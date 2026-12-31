"""Phase B review (B-K2) of the 0.9.5om round: a vendor notice asks its reader for what they can do. Recording a
questionnaire's outcome or a responsibility matrix takes a framework manager (the API refuses anyone else), so a vendor
owner without that is told who records it instead of being sent to a form that answers 403."""
from django.utils import timezone

from testutils import APITestBase
from vendors.models import QuestionnaireInvite, Vendor, VendorAssessment

from .notifications import build


class VendorNoticeWordingTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.vendor = Vendor.objects.create(name="Cloudy", tier="high", status="active", owner=self.owner)
        returned = VendorAssessment.objects.create(vendor=self.vendor, kind="questionnaire", result="pending",
                                                   answers={"soc2": {"answer": "yes", "note": ""}})
        QuestionnaireInvite.objects.create(
            vendor=self.vendor, token_hash="a" * 64, sent_to="rae@cloudy.example", sent_by=self.manager,
            expires_at=timezone.now() + timezone.timedelta(days=7), submitted_at=timezone.now(),
            respondent_name="Rae", assessment=returned)
        VendorAssessment.objects.create(vendor=self.vendor, kind="questionnaire", result="pending")

    def details(self, user):
        return {item["key"].split(":")[0]: item["detail"] for item in build(user)
                if item["key"].startswith(("vendor-questionnaire", "vendor-onboard"))}

    def test_the_owner_who_cannot_record_is_told_who_does(self):
        seen = self.details(self.owner)
        self.assertEqual(set(seen), {"vendor-questionnaire", "vendor-questionnaire-filed", "vendor-onboard"})
        for key in ("vendor-questionnaire", "vendor-questionnaire-filed"):
            self.assertIn("a framework manager records the outcome", seen[key])
            self.assertNotIn("record the outcome", seen[key].replace("records the outcome", ""))
        self.assertIn("A framework manager records which controls they cover", seen["vendor-onboard"])
        # The API indeed refuses them the outcome.
        row = VendorAssessment.objects.filter(vendor=self.vendor).first()
        r = self.client_for(self.owner).patch(f"/api/vendor-assessments/{row.pk}/", {"result": "satisfactory"},
                                              format="json")
        self.assertEqual(r.status_code, 403)

    def test_a_framework_manager_is_still_asked_to_record_it(self):
        seen = self.details(self.manager)
        for key in ("vendor-questionnaire", "vendor-questionnaire-filed"):
            self.assertIn("Review the answers and record the outcome", seen[key])
        self.assertIn("Record which controls they cover, or import their matrix.", seen["vendor-onboard"])


class ReturnedEmailWordingTests(APITestBase):
    def test_the_email_tells_an_owner_who_cannot_record_who_does(self):
        from types import SimpleNamespace

        from django.core import mail
        from django.test import override_settings

        from vendors.questionnaire import _notify_returned

        cases = ((self.owner, "a framework manager records the outcome"),
                 (self.manager, "Review the answers and record the outcome"),
                 (None, "Review the answers and record the outcome"))
        with override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local"):
            for i, (owner, wording) in enumerate(cases):
                with self.subTest(owner=getattr(owner, "username", None)):
                    vendor = Vendor.objects.create(name=f"Vendor {i}", owner=owner)
                    invite = SimpleNamespace(vendor=vendor, sent_by=None, respondent_name="Rita",
                                             respondent_title="", sent_to="rita@northwind.example")
                    _notify_returned(invite, SimpleNamespace(answers={}), 0)
                    msg = mail.outbox.pop()
                    self.assertIn(wording, msg.body)
                    self.assertIn(wording, " ".join(msg.alternatives[0][0].split()))


class BridgeAndResendWordingTests(APITestBase):
    """Phase B fix round (B-K2): filing a bridge letter and sending a questionnaire again are framework managers' too."""

    def setUp(self):
        super().setUp()
        from datetime import timedelta

        today = timezone.localdate()
        self.vendor = Vendor.objects.create(name="Cloudy", tier="high", status="active", owner=self.owner)
        self.report = VendorAssessment.objects.create(
            vendor=self.vendor, kind="soc2_type2", result="satisfactory",
            issued_at=today - timedelta(days=400), expires_at=today - timedelta(days=10))
        QuestionnaireInvite.objects.create(
            vendor=self.vendor, token_hash="b" * 64, sent_to="rae@cloudy.example", sent_by=self.manager,
            expires_at=timezone.now() - timezone.timedelta(days=2))

    def details(self, user):
        return {item["key"].split(":")[0]: item["detail"] for item in build(user)
                if item["key"].startswith(("vendor-bridge", "vendor-questionnaire-lapsed"))}

    def test_the_owner_who_cannot_file_or_send_is_told_who_does(self):
        seen = self.details(self.owner)
        self.assertEqual(set(seen), {"vendor-bridge", "vendor-questionnaire-lapsed"})
        self.assertIn("a framework manager files it against the vendor", seen["vendor-bridge"])
        self.assertIn("ask a framework manager to send it again", seen["vendor-questionnaire-lapsed"])
        c = self.client_for(self.owner)
        self.assertEqual(c.post("/api/vendor-assessments/", {"vendor": self.vendor.pk, "kind": "bridge_letter"},
                                format="json").status_code, 403)
        self.assertEqual(c.post(f"/api/vendors/{self.vendor.pk}/questionnaire/send/", {"email": "a@b.example"},
                                format="json").status_code, 403)

    def test_a_framework_manager_is_still_asked_to_do_it(self):
        seen = self.details(self.manager)
        self.assertIn("Ask for a bridge letter and file it against the vendor.", seen["vendor-bridge"])
        self.assertIn("Send it again or chase them.", seen["vendor-questionnaire-lapsed"])

    def test_the_bridge_email_tells_an_owner_who_cannot_file_who_does(self):
        from django.core import mail
        from django.test import override_settings

        from .tasks import _notify_bridge

        cases = ((self.owner, "have a framework manager file it against"), (self.manager, "then file it against"),
                 (None, "then file it against"))
        with override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local"):
            for owner, wording in cases:
                with self.subTest(owner=getattr(owner, "username", None)):
                    self.vendor.owner = owner
                    _notify_bridge(self.vendor, self.report)
                    msg = mail.outbox.pop()
                    self.assertIn(wording, " ".join(msg.body.split()))
                    self.assertIn(wording, " ".join(msg.alternatives[0][0].split()))
