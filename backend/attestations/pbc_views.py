"""The PBC request list. Reading an attached document is the second folder-permission bypass (``access.py`` holds it
beside the first): the issued auditor under a live grant, the assignee for their own lines."""
import csv
import functools

from django.db.models import F
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from audit.events import record_package_event
from documents import monitor
from documents.access import accessible_folder_ids
from documents.downloads import serve_stored_file
from notifications import webhooks
from notifications.wording import count_of

from . import access
from .actionable import live_package_q
import django_filters as filters

from config.personfilters import IdFilterSet, person

from .models import EvidencePackage, PackageGrant, PbcItem, PbcRequest
from .serializers import PbcItemSerializer, PbcRequestSerializer
from .snapshot import digest_and_size, stamp


def _name(user):
    return (user.get_full_name() or user.get_username())[:200]


def _side(user, package):
    """Which side of the table the caller sits on for this package."""
    if access.live_grant(user, package) is not None:
        return PbcRequest.Side.AUDITOR
    if access.can_assemble(user):
        return PbcRequest.Side.ORGANISATION
    return None


def _require_list_open(package):
    """A withdrawn package closes its request list: nothing on it changes again, whoever asks."""
    if package.status == EvidencePackage.Status.WITHDRAWN:
        raise ValidationError({"detail": "This package is withdrawn; its request list is closed."})


def _hold_package(package):
    """Hold a sealed package against its withdrawal for the rest of the transaction, before any request row: a
    withdrawal waits for the write, or the write waits for it and then reads the package withdrawn and the auditor's
    grant revoked. Returns the package as it stands. NO KEY: rows that point at the package need not wait. A draft is
    not held, so request-list work does not queue behind a seal that is hashing files; a draft cannot be withdrawn."""
    if package.status == EvidencePackage.Status.DRAFT:
        return package
    return EvidencePackage.objects.select_for_update(no_key=True).get(pk=package.pk)


class PbcRequestFilter(IdFilterSet):
    """``assignee`` as a number, not a ModelChoiceFilter, which answers 400 for an id that is nobody and 200 for one
    that is somebody: an auditor may GET this collection and would learn who exists."""

    assignee = person("assignee_id")

    class Meta:
        model = PbcRequest
        fields = ["package", "status", "assignee", "priority"]


