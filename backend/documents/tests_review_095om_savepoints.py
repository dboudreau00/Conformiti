"""Phase B round 2 (B-K2): bookkeeping writes that swallow their own failure do it in a savepoint. A failed insert caught
with no savepoint leaves the surrounding transaction unable to run another query or commit (on PostgreSQL the whole
transaction is aborted), so the change being recorded would be lost or the request would fail after all.

Each test makes the bookkeeping insert fail in the database, inside a transaction, and then uses that transaction."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction

from audit.models import AuditLog
from notifications import webhooks
from notifications.models import WebhookDelivery
from testutils import APITestBase, make_doc
from vendors import questionnaire

from . import monitor, scanning
from .models import Document


@contextmanager
def inserts_refused(model):
    """``model.objects.create`` fails in the database, as a full disk or a missing table would, and marks the
    transaction it runs in as an ORM write does."""
    def refused(**_kwargs):
        with transaction.mark_for_rollback_on_error():
            with connection.cursor() as cursor:
                cursor.execute("INSERT INTO conformiti_no_such_table VALUES (1)")

    with mock.patch.object(model.objects, "create", refused):
        yield


class SavepointTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.doc = make_doc(self.tree.ctrl1, self.owner, name="Access policy")

    def still_usable(self, record):
        with inserts_refused(record[0]):
            with transaction.atomic():
                record[1]()
                # The caller carries on in its transaction.
                self.assertEqual(Document.objects.filter(pk=self.doc.pk).count(), 1)

    def test_a_scan_event_that_cannot_be_recorded(self):
        self.still_usable((AuditLog, lambda: monitor._record(self.doc, "update", "released")))

    def test_a_refused_upload_that_cannot_be_recorded(self):
        upload = SimpleUploadedFile("eicar.txt", b"x")
        self.still_usable((AuditLog, lambda: scanning._record(None, upload, "Eicar-Test-Signature")))

    def test_a_questionnaire_event_that_cannot_be_recorded(self):
        invite = SimpleNamespace(pk=1)
        self.still_usable((AuditLog, lambda: questionnaire._audit(None, invite, "update", "saved")))

    def test_a_webhook_delivery_that_cannot_be_recorded(self):
        self.still_usable((WebhookDelivery, lambda: webhooks._record("test", "slack", True, 200)))

    def test_they_are_still_recorded_when_nothing_fails(self):
        monitor._record(self.doc, "update", "released")
        questionnaire._audit(None, SimpleNamespace(pk=7), "update", "saved")
        self.assertTrue(AuditLog.objects.filter(object_type="documents", detail="released").exists())
        self.assertTrue(AuditLog.objects.filter(object_type="vendor-questionnaire", object_id="7").exists())
