import csv

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from accounts.permissions import AUDITOR_REFUSED, ONLY, ONLY_ADMINISTRATORS, is_external_auditor
from documents.models import FolderPermission
from documents.serializers import person_name
from notifications.wording import count_of

from .models import (
    AccessReview,
    AccessReviewItem,
    ChampionGroup,
    GroupMember,
    MeetingMinute,
    MeetingSeries,
)
from .serializers import (
    AccessReviewItemSerializer,
    AccessReviewSerializer,
    ChampionGroupSerializer,
    GroupMemberSerializer,
    MeetingMinuteSerializer,
    MeetingSeriesSerializer,
    ReviewIsCompleted,
)


class AccessAuditPermission(BasePermission):
    """Managers run access reviews, auditors may read them. With the audit log, one of the two places an external
    auditor is let in on purpose."""

    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            self.message = "Only administrators and auditors can read access reviews."
            return u.can_manage_users or u.is_auditor
        self.message = "Only administrators can run an access review."
        return u.can_manage_users


class ManageDocumentsOrReadOnly(BasePermission):
    """Meeting cadence and minutes are the organisation's own record: an external auditor gets only what is put in a
    package."""

    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated):
            return False
        if is_external_auditor(u):
            self.message = AUDITOR_REFUSED
            return False
        self.message = ONLY["can_manage_documents"]
        return True if request.method in SAFE_METHODS else u.can_manage_documents


class ManageUsersOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated):
            return False
        if is_external_auditor(u):
            self.message = AUDITOR_REFUSED
            return False
        self.message = ONLY_ADMINISTRATORS
        return True if request.method in SAFE_METHODS else u.can_manage_users


CAP_FLAGS = [
    ("can_manage_users", "users"),
    ("can_manage_frameworks", "frameworks"),
    ("can_manage_documents", "documents"),
    ("can_manage_folders", "folders"),
    ("can_view_all", "view-all"),
    ("is_auditor", "auditor"),
]

# Snapshot fields are user-controlled: every export row goes through csv_safe so "=1+1" cannot run as a formula.
from config.csvsafe import csv_safe as _csv_safe  # noqa: E402


def _snapshot_items(review):
    from django.contrib.auth import get_user_model
    from django.db.models import Count

    User = get_user_model()
    # Two grouped counts, not two queries an account: a review snapshots every account in the workspace at once.
    by_user = dict(FolderPermission.objects.filter(user__isnull=False).values_list("user").annotate(n=Count("id")))
    by_role = dict(FolderPermission.objects.filter(role__isnull=False).values_list("role").annotate(n=Count("id")))
    rows = []
    for u in User.objects.select_related("role").order_by("username"):
        caps = ", ".join(label for attr, label in CAP_FLAGS if getattr(u, attr))
        grants = by_user.get(u.pk, 0) + (by_role.get(u.role_id, 0) if u.role_id else 0)
        rows.append(AccessReviewItem(
            review=review, user=u,
            username=u.username, full_name=u.get_full_name(), email=u.email,
            job_title=getattr(u, "job_title", "") or "",
            role_name=u.role.name if u.role_id else "",
            is_active=u.is_active, last_login=u.last_login,
            folder_grants=grants, capabilities=caps,
        ))
    AccessReviewItem.objects.bulk_create(rows)


def _apply_revocations(request, review):
    """Deactivate each account the review decided to revoke; returns ``{"revoked": [usernames], "skipped": [{"username",
    "reason"}]}``. The reviewer's own account, superusers, missing users and the last administrator are reported, never
    applied."""
    from accounts.session_views import _blacklist_all
    from accounts.views import last_administrator_would_go, lock_administrators
    from audit.events import record_auth_event

    revoked, skipped = [], []
    # Taken in turn with the user API's own removals, so the last-administrator check sees what those left.
    lock_administrators()
    rows = review.items.filter(decision=AccessReviewItem.Decision.REVOKE).select_related("user", "user__role")
    for item in rows:
        user = item.user
        if user is None:
            skipped.append({"username": item.username, "reason": "the account no longer exists"})
            continue
        if user.pk == request.user.pk:
            skipped.append({"username": user.username, "reason": "you cannot revoke your own access"})
            continue
        if user.is_superuser:
            skipped.append({"username": user.username,
                            "reason": "an administrator who works across workspaces is deactivated by hand, "
                                      "never by a review"})
            continue
        if not user.is_active:
            skipped.append({"username": user.username, "reason": "already inactive"})
            continue
        # The rule the user API and the Django admin share, judged after the lock taken above.
        if last_administrator_would_go(user, active=False):
            skipped.append({"username": user.username, "reason": "this is the last active administrator"})
            continue
        user.is_active = False
        user.save(update_fields=["is_active"])
        sessions = _blacklist_all(user)
        record_auth_event(
            request, user, "deactivated",
            f"access revoked by review \"{review.name}\" ({count_of(sessions, 'refresh token')} revoked)")
        revoked.append(user.username)
    return {"revoked": revoked, "skipped": skipped}