def _atomic(method):
    """Run a status-changing action in one transaction, so the row lock taken by ``_locked`` holds until the new
    status is saved."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with transaction.atomic():
            return method(self, *args, **kwargs)
    return wrapper


class PbcRequestViewSet(viewsets.ModelViewSet):
    serializer_class = PbcRequestSerializer
    permission_classes = [IsAuthenticated]
    filterset_class = PbcRequestFilter
    search_fields = ["reference", "title", "description", "control_ref"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = access.readable_pbc_requests(self.request.user)
        if self.request.query_params.get("mine") in ("1", "true"):
            # The caller's work list: a withdrawn package's lines are history, not work, so they leave it as they
            # leave the bell (review 2026-12-27, R5). Each stays readable by its id and on the package's own list.
            qs = qs.filter(live_package_q(), assignee=self.request.user)
        return qs.select_related("package", "assignee", "package_control").prefetch_related("items")

    def _locked(self):
        """The request re-read under a row lock (``get_object`` has applied permissions), so the status check and
        the save are one step: an accept racing a withdraw, or two accepts, cannot both pass. A sealed package is held
        first (``_hold_package``), so the package and the grant read with the row are the ones a withdrawal left."""
        req = self.get_object()
        _hold_package(req.package)
        # The request row only (``of``): the package is held above when it needs to be, and NO KEY at that.
        return (PbcRequest.objects.select_for_update(of=("self",))
                .select_related("package").get(pk=req.pk))

    def perform_create(self, serializer):
        user = self.request.user
        data = serializer.validated_data
        package = data["package"]
        if package not in access.readable_packages(user):
            raise PermissionDenied("That package is not available to you.")
        _require_list_open(package)
        side = _side(user, package)
        if side is None:
            raise PermissionDenied("Only framework managers, or an auditor with live access to this audit package, "
                                   "can add a request. Ask an administrator.")
        row = data.get("package_control")
        if row is not None and row.package_id != package.pk:
            raise ValidationError({"package_control": "Pick a control in this package."})
        assignee = data.get("assignee")
        for attempt in range(3):
            try:
                with transaction.atomic():
                    # The checks above again, under the hold a withdrawal waits for or makes this wait for.
                    package = _hold_package(package)
                    _require_list_open(package)
                    side = _side(user, package)
                    if side is None:
                        raise PermissionDenied("Only framework managers, or an auditor with live access to this audit "
                                               "package, can add a request. Ask an administrator.")
                    ordinal = (package.pbc_requests.order_by("-ordinal").values_list("ordinal", flat=True).first()
                               or 0) + 1
                    req = serializer.save(
                        ordinal=ordinal, reference=f"PBC-{ordinal:02d}",
                        control_ref=row.control_ref if row else "",
                        assignee_name=_name(assignee) if assignee else "",
                        requested_by=user, requested_by_name=_name(user), requested_by_side=side,
                    )
                break
            except IntegrityError:
                if attempt == 2:
                    raise
        record_package_event(self.request, package, "create",
                             f"{req.reference} raised by the {side}: {req.title[:120]}")
        if side == PbcRequest.Side.AUDITOR:
            webhooks.post_event(
                "pbc.raised", f"Auditor request {req.reference}: {req.title}",
                f"Raised by {req.requested_by_name} in {package.name}."
                f"{' Due ' + req.due_date.isoformat() + '.' if req.due_date else ''}",
                facts=[("Assigned to", req.assignee_name or "nobody yet"), ("Control", req.control_ref or "-")],
                path="/packages", severity="medium")

    EDITABLE = {"title", "description", "package_control", "priority", "due_date", "assignee"}

    @_atomic
    def perform_update(self, serializer):
        # Saved from the locked row, so a concurrent accept, return or withdraw is not written back over.
        req = serializer.instance = self._locked()
        user = self.request.user
        data = serializer.validated_data
        touched = set(data) & self.EDITABLE
        # The serializer drops read-only fields silently: say so, so a client PATCHing status learns to use the actions.
        stray = set(getattr(self.request.data, "keys", lambda: [])()) - self.EDITABLE
        if stray:
            raise ValidationError({"detail": "Only the request's own details can be changed here. "
                                             "Use Mark provided, Accept, Return or Withdraw to move it on."})
        _require_list_open(req.package)
        if not self._may_edit(user, req):
            raise PermissionDenied("Only framework managers, or the auditor who raised it while it is open or returned, "
                                   "can change this request.")
        # Who answers a request is the organisation's to say. An auditor's field takes nobody (its choices are empty), so
        # for them the only value it carries is "nobody", which would take the line away from the person working it.
        if "assignee" in data and not access.can_assemble(user) \
                and (data["assignee"].pk if data["assignee"] else None) != req.assignee_id:
            raise PermissionDenied("Only the organisation can change who a request is assigned to.")
        extra = {}
        if "package_control" in data:
            row = data.get("package_control")
            if row is not None and row.package_id != req.package_id:
                raise ValidationError({"package_control": "Pick a control in this package."})
            extra["control_ref"] = row.control_ref if row else ""
        if "assignee" in data:
            extra["assignee_name"] = _name(data["assignee"]) if data.get("assignee") else ""
        if "due_date" in data and data.get("due_date") != req.due_date:
            extra["reminders_sent"] = []      # a new date is a new clock
        serializer.save(**extra)
        if touched:
            record_package_event(self.request, req.package, "update",
                                 f"{req.reference} edited: {', '.join(sorted(touched))}")

    @staticmethod
    def _may_edit(user, req):
        if access.can_assemble(user):
            return True
        grant = access.live_grant(user, req.package)
        return (grant is not None and req.requested_by_id == user.pk
                and req.status in (PbcRequest.Status.OPEN, PbcRequest.Status.RETURNED))

    def perform_destroy(self, instance):
        raise ValidationError({"detail": "A request cannot be deleted. Withdraw it instead."})

    @action(detail=True, methods=["post"])
    @_atomic
    def provide(self, request, pk=None):
        """Mark the answer given: needs an attached document or a note saying why there is none."""
        req = self._locked()
        user = request.user
        if not (access.can_assemble(user) or req.assignee_id == user.pk):
            raise PermissionDenied("Only framework managers, or the person this request is assigned to, "
                                   "can answer it.")
        _require_list_open(req.package)
        if not req.is_actionable:
            raise ValidationError({"detail": f"This request is {req.get_status_display().lower()}."})
        note = str(request.data.get("response_note") or "").strip()[:4000]
        if not note and not req.items.exists():
            raise ValidationError({"response_note": "Attach a document, or say why nothing is attached."})
        req.response_note = note
        req.status = PbcRequest.Status.PROVIDED
        stamp(req, user, "provided")
        req.save()
        record_package_event(request, req.package, "update",
                             f"{req.reference} provided by {_name(user)} ({count_of(req.items.count(), 'item')})")
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=["post"])
    @_atomic
    def accept(self, request, pk=None):
        req = self._locked()
        if not self._may_judge(request.user, req):
            raise PermissionDenied("Only the auditor this package was issued to, or a framework manager "
                                   "closing a request they entered for the auditor, can accept an answer.")
        _require_list_open(req.package)
        if req.status != PbcRequest.Status.PROVIDED:
            raise ValidationError({"detail": "Only a provided request can be accepted."})
        req.status = PbcRequest.Status.ACCEPTED
        stamp(req, request.user, "accepted")
        req.save()
        record_package_event(request, req.package, "update",
                             f"{req.reference} accepted by {_name(request.user)}")
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=["post"], url_path="return")
    @_atomic
    def return_(self, request, pk=None):
        req = self._locked()
        if not self._may_judge(request.user, req):
            raise PermissionDenied("Only the auditor this package was issued to, or a framework manager "
                                   "closing a request they entered for the auditor, can return an answer.")
        _require_list_open(req.package)
        if req.status != PbcRequest.Status.PROVIDED:
            raise ValidationError({"detail": "Only a provided request can be returned."})
        note = str(request.data.get("returned_note") or "").strip()[:4000]
        if not note:
            raise ValidationError({"returned_note": "Say what is missing or wrong."})
        req.returned_note = note
        req.returned_at = timezone.now()
        req.status = PbcRequest.Status.RETURNED
        req.reminders_sent = []
        req.save()
        record_package_event(request, req.package, "update",
                             f"{req.reference} returned by {_name(request.user)}: {note[:100]}")
        webhooks.post_event(
            "pbc.returned", f"Returned by the auditor: {req.reference} {req.title}",
            f"{_name(request.user)} returned the answer in {req.package.name}: {note[:300]}",
            facts=[("Assigned to", req.assignee_name or "nobody yet")],
            path="/packages", severity="high")
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=["post"])
    @_atomic
    def withdraw(self, request, pk=None):
        req = self._locked()
        user = request.user
        own = access.live_grant(user, req.package) is not None and req.requested_by_id == user.pk
        if not (access.can_assemble(user) or own):
            raise PermissionDenied("Only framework managers, or the auditor who raised it, can withdraw a request.")
        _require_list_open(req.package)
        if req.status in (PbcRequest.Status.ACCEPTED, PbcRequest.Status.WITHDRAWN):
            raise ValidationError({"detail": f"This request is already {req.get_status_display().lower()}."})
        req.status = PbcRequest.Status.WITHDRAWN
        req.withdrawn_at = timezone.now()
        req.save(update_fields=["status", "withdrawn_at", "updated_at"])
        record_package_event(request, req.package, "update",
                             f"{req.reference} withdrawn by {_name(user)}")
        return Response(self.get_serializer(req).data)

    @staticmethod
    def _may_judge(user, req):
        # The issued auditor judges any line; the organisation only a line it raised itself (one it transcribed from the
        # auditor's email).
        if access.live_grant(user, req.package) is not None:
            return True
        return access.can_assemble(user) and req.requested_by_side == PbcRequest.Side.ORGANISATION

    @action(detail=False, methods=["get"])
    def export(self, request):
        from config.csvsafe import csv_safe

        rows = self.filter_queryset(self.get_queryset())
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="pbc-requests.csv"'
        writer = csv.writer(response)
        writer.writerow(["Package", "Reference", "Title", "Control", "Priority", "Status", "Due",
                         "Assignee", "Raised by", "Side", "Provided", "Items", "Accepted", "Note"])
        for r in rows:
            writer.writerow(csv_safe([
                r.package.name, r.reference, r.title, r.control_ref, r.get_priority_display(),
                r.get_status_display(), r.due_date or "", r.assignee_name, r.requested_by_name,
                r.get_requested_by_side_display(), timezone.localtime(r.provided_at).date() if r.provided_at else "",
                "; ".join(i.document_name for i in r.items.all()),
                timezone.localtime(r.accepted_at).date() if r.accepted_at else "",
                r.returned_note if r.status == "returned" else r.response_note,
            ]))
        return response


class PbcItemViewSet(viewsets.ModelViewSet):
    serializer_class = PbcItemSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["request"]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        return PbcItem.objects.filter(
            request__in=access.readable_pbc_requests(self.request.user)
        ).select_related("request__package", "document")

    @staticmethod
    def _may_answer(user, req):
        return access.can_assemble(user) or req.assignee_id == user.pk

    def perform_create(self, serializer):
        user = self.request.user
        req = serializer.validated_data["request"]
        document = serializer.validated_data.get("document")
        if req not in access.readable_pbc_requests(user):
            raise PermissionDenied("That request is not available to you.")
        if not self._may_answer(user, req):
            raise PermissionDenied("Only framework managers, or the person this request is assigned to, "
                                   "can attach documents to it.")
        _require_list_open(req.package)
        if req.status in (PbcRequest.Status.ACCEPTED, PbcRequest.Status.WITHDRAWN):
            raise ValidationError({"detail": f"This request is {req.get_status_display().lower()}."})
        if document is None:
            raise ValidationError({"document": "A document is required."})
        # You cannot hand over what you cannot see: the same rule as pinning.
        if document.folder_id not in accessible_folder_ids(user):
            raise PermissionDenied("You can only attach documents from folders you can already see.")
        # Hashed before the lock, so the line is not held while a large file is read.
        sha, size = digest_and_size(document.file)
        with transaction.atomic():
            # Decided under the request's row lock (the one accept, return, withdraw and a detach take), and a sealed
            # package's hold before it: an accept or a withdrawal that committed since the checks above must not gain
            # an attachment, and of two attaches of one document the second finds the first instead of failing on the
            # unique pair.
            _hold_package(req.package)
            req = (PbcRequest.objects.select_for_update(of=("self",))
                   .select_related("package").get(pk=req.pk))
            if not self._may_answer(user, req):
                raise PermissionDenied("Only framework managers, or the person this request is assigned to, "
                                       "can attach documents to it.")
            _require_list_open(req.package)
            if req.status in (PbcRequest.Status.ACCEPTED, PbcRequest.Status.WITHDRAWN):
                raise ValidationError({"detail": f"This request is {req.get_status_display().lower()}."})
            if req.items.filter(document=document).exists():
                raise ValidationError({"document": "Already attached to this request."})
            item = serializer.save(
                request=req, document_name=document.name[:255], version=document.version, size_bytes=size,
                content_sha256=sha or "", attached_by=user, attached_by_name=_name(user),
            )
        record_package_event(self.request, req.package, "update",
                             f"{req.reference}: attached '{item.document_name}' v{item.version}")

    def perform_destroy(self, instance):
        # One step under the request's row lock (the one accept, return and withdraw take): an accept landing between
        # the check and the reopening must not be overwritten with "open", nor an accepted request lose its attachment.
        with transaction.atomic():
            _hold_package(instance.request.package)
            req = (PbcRequest.objects.select_for_update(of=("self",))
                   .select_related("package").get(pk=instance.request_id))
            if not self._may_answer(self.request.user, req):
                raise PermissionDenied("Only framework managers, or the person this request is assigned to, "
                                       "can change its answer.")
            _require_list_open(req.package)
            if req.status in (PbcRequest.Status.ACCEPTED, PbcRequest.Status.WITHDRAWN):
                raise ValidationError({"detail": f"This request is {req.get_status_display().lower()}."})
            record_package_event(self.request, req.package, "update",
                                 f"{req.reference}: detached '{instance.document_name}'")
            instance.delete()
            # An answer with nothing attached and no note is no answer (provide would refuse it): back to open.
            if (req.status == PbcRequest.Status.PROVIDED and not req.response_note
                    and not req.items.exists()):
                req.status = PbcRequest.Status.OPEN
                req.provided_at = None
                req.save(update_fields=["status", "provided_at", "updated_at"])
                record_package_event(self.request, req.package, "update",
                                     f"{req.reference}: reopened, its last document was detached")

    def _touch_grant(self, request, package):
        grant = access.live_grant(request.user, package)
        if grant is not None:
            PackageGrant.objects.filter(pk=grant.pk).update(
                last_accessed_at=timezone.now(), access_count=F("access_count") + 1)

    @staticmethod
    def _attached_file(item):
        """The file as it stood when attached, or None: ``document.file`` would hand the auditor whatever a later
        version holds while the item still names the attached version and digest. No archived version means gone."""
        document = item.document
        if document is None or not document.file:
            return None
        if document.version == item.version:
            return document.file
        archived = document.versions.filter(version=item.version).first()
        return archived.file if archived is not None and archived.file else None

    def _stored_for_read(self, request, item):
        stored = self._attached_file(item)
        if stored is None:
            raise ValidationError({"detail": "This document is no longer available."})
        monitor.refuse_if_quarantined(item.document)
        if item.document.version != item.version:
            # The bytes served are an archived version, which the sweep quarantines on its own.
            monitor.refuse_if_quarantined(item.document.versions.filter(version=item.version).first())
        package = item.request.package
        self._touch_grant(request, package)
        return stored, package

    @action(detail=True, methods=["get"])
    def preview(self, request, pk=None):
        from documents.views import preview_response

        item = self.get_object()
        stored, package = self._stored_for_read(request, item)
        record_package_event(request, package, "read",
                             f"previewed '{item.document_name}' from {item.request.reference} in package {package.pk}")
        return preview_response(request, stored, item.document_name, item.document)

    @action(detail=True, methods=["get"])
    def file(self, request, pk=None):
        item = self.get_object()
        stored, package = self._stored_for_read(request, item)
        record_package_event(request, package, "read",
                             f"read '{item.document_name}' from {item.request.reference} in package {package.pk}")
        return serve_stored_file(stored, item.document_name)
