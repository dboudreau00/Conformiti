"""B7, as decided: only a reviewed answer is current assurance. A questionnaire the vendor returned and nobody here has
reviewed is awaiting review, neither assurance nor lapsed, in the register, the rating, the summary, the export and the
reminders alike."""
import csv
import io
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from notifications.notifications import build as build_feed
from testutils import APITestBase
from vendors.models import Vendor, VendorAssessment


class AwaitingReviewTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.vendor = Vendor.objects.create(name="Northwind Cloud", category="Cloud hosting", tier="low",
                                            status="active", owner=self.owner)

    def answers(self, result="pending", **extra):
        return VendorAssessment.objects.create(vendor=self.vendor, kind="questionnaire", result=result,
                                               answers={"soc2": {"answer": "yes"}}, **extra)

    def report(self, days, result="satisfactory"):
        return VendorAssessment.objects.create(vendor=self.vendor, kind="soc2_type2", result=result,
                                               expires_at=self.today + timedelta(days=days))

    def test_answers_alone_are_awaiting_review_not_current(self):
        self.answers()
        a = self.vendor.assurance()
        self.assertEqual((a["posture"], a["current"], a["expired"], a["unread"]), ("awaiting_review", 0, 0, 1))

    def test_reviewing_the_answers_makes_them_current(self):
        row = self.answers()
        row.result = "exceptions"
        row.save()
        a = self.vendor.assurance()
        self.assertEqual((a["posture"], a["current"], a["unread"]), ("current", 1, 0))

    def test_answers_do_not_turn_a_lapsed_report_into_partial_assurance(self):
        self.report(-10)
        self.answers()
        a = self.vendor.assurance()
        self.assertEqual((a["posture"], a["current"], a["expired"], a["unread"]), ("expired", 0, 1, 1))

    def test_answers_beside_a_reviewed_report_leave_it_current(self):
        self.report(200)
        self.answers()
        a = self.vendor.assurance()
        self.assertEqual((a["posture"], a["current"], a["unread"]), ("current", 1, 1))

    def test_an_unsatisfactory_result_still_outranks_everything(self):
        self.answers()
        self.report(200, result="unsatisfactory")
        self.assertEqual(self.vendor.assurance()["posture"], "unsatisfactory")

    def test_a_vendors_own_answers_do_not_improve_its_rating(self):
        nothing = self.vendor.risk_rating()
        self.answers()
        self.assertEqual(self.vendor.risk_rating(), nothing)
        self.assertEqual(self.vendor.risk_rating(), "high", "no reviewed assurance is never 'low'")
        lapsed = Vendor.objects.create(name="Lapsed Ltd", tier="low", status="active")
        VendorAssessment.objects.create(vendor=lapsed, kind="soc2_type2", result="satisfactory",
                                        expires_at=self.today - timedelta(days=5))
        before = lapsed.risk_rating()
        VendorAssessment.objects.create(vendor=lapsed, kind="questionnaire", result="pending")
        self.assertEqual(lapsed.risk_rating(), before, "nor turn an expired posture into a partial one")

    def test_the_posture_can_be_read_for_another_day(self):
        self.report(10)
        self.assertEqual(self.vendor.assurance()["posture"], "current")
        self.assertEqual(self.vendor.assurance(today=self.today + timedelta(days=30))["posture"], "expired")
        self.assertEqual(self.vendor.risk_rating(today=self.today + timedelta(days=30)), "moderate")

    def test_every_posture_word_is_listed(self):
        self.assertEqual(set(Vendor.POSTURES), {"none", "awaiting_review", "unsatisfactory", "expired", "partial",
                                                "current"})

    def test_the_summary_counts_answers_awaiting_review_on_their_own(self):
        self.answers()
        lapsed = Vendor.objects.create(name="Lapsed Ltd", tier="low", status="active")
        VendorAssessment.objects.create(vendor=lapsed, kind="soc2_type2", result="satisfactory",
                                        expires_at=self.today - timedelta(days=5))
        r = self.client_for(self.viewer).get("/api/vendors/summary/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["by_posture"]["awaiting_review"], 1)
        self.assertEqual(r.data["by_posture"]["current"], 0)
        self.assertEqual(r.data["by_posture"]["expired"], 1)

    def test_the_export_says_awaiting_review_and_counts_it_apart(self):
        self.answers()
        r = self.client_for(self.manager).get("/api/vendors/export/")
        self.assertEqual(r.status_code, 200)
        rows = list(csv.reader(io.StringIO(r.content.decode("utf-8"))))
        header, row = rows[0], rows[1]
        # The new column is the last one, so a sheet reading the old columns by position is unchanged.
        self.assertEqual(header[:13], ["Vendor", "Category", "Tier", "Status", "Data handled", "Owner",
                                       "Assurance", "Current", "Expired", "Risk rating", "Next review",
                                       "Controls", "Open risks"])
        self.assertEqual(header[-1], "Awaiting review")
        record = dict(zip(header, row))
        self.assertEqual((record["Assurance"], record["Current"], record["Awaiting review"]),
                         ("awaiting_review", "0", "1"))

    def test_the_register_shows_the_posture_and_the_count(self):
        self.answers()
        r = self.client_for(self.viewer).get(f"/api/vendors/{self.vendor.pk}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["assurance"]["posture"], "awaiting_review")
        self.assertEqual(r.data["assurance"]["unread"], 1)
        self.assertEqual(r.data["risk_rating"], "high")


class AnswersWithADateTests(APITestBase):
    """Round 2: answers awaiting review are neither assurance nor lapsed whatever date the row carries. Staff can file a
    questionnaire by hand with an expiry and leave its result at the default, pending."""

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.vendor = Vendor.objects.create(name="Northwind Cloud", category="Cloud hosting", tier="low",
                                            status="active", owner=self.owner)

    def answers(self, days, result="pending"):
        return VendorAssessment.objects.create(vendor=self.vendor, kind="questionnaire", result=result,
                                               expires_at=self.today + timedelta(days=days))

    def test_answers_past_their_date_are_awaiting_review_not_expired(self):
        nothing = self.vendor.risk_rating()
        self.answers(-30)
        a = self.vendor.assurance()
        self.assertEqual((a["posture"], a["current"], a["expired"], a["unread"]), ("awaiting_review", 0, 0, 1))
        self.assertEqual(self.vendor.risk_rating(), nothing, "they rank as nothing reviewed, not as lapsed assurance")
        self.assertEqual(self.vendor.risk_rating(), "high")

    def test_answers_that_lapse_later_stay_awaiting_review_on_that_day(self):
        self.answers(10)
        later = self.today + timedelta(days=30)
        self.assertEqual(self.vendor.assurance(today=later)["posture"], "awaiting_review")
        self.assertEqual(self.vendor.assurance(today=later)["expired"], 0)

    def test_beside_a_current_report_they_leave_it_current_and_beside_a_lapsed_one_expired(self):
        self.answers(-30)
        report = VendorAssessment.objects.create(vendor=self.vendor, kind="soc2_type2", result="satisfactory",
                                                 expires_at=self.today + timedelta(days=200))
        self.assertEqual(self.vendor.assurance()["posture"], "current")
        report.expires_at = self.today - timedelta(days=5)
        report.save()
        a = self.vendor.assurance()
        self.assertEqual((a["posture"], a["expired"], a["unread"]), ("expired", 1, 1),
                         "only the report counts as lapsed")

    def test_once_reviewed_a_past_date_is_an_expired_answer(self):
        self.answers(-30, result="satisfactory")
        self.assertEqual(self.vendor.assurance()["posture"], "expired")

    def test_filed_through_the_api_with_a_past_date_and_no_result(self):
        r = self.client_for(self.manager).post("/api/vendor-assessments/", {
            "vendor": self.vendor.pk, "kind": "questionnaire",
            "expires_at": (self.today - timedelta(days=3)).isoformat()}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["result"], "pending")
        detail = self.client_for(self.viewer).get(f"/api/vendors/{self.vendor.pk}/").data
        self.assertEqual((detail["assurance"]["posture"], detail["assurance"]["expired"]), ("awaiting_review", 0))
        self.assertEqual(detail["risk_rating"], "high")

    def test_the_summary_does_not_count_answers_awaiting_review_as_assurance_about_to_run_out(self):
        self.answers(20)
        VendorAssessment.objects.create(vendor=self.vendor, kind="soc2_type2", result="satisfactory",
                                        expires_at=self.today + timedelta(days=30))
        r = self.client_for(self.viewer).get("/api/vendors/summary/")
        self.assertEqual(r.data["assessments_expiring_60d"], 1)


@override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local",
                   PUBLIC_URL="https://grc.example")
class RemindersTests(APITestBase):
    """The feed asks for a review of returned answers, not for assurance the vendor has just sent."""

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.vendor = Vendor.objects.create(name="Northwind Cloud", category="Cloud hosting", tier="critical",
                                            status="active", owner=self.owner,
                                            contact_email="security@northwind.example")

    def keys(self):
        return [item["key"] for item in build_feed(self.owner)]

    def answer_through_the_link(self):
        r = self.client_for(self.manager).post(
            f"/api/vendors/{self.vendor.pk}/questionnaire/send/", {}, format="json")
        token = r.data["link"].rsplit("/", 1)[1]
        r = APIClient().post(f"/api/questionnaire/{token}/submit/",
                             {"answers": {"soc2": {"answer": "yes"}}, "respondent_name": "Nia"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        return VendorAssessment.objects.get(vendor=self.vendor, kind="questionnaire")

    def test_nothing_on_file_still_asks_for_assurance(self):
        self.assertIn(f"vendor-assurance:{self.vendor.pk}", self.keys())

    def test_answers_returned_through_the_link_ask_for_a_review_instead(self):
        row = self.answer_through_the_link()
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.assurance()["posture"], "awaiting_review")
        keys = self.keys()
        self.assertIn(f"vendor-questionnaire:{row.pk}", keys)
        # Unreviewed answers are not assurance, so the high alert stays and says what is waiting (A6 round 3).
        alert = next(i for i in build_feed(self.owner) if i["key"] == f"vendor-assurance:{self.vendor.pk}")
        self.assertIn("no reviewed assessment on file", alert["detail"])
        self.assertIn("waiting for review", alert["detail"])

    def test_answers_do_not_hide_a_lapsed_report(self):
        VendorAssessment.objects.create(vendor=self.vendor, kind="soc2_type2", result="satisfactory",
                                        expires_at=self.today - timedelta(days=5))
        self.answer_through_the_link()
        self.assertIn(f"vendor-assurance:{self.vendor.pk}", self.keys())

    def test_once_reviewed_the_answers_are_assurance(self):
        row = self.answer_through_the_link()
        r = self.client_for(self.manager).patch(f"/api/vendor-assessments/{row.pk}/",
                                                {"result": "satisfactory"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        keys = self.keys()
        self.assertNotIn(f"vendor-assurance:{self.vendor.pk}", keys)
        self.assertNotIn(f"vendor-questionnaire:{row.pk}", keys)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.assurance()["posture"], "current")