class AccessReviewViewSet(viewsets.ModelViewSet):
    queryset = AccessReview.objects.all()
    serializer_class = AccessReviewSerializer
    permission_classes = [AccessAuditPermission]
    filterset_fields = ["status"]

    def perform_create(self, serializer):
        with transaction.atomic():
            review = serializer.save(created_by=self.request.user)
            _snapshot_items(review)

    def perform_update(self, serializer):
        # Under the row lock ``complete`` takes: the instance was read before it, so a completion that committed in
        # between would otherwise be written back as open, with its revocations still applied.
        with transaction.atomic():
            locked = AccessReview.objects.select_for_update().get(pk=serializer.instance.pk)
            if locked.status == AccessReview.Status.COMPLETED:
                raise ReviewIsCompleted()
            # Save the row as it is now: the loaded copy would write an older name or notes over a concurrent edit.
            serializer.instance = locked
            serializer.save()

    def perform_destroy(self, instance):
        # A completed review is the evidence that the control operated, so it is not deletable; the status is re-read
        # under the lock, not trusted from a request that began before a completion.
        with transaction.atomic():
            locked = AccessReview.objects.select_for_update().get(pk=instance.pk)
            if locked.status == AccessReview.Status.COMPLETED:
                raise ReviewIsCompleted()
            locked.delete()

    @staticmethod
    def _shown(request):
        """``decisions``, the decision the screen showed for each row (``{item id: decision}``). Required: a review is
        completed only as it was seen, so a request without it, or with a map of another shape, is a 400."""
        shown = request.data.get("decisions")
        refused = ValidationError({"decisions": "Send the decision shown for each row, by its id, so the review is "
                                                "completed as you saw it."})
        if not isinstance(shown, dict):
            raise refused
        out = {}
        for key, decision in shown.items():
            if not isinstance(decision, str) or decision not in AccessReviewItem.Decision.values:
                raise refused
            try:
                out[int(key)] = decision
            except (TypeError, ValueError):
                raise refused
        return out

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        self.get_object()  # permission and workspace checks
        shown = self._shown(request)
        # One transaction under a row lock: two completions must not both pass the status check and apply the
        # revocations twice, and a failure half way must not leave accounts revoked on a review that reads as open.
        with transaction.atomic():
            review = AccessReview.objects.select_for_update().get(pk=pk)
            if review.status == AccessReview.Status.COMPLETED:
                return Response({"detail": "This review is already completed."}, status=status.HTTP_400_BAD_REQUEST)
            # What is applied must be what the reviewer saw: a decision changed by someone else after the screen was
            # drawn is refused, not revoked unseen. Decisions are written under this same lock (AccessReviewItemViewSet),
            # so none can change between this check and the revocations.
            current = dict(review.items.values_list("id", "decision"))
            if set(shown) != set(current):
                raise ValidationError({"decisions": "Send the decision shown for each row of this review."})
            changed = sorted(item_id for item_id, decision in current.items() if shown[item_id] != decision)
            if changed:
                names = dict(review.items.filter(pk__in=changed).values_list("id", "username"))
                return Response(
                    {"detail": f"{count_of(len(changed), 'decision')} changed since this page was loaded. "
                               "Reload, check them, then complete the review.",
                     "code": "decisions_changed",
                     "changed": [{"id": item_id, "username": names.get(item_id, ""), "decision": current[item_id]}
                                 for item_id in changed]},
                    status=status.HTTP_409_CONFLICT)
            pending = review.items.filter(decision=AccessReviewItem.Decision.PENDING).count()
            if pending:
                return Response(
                    {"detail": f"{count_of(pending, 'row')} still {'needs' if pending == 1 else 'need'} a decision."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            applied = _apply_revocations(request, review)
            review.status = AccessReview.Status.COMPLETED
            review.completed_at = timezone.now()
            review.save(update_fields=["status", "completed_at"])
        data = AccessReviewSerializer(review).data
        data["applied"] = applied
        return Response(data)

    @action(detail=True, methods=["get"])
    def export(self, request, pk=None):
        review = self.get_object()
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            f'attachment; filename="access-review-{review.id}.csv"'
        )
        writer = csv.writer(response)
        writer.writerow([
            "Username", "Full name", "Email", "Job title", "Role", "Active",
            "Last login", "Folder grants", "Capabilities",
            "Decision", "Notes", "Decided by", "Decided at",
        ])
        for it in review.items.select_related("decided_by"):
            writer.writerow(_csv_safe([
                it.username, it.full_name, it.email, it.job_title, it.role_name,
                "yes" if it.is_active else "no",
                it.last_login.isoformat() if it.last_login else "",
                it.folder_grants, it.capabilities,
                it.get_decision_display(), it.decision_notes,
                person_name(it.decided_by),
                it.decided_at.isoformat() if it.decided_at else "",
            ]))
        return response


class AccessReviewItemViewSet(viewsets.ModelViewSet):
    queryset = AccessReviewItem.objects.select_related("review", "decided_by")
    serializer_class = AccessReviewItemSerializer
    permission_classes = [AccessAuditPermission]
    # The grid needs every account at once; the default 50-row page would truncate the audit grid.
    pagination_class = None
    filterset_fields = ["review", "decision"]
    http_method_names = ["get", "patch", "head", "options"]

    def perform_update(self, serializer):
        # Under the review's row lock (the one ``complete`` takes): no decision lands between the completion check and
        # its revocations, or after the review is sealed.
        with transaction.atomic():
            review = AccessReview.objects.select_for_update().get(pk=serializer.instance.review_id)
            if review.status == AccessReview.Status.COMPLETED:
                raise ReviewIsCompleted()
            # Reload the row under the lock: saving the copy loaded before it would write back a decision that a
            # concurrent request has since changed.
            serializer.instance = AccessReviewItem.objects.select_for_update().get(pk=serializer.instance.pk)
            serializer.save()


class MeetingSeriesViewSet(viewsets.ModelViewSet):
    queryset = MeetingSeries.objects.select_related("owner")
    serializer_class = MeetingSeriesSerializer
    permission_classes = [ManageDocumentsOrReadOnly]
    filterset_fields = ["active"]
    search_fields = ["name"]


class MeetingMinuteViewSet(viewsets.ModelViewSet):
    queryset = MeetingMinute.objects.select_related("series", "created_by")
    serializer_class = MeetingMinuteSerializer
    permission_classes = [ManageDocumentsOrReadOnly]
    filterset_fields = ["series"]

    def perform_create(self, serializer):
        from documents.scanning import scan_or_raise
        scan_or_raise(serializer.validated_data.get("file"), self.request)
        self._scanned(serializer.save(created_by=self.request.user))

    def perform_update(self, serializer):
        from documents.scanning import scan_or_raise
        replaced = serializer.validated_data.get("file")
        scan_or_raise(replaced, self.request)
        minute = serializer.save()
        if replaced:
            # A new file is a new scan subject, scanner on or off: the old file's quarantine and verdict do not carry
            # over, or the replacement would be refused for what the bytes it replaced held (as a document version).
            minute.scan_status, minute.scan_signature, minute.quarantined_at = "unscanned", "", None
            minute.save(update_fields=["scan_status", "scan_signature", "quarantined_at"])
            self._scanned(minute)

    @staticmethod
    def _scanned(minute):
        """The file just uploaded passed the scanner: record that, and lift a quarantine the bytes it replaced earned."""
        from documents import monitor
        if minute.file and monitor.enabled():
            minute.scan_status, minute.scan_signature = "clean", ""
            minute.scanned_at, minute.quarantined_at = timezone.now(), None
            minute.save(update_fields=["scan_status", "scan_signature", "scanned_at", "quarantined_at"])

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        """Minutes are internal governance records, not package evidence: an external auditor has no route to them,
        grant or no grant."""
        from documents.downloads import serve_stored_file
        if request.user.is_auditor:
            raise PermissionDenied("Meeting minutes are not part of an audit package.")
        from documents import monitor
        minute = monitor.refuse_if_quarantined(self.get_object())
        return serve_stored_file(minute.file, f"{minute.title or 'minutes'}")


class ChampionGroupViewSet(viewsets.ModelViewSet):
    queryset = ChampionGroup.objects.select_related("owner")
    serializer_class = ChampionGroupSerializer
    permission_classes = [ManageUsersOrReadOnly]
    search_fields = ["name"]


class GroupMemberViewSet(viewsets.ModelViewSet):
    queryset = GroupMember.objects.select_related("group", "user")
    serializer_class = GroupMemberSerializer
    permission_classes = [ManageUsersOrReadOnly]
    filterset_fields = ["group"]


from django.db.models import Count
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import User
from compliance.models import Control

from .models import Risk, RiskNote
from .risk_import import MAX_FILE_BYTES, normalize, parse_upload
from .serializers import RiskNoteSerializer, RiskSerializer


def _lock_workspace():
    """Row lock on the active workspace, held to the end of the surrounding transaction: serialises the writers that
    must not interleave (risk imports). NO KEY: every tenant insert checks its foreign key to this row with KEY SHARE,
    which a plain FOR UPDATE would make wait for the whole import on PostgreSQL."""
    from accounts import tenancy
    from accounts.models import Workspace

    Workspace.objects.select_for_update(no_key=True).filter(pk=tenancy.current_id()).first()


class RiskPermission(BasePermission):
    """Read: anyone but an external auditor. Create, delete, import: framework managers. Update: framework managers,
    or the risk's owner driving their remediation."""

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if is_external_auditor(user):
            # An outside auditor gets the findings that reach a package, not the whole register.
            self.message = AUDITOR_REFUSED
            return False
        if request.method in SAFE_METHODS:
            return True
        if view.action in ("create", "import_file"):
            self.message = "Only framework managers can add risks. Ask an administrator."
            return user.can_manage_frameworks
        return True  # PATCH/DELETE decided per-object below

    def has_object_permission(self, request, view, obj):
        user = request.user
        if request.method in SAFE_METHODS:
            return True
        if request.method == "DELETE":
            self.message = "Only framework managers can delete a risk. Ask an administrator."
            return user.can_manage_frameworks
        self.message = "Only framework managers, or the risk's owner, can change a risk."
        return user.can_manage_frameworks or obj.owner_id == user.id


class RiskViewSet(viewsets.ModelViewSet):
    serializer_class = RiskSerializer
    permission_classes = [RiskPermission]
    filterset_fields = ["status", "risk_type", "owner", "control", "treatment"]
    search_fields = ["title", "description", "jira_key"]

    def get_queryset(self):
        # The note count makes this a GROUP BY, which ignores Meta.ordering: the order is explicit, with the id as a
        # unique tie-break, or pages may repeat or skip a risk.
        return (
            Risk.objects.select_related(
                "owner", "created_by",
                "control", "control__category", "control__category__framework",
            )
            .annotate(note_count=Count("notes", distinct=True))
            .order_by("-created_at", "-id")
        )

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        today = timezone.localdate()
        live = Risk.objects.filter(status__in=[Risk.Status.OPEN, Risk.Status.MITIGATING])
        by_rating = {"low": 0, "moderate": 0, "high": 0, "critical": 0}
        for risk in live.only("likelihood", "impact"):
            by_rating[risk.rating] += 1
        return Response({
            "open": live.filter(status=Risk.Status.OPEN).count(),
            "mitigating": live.filter(status=Risk.Status.MITIGATING).count(),
            "overdue": live.filter(due_date__lt=today).count(),
            "accepted": Risk.objects.filter(status=Risk.Status.ACCEPTED).count(),
            "closed": Risk.objects.filter(status=Risk.Status.CLOSED).count(),
            "by_rating": by_rating,
        })

    @action(detail=False, methods=["get"])
    def export(self, request):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="risk-register.csv"'
        writer = csv.writer(response)
        writer.writerow([
            "Title", "Type", "Status", "Treatment", "Likelihood", "Impact",
            "Score", "Rating", "Owner", "Due date", "Identified", "Control",
            "Jira", "Mitigation plan", "Description", "Created", "Closed",
        ])
        for r in self.get_queryset().order_by("status", "-created_at"):
            writer.writerow(_csv_safe([
                r.title, r.get_risk_type_display(), r.get_status_display(),
                r.get_treatment_display(), r.likelihood, r.impact,
                r.score, r.rating,
                person_name(r.owner),
                r.due_date.isoformat() if r.due_date else "",
                r.identified_on.isoformat() if r.identified_on else "",
                r.control.control_id if r.control else "",
                r.jira_key, r.mitigation_plan, r.description,
                timezone.localtime(r.created_at).date().isoformat(),
                timezone.localtime(r.closed_at).date().isoformat() if r.closed_at else "",
            ]))
        return response

    @action(detail=False, methods=["post"], url_path="import")
    def import_file(self, request):
        """Create risks from a .csv or .xlsx register: a title that already exists is skipped, and row problems come
        back as warnings."""
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": "Attach a .csv or .xlsx file."})
        if upload.size > MAX_FILE_BYTES:
            raise ValidationError({"file": "File is larger than the 2 MB import limit."})
        try:
            rows = parse_upload(upload.name, upload.read())
        except ValueError as exc:
            raise ValidationError({"file": str(exc)})
        records, issues, fatal = normalize(rows)
        if fatal:
            raise ValidationError({"file": fatal})
        if getattr(rows, "encoding", "utf-8") != "utf-8":
            issues.insert(0, {"row": 0, "field": "file",
                              "message": f"The file is not UTF-8, so it was read as {rows.encoding}"})

        owners_by_login, owners_by_name = {}, {}
        for u in User.objects.all():
            owners_by_login[u.username.lower()] = u
            if u.email:
                owners_by_login[u.email.lower()] = u
            full = u.get_full_name().strip().lower()
            if full:
                owners_by_name.setdefault(full, []).append(u)

        control_lookup = {}
        for c in Control.objects.select_related("category__framework"):
            control_lookup.setdefault(c.control_id.lower(), []).append(c)
            control_lookup.setdefault(
                f"{c.category.framework.key.lower()}:{c.control_id.lower()}", [c]
            )

        created, skipped = [], []
        with transaction.atomic():
            # Two imports of one register run one after the other: the second reads the titles the first committed.
            _lock_workspace()
            existing_titles = {t.lower() for t in Risk.objects.values_list("title", flat=True)}
            for rec in records:
                if rec["title"].lower() in existing_titles:
                    skipped.append({"row": rec["row"], "title": rec["title"],
                                    "reason": "a risk with this title already exists"})
                    continue
                owner = None
                if rec["owner"]:
                    key = rec["owner"].lower()
                    owner = owners_by_login.get(key)
                    named = owners_by_name.get(key, [])
                    if owner is None and len(named) == 1:
                        owner = named[0]
                    if owner is None:
                        reason = ("matches more than one person, use a username or email" if len(named) > 1
                                  else "not found")
                        issues.append({"row": rec["row"], "field": "owner",
                                       "message": f"Owner \"{rec['owner']}\" {reason}, left unassigned"})
                control = None
                if rec["control"]:
                    matches = control_lookup.get(rec["control"].lower(), [])
                    if len(matches) == 1:
                        control = matches[0]
                    else:
                        reason = "not found" if not matches else "ambiguous, prefix with framework key like soc2:CC6.1"
                        issues.append({"row": rec["row"], "field": "control",
                                       "message": f"Control \"{rec['control']}\" {reason}"})
                risk = Risk.objects.create(
                    title=rec["title"],
                    description=rec["description"],
                    status=rec["status"],
                    risk_type=rec["risk_type"],
                    treatment=rec["treatment"],
                    likelihood=rec["likelihood"] or 3,
                    impact=rec["impact"] or 3,
                    owner=owner,
                    control=control,
                    due_date=rec["due_date"],
                    identified_on=rec["identified_on"] or timezone.localdate(),
                    jira_key=rec["jira_key"],
                    mitigation_plan=rec["mitigation_plan"],
                    created_by=request.user,
                    closed_at=timezone.now() if rec["status"] == Risk.Status.CLOSED else None,
                )
                if rec["note"]:
                    RiskNote.objects.create(risk=risk, author=request.user, text=rec["note"])
                existing_titles.add(rec["title"].lower())
                created.append(risk.id)

        return Response({
            "created": len(created),
            "skipped": skipped,
            "warnings": issues,
        })


class RiskNoteViewSet(viewsets.ModelViewSet):
    """Anyone but an external auditor may read and add notes; a note is deleted by its author or a framework manager."""
    serializer_class = RiskNoteSerializer
    http_method_names = ["get", "post", "delete", "head", "options"]
    filterset_fields = ["risk"]

    def get_queryset(self):
        return RiskNote.objects.select_related("author").all()

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)

    def perform_destroy(self, instance):
        user = self.request.user
        if not (user.can_manage_frameworks or instance.author_id == user.id):
            raise PermissionDenied("Only the note's author or a framework manager can delete it.")
        instance.delete()
