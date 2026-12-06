from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APIRequestFactory

from accounts import tenancy
from audit.models import AuditLog
from notifications.notifications import build as build_feed
from testutils import APITestBase
from vendors import questionnaire
from vendors.models import QuestionnaireInvite, Vendor, VendorAssessment


def _vendor(**extra):
    defaults = dict(name="Northwind Cloud", category="Cloud hosting", tier="critical",
                    contact_email="security@northwind.example")
    defaults.update(extra)
    return Vendor.objects.create(**defaults)


@override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local",
                   ORGANISATION_NAME="Acme Ltd", PUBLIC_URL="https://grc.acme.example")
class SendTests(APITestBase):
    def send(self, vendor, **body):
        return self.client_for(self.manager).post(
            f"/api/vendors/{vendor.pk}/questionnaire/send/", body, format="json")

    def test_sending_emails_a_link_and_returns_it_once(self):
        v = _vendor(owner=self.owner)
        r = self.send(v, message="Please answer before the audit.")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data["link"].startswith("https://grc.acme.example/questionnaire/"))
        self.assertEqual(r.data["sent_to"], "security@northwind.example")
        self.assertEqual(r.data["status"], "open")
        self.assertTrue(r.data["email_sent"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["security@northwind.example"])
        self.assertIn(r.data["link"], mail.outbox[0].body)
        self.assertIn("Please answer before the audit.", mail.outbox[0].body)
        self.assertIn("Acme Ltd", mail.outbox[0].subject)
        # The token is never stored or listed; only its hash is.
        token = r.data["link"].rsplit("/", 1)[1]
        self.assertNotIn(token, str(QuestionnaireInvite.objects.values()))
        listed = self.client_for(self.manager).get(f"/api/vendors/{v.pk}/questionnaire/invites/").data
        self.assertEqual(len(listed), 1)
        self.assertNotIn("link", listed[0])
        self.assertNotIn("token_hash", listed[0])
        self.assertTrue(AuditLog.objects.filter(object_type="vendor-questionnaire",
                                                detail__contains="questionnaire sent to").exists())

    def test_a_recipient_and_a_sane_window_are_required(self):
        v = _vendor(contact_email="")
        self.assertEqual(self.send(v).status_code, 400)
        self.assertEqual(self.send(v, email="not-an-email").status_code, 400)
        self.assertEqual(self.send(v, email="a@b.example", days=0).status_code, 400)
        self.assertEqual(self.send(v, email="a@b.example", days=400).status_code, 400)
        ok = self.send(v, email="a@b.example", days=30)
        self.assertEqual(ok.status_code, 201)
        window = QuestionnaireInvite.objects.get().expires_at - timezone.now()
        self.assertAlmostEqual(window.days, 29, delta=1)

    def test_the_audit_entry_counts_the_days_in_words(self):
        v = _vendor()
        self.send(v, email="a@b.example", days=1)
        self.send(v, email="a@b.example", days=30)
        details = list(AuditLog.objects.filter(
            object_type="vendor-questionnaire", detail__startswith="questionnaire sent to",
        ).order_by("pk").values_list("detail", flat=True))
        self.assertEqual(len(details), 2)
        self.assertRegex(details[0], r"for Northwind Cloud, 1 day($| \()")
        self.assertRegex(details[1], r"for Northwind Cloud, 30 days($| \()")
        self.assertNotIn("(s)", " ".join(details))

    def test_a_second_send_supersedes_the_first_and_only_the_frameworks_capability_sends(self):
        v = _vendor()
        first = self.send(v).data["link"].rsplit("/", 1)[1]
        second = self.send(v).data["link"].rsplit("/", 1)[1]
        self.assertEqual(APIClient().get(f"/api/questionnaire/{first}/").data["status"], "revoked")
        self.assertEqual(APIClient().get(f"/api/questionnaire/{second}/").data["status"], "open")
        for who in (self.viewer, self.owner, self.auditor):
            r = self.client_for(who).post(f"/api/vendors/{v.pk}/questionnaire/send/", {}, format="json")
            self.assertEqual(r.status_code, 403, who.username)

    def test_revoking_closes_the_link(self):
        v = _vendor()
        r = self.send(v)
        token = r.data["link"].rsplit("/", 1)[1]
        self.assertEqual(self.client_for(self.manager).post(
            f"/api/questionnaire-invites/{r.data['id']}/revoke/").data["status"], "revoked")
        anon = APIClient()
        self.assertEqual(anon.get(f"/api/questionnaire/{token}/").data["status"], "revoked")
        self.assertEqual(anon.put(f"/api/questionnaire/{token}/", {"answers": {}}, format="json").status_code, 400)
        self.assertEqual(anon.post(f"/api/questionnaire/{token}/submit/",
                                   {"answers": {"soc2": {"answer": "yes"}}, "respondent_name": "X"},
                                   format="json").data["code"], "revoked")


@override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local",
                   PUBLIC_URL="https://grc.example")
class VendorSideTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.vendor = _vendor(owner=self.owner)
        r = self.client_for(self.manager).post(
            f"/api/vendors/{self.vendor.pk}/questionnaire/send/", {}, format="json")
        self.token = r.data["link"].rsplit("/", 1)[1]
        self.invite = QuestionnaireInvite.objects.get(pk=r.data["id"])
        mail.outbox.clear()
        self.anon = APIClient()

    def test_the_link_shows_the_questions_and_nothing_else_about_us(self):
        r = self.anon.get(f"/api/questionnaire/{self.token}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["vendor"], "Northwind Cloud")
        self.assertEqual(r.data["status"], "open")
        self.assertEqual(len(r.data["questions"]), 12)
        self.assertEqual(r.data["answers"], {})
        self.assertNotIn("tier", r.data)
        self.assertNotIn("owner", r.data)
        self.invite.refresh_from_db()
        self.assertIsNotNone(self.invite.opened_at)
        self.assertEqual(self.anon.get("/api/questionnaire/nope/").status_code, 404)
        self.assertEqual(self.anon.get(f"/api/questionnaire/{self.token[:-1]}x/").status_code, 404)

    def test_a_body_that_is_not_an_object_is_refused_not_a_crash(self):
        for body in (["yes"], "yes", 7):
            with self.subTest(body=body):
                r = self.anon.put(f"/api/questionnaire/{self.token}/", body, format="json")
                self.assertEqual(r.status_code, 400, r.data)
                r = self.anon.post(f"/api/questionnaire/{self.token}/submit/", body, format="json")
                self.assertEqual(r.status_code, 400, r.data)
        self.invite.refresh_from_db()
        self.assertIsNone(self.invite.submitted_at)

    def test_drafts_save_with_validation_and_come_back(self):
        r = self.anon.put(f"/api/questionnaire/{self.token}/",
                          {"answers": {"soc2": {"answer": "yes", "note": "Report attached separately"}}},
                          format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.anon.get(f"/api/questionnaire/{self.token}/").data["answers"]["soc2"]["note"],
                         "Report attached separately")
        bad = self.anon.put(f"/api/questionnaire/{self.token}/",
                            {"answers": {"made_up": {"answer": "yes"}}}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertNotIn("made_up", str(bad.data))
        bad = self.anon.put(f"/api/questionnaire/{self.token}/",
                            {"answers": {"soc2": {"answer": "maybe"}}}, format="json")
        self.assertEqual(bad.status_code, 400)
        # The vendor is shown the question itself and what to choose, never its internal id.
        self.assertTrue(bad.data["detail"].startswith("Does the vendor hold a current SOC 2 Type II report"))
        self.assertTrue(bad.data["detail"].endswith("Choose Yes, No, Partial or N/A."))
        self.assertNotIn("soc2:", bad.data["detail"])
        long_note = self.anon.put(f"/api/questionnaire/{self.token}/",
                                  {"answers": {"soc2": {"answer": "yes", "note": "x" * 1001}}}, format="json")
        self.assertIn("The note is too long (1000 characters at most).", long_note.data["detail"])
        self.assertFalse(VendorAssessment.objects.exists())

    def test_submitting_files_a_pending_assessment_notifies_and_closes_the_link(self):
        body = {"answers": {"soc2": {"answer": "yes"}, "pentest": {"answer": "no", "note": "Planned Q4"},
                            "dpa": {"answer": "partial"}},
                "respondent_name": "Nia Northwind", "respondent_title": "CISO"}
        r = self.anon.post(f"/api/questionnaire/{self.token}/submit/", body, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["status"], "submitted")
        a = VendorAssessment.objects.get()
        self.assertEqual((a.kind, a.result, a.vendor_id), ("questionnaire", "pending", self.vendor.pk))
        self.assertEqual(a.answers["pentest"], {"answer": "no", "note": "Planned Q4"})
        self.assertIn("Nia Northwind (CISO)", a.findings)
        self.assertIn("3 of 12", a.findings)
        self.assertIsNone(a.reviewed_by)
        self.invite.refresh_from_db()
        self.assertEqual(self.invite.assessment_id, a.pk)
        self.assertEqual(self.invite.respondent_name, "Nia Northwind")
        # The owner, the sender and the team hear about it.
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(set(mail.outbox[0].to), {"owen@test.local", "mia@test.local", "grc@test.local"})
        self.assertIn("returned their security questionnaire", mail.outbox[0].subject)
        self.assertIn("3 of 12", mail.outbox[0].body)
        r = self.anon.post(f"/api/questionnaire/{self.token}/submit/", body, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["code"], "submitted")
        self.assertEqual(self.anon.get(f"/api/questionnaire/{self.token}/").data["status"], "submitted")
        self.assertEqual(VendorAssessment.objects.count(), 1)
        self.assertTrue(AuditLog.objects.filter(object_type="vendor-questionnaire", user__isnull=True,
                                                detail__contains="submitted by Nia Northwind").exists())

    def test_submission_needs_a_name_and_an_answer(self):
        r = self.anon.post(f"/api/questionnaire/{self.token}/submit/",
                           {"answers": {"soc2": {"answer": "yes"}}}, format="json")
        self.assertEqual(r.data["code"], "name")
        r = self.anon.post(f"/api/questionnaire/{self.token}/submit/",
                           {"answers": {}, "respondent_name": "Nia"}, format="json")
        self.assertEqual(r.data["code"], "answers")
        self.assertFalse(VendorAssessment.objects.exists())

    def test_an_expired_link_says_so_and_takes_nothing(self):
        QuestionnaireInvite.objects.filter(pk=self.invite.pk).update(
            expires_at=timezone.now() - timezone.timedelta(minutes=1))
        self.assertEqual(self.anon.get(f"/api/questionnaire/{self.token}/").data["status"], "expired")
        r = self.anon.post(f"/api/questionnaire/{self.token}/submit/",
                           {"answers": {"soc2": {"answer": "yes"}}, "respondent_name": "Nia"}, format="json")
        self.assertEqual(r.data["code"], "expired")

    def test_the_organisation_reviews_the_returned_answers(self):
        self.anon.post(f"/api/questionnaire/{self.token}/submit/",
                       {"answers": {"soc2": {"answer": "no"}}, "respondent_name": "Nia"}, format="json")
        a = VendorAssessment.objects.get()
        owner_keys = [i["key"] for i in build_feed(self.owner)]
        self.assertIn(f"vendor-questionnaire:{a.pk}", owner_keys)
        self.assertIn(f"vendor-questionnaire:{a.pk}", [i["key"] for i in build_feed(self.manager)])
        self.assertNotIn(f"vendor-questionnaire:{a.pk}", [i["key"] for i in build_feed(self.viewer)])
        r = self.client_for(self.manager).patch(f"/api/vendor-assessments/{a.pk}/",
                                                {"result": "exceptions"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["reviewed_by_name"], self.manager.get_full_name())
        self.assertNotIn(f"vendor-questionnaire:{a.pk}", [i["key"] for i in build_feed(self.owner)])
        detail = self.client_for(self.manager).get(f"/api/vendors/{self.vendor.pk}/").data
        self.assertEqual(detail["questionnaire_invites"][0]["status"], "submitted")
        self.assertEqual(detail["questionnaire_invites"][0]["assessment_result"], "exceptions")

    def test_a_lapsed_unanswered_link_is_flagged_to_the_owner(self):
        QuestionnaireInvite.objects.filter(pk=self.invite.pk).update(
            expires_at=timezone.now() - timezone.timedelta(days=2))
        keys = [i["key"] for i in build_feed(self.owner)]
        self.assertIn(f"vendor-questionnaire-lapsed:{self.invite.pk}", keys)

    def test_the_public_endpoints_are_throttled_on_their_own_scope(self):
        from unittest import mock
        from vendors.public_views import _QuestionnaireThrottle
        # DRF snapshots the rate table on the class at import; patch it there.
        with mock.patch.object(_QuestionnaireThrottle, "THROTTLE_RATES", {"questionnaire": "3/min"}):
            codes = [self.anon.get(f"/api/questionnaire/{self.token}/").status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])

    def test_without_public_url_the_send_is_refused_rather_than_guessed(self):
        """Fails closed: the link host must not fall back to the request's Origin (REVIEWS.md (0.9.5 review), S-5)."""
        live = QuestionnaireInvite.objects.filter(
            vendor=self.vendor, revoked_at__isnull=True).count()
        with override_settings(PUBLIC_URL=""):
            r = self.client_for(self.manager).post(
                f"/api/vendors/{self.vendor.pk}/questionnaire/send/",
                {}, HTTP_ORIGIN="https://phish.example", format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("link cannot be built", r.data["detail"])
        self.assertNotIn("PUBLIC_URL", str(r.data))
        # Nothing happened: the live link was not revoked to make room for one that could not be built.
        self.assertEqual(QuestionnaireInvite.objects.filter(
            vendor=self.vendor, revoked_at__isnull=True).count(), live)
        self.assertEqual(len(mail.outbox), 0)


@override_settings(EMAIL_PROVIDER="console", ORGANISATION_NAME="Acme Ltd",
                   PUBLIC_URL="https://grc.acme.example")
class OneLiveLinkTests(APITestBase):
    def send(self, vendor, **body):
        return self.client_for(self.manager).post(
            f"/api/vendors/{vendor.pk}/questionnaire/send/", body, format="json")

    def live(self, vendor):
        return QuestionnaireInvite.objects.filter(
            vendor=vendor, submitted_at__isnull=True, revoked_at__isnull=True,
            expires_at__gt=timezone.now()).count()

    def test_a_second_send_supersedes_the_first(self):
        v = _vendor(owner=self.owner)
        self.assertEqual(self.send(v).status_code, 201)
        self.assertEqual(self.send(v).status_code, 201)
        self.assertEqual(self.live(v), 1)
        self.assertEqual(QuestionnaireInvite.objects.filter(vendor=v).count(), 2)

    def test_the_vendor_row_is_held_while_the_swap_happens(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        if not connection.features.has_select_for_update:
            self.skipTest("this backend has no row-level lock to take")
        v = _vendor(owner=self.owner)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.send(v).status_code, 201)
        self.assertTrue(
            any("FOR UPDATE" in q["sql"].upper() and '"vendors_vendor"' in q["sql"].lower()
                for q in queries.captured_queries),
            "the vendor row was not locked before its live links were swapped")


@override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local",
                   ORGANISATION_NAME="Acme Ltd", PUBLIC_URL="https://grc.acme.example")
class DeadLinkDisclosureTests(APITestBase):
    """L-6: a dead link (expired, revoked or submitted) must not leak names, address or message on the public GET."""

    def setUp(self):
        super().setUp()
        self.vendor = _vendor(owner=self.owner)
        r = self.client_for(self.manager).post(
            f"/api/vendors/{self.vendor.pk}/questionnaire/send/",
            {"message": "Please complete by Friday, Dana"}, format="json")
        self.token = r.data["link"].rsplit("/", 1)[1]
        self.invite = QuestionnaireInvite.objects.get(pk=r.data["id"])
        self.anon = APIClient()

    def kill(self, how):
        if how == "expired":
            self.invite.expires_at = timezone.now() - timezone.timedelta(days=1)
            self.invite.save(update_fields=["expires_at"])
        elif how == "revoked":
            self.invite.revoked_at = timezone.now()
            self.invite.save(update_fields=["revoked_at"])
        else:
            self.invite.submitted_at = timezone.now()
            self.invite.save(update_fields=["submitted_at"])
        self.invite.refresh_from_db()
        self.assertEqual(self.invite.status, how)

    def revive(self):
        """Back to open between states: re-running setUp would send a second questionnaire (one-live-link rule)."""
        self.invite.expires_at = timezone.now() + timezone.timedelta(days=7)
        self.invite.revoked_at = None
        self.invite.submitted_at = None
        self.invite.save(update_fields=["expires_at", "revoked_at", "submitted_at"])
        self.invite.refresh_from_db()

    def test_a_dead_link_names_nobody(self):
        for how in ("expired", "revoked", "submitted"):
            with self.subTest(state=how):
                self.revive()
                self.kill(how)
                body = str(self.anon.get(f"/api/questionnaire/{self.token}/").data)
                self.assertNotIn(self.vendor.name, body)
                self.assertNotIn(self.invite.sent_to, body)
                self.assertNotIn("Acme Ltd", body)
                self.assertNotIn("Dana", body)

    def test_it_still_says_which_state_it_is_in(self):
        self.kill("expired")
        r = self.anon.get(f"/api/questionnaire/{self.token}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["status"], "expired")
        self.assertEqual(r.data["answers"], {})
        self.assertEqual(r.data["questions"], [])

    def test_a_live_link_is_unchanged(self):
        r = self.anon.get(f"/api/questionnaire/{self.token}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["vendor"], self.vendor.name)
        self.assertTrue(r.data["questions"])
        self.assertEqual(r.data["organisation"], "Acme Ltd")


@override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local",
                   PUBLIC_URL="https://grc.example")
class LateWriteTests(APITestBase):
    """Review 2026-12-06, F4 and F5: a draft save or a revocation that checked the link on an earlier read must not
    write over a submission that committed in between. ``stale()`` is the row as the losing request read it before
    the other one committed; the call then writes from that copy, as it would on PostgreSQL after waiting."""

    ANSWERS = {"soc2": {"answer": "yes"}, "dpa": {"answer": "partial"}}

    def setUp(self):
        super().setUp()
        self.vendor = _vendor(owner=self.owner)
        r = self.client_for(self.manager).post(
            f"/api/vendors/{self.vendor.pk}/questionnaire/send/", {}, format="json")
        self.invite = QuestionnaireInvite.objects.get(pk=r.data["id"])
        self.request = APIRequestFactory().post("/")
        self.request.user = self.manager

    def stale(self):
        return QuestionnaireInvite.objects.select_related("vendor").get(pk=self.invite.pk)

    def call(self, fn, *args):
        with tenancy.scoped(self.invite.workspace_id):
            return fn(*args)

    def withdrawals(self):
        return AuditLog.objects.filter(object_type="vendor-questionnaire", object_id=str(self.invite.pk),
                                       action="delete").count()

    def test_a_draft_save_that_lost_the_race_to_submission_is_refused(self):
        late = self.stale()
        assessment = self.call(questionnaire.submit, self.stale(), self.ANSWERS, "Nia Northwind")
        with self.assertRaises(questionnaire.QuestionnaireError) as caught:
            self.call(questionnaire.save_draft, late, {"soc2": {"answer": "no"}})
        self.assertEqual(caught.exception.code, "submitted")
        self.invite.refresh_from_db()
        self.assertEqual(self.invite.draft, assessment.answers)
        self.assertEqual(self.invite.draft["soc2"]["answer"], "yes")
        self.assertEqual(self.invite.saved_at, self.invite.submitted_at)

    def test_a_draft_saved_first_does_not_stop_a_later_submission(self):
        self.call(questionnaire.save_draft, self.stale(), {"soc2": {"answer": "no"}})
        assessment = self.call(questionnaire.submit, self.stale(), self.ANSWERS, "Nia Northwind")
        self.invite.refresh_from_db()
        self.assertEqual(self.invite.status, "submitted")
        self.assertEqual(assessment.answers["soc2"]["answer"], "yes")
        self.assertEqual(self.invite.draft, assessment.answers)

    def test_a_revocation_that_lost_the_race_to_submission_is_refused_and_records_nothing(self):
        late = self.stale()
        self.call(questionnaire.submit, self.stale(), self.ANSWERS, "Nia Northwind")
        with self.assertRaises(questionnaire.QuestionnaireError) as caught:
            self.call(questionnaire.revoke, late, self.request)
        self.assertEqual(caught.exception.code, "state")
        self.invite.refresh_from_db()
        self.assertIsNone(self.invite.revoked_at)
        self.assertEqual(self.invite.status, "submitted")
        self.assertEqual(self.withdrawals(), 0)

    def test_a_submission_that_lost_the_race_to_revocation_is_refused(self):
        late = self.stale()
        self.call(questionnaire.revoke, self.stale(), self.request)
        with self.assertRaises(questionnaire.QuestionnaireError) as caught:
            self.call(questionnaire.submit, late, self.ANSWERS, "Nia Northwind")
        self.assertEqual(caught.exception.code, "revoked")
        self.assertFalse(VendorAssessment.objects.exists())
        self.invite.refresh_from_db()
        self.assertIsNone(self.invite.submitted_at)
        self.assertEqual(self.withdrawals(), 1)

    def test_revoking_twice_answers_the_same_and_records_one_withdrawal(self):
        first = self.call(questionnaire.revoke, self.stale(), self.request).revoked_at
        again = self.call(questionnaire.revoke, self.stale(), self.request)
        self.assertEqual(again.revoked_at, first)
        self.assertEqual(again.status, "revoked")
        self.assertEqual(self.withdrawals(), 1)

    def test_save_and_revoke_take_the_row_lock_submit_takes(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        if not connection.features.has_select_for_update:
            self.skipTest("this backend has no row-level lock to take")
        for name, fn, args in (("save_draft", questionnaire.save_draft, (self.ANSWERS,)),
                               ("revoke", questionnaire.revoke, (self.request,))):
            with CaptureQueriesContext(connection) as queries:
                self.call(fn, self.stale(), *args)
            self.assertTrue(
                any("FOR UPDATE" in q["sql"].upper() and '"vendors_questionnaireinvite"' in q["sql"].lower()
                    for q in queries.captured_queries),
                f"{name} wrote without locking the invite row")
