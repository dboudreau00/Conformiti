"""Readable by every signed-in user (owner and control pickers need the names); written by the frameworks capability."""
import csv

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import CanManageFrameworks

from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser

from compliance.models import Control
from config.parsers import ObjectJSONParser
from documents.serializers import changes, person_name

from . import matrix as matrix_lib
from . import questionnaire as questionnaire_lib
from .models import (
    DEFAULT_QUESTIONNAIRE, QuestionnaireInvite, SharedResponsibility, Vendor, VendorAssessment,
)
from .serializers import (
    QuestionnaireInviteSerializer,
    VendorAssessmentSerializer,
    VendorDetailSerializer,
    VendorSerializer,
)

RESPONSIBILITY_VALUES = {c[0] for c in SharedResponsibility.Responsibility.choices}


class VendorViewSet(viewsets.ModelViewSet):
    queryset = Vendor.objects.select_related("owner")
    permission_classes = [CanManageFrameworks]
    filterset_fields = ["tier", "status", "owner", "review_cadence"]
    search_fields = ["name", "category", "data_handled", "services"]
    ordering_fields = ["name", "tier", "next_review_date", "updated_at"]

    def get_queryset(self):
        """Counts come from annotations, not three queries per row. GROUP BY drops Meta.ordering, so the order is
        explicit (name, then the id as a unique tie-break); a valid ?ordering= still replaces it."""
        from django.db.models import Count, Prefetch, Q

        return (
            Vendor.objects.select_related("owner")
            .annotate(
                n_assessments=Count("assessments", distinct=True),
                n_controls=Count("shared_responsibilities__control", distinct=True),
                n_open_risks=Count("risks", filter=Q(risks__status__in=("open", "mitigating")), distinct=True),
            )
            .prefetch_related(Prefetch(
                "assessments",
                queryset=VendorAssessment.objects.select_related("document", "reviewed_by"),
            ))
            .order_by("name", "id")
        )

    def get_serializer_context(self):
        from documents.access import accessible_folder_ids

        context = super().get_serializer_context()
        # Once per request: nested assessments blank out documents the reader cannot see, without recomputing per row.
        context["visible_folders"] = accessible_folder_ids(self.request.user)
        return context

    def get_serializer_class(self):
        return VendorDetailSerializer if self.action == "retrieve" else VendorSerializer

    def perform_create(self, serializer):
        vendor = serializer.save(created_by=self.request.user)
        vendor.compute_next_review()
        vendor.save(update_fields=["next_review_date"])

    def perform_update(self, serializer):
        before = (serializer.instance.review_cadence, serializer.instance.last_reviewed)
        vendor = serializer.save()
        moved = (vendor.review_cadence, vendor.last_reviewed) != before
        if not moved and vendor.next_review_date:
            return
        with transaction.atomic():
            # From the row as it stands, held: this request wrote only what it changed, so a cadence or review date
            # another edit set meanwhile is part of the clock too.
            row = Vendor.objects.select_for_update(no_key=True).filter(pk=vendor.pk).first()
            if row is None:
                raise NotFound()
            # Only a change to the clock's inputs moves the clock: editing notes must not push a due review out.
            if moved or not row.next_review_date:
                row.compute_next_review()
                row.save(update_fields=["next_review_date"])
        for name in ("review_cadence", "last_reviewed", "next_review_date"):
            setattr(vendor, name, getattr(row, name))

    @action(detail=True, methods=["post"])
    def mark_reviewed(self, request, pk=None):
        vendor = self.get_object()
        vendor.last_reviewed = timezone.localdate()
        vendor.compute_next_review()
        vendor.save(update_fields=["last_reviewed", "next_review_date", "updated_at"])
        return Response(VendorSerializer(vendor, context={"request": request}).data)

    def _controls_for(self, request):
        controls = Control.objects.select_related("category__framework").exclude(
            status="not_applicable")
        framework = request.query_params.get("framework") or request.data.get("framework")
        if framework:
            controls = controls.filter(category__framework__key=framework)
        return controls.order_by("category__framework__name", "category__order", "category__key", "order", "control_id")

    @action(detail=True, methods=["get"], url_path="matrix")
    def matrix(self, request, pk=None):
        """Every control in scope with this vendor's stated responsibility, blank where nothing has been said yet."""
        vendor = self.get_object()
        stated = {r.control_id: r for r in SharedResponsibility.objects.filter(vendor=vendor)}
        rows, done = [], 0
        for c in self._controls_for(request):
            r = stated.get(c.pk)
            if r:
                done += 1
            rows.append({
                "control": c.pk, "control_id": c.control_id, "title": c.title,
                "framework": c.category.framework.key,
                "framework_name": c.category.framework.name,
                "category": c.category.name,
                "responsibility": r.responsibility if r else None,
                "provider_statement": r.provider_statement if r else "",
                "customer_statement": r.customer_statement if r else "",
                "source": r.source if r else None,
                "updated_at": r.updated_at if r else None,
            })
        return Response({"vendor": vendor.pk, "rows": rows,
                         "summary": {"controls": len(rows), "stated": done,
                                     "unstated": len(rows) - done}})

    @matrix.mapping.put
    def matrix_save(self, request, pk=None):
        """Bulk upsert; a row with a null responsibility clears that control. Everything is validated before anything
        is written."""
        vendor = self.get_object()
        rows = request.data.get("rows")
        source = "import" if request.data.get("source") == "import" else "manual"
        if not isinstance(rows, list):
            raise ValidationError({"detail": "Send a list of rows."})
        if len(rows) > 2000:
            raise ValidationError({"detail": "Too many rows in one save."})
        refs = dict(Control.objects.values_list("pk", "control_id"))
        clean, clear, named = [], [], set()
        for i, row in enumerate(rows):
            try:
                raw = row.get("control")
                # True is 1 and 12.9 truncates to 12: neither names a control, as in Document move.
                if isinstance(raw, (bool, float)):
                    raise ValueError(raw)
                control_id = int(raw)
            except (TypeError, ValueError, AttributeError):
                raise ValidationError({"detail": f"Row {i + 1}: the control is missing."})
            if control_id not in refs:
                raise ValidationError({"detail": f"Row {i + 1}: that control was not found."})
            # Named by its own reference ("CC6.1"), which is what the person sees in the matrix.
            where = f"Control {refs[control_id]}"
            # One line a control: of two, the second would overwrite the first and the reply would count both as saved.
            if control_id in named:
                raise ValidationError({"detail": f"{where} is in the list twice. Keep one line for it."})
            named.add(control_id)
            resp = row.get("responsibility")
            if resp in (None, ""):
                if str(row.get("provider_statement") or "").strip() or str(row.get("customer_statement") or "").strip():
                    raise ValidationError({"detail": f"{where}: choose Provider, Customer, Shared or Not applicable "
                                                     "for the statement, or clear the statement."})
                clear.append(control_id)
                continue
            if not isinstance(resp, str) or resp not in RESPONSIBILITY_VALUES:
                raise ValidationError({"detail": f"{where}: choose Provider, Customer, Shared or Not applicable."})
            clean.append((control_id, resp,
                          str(row.get("provider_statement") or "")[:4000],
                          str(row.get("customer_statement") or "")[:4000]))
        layout = None
        if source == "import" and isinstance(request.data.get("layout"), list):
            layout = matrix_lib.clean_layout(
                request.data["layout"], str(request.data.get("layout_name") or "")[:120],
                str(request.data.get("framework") or "")[:40])
        with transaction.atomic():
            if clear:
                SharedResponsibility.objects.filter(vendor=vendor, control_id__in=clear).delete()
            for control_id, resp, ps, cs in clean:
                SharedResponsibility.objects.update_or_create(
                    vendor=vendor, control_id=control_id,
                    defaults={"responsibility": resp, "provider_statement": ps,
                              "customer_statement": cs, "source": source,
                              "updated_by": request.user},
                )
            if layout:
                vendor.matrix_layout = layout
                vendor.save(update_fields=["matrix_layout", "updated_at"])
        return Response({"saved": len(clean), "cleared": len(clear), "layout_saved": bool(layout)})

    @action(detail=True, methods=["post"], url_path="matrix/parse",
            parser_classes=[MultiPartParser, FormParser, ObjectJSONParser])
    def matrix_parse(self, request, pk=None):
        """Report what was recognised in the vendor's own matrix file; writes nothing."""
        from governance.risk_import import MAX_FILE_BYTES

        vendor = self.get_object()
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": "Attach a .csv or .xlsx file."})
        # A bare "6.1" exists in PCI, ISO and SOC 2: only the person knows which one the file is about.
        if not (request.data.get("framework") or request.query_params.get("framework")):
            raise ValidationError({"framework": "Say which framework the file refers to."})
        if upload.size > MAX_FILE_BYTES:
            raise ValidationError(
                {"file": f"File is larger than the {MAX_FILE_BYTES // (1024 * 1024)} MB limit."})
        refs = {}
        for c in self._controls_for(request):
            refs[matrix_lib.normalise_ref(c.control_id)] = c.pk
            refs[c.control_id.lower()] = c.pk
        try:
            result = matrix_lib.recognise(upload.name, upload.read(), vendor.name, refs)
        except ValueError as exc:
            raise ValidationError({"file": str(exc)})
        return Response(result)

    @action(detail=True, methods=["get"], url_path="matrix/export")
    def matrix_export(self, request, pk=None):
        """The matrix as CSV, in our layout or, with ``?layout=vendor``, in the layout of the file they last sent."""
        from config.csvsafe import csv_safe

        vendor = self.get_object()
        data = self.matrix(request, pk=pk).data
        response = HttpResponse(content_type="text/csv")
        slug = "".join(ch if ch.isalnum() else "-" for ch in vendor.name).strip("-").lower()
        writer = csv.writer(response)
        if request.query_params.get("layout") == "vendor" and vendor.matrix_layout:
            response["Content-Disposition"] = (
                'attachment; filename="responsibility-matrix-' + slug + '-their-layout.csv"')
            # Their layout was read from a matrix for one framework: export that framework's statements under its
            # headings, not every framework's, which would mix references such as "6.1" from two standards.
            theirs = (vendor.matrix_layout or {}).get("framework") or ""
            rows = [r for r in data["rows"] if r["responsibility"] and (not theirs or r["framework"] == theirs)]
            header, lines = matrix_lib.render_layout(vendor.matrix_layout, rows)
            writer.writerow(csv_safe(header))
            for line in lines:
                writer.writerow(csv_safe(line))
            return response
        response["Content-Disposition"] = (
            'attachment; filename="responsibility-matrix-' + slug + '.csv"')
        writer.writerow(["Framework", "Control ID", "Title", "Responsibility",
                         "Provider statement", "Customer statement"])
        for r in data["rows"]:
            writer.writerow(csv_safe([
                r["framework"], r["control_id"], r["title"], r["responsibility"] or "",
                r["provider_statement"], r["customer_statement"],
            ]))
        return response

    @action(detail=False, methods=["get"])
    def questionnaire(self, request):
        return Response(DEFAULT_QUESTIONNAIRE)

    @action(detail=True, methods=["post"], url_path="questionnaire/send")
    def questionnaire_send(self, request, pk=None):
        """Email the vendor a time-boxed link; the link appears in this response exactly once."""
        vendor = self.get_object()
        try:
            invite, link = questionnaire_lib.create_invite(
                vendor, request, request.data.get("email") or vendor.contact_email,
                request.data.get("days"), request.data.get("message") or "",
            )
        except questionnaire_lib.QuestionnaireError as exc:
            # Keyed to a field only where the send form has that field; the rest answer as plain messages.
            raise ValidationError({exc.code if exc.code in ("email", "days") else "detail": exc.message})
        data = QuestionnaireInviteSerializer(invite).data
        data["link"] = link
        return Response(data, status=201)

    @action(detail=True, methods=["get"], url_path="questionnaire/invites")
    def questionnaire_invites(self, request, pk=None):
        vendor = self.get_object()
        rows = vendor.questionnaire_invites.select_related("sent_by", "assessment")[:20]
        return Response(QuestionnaireInviteSerializer(rows, many=True).data)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """The numbers the dashboard and the notifications feed share."""
        today = timezone.localdate()
        live = Vendor.objects.filter(status__in=("active", "offboarding"))
        rows = list(live.prefetch_related("assessments"))
        by_rating = {"critical": 0, "high": 0, "moderate": 0, "low": 0}
        by_posture = dict.fromkeys(Vendor.POSTURES, 0)
        for v in rows:
            by_rating[v.risk_rating()] += 1
            by_posture[v.assurance()["posture"]] += 1
        # Answers awaiting review are not assurance, so they are not assurance about to run out either.
        expiring = VendorAssessment.objects.filter(
            vendor__in=live, expires_at__gte=today,
            expires_at__lte=today + timezone.timedelta(days=60),
        ).exclude(kind=VendorAssessment.Kind.QUESTIONNAIRE, result=VendorAssessment.Result.PENDING).count()
        return Response({
            "vendors": len(rows),
            "by_rating": by_rating,
            "by_posture": by_posture,
            "reviews_overdue": sum(1 for v in rows if v.next_review_date and v.next_review_date < today),
            "assessments_expiring_60d": expiring,
        })

    @action(detail=False, methods=["get"])
    def export(self, request):
        from config.csvsafe import csv_safe

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="vendors.csv"'
        writer = csv.writer(response)
        # "Awaiting review" goes last, so a sheet that reads the columns by position keeps working.
        writer.writerow(["Vendor", "Category", "Tier", "Status", "Data handled", "Owner",
                         "Assurance", "Current", "Expired", "Risk rating", "Next review",
                         "Controls", "Open risks", "Awaiting review"])
        for v in self.filter_queryset(self.get_queryset()):
            a = v.assurance()
            writer.writerow(csv_safe([
                v.name, v.category, v.get_tier_display(), v.get_status_display(), v.data_handled,
                person_name(v.owner), a["posture"], a["current"], a["expired"],
                v.risk_rating(), v.next_review_date or "",
                v.n_controls, v.n_open_risks,     # annotated by get_queryset
                a["unread"],
            ]))
        return response


