"""0.9.5om review, R1: a delete and a seal that overlap. Whichever commits first decides, and a package that seals keeps
every pin it sealed. One connection never waits for a lock it holds itself, so these tests run the other request in the
gap between a request's unlocked first read and its locked one; tests_review_095om_deletion_locks.py runs the two on
separate PostgreSQL connections."""
import hashlib
import io
import zipfile
from contextlib import contextmanager
from unittest import mock, skipUnless

from django.core.files.base import ContentFile
from django.db import IntegrityError, connection
from django.db.models.signals import post_delete, post_save
from django.test import SimpleTestCase, TestCase

from audit.models import AuditLog
from compliance.models import ControlEvidence
from documents import views as document_views
from documents.models import Document, Folder
from testutils import APITestBase, make_doc

from . import locking
from . import views as package_views
from .models import EvidencePackage, PackageEvidence
from .tests import ASSERTION, PackageTestBase

REVIEW = b"review bytes"
DELETED = "Some pinned evidence has been deleted. Unpin it, then seal."
HELD_DOCUMENT = "This document is evidence in a sealed audit package and cannot be deleted."
HELD_FOLDER = "A document in this folder is evidence in a sealed audit package, so the folder cannot be deleted."
CONFLICT = "Someone else changed this at the same moment. Reload and try again."
CYCLE = "A folder cannot be moved inside itself or one of its subfolders."


@contextmanager
def after_first_call(target, name, then):
    """Run ``then()`` once, just after the first call of ``target.name`` returns."""
    original = getattr(target, name)
    done = []

    def wrapper(*args, **kwargs):
        result = original(*args, **kwargs)
        if not done:
            done.append(True)
            then()
        return result

    with mock.patch.object(target, name, wrapper):
        yield


@contextmanager
def before_first_call(target, name, then):
    """Run ``then()`` once, just before the first call of ``target.name``."""
    original = getattr(target, name)
    done = []

    def wrapper(*args, **kwargs):
        if not done:
            done.append(True)
            then()
        return original(*args, **kwargs)

    with mock.patch.object(target, name, wrapper):
        yield


class OverlapBase(PackageTestBase):
    """The package pins ``extra``, which sits in Shelf/Inner: the document and an ancestor folder of it."""

    def setUp(self):
        super().setUp()
        self.shelf = Folder.objects.create(name="Shelf")
        self.inner = Folder.objects.create(name="Inner", parent=self.shelf)
        self.extra = make_doc(self.inner, self.owner, name="Access review Q3", content=REVIEW)
        ControlEvidence.objects.create(control=self.tree.c1, document=self.extra, linked_by=self.manager)
        self.add_control()
        self.seal_url = f"/api/evidence-packages/{self.package.pk}/seal/"

    def seal_from_another_request(self, package=None):
        r = self.client_for(self.manager).post(
            f"/api/evidence-packages/{(package or self.package).pk}/seal/", {"assertion": ASSERTION}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def delete_from_another_request(self, path):
        r = self.client_for(self.manager).delete(path)
        self.assertEqual(r.status_code, 204, getattr(r, "data", None))

    def assert_sealed_bytes_intact(self, package=None):
        """Sealed, verified clean, and verify, the file route and the export all read the bytes that were pinned."""
        package = package or self.package
        package.refresh_from_db()
        self.assertEqual(package.status, EvidencePackage.Status.SEALED)
        pin = PackageEvidence.objects.get(package_control__package=package, document_name="Access review Q3")
        self.assertEqual(pin.document_id, self.extra.pk, "the sealed pin lost its document")
        self.assertEqual(pin.content_sha256, hashlib.sha256(REVIEW).hexdigest())
        verify = self.manager_client.get(f"/api/evidence-packages/{package.pk}/verify/")
        self.assertEqual(verify.status_code, 200, verify.data)
        self.assertEqual((verify.data["ok"], verify.data["discrepancies"]), (True, []))
        served = self.manager_client.get(f"/api/package-evidence/{pin.pk}/file/")
        self.assertEqual(served.status_code, 200)
        self.assertEqual(b"".join(served.streaming_content), REVIEW)
        exported = self.manager_client.get(f"/api/evidence-packages/{package.pk}/export/")
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported["X-Conformiti-Integrity"], "ok")
        with zipfile.ZipFile(io.BytesIO(b"".join(exported.streaming_content))) as bundle:
            self.assertEqual(bundle.read(pin.member_path), REVIEW)

    def assert_a_draft_with_the_pin_detached(self):
        self.package.refresh_from_db()
        self.assertEqual(self.package.status, EvidencePackage.Status.DRAFT)
        self.assertFalse(self.package.manifest_sha256)
        self.assertFalse(Document.objects.filter(pk=self.extra.pk).exists())
        pin = PackageEvidence.objects.get(package_control__package=self.package, document_name="Access review Q3")
        self.assertIsNone(pin.document_id)


