"""0.9.5om review, phase B: a failed audit write is rolled back alone.

Every audit writer swallows its own failure, so the trail never breaks a request, and many write inside the caller's
transaction (a password set on the Users page, a package deleted). Without a savepoint of its own a failed insert left
that transaction aborted on PostgreSQL, which then rolled back the very change being recorded, or answered 500. SQLite
carries on after a failed statement, so the tests that show the fault need PostgreSQL; they pass on both."""
from types import SimpleNamespace
from unittest import mock

from django.db import connection, transaction
from django.test import RequestFactory, TestCase

from audit import events
from audit.models import AuditLog
from testutils import APITestBase, PASSWORD, make_user


def failing_audit_writes():
    """Every audit insert fails as a database fault does: the statement errors, which on PostgreSQL aborts the
    transaction it runs in."""
    def boom(*args, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM conformiti_audit_no_such_table")

    return mock.patch.object(AuditLog.objects, "create", side_effect=boom)


class RecorderTests(TestCase):
    def setUp(self):
        self.user = make_user("ada")
        self.request = RequestFactory().post("/api/auth/token/", {"username": "ada"})
        self.request.user = self.user
        self.request.data = {"username": "ada"}

    def recorders(self):
        from rest_framework.response import Response

        return {
            "record_login_attempt": lambda: events.record_login_attempt(self.request, Response(status=401)),
            "record_admin_sign_in": lambda: events.record_admin_sign_in(self.request, "ada"),
            "record_logout": lambda: events.record_logout(self.request),
            "record_auth_event": lambda: events.record_auth_event(self.request, self.user, "mfa", "x"),
            "record_evidence_read": lambda: events.record_evidence_read(
                self.request, SimpleNamespace(pk=1, version=1, name="doc")),
            "record_package_event": lambda: events.record_package_event(
                self.request, SimpleNamespace(pk=1), "update", "x"),
        }

    def test_a_failed_write_leaves_the_callers_transaction_usable(self):
        for name, record in self.recorders().items():
            with self.subTest(recorder=name):
                with transaction.atomic():
                    with failing_audit_writes(), self.assertLogs("audit.events", "ERROR"):
                        record()
                    # The caller carries on in the same transaction, and what it does next is kept.
                    self.user.first_name = name
                    self.user.save(update_fields=["first_name"])
                self.user.refresh_from_db()
                self.assertEqual(self.user.first_name, name)

    def test_a_write_that_works_is_still_written(self):
        events.record_auth_event(self.request, self.user, "mfa", "kept")
        self.assertTrue(AuditLog.objects.filter(detail="kept", user=self.user).exists())


class PasswordSetWithTheTrailDownTests(APITestBase):
    def test_the_password_an_administrator_sets_is_kept(self):
        """The Users page sets a password inside its own transaction and records it there."""
        new = "Another-Horse-Battery-7"
        # "audit": the request's own entry, written by the middleware afterwards, fails and is logged as well.
        with failing_audit_writes(), self.assertLogs("audit", "ERROR"):
            response = self.client_for(self.admin).patch(
                f"/api/users/{self.viewer.pk}/", {"password": new}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.viewer.refresh_from_db()
        self.assertTrue(self.viewer.check_password(new))
        self.assertFalse(self.viewer.check_password(PASSWORD))
