"""0.9.5ol audit, attestations: a sealed package keeps its evidence, and only a sealed package is withdrawn."""
from documents.models import Document, Folder
from testutils import grant, make_doc

from .models import EvidencePackage, PackageEvidence
from .tests import PackageTestBase


class SealedEvidenceIsKeptTests(PackageTestBase):
    """Deleting a document, or a folder above it, must not take evidence out of a sealed or withdrawn package."""

    def setUp(self):
        super().setUp()
        self.shelf = Folder.objects.create(name="Shelf")
        self.extra = make_doc(self.shelf, self.owner, name="Access review Q3", content=b"review bytes")
        self.manager_client.post("/api/control-evidence/", {"control": self.tree.c1.pk, "document": self.extra.pk},
                                 format="json")
        self.add_control()

    def _verify_ok(self):
        r = self.manager_client.get(f"/api/evidence-packages/{self.package.pk}/verify/")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data["ok"]

    def test_the_pin_is_there(self):
        self.assertTrue(PackageEvidence.objects.filter(document=self.extra).exists())

    def test_a_document_pinned_by_a_draft_can_still_be_deleted(self):
        r = self.manager_client.delete(f"/api/documents/{self.extra.pk}/")
        self.assertEqual(r.status_code, 204, getattr(r, "data", None))

    def test_a_document_pinned_by_a_sealed_package_cannot_be_deleted(self):
        self.seal()
        r = self.manager_client.delete(f"/api/documents/{self.extra.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertTrue(Document.objects.filter(pk=self.extra.pk).exists())
        self.assertTrue(self._verify_ok())

    def test_nor_can_a_folder_above_it_at_any_depth(self):
        inner = Folder.objects.create(name="Inner", parent=self.shelf)
        Document.objects.filter(pk=self.extra.pk).update(folder=inner)
        self.seal()
        r = self.manager_client.delete(f"/api/folders/{self.shelf.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertTrue(Folder.objects.filter(pk=self.shelf.pk).exists())
        self.assertTrue(Document.objects.filter(pk=self.extra.pk).exists())
        self.assertTrue(self._verify_ok())

    def test_a_withdrawn_package_keeps_its_evidence_too(self):
        self.seal()
        r = self.manager_client.post(f"/api/evidence-packages/{self.package.pk}/withdraw/", {"reason": "superseded"},
                                     format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.manager_client.delete(f"/api/documents/{self.extra.pk}/").status_code, 409)

    def test_a_folder_holding_no_sealed_evidence_is_deleted_as_before(self):
        self.seal()
        spare = Folder.objects.create(name="Spare")
        make_doc(spare, self.owner, name="Scratch")
        self.assertEqual(self.manager_client.delete(f"/api/folders/{spare.pk}/").status_code, 204)

    def test_edit_on_a_folder_is_not_a_route_to_deleting_its_sealed_evidence(self):
        """The chain the audit traced: name yourself owner of a new subfolder, move the document in, delete it."""
        self.seal()
        grant(self.shelf, user=self.viewer, level="edit")
        c = self.client_for(self.viewer)
        made = c.post("/api/folders/", {"name": "Mine", "parent": self.shelf.pk, "owner": self.viewer.pk},
                      format="json")
        self.assertEqual(made.status_code, 403, made.data)
        self.assertEqual(c.delete(f"/api/documents/{self.extra.pk}/").status_code, 403)


class WithdrawTests(PackageTestBase):
    def test_a_draft_cannot_be_withdrawn(self):
        self.add_control()
        r = self.manager_client.post(f"/api/evidence-packages/{self.package.pk}/withdraw/", {"reason": "x"},
                                     format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.package.refresh_from_db()
        self.assertEqual(self.package.status, EvidencePackage.Status.DRAFT)
        # Still a draft, so it can still be deleted.
        self.assertEqual(self.manager_client.delete(f"/api/evidence-packages/{self.package.pk}/").status_code, 204)

    def test_a_sealed_package_is_withdrawn_as_before(self):
        self.add_control()
        self.seal()
        r = self.manager_client.post(f"/api/evidence-packages/{self.package.pk}/withdraw/", {"reason": "x"},
                                     format="json")
        self.assertEqual(r.status_code, 200, r.data)


class AuditorCannotUnassignTests(PackageTestBase):
    """Who answers a request is the organisation's to say: the auditor who raised a line cannot take it off the person
    working it."""

    def setUp(self):
        super().setUp()
        self.add_control()
        self.seal()
        self.assertEqual(self.issue_to(self.auditor).status_code, 201)
        self.auditor_client = self.client_for(self.auditor)
        made = self.auditor_client.post("/api/pbc-requests/", {"package": self.package.pk, "title": "Tickets"},
                                        format="json")
        self.assertEqual(made.status_code, 201, made.data)
        self.line = made.data["id"]
        given = self.manager_client.patch(f"/api/pbc-requests/{self.line}/", {"assignee": self.owner.pk},
                                          format="json")
        self.assertEqual(given.status_code, 200, given.data)

    def test_the_auditor_cannot_clear_the_assignee(self):
        r = self.auditor_client.patch(f"/api/pbc-requests/{self.line}/", {"assignee": None}, format="json")
        self.assertEqual(r.status_code, 403, r.data)
        from .models import PbcRequest

        self.assertEqual(PbcRequest.objects.get(pk=self.line).assignee_id, self.owner.pk)

    def test_the_auditor_still_edits_their_own_line(self):
        r = self.auditor_client.patch(f"/api/pbc-requests/{self.line}/", {"title": "Tickets for Q3"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["assignee_name"], "Owen Tester")

    def test_the_organisation_still_reassigns(self):
        r = self.manager_client.patch(f"/api/pbc-requests/{self.line}/", {"assignee": None}, format="json")
        self.assertEqual(r.status_code, 200, r.data)


class RevokedAuditorHearsNothingTests(PackageTestBase):
    """An auditor named on a line stops being told about it when their grant ends."""

    def setUp(self):
        super().setUp()
        from django.utils import timezone

        from .models import PackageGrant, PbcRequest

        self.add_control()
        self.seal()
        self.assertEqual(self.issue_to(self.auditor).status_code, 201)
        made = self.manager_client.post("/api/pbc-requests/", {"package": self.package.pk, "title": "Secret title"},
                                        format="json")
        self.assertEqual(made.status_code, 201, made.data)
        PbcRequest.objects.filter(pk=made.data["id"]).update(
            assignee=self.auditor, due_date=timezone.localdate() - timezone.timedelta(days=2))
        self.grants = PackageGrant.objects.filter(package=self.package)

    def _feed(self):
        r = self.client_for(self.auditor).get("/api/notifications/")
        self.assertEqual(r.status_code, 200, r.data)
        return str(r.data)

    def test_while_the_grant_lives_the_line_is_in_the_feed(self):
        self.assertIn("Secret title", self._feed())

    def test_once_it_is_revoked_the_line_is_gone_from_the_feed_and_the_mail(self):
        from django.core import mail
        from django.utils import timezone

        from notifications.tasks import run_pbc_scan

        self.grants.update(revoked_at=timezone.now())
        self.assertNotIn("Secret title", self._feed())
        mail.outbox.clear()
        run_pbc_scan()
        self.assertTrue(mail.outbox, "the reminder still goes to the organisation's inbox")
        for message in mail.outbox:
            self.assertNotIn(self.auditor.email, message.to)


class RotationPublishesNothingNewTests(PackageTestBase):
    """Rotating the key registers one only for a workspace that already publishes one."""

    def test_a_workspace_that_never_sealed_gets_no_key_row(self):
        import tempfile
        from io import StringIO
        from pathlib import Path

        from django.core.management import call_command
        from django.test import override_settings

        from accounts import tenancy
        from accounts.models import Workspace

        from . import signing
        from .models import SigningKey

        quiet = Workspace.objects.create(name="Quiet Ltd", slug="quiet-ltd")
        with tempfile.TemporaryDirectory() as where, \
                override_settings(SIGNING_KEY_FILE=str(Path(where) / "key"), SIGNING_KEY=""):
            signing._cache.update(path=None, mtime=None, key=None)
            try:
                self.add_control()
                self.seal()
                call_command("rotate_signing_key", stdout=StringIO(), stderr=StringIO())
                self.assertFalse(SigningKey.objects.filter(workspace=quiet).exists())
                sealed_in = tenancy.current_id() or self.package.workspace_id
                self.assertGreaterEqual(SigningKey.objects.filter(workspace_id=sealed_in).count(), 2,
                                        "the workspace that sealed has its new key")
            finally:
                signing._cache.update(path=None, mtime=None, key=None)


class StaleControlSaveTests(PackageTestBase):
    """A conclusion and a management response on one control are two people's fields: a save made from a copy of the
    row read before the other's save must not write that copy back over it."""

    def setUp(self):
        super().setUp()
        self.add_control()
        self.seal()
        self.assertEqual(self.issue_to(self.auditor).status_code, 201)

    def test_a_response_saved_from_an_older_copy_keeps_the_auditors_conclusion(self):
        from unittest import mock

        from . import views
        from .models import PackageControl

        stale = PackageControl.objects.select_related("package").get(package=self.package)
        concluded = self.client_for(self.auditor).patch(
            f"/api/package-controls/{stale.pk}/", {"design_conclusion": "exceptions", "auditor_note": "No evidence"},
            format="json")
        self.assertEqual(concluded.status_code, 200, concluded.data)
        with mock.patch.object(views.PackageControlViewSet, "get_object", return_value=stale):
            r = self.manager_client.patch(f"/api/package-controls/{stale.pk}/",
                                          {"management_response": "Fixed on 3 December"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = PackageControl.objects.get(pk=stale.pk)
        self.assertEqual(row.management_response, "Fixed on 3 December")
        self.assertEqual((row.design_conclusion, row.auditor_note), ("exceptions", "No evidence"))
