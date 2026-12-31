"""Phase B review (B-K2) of the 0.9.5om round, vendors: an edit writes only the fields it sets. A full save of the copy
read at the start of the request wrote back a matrix layout imported meanwhile, and the bridge-letter stamp the
morning scan had just set, so the vendor was chased again for the same lapse."""
from contextlib import contextmanager
from datetime import date
from unittest import mock

from django.utils import timezone

from testutils import APITestBase

from .models import Vendor, VendorAssessment
from .views import VendorAssessmentViewSet, VendorViewSet


@contextmanager
def committed_after_read(viewset, then):
    """Run ``then(instance)`` once, just after the view has read the row it is about to save."""
    original = viewset.get_object
    done = []

    def wrapper(view_self):
        instance = original(view_self)
        if not done:
            done.append(True)
            then(instance)
        return instance

    with mock.patch.object(viewset, "get_object", wrapper):
        yield


class VendorEditTests(APITestBase):
    def test_an_edit_keeps_a_matrix_layout_imported_meanwhile(self):
        vendor = Vendor.objects.create(name="Cloudy", tier="high")
        layout = {"framework": "tfw", "name": "Their matrix", "columns": ["Control", "Owner"]}

        def imported(row):
            Vendor.objects.filter(pk=row.pk).update(matrix_layout=layout)

        with committed_after_read(VendorViewSet, imported):
            r = self.client_for(self.manager).patch(f"/api/vendors/{vendor.pk}/", {"notes": "Renewal in May"},
                                                    format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = Vendor.objects.get(pk=vendor.pk)
        self.assertEqual((row.notes, row.matrix_layout), ("Renewal in May", layout))

    def test_an_assessment_edit_keeps_the_reminder_stamp_set_meanwhile(self):
        vendor = Vendor.objects.create(name="Cloudy", tier="high")
        report = VendorAssessment.objects.create(
            vendor=vendor, kind="soc2_type2", result="satisfactory",
            issued_at=date(2025, 1, 1), expires_at=date(2025, 12, 31))
        stamped = timezone.now()

        def chased(row):
            VendorAssessment.objects.filter(pk=row.pk).update(bridge_reminded_at=stamped)

        with committed_after_read(VendorAssessmentViewSet, chased):
            r = self.client_for(self.manager).patch(f"/api/vendor-assessments/{report.pk}/",
                                                    {"findings": "Two CUECs to follow up."}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = VendorAssessment.objects.get(pk=report.pk)
        self.assertEqual((row.findings, row.bridge_reminded_at), ("Two CUECs to follow up.", stamped))
        self.assertEqual(row.reviewed_by_id, self.manager.pk)


class FixRoundTests(APITestBase):
    """Phase B fix round (B-K2): the review clock is computed from the vendor as it stands, and an assessment's dates
    are checked against the row as it stands, since each edit writes only what it changes."""

    def test_the_next_review_counts_a_review_marked_meanwhile(self):
        """Round 2: last_reviewed is read-only on the API, so the clock input this request changes is the cadence and
        the one that moves meanwhile is a review marked (Mark reviewed)."""
        vendor = Vendor.objects.create(name="Cloudy", tier="high", review_cadence="annual")

        def marked(row):
            Vendor.objects.filter(pk=row.pk).update(last_reviewed=date(2026, 6, 1))

        with committed_after_read(VendorViewSet, marked):
            r = self.client_for(self.manager).patch(f"/api/vendors/{vendor.pk}/", {"review_cadence": "quarterly"},
                                                    format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = Vendor.objects.get(pk=vendor.pk)
        self.assertEqual((row.last_reviewed, row.next_review_date), (date(2026, 6, 1), date(2026, 8, 31)))

    def test_the_last_review_is_set_by_mark_reviewed_only(self):
        c = self.client_for(self.manager)
        r = c.post("/api/vendors/", {"name": "Fresh", "tier": "low", "last_reviewed": "2020-01-01"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        vendor = Vendor.objects.get(pk=r.data["id"])
        self.assertIsNone(vendor.last_reviewed)
        r = c.patch(f"/api/vendors/{vendor.pk}/", {"last_reviewed": "2020-01-01", "notes": "x"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        vendor.refresh_from_db()
        self.assertEqual((vendor.last_reviewed, vendor.notes), (None, "x"))
        r = c.post(f"/api/vendors/{vendor.pk}/mark_reviewed/")
        self.assertEqual(r.status_code, 200, r.data)
        vendor.refresh_from_db()
        self.assertEqual(vendor.last_reviewed, timezone.localdate())

    def test_two_edits_of_the_two_ends_of_a_period_cannot_make_it_end_before_it_starts(self):
        vendor = Vendor.objects.create(name="Cloudy", tier="high")
        report = VendorAssessment.objects.create(
            vendor=vendor, kind="soc2_type2", result="satisfactory",
            period_start=date(2025, 1, 1), period_end=date(2025, 12, 31))

        def shortened(row):
            VendorAssessment.objects.filter(pk=row.pk).update(period_end=date(2025, 6, 30))

        with committed_after_read(VendorAssessmentViewSet, shortened):
            r = self.client_for(self.manager).patch(f"/api/vendor-assessments/{report.pk}/",
                                                    {"period_start": "2025-09-01"}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("period_end", r.data)
        row = VendorAssessment.objects.get(pk=report.pk)
        self.assertEqual((row.period_start, row.period_end), (date(2025, 1, 1), date(2025, 6, 30)))

    def test_an_assessment_edit_within_the_dates_still_saves(self):
        vendor = Vendor.objects.create(name="Cloudy", tier="high")
        report = VendorAssessment.objects.create(
            vendor=vendor, kind="soc2_type2", result="satisfactory",
            period_start=date(2025, 1, 1), period_end=date(2025, 12, 31))
        r = self.client_for(self.manager).patch(f"/api/vendor-assessments/{report.pk}/",
                                                {"period_start": "2025-03-01"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(VendorAssessment.objects.get(pk=report.pk).period_start, date(2025, 3, 1))

    def test_the_last_to_save_is_the_reviewer_even_when_it_is_the_one_read(self):
        from testutils import make_user

        other = make_user("mo", self.roles["Compliance Manager"])
        vendor = Vendor.objects.create(name="Cloudy", tier="high")
        report = VendorAssessment.objects.create(vendor=vendor, kind="soc2_type2", result="pending",
                                                 reviewed_by=self.manager)

        def reviewed_by_other(row):
            VendorAssessment.objects.filter(pk=row.pk).update(reviewed_by=other, findings="Seen")

        with committed_after_read(VendorAssessmentViewSet, reviewed_by_other):
            r = self.client_for(self.manager).patch(f"/api/vendor-assessments/{report.pk}/",
                                                    {"result": "satisfactory"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = VendorAssessment.objects.get(pk=report.pk)
        self.assertEqual((row.result, row.reviewed_by_id, row.findings), ("satisfactory", self.manager.pk, "Seen"))


class SharedResponsibilitySaveTests(APITestBase):
    """Phase B final gaps (B-K2): the vendor responsibility serializer has no route today; if one writes through it, it
    saves only what the request changes."""

    def test_a_statement_edit_keeps_a_responsibility_set_meanwhile(self):
        from .models import SharedResponsibility
        from .serializers import SharedResponsibilitySerializer

        vendor = Vendor.objects.create(name="Cloudy", tier="high")
        row = SharedResponsibility.objects.create(vendor=vendor, control=self.tree.c1, responsibility="provider")
        stale = SharedResponsibility.objects.get(pk=row.pk)
        SharedResponsibility.objects.filter(pk=row.pk).update(responsibility="shared")
        serializer = SharedResponsibilitySerializer(stale, data={"provider_statement": "Encrypts at rest"}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        row.refresh_from_db()
        self.assertEqual((row.provider_statement, row.responsibility), ("Encrypts at rest", "shared"))
