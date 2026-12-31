"""0.9.5ol audit, vendors: a bridge letter with no end date closes the gap, and a PATCH of one date is checked
against the other."""
from datetime import timedelta

from django.utils import timezone

from testutils import APITestBase
from vendors import assurance
from vendors.models import Vendor, VendorAssessment


class BridgeLetterWithNoEndDateTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.vendor = Vendor.objects.create(name="Northwind Cloud", category="Cloud hosting", tier="critical",
                                            status="active", owner=self.owner)
        VendorAssessment.objects.create(vendor=self.vendor, kind="soc2_type2", result="satisfactory",
                                        expires_at=self.today - timedelta(days=10))

    def gap(self):
        return assurance.lapsed_soc_report(self.vendor, self.today)

    def test_the_lapsed_report_is_a_gap(self):
        self.assertIsNotNone(self.gap())

    def test_a_letter_filed_since_with_no_end_date_closes_it(self):
        VendorAssessment.objects.create(vendor=self.vendor, kind="bridge_letter", result="satisfactory",
                                        issued_at=self.today - timedelta(days=2))
        self.assertIsNone(self.gap())

    def test_a_letter_from_before_the_lapse_with_no_end_date_does_not(self):
        VendorAssessment.objects.create(vendor=self.vendor, kind="bridge_letter", result="satisfactory",
                                        issued_at=self.today - timedelta(days=400))
        self.assertIsNotNone(self.gap())


class AssessmentDateOrderTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.vendor = Vendor.objects.create(name="Northwind Cloud", category="Cloud hosting", tier="critical",
                                            status="active", owner=self.owner)
        self.row = VendorAssessment.objects.create(
            vendor=self.vendor, kind="soc2_type2", result="satisfactory", issued_at="2026-06-01",
            period_start="2025-06-01", period_end="2026-05-31", expires_at="2027-06-01")
        self.c = self.client_for(self.manager)

    def test_a_patch_of_one_date_is_checked_against_the_stored_other(self):
        r = self.c.patch(f"/api/vendor-assessments/{self.row.pk}/", {"expires_at": "2020-01-01"}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        r = self.c.patch(f"/api/vendor-assessments/{self.row.pk}/", {"period_end": "2024-01-01"}, format="json")
        self.assertEqual(r.status_code, 400, r.data)

    def test_a_patch_that_keeps_the_order_saves(self):
        r = self.c.patch(f"/api/vendor-assessments/{self.row.pk}/", {"expires_at": "2027-12-31"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)


class MatrixNamesAControlOnceTests(APITestBase):
    def test_two_lines_for_one_control_are_refused_and_nothing_is_saved(self):
        from vendors.models import SharedResponsibility

        vendor = Vendor.objects.create(name="Northwind Cloud", category="Cloud hosting", tier="critical",
                                       status="active", owner=self.owner)
        c = self.client_for(self.manager)
        r = c.put(f"/api/vendors/{vendor.pk}/matrix/", {"rows": [
            {"control": self.tree.c1.pk, "responsibility": "provider", "provider_statement": "First line"},
            {"control": self.tree.c2.pk, "responsibility": "customer"},
            {"control": self.tree.c1.pk, "responsibility": "shared", "provider_statement": "Second line"},
        ]}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("TC1.1", str(r.data))
        self.assertFalse(SharedResponsibility.objects.filter(vendor=vendor).exists())


class UnreadQuestionnaireTests(APITestBase):
    """A questionnaire the vendor submitted and nobody has reviewed is counted apart, as ``unread``. Since B7 was
    decided it is awaiting review and no longer assurance (``tests_review_095om_assurance``)."""

    def setUp(self):
        super().setUp()
        self.vendor = Vendor.objects.create(name="Northwind Cloud", category="Cloud hosting", tier="critical",
                                            status="active", owner=self.owner)

    def test_the_vendors_own_unread_answers_are_counted_apart(self):
        self.assertEqual(self.vendor.assurance()["unread"], 0)
        row = VendorAssessment.objects.create(vendor=self.vendor, kind="questionnaire", result="pending")
        self.assertEqual((self.vendor.assurance()["posture"], self.vendor.assurance()["unread"]),
                         ("awaiting_review", 1))
        row.result = "satisfactory"
        row.save()
        self.assertEqual((self.vendor.assurance()["posture"], self.vendor.assurance()["unread"]), ("current", 0))

    def test_a_report_filed_by_the_organisation_counts_as_before(self):
        VendorAssessment.objects.create(vendor=self.vendor, kind="soc2_type2", result="pending")
        self.assertEqual(self.vendor.assurance()["posture"], "current")


class MatrixHeaderRowTests(APITestBase):
    """A matrix that opens with a title, or names a column "Evidence required", is still read."""

    REFS = {"TC1.1": 1, "TC1.2": 2}

    def read(self, text):
        from vendors import matrix as mx

        return mx.recognise("m.csv", text.encode(), "Northwind", self.REFS)

    def test_title_lines_above_the_headings_are_stepped_over(self):
        out = self.read("Northwind Cloud responsibility matrix,,\n"
                        "Issued 2026-10-01 for customers,,\n"
                        "Requirement,Responsibility,Provider statement\n"
                        "TC1.1,Shared,We patch the platform\n"
                        "TC1.2,Customer,\n")
        self.assertNotIn("error", out["summary"])
        self.assertEqual((out["summary"]["matched"], out["summary"]["header_row"]), (2, 3))
        self.assertEqual([r["line"] for r in out["rows"]], [4, 5])

    def test_a_file_that_starts_with_its_headings_reads_as_before(self):
        out = self.read("Requirement,Responsibility\nTC1.1,Shared\n")
        self.assertEqual((out["summary"]["matched"], out["summary"]["header_row"]), (1, 1))
        self.assertEqual(out["rows"][0]["line"], 2)

    def test_a_short_hint_inside_a_longer_word_is_not_a_heading(self):
        from vendors import matrix as mx

        assigned, _ = mx.recognise_headers(["Evidence required", "Guidance", "Provider"])
        self.assertNotIn("control", assigned)
        assigned, _ = mx.recognise_headers(["Req ID", "Responsibility"])
        self.assertEqual(assigned.get("control"), 0)

    def test_a_control_named_on_two_lines_is_reported(self):
        out = self.read("Requirement,Responsibility\nTC1.1,Shared\nReq TC1.1.,Provider\nTC1.2,Customer\n")
        self.assertEqual(out["summary"]["repeated"], ["TC1.1"])