class VendorAssessmentViewSet(viewsets.ModelViewSet):
    queryset = VendorAssessment.objects.select_related("vendor", "document", "reviewed_by")
    serializer_class = VendorAssessmentSerializer
    permission_classes = [CanManageFrameworks]
    filterset_fields = ["vendor", "kind", "result"]

    def get_serializer_context(self):
        from documents.access import accessible_folder_ids

        context = super().get_serializer_context()
        context["visible_folders"] = accessible_folder_ids(self.request.user)
        return context

    def perform_create(self, serializer):
        serializer.save(reviewed_by=self.request.user)

    def perform_update(self, serializer):
        changed = changes(serializer.instance, serializer.validated_data)
        with transaction.atomic():
            # The date rules again on the row as it stands, held: the request writes only what it changes, so its
            # dates meet the ones another edit wrote meanwhile, not the ones that were read.
            row = VendorAssessment.objects.select_for_update(no_key=True).filter(pk=serializer.instance.pk).first()
            if row is None:
                raise NotFound()
            serializer.check_dates(lambda field: changed[field] if field in changed else getattr(row, field))
            serializer.save(reviewed_by=self.request.user)


class QuestionnaireInviteViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only apart from revoke; links are issued from ``/vendors/{id}/questionnaire/send/``."""
    serializer_class = QuestionnaireInviteSerializer
    permission_classes = [CanManageFrameworks]
    filterset_fields = ["vendor"]

    def get_queryset(self):
        return QuestionnaireInvite.objects.select_related("vendor", "sent_by", "assessment")

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        invite = self.get_object()
        try:
            questionnaire_lib.revoke(invite, request)
        except questionnaire_lib.QuestionnaireError as exc:
            raise ValidationError({"detail": exc.message})
        return Response(QuestionnaireInviteSerializer(invite).data)