class SealInsideTheDeleteTests(OverlapBase):
    """The seal commits after the delete's first read: the delete reads it under its locks and answers 409."""

    def test_the_document_delete_reads_the_seal_and_is_refused(self):
        with after_first_call(document_views, "_refuse_if_sealed_evidence", self.seal_from_another_request):
            r = self.manager_client.delete(f"/api/documents/{self.extra.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(r.data["detail"], HELD_DOCUMENT)
        self.assert_sealed_bytes_intact()

    def test_the_ancestor_folder_delete_reads_the_seal_and_is_refused(self):
        with after_first_call(document_views, "_refuse_if_sealed_evidence", self.seal_from_another_request):
            r = self.manager_client.delete(f"/api/folders/{self.shelf.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(r.data["detail"], HELD_FOLDER)
        self.assertTrue(Folder.objects.filter(pk__in=[self.shelf.pk, self.inner.pk]).count() == 2)
        self.assert_sealed_bytes_intact()

    def test_a_package_that_pins_and_seals_the_document_after_the_plan_is_read_again_and_refused(self):
        """The packages are read before anything is held; one that appears before the locks starts the delete again."""
        second = EvidencePackage.objects.create(name="ISO surveillance", framework=self.tree.framework,
                                                created_by=self.manager, created_by_name=self.manager.get_full_name())

        def pin_and_seal_elsewhere():
            added = self.client_for(self.manager).post(f"/api/evidence-packages/{second.pk}/add_controls/",
                                                       {"controls": [self.tree.c1.pk]}, format="json")
            self.assertEqual(added.status_code, 201, added.data)
            self.seal_from_another_request(second)

        with after_first_call(locking, "_pinning", pin_and_seal_elsewhere):
            r = self.manager_client.delete(f"/api/documents/{self.extra.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(r.data["detail"], HELD_DOCUMENT)
        self.assert_sealed_bytes_intact(second)
        self.package.refresh_from_db()
        self.assertEqual(self.package.status, EvidencePackage.Status.DRAFT)

    def test_a_delete_whose_locked_read_never_agrees_gives_up_and_takes_nothing(self):
        with mock.patch.object(locking, "_hold_packages", return_value={}):
            r = self.manager_client.delete(f"/api/documents/{self.extra.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(r.data["detail"], "Someone else changed this at the same moment. Reload and try again.")
        self.assertTrue(Document.objects.filter(pk=self.extra.pk).exists())
        self.assertTrue(PackageEvidence.objects.filter(document=self.extra).exists())


class DeleteInsideTheSealTests(OverlapBase):
    """The delete commits after the seal's first read: the seal re-reads its pins under its lock and refuses."""

    def test_a_document_deleted_after_the_seal_first_read_is_refused_by_the_seal(self):
        def delete():
            self.delete_from_another_request(f"/api/documents/{self.extra.pk}/")

        with after_first_call(package_views, "assert_open", delete):
            r = self.manager_client.post(self.seal_url, {"assertion": ASSERTION}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(r.data["detail"], DELETED)
        self.assertEqual([d["document"] for d in r.data["drifted"]], ["Access review Q3"])
        self.assert_a_draft_with_the_pin_detached()

    def test_an_ancestor_folder_deleted_after_the_seal_first_read_is_refused_by_the_seal(self):
        def delete():
            self.delete_from_another_request(f"/api/folders/{self.shelf.pk}/")

        with after_first_call(package_views, "assert_open", delete):
            r = self.manager_client.post(self.seal_url, {"assertion": ASSERTION}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(r.data["detail"], DELETED)
        self.assertFalse(Folder.objects.filter(pk__in=[self.shelf.pk, self.inner.pk]).exists())
        self.assert_a_draft_with_the_pin_detached()

    def test_a_changed_file_still_says_refresh(self):
        self.extra.file.save("Access review Q3 v2.txt", ContentFile(b"other bytes"), save=True)
        r = self.manager_client.post(self.seal_url, {"assertion": ASSERTION}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(r.data["detail"],
                         "Some pinned evidence no longer matches what was pinned. Refresh or unpin it, then seal.")


class MovedIntoADeleteTests(OverlapBase):
    """Sealed evidence moved into a folder while that folder's delete is under way must stop the delete."""

    def setUp(self):
        super().setUp()
        self.elsewhere = Folder.objects.create(name="Elsewhere")
        Document.objects.filter(pk=self.extra.pk).update(folder=self.elsewhere)
        self.seal()

    def test_a_sealed_document_moved_in_after_the_first_read_stops_the_folder_delete(self):
        def move():
            r = self.client_for(self.manager).post(f"/api/documents/{self.extra.pk}/move/",
                                                   {"folder": self.inner.pk}, format="json")
            self.assertEqual(r.status_code, 200, r.data)

        with after_first_call(document_views, "_refuse_if_sealed_evidence", move):
            r = self.manager_client.delete(f"/api/folders/{self.shelf.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(r.data["detail"], HELD_FOLDER)
        self.assertEqual(Document.objects.get(pk=self.extra.pk).folder_id, self.inner.pk)
        self.assert_sealed_bytes_intact()

    def test_a_folder_holding_sealed_evidence_moved_in_after_the_first_read_stops_the_folder_delete(self):
        carton = Folder.objects.create(name="Carton")
        Document.objects.filter(pk=self.extra.pk).update(folder=carton)

        def move():
            r = self.client_for(self.manager).patch(f"/api/folders/{carton.pk}/", {"parent": self.inner.pk},
                                                    format="json")
            self.assertEqual(r.status_code, 200, r.data)

        with after_first_call(document_views, "_refuse_if_sealed_evidence", move):
            r = self.manager_client.delete(f"/api/folders/{self.shelf.pk}/")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(Folder.objects.get(pk=carton.pk).parent_id, self.inner.pk)
        self.assert_sealed_bytes_intact()

    # A delete that commits while a move waits for its destination leaves nothing to hold. On one connection that delete
    # would run inside the move's own transaction and be rolled back with it, so these give the move an empty hold.

    def test_a_document_move_whose_destination_is_gone_once_held_is_refused(self):
        with mock.patch.object(locking, "hold_folders", return_value=set()):
            r = self.manager_client.post(f"/api/documents/{self.extra.pk}/move/", {"folder": self.inner.pk},
                                         format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(r.data, {"folder": "That folder was not found."})
        self.assertEqual(Document.objects.get(pk=self.extra.pk).folder_id, self.elsewhere.pk)

    def test_a_document_patch_whose_destination_is_gone_once_held_is_refused(self):
        with mock.patch.object(locking, "hold_folders", return_value=set()):
            r = self.manager_client.patch(f"/api/documents/{self.extra.pk}/", {"folder": self.inner.pk},
                                          format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("folder", r.data)
        self.assertEqual(Document.objects.get(pk=self.extra.pk).folder_id, self.elsewhere.pk)

    def test_a_folder_move_whose_destination_is_gone_once_held_is_refused(self):
        carton = Folder.objects.create(name="Carton")
        with mock.patch.object(locking, "hold_folders", return_value={carton.pk}):
            r = self.manager_client.patch(f"/api/folders/{carton.pk}/", {"parent": self.inner.pk}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("parent", r.data)
        self.assertIsNone(Folder.objects.get(pk=carton.pk).parent_id)

    def test_a_document_gone_once_its_move_holds_it_is_not_found(self):
        with mock.patch.object(locking, "hold_documents", return_value=set()):
            r = self.manager_client.post(f"/api/documents/{self.extra.pk}/move/", {"folder": self.inner.pk},
                                         format="json")
        self.assertEqual(r.status_code, 404, getattr(r, "data", None))
        self.assertEqual(Document.objects.get(pk=self.extra.pk).folder_id, self.elsewhere.pk)


class SwallowedErrorTests(OverlapBase):
    """Code run by a save or a delete (a signal receiver) that catches a database error leaves the transaction to roll
    back at the end of the block, with no error. The answer must be a refusal, never a success for a change that was
    never saved, and the trail must not record one."""

    def setUp(self):
        super().setUp()
        self.elsewhere = Folder.objects.create(name="Elsewhere")
        self.scratch = make_doc(self.elsewhere, self.owner, name="Scratch", content=b"scratch bytes")
        # Outside every folder these tests move or delete, so the cascade never takes it first.
        self.bystander = make_doc(Folder.objects.create(name="Aside"), self.owner, name="Bystander",
                                  content=b"other bytes")

    def swallow_on(self, signal, sender):
        """A receiver that makes a write the database refuses, and catches the error, as a receiver that never raises
        does."""
        bystander = self.bystander.pk

        def receiver(**_kwargs):
            try:
                Document.objects.filter(pk=bystander).update(name=None)
            except IntegrityError:
                pass

        signal.connect(receiver, sender=sender, dispatch_uid="tests_review_095om_swallow", weak=False)
        self.addCleanup(signal.disconnect, sender=sender, dispatch_uid="tests_review_095om_swallow")

    def assert_conflict(self, r):
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(r.data["detail"], CONFLICT)

    def test_a_move_is_refused_not_reported_as_done(self):
        self.swallow_on(post_save, Document)
        self.assert_conflict(self.manager_client.post(f"/api/documents/{self.scratch.pk}/move/",
                                                      {"folder": self.inner.pk}, format="json"))
        self.assertEqual(Document.objects.get(pk=self.scratch.pk).folder_id, self.elsewhere.pk)
        self.assertFalse(AuditLog.objects.filter(object_type="documents", object_id=str(self.scratch.pk)).exists())

    def test_a_move_by_patch_is_refused_not_reported_as_done(self):
        self.swallow_on(post_save, Document)
        self.assert_conflict(self.manager_client.patch(f"/api/documents/{self.scratch.pk}/",
                                                       {"folder": self.inner.pk}, format="json"))
        self.assertEqual(Document.objects.get(pk=self.scratch.pk).folder_id, self.elsewhere.pk)
        self.assertFalse(AuditLog.objects.filter(object_type="documents", object_id=str(self.scratch.pk)).exists())

    def test_a_folder_move_is_refused_not_reported_as_done(self):
        self.swallow_on(post_save, Folder)
        self.assert_conflict(self.manager_client.patch(f"/api/folders/{self.elsewhere.pk}/",
                                                       {"parent": self.inner.pk}, format="json"))
        self.assertIsNone(Folder.objects.get(pk=self.elsewhere.pk).parent_id)

    def test_a_document_delete_is_refused_not_reported_as_done(self):
        self.swallow_on(post_delete, Document)
        self.assert_conflict(self.manager_client.delete(f"/api/documents/{self.scratch.pk}/"))
        self.assertTrue(Document.objects.filter(pk=self.scratch.pk).exists())

    def test_a_folder_delete_is_refused_not_reported_as_done(self):
        self.swallow_on(post_delete, Folder)
        self.assert_conflict(self.manager_client.delete(f"/api/folders/{self.elsewhere.pk}/"))
        self.assertTrue(Folder.objects.filter(pk=self.elsewhere.pk).exists())
        self.assertTrue(Document.objects.filter(pk=self.scratch.pk).exists())

    def test_without_an_error_they_go_through(self):
        r = self.manager_client.post(f"/api/documents/{self.scratch.pk}/move/", {"folder": self.inner.pk},
                                     format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Document.objects.get(pk=self.scratch.pk).folder_id, self.inner.pk)
        self.assertEqual(self.manager_client.delete(f"/api/documents/{self.scratch.pk}/").status_code, 204)
        self.assertFalse(Document.objects.filter(pk=self.scratch.pk).exists())


class MoveChecksAgainUnderLocksTests(APITestBase):
    """A folder move checks for a loop again once it holds its destination's chain. One committed between its first
    check and its locks must not let the two moves close a loop between them."""

    def setUp(self):
        super().setUp()
        self.c = self.client_for(self.manager)
        self.a = Folder.objects.create(name="A")
        self.b = Folder.objects.create(name="B")

    def move(self, folder, parent):
        return self.client_for(self.manager).patch(f"/api/folders/{folder.pk}/", {"parent": parent.pk},
                                                   format="json")

    def test_a_loop_closed_meanwhile_is_refused(self):
        def b_under_a():
            r = self.move(self.b, self.a)
            self.assertEqual(r.status_code, 200, r.data)

        with before_first_call(locking, "hold_folders", b_under_a):
            r = self.move(self.a, self.b)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual([str(m) for m in r.data["parent"]], [CYCLE])
        # On one connection the other move ran inside this request's transaction and went back with it; on two it stays
        # (tests_review_095om_deletion_locks.py). Either way A did not move, so there is no loop.
        self.assertIsNone(Folder.objects.get(pk=self.a.pk).parent_id)

    def test_a_chain_that_changed_above_the_destination_is_a_conflict(self):
        above = Folder.objects.create(name="Above")

        def b_under_above():
            r = self.move(self.b, above)
            self.assertEqual(r.status_code, 200, r.data)

        with before_first_call(locking, "hold_folders", b_under_above):
            r = self.move(self.a, self.b)
        self.assertEqual(r.status_code, 409, r.data)
        self.assertEqual(r.data["detail"], CONFLICT)
        self.assertIsNone(Folder.objects.get(pk=self.a.pk).parent_id)

    def test_a_move_with_nothing_in_its_way_goes_through(self):
        self.assertEqual(self.move(self.a, self.b).status_code, 200)
        self.assertEqual(Folder.objects.get(pk=self.a.pk).parent_id, self.b.pk)


class SqliteTransactionModeTests(TestCase):
    @skipUnless(connection.vendor == "sqlite", "the setting is SQLite's")
    def test_a_transaction_takes_the_write_lock_as_it_begins(self):
        """So a move or a delete that reads and then writes waits for a busy database instead of failing at its first
        write with "database is locked"."""
        connection.ensure_connection()
        self.assertEqual(connection.transaction_mode, "IMMEDIATE")


class LockOrderTests(SimpleTestCase):
    """The rows a delete locks before a document: one that points at another of them comes first, because its writer has
    the database check what it points at as it commits, after everything else it holds."""

    @staticmethod
    def points_at(model, other):
        return any(field.is_relation and field.related_model is other for field in model._meta.concrete_fields)

    def test_a_model_that_points_at_another_is_placed_before_it(self):
        from documents.models import DocumentVersion

        place = locking._pointing_first({Folder, Document, DocumentVersion})
        self.assertLess(place[DocumentVersion], place[Document])
        self.assertLess(place[Document], place[Folder])

    def test_no_referrer_is_locked_after_a_row_it_points_at(self):
        order = [rel.related_model for rel in locking._referrers()]
        for i, later in enumerate(order):
            for earlier in order[:i]:
                if earlier is not later:
                    self.assertFalse(self.points_at(later, earlier),
                                     f"{later._meta.label} points at {earlier._meta.label}, locked before it")
