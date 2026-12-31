"""0.9.5om review, R1 in the Django admin: a delete there is held to the API's rule. Evidence in a sealed or withdrawn
audit package is listed as protected on the confirmation page, and the delete takes the locks a seal takes, so a package
sealed between that check and the delete still stops it."""
from unittest import mock

from django.contrib.admin.models import DELETION, LogEntry
from django.test import Client

from attestations.models import EvidencePackage, PackageEvidence
from attestations.tests import PackageTestBase
from audit.models import AuditLog
from compliance.models import ControlEvidence
from testutils import make_doc

from .admin import DocumentAdmin, FolderAdmin
from .models import Document, Folder

KEPT = "Document: Access review Q3"


class AdminDeleteBase(PackageTestBase):
    def setUp(self):
        super().setUp()
        self.shelf = Folder.objects.create(name="Shelf")
        self.extra = make_doc(self.shelf, self.owner, name="Access review Q3", content=b"review bytes")
        ControlEvidence.objects.create(control=self.tree.c1, document=self.extra, linked_by=self.manager)
        self.add_control()
        self.loose = make_doc(Folder.objects.create(name="Loose"), self.owner, name="Scratch")
        self.page = Client()
        self.page.force_login(self.admin)

    def delete_one(self, model, obj):
        return self.page.post(f"/admin/documents/{model}/{obj.pk}/delete/", {"post": "yes"})

    def delete_selected(self, model, objs):
        return self.page.post(f"/admin/documents/{model}/", {
            "action": "delete_selected", "post": "yes", "_selected_action": [obj.pk for obj in objs]})

    def assert_kept(self, r):
        """Refused on the confirmation page: nothing deleted, the evidence named as protected, nothing recorded."""
        self.assertEqual(r.status_code, 200)
        self.assertIn(KEPT, [str(item) for item in r.context["protected"]])
        self.assertTrue(Document.objects.filter(pk=self.extra.pk).exists())
        self.assertEqual(PackageEvidence.objects.get(document_name="Access review Q3").document_id, self.extra.pk)
        self.assertFalse(LogEntry.objects.filter(action_flag=DELETION).exists())
        self.assertFalse(AuditLog.objects.filter(action="delete", object_type__startswith="admin:").exists())


class AdminDeleteTests(AdminDeleteBase):
    def test_evidence_pinned_by_a_draft_is_deleted_as_before(self):
        r = self.delete_one("document", self.extra)
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Document.objects.filter(pk=self.extra.pk).exists())
        self.assertIsNone(PackageEvidence.objects.get(document_name="Access review Q3").document_id)

    def test_a_document_in_a_sealed_package_is_listed_as_protected_and_kept(self):
        self.seal()
        self.assert_kept(self.delete_one("document", self.extra))

    def test_a_folder_holding_one_is_kept_too(self):
        self.seal()
        self.assert_kept(self.delete_one("folder", self.shelf))
        self.assertTrue(Folder.objects.filter(pk=self.shelf.pk).exists())

    def test_a_withdrawn_package_keeps_its_evidence_in_the_admin(self):
        self.seal()
        EvidencePackage.objects.filter(pk=self.package.pk).update(status=EvidencePackage.Status.WITHDRAWN)
        self.assert_kept(self.delete_one("document", self.extra))

    def test_the_bulk_delete_takes_none_of_them(self):
        self.seal()
        self.assert_kept(self.delete_selected("document", [self.loose, self.extra]))
        self.assertTrue(Document.objects.filter(pk=self.loose.pk).exists())
        self.assert_kept(self.delete_selected("folder", [self.loose.folder, self.shelf]))
        self.assertTrue(Folder.objects.filter(pk=self.loose.folder_id).exists())

    def test_what_holds_no_sealed_evidence_is_deleted_as_before(self):
        self.seal()
        self.assertEqual(self.delete_selected("document", [self.loose]).status_code, 302)
        self.assertFalse(Document.objects.filter(pk=self.loose.pk).exists())
        spare = Folder.objects.create(name="Spare")
        make_doc(spare, self.owner, name="Spare notes")
        self.assertEqual(self.delete_one("folder", spare).status_code, 302)
        self.assertFalse(Folder.objects.filter(pk=spare.pk).exists())


class AdminLateSealTests(AdminDeleteBase):
    """The package is sealed after the confirmation check, just before the delete. On one connection the seal runs inside
    the admin's own transaction and goes back with the refusal; tests_review_095om_deletion_locks.py runs it on two."""

    def sealing_first(self, admin_class):
        original = admin_class.log_deletions

        def seal_then_log(admin_self, request, queryset):
            self.seal()
            return original(admin_self, request, queryset)

        return mock.patch.object(admin_class, "log_deletions", seal_then_log)

    def assert_refused(self, r, admin_class):
        # Phase B (B-K2): an admin page with the reason as a message, not a bare 403 page; not a redirect, which the
        # audit trail would record as a delete (checked below).
        self.assertContains(r, admin_class.refused, status_code=409)
        self.assertContains(r, "Nothing was deleted", status_code=409)
        self.assertTrue(Document.objects.filter(pk=self.extra.pk).exists())
        self.assertEqual(PackageEvidence.objects.get(document_name="Access review Q3").document_id, self.extra.pk)
        self.assertFalse(LogEntry.objects.filter(action_flag=DELETION).exists())
        self.assertFalse(AuditLog.objects.filter(action="delete", object_type__startswith="admin:").exists())

    def test_the_document_delete_is_refused(self):
        with self.sealing_first(DocumentAdmin):
            self.assert_refused(self.delete_one("document", self.extra), DocumentAdmin)

    def test_the_folder_delete_is_refused(self):
        with self.sealing_first(FolderAdmin):
            self.assert_refused(self.delete_one("folder", self.shelf), FolderAdmin)
        self.assertTrue(Folder.objects.filter(pk=self.shelf.pk).exists())

    def test_the_bulk_delete_is_refused_with_its_log_entries(self):
        with self.sealing_first(DocumentAdmin):
            self.assert_refused(self.delete_selected("document", [self.loose, self.extra]), DocumentAdmin)
        self.assertTrue(Document.objects.filter(pk=self.loose.pk).exists())
