"""0.9.5om review, R1, on two PostgreSQL connections. Each request runs on a thread of its own, so on a connection of its
own, and is held at a chosen point until the test lets it go. These are the orders one connection cannot show, because
a connection never waits for a lock it holds itself: the request that holds the package first must make the other wait,
and whichever commits first decides. Skipped unless the tests run on PostgreSQL."""
import hashlib
import io
import shutil
import tempfile
import threading
import time
import zipfile
from contextlib import contextmanager
from unittest import mock, skipUnless

from django.core.cache import cache
from django.db import connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from accounts import tenancy
from compliance.models import ControlEvidence
from documents import views as document_views
from documents.models import Document, Folder
from testutils import Tree, make_doc, make_roles, make_user

from . import views as package_views
from .models import EvidencePackage, PackageEvidence
from .tests import ASSERTION

REVIEW = b"review bytes"
DELETED = "Some pinned evidence has been deleted. Unpin it, then seal."
HELD_DOCUMENT = "This document is evidence in a sealed audit package and cannot be deleted."
HELD_FOLDER = "A document in this folder is evidence in a sealed audit package, so the folder cannot be deleted."
# Generous: a run that behaves never comes near it, and a wrong one fails rather than hangs.
WAIT = 20


class Call(threading.Thread):
    """One API request on its own thread, so on its own database connection."""

    def __init__(self, name, user, method, path, data=None):
        super().__init__(name=name, daemon=True)
        self.user, self.method, self.path, self.data = user, method, path, data
        self.pid = None
        self.connected = threading.Event()
        self.response = None
        self.error = None

    def run(self):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                self.pid = cursor.fetchone()[0]
                # A lock that is never released fails the request instead of hanging the run.
                cursor.execute("SET lock_timeout = '30s'")
            self.connected.set()
            client = APIClient()
            client.force_authenticate(self.user)
            self.response = getattr(client, self.method)(self.path, self.data, format="json")
        except BaseException as exc:  # noqa: BLE001 - raised again on the test's thread by outcome()
            self.error = exc
        finally:
            self.connected.set()
            connections.close_all()

    def outcome(self):
        self.join(WAIT * 2)
        if self.is_alive():
            raise AssertionError(f"the {self.name} request never finished")
        if self.error is not None:
            raise self.error
        return self.response


class Work(Call):
    """Any code, not a request, on its own thread and connection, in the given workspace."""

    def __init__(self, name, workspace, fn):
        super().__init__(name, None, None, None)
        self.workspace, self.fn = workspace, fn

    def run(self):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                self.pid = cursor.fetchone()[0]
                cursor.execute("SET lock_timeout = '30s'")
            self.connected.set()
            with tenancy.scoped(self.workspace):
                self.response = self.fn()
        except BaseException as exc:  # noqa: BLE001 - raised again on the test's thread by outcome()
            self.error = exc
        finally:
            self.connected.set()
            connections.close_all()


class Hold:
    """Stops the named thread the first time it gets here, until ``release()``."""

    def __init__(self, thread_name):
        self.thread_name = thread_name
        self.reached = threading.Event()
        self._released = threading.Event()
        self._used = False

    def __call__(self):
        if threading.current_thread().name != self.thread_name or self._used:
            return
        self._used = True
        self.reached.set()
        if not self._released.wait(WAIT):
            raise RuntimeError(f"the {self.thread_name} request was never released")

    def release(self):
        self._released.set()


@contextmanager
def held_before(target, name, hold):
    original = getattr(target, name)

    def wrapper(*args, **kwargs):
        hold()
        return original(*args, **kwargs)

    with mock.patch.object(target, name, wrapper):
        yield


@contextmanager
def held_after(target, name, hold):
    original = getattr(target, name)

    def wrapper(*args, **kwargs):
        result = original(*args, **kwargs)
        hold()
        return result

    with mock.patch.object(target, name, wrapper):
        yield


@skipUnless(connection.vendor == "postgresql", "two connections that wait for each other need PostgreSQL")
class TwoConnectionBase(TransactionTestCase):
    """The package pins ``extra``, which sits in Shelf/Inner: the document and an ancestor folder of it."""

    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp(prefix="conformiti-test-media-")
        self.addCleanup(shutil.rmtree, media, True)
        overridden = override_settings(MEDIA_ROOT=media, AUTH_TRANSPORT="header")
        overridden.enable()
        self.addCleanup(overridden.disable)
        cache.clear()
        # A TransactionTestCase empties the tables after every test, the workspace included.
        scope = tenancy.scoped(tenancy.default_workspace())
        scope.__enter__()
        self.addCleanup(scope.__exit__, None, None, None)
        roles = make_roles()
        self.manager = make_user("mia", roles["Compliance Manager"])
        self.owner = make_user("owen", roles["Control Owner"])
        self.tree = Tree()
        self.shelf = Folder.objects.create(name="Shelf")
        self.inner = Folder.objects.create(name="Inner", parent=self.shelf)
        self.extra = make_doc(self.inner, self.owner, name="Access review Q3", content=REVIEW)
        ControlEvidence.objects.create(control=self.tree.c1, document=self.extra, linked_by=self.manager)
        self.package = EvidencePackage.objects.create(
            name="SOC 2 fieldwork", framework=self.tree.framework, created_by=self.manager,
            created_by_name=self.manager.get_full_name())
        added = self.as_manager().post(f"/api/evidence-packages/{self.package.pk}/add_controls/",
                                   {"controls": [self.tree.c1.pk]}, format="json")
        self.assertEqual(added.status_code, 201, added.data)
        self.seal_url = f"/api/evidence-packages/{self.package.pk}/seal/"
        self._holds, self._calls = [], []
        # Added last, so it runs first: even after a failed assertion no request is left holding a lock.
        self.addCleanup(self._finish)

    def _finish(self):
        for hold in self._holds:
            hold.release()
        for request in self._calls:
            request.join(WAIT * 2)

    def as_manager(self):
        c = APIClient()
        c.force_authenticate(self.manager)
        return c

    def call(self, name, method, path, data=None):
        request = Call(name, self.manager, method, path, data)
        self._calls.append(request)
        request.start()
        return request

    def hold(self, thread_name):
        hold = Hold(thread_name)
        self._holds.append(hold)
        return hold

    def waits_for_a_lock(self, request):
        """True once ``request``'s connection waits for a lock; False when it finished first or never waited."""
        request.connected.wait(WAIT)
        deadline = time.monotonic() + WAIT
        while time.monotonic() < deadline and request.is_alive():
            with connection.cursor() as cursor:
                cursor.execute("SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", [request.pid])
                row = cursor.fetchone()
            if row and row[0] == "Lock":
                return True
            time.sleep(0.02)
        return False

    def seal_with_the_document_elsewhere(self):
        self.elsewhere = Folder.objects.create(name="Elsewhere")
        Document.objects.filter(pk=self.extra.pk).update(folder=self.elsewhere)
        sealed = self.as_manager().post(self.seal_url, {"assertion": ASSERTION}, format="json")
        self.assertEqual(sealed.status_code, 200, sealed.data)

    def assert_sealed_bytes_intact(self):
        """Sealed, verified clean, and verify, the file route and the export all read the bytes that were pinned."""
        self.package.refresh_from_db()
        self.assertEqual(self.package.status, EvidencePackage.Status.SEALED)
        pin = PackageEvidence.objects.get(package_control__package=self.package, document_name="Access review Q3")
        self.assertEqual(pin.document_id, self.extra.pk, "the sealed pin lost its document")
        self.assertEqual(pin.content_sha256, hashlib.sha256(REVIEW).hexdigest())
        client = self.as_manager()
        verify = client.get(f"/api/evidence-packages/{self.package.pk}/verify/")
        self.assertEqual(verify.status_code, 200, verify.data)
        self.assertEqual((verify.data["ok"], verify.data["discrepancies"]), (True, []))
        served = client.get(f"/api/package-evidence/{pin.pk}/file/")
        self.assertEqual(served.status_code, 200)
        self.assertEqual(b"".join(served.streaming_content), REVIEW)
        exported = client.get(f"/api/evidence-packages/{self.package.pk}/export/")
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


class SealFirstTests(TwoConnectionBase):
    """The seal holds the package: the delete waits for it, then reads it sealed and is refused."""

    def _race(self, path):
        hold = self.hold("seal")
        with held_after(package_views, "lock_open", hold):
            seal = self.call("seal", "post", self.seal_url, {"assertion": ASSERTION})
            self.assertTrue(hold.reached.wait(WAIT), "the seal never took the package")
            delete = self.call("delete", "delete", path)
            waited = self.waits_for_a_lock(delete)
            hold.release()
            sealed, refused = seal.outcome(), delete.outcome()
        self.assertTrue(waited, "the delete went ahead while the seal held the package")
        self.assertEqual(sealed.status_code, 200, sealed.data)
        self.assertEqual(refused.status_code, 409, getattr(refused, "data", None))
        return refused

    def test_the_document_delete_waits_for_the_seal_and_is_refused(self):
        refused = self._race(f"/api/documents/{self.extra.pk}/")
        self.assertEqual(refused.data["detail"], HELD_DOCUMENT)
        self.assert_sealed_bytes_intact()

    def test_the_ancestor_folder_delete_waits_for_the_seal_and_is_refused(self):
        refused = self._race(f"/api/folders/{self.shelf.pk}/")
        self.assertEqual(refused.data["detail"], HELD_FOLDER)
        self.assertEqual(Folder.objects.filter(pk__in=[self.shelf.pk, self.inner.pk]).count(), 2)
        self.assert_sealed_bytes_intact()


class DeleteFirstTests(TwoConnectionBase):
    """The delete holds the package, the folders and the document: the seal waits, then finds the pin detached."""

    def _race(self, model, path):
        hold = self.hold("delete")
        with held_before(model, "delete", hold):
            delete = self.call("delete", "delete", path)
            self.assertTrue(hold.reached.wait(WAIT), "the delete never reached its cascade")
            seal = self.call("seal", "post", self.seal_url, {"assertion": ASSERTION})
            waited = self.waits_for_a_lock(seal)
            hold.release()
            deleted, refused = delete.outcome(), seal.outcome()
        self.assertTrue(waited, "the seal went ahead while the delete held the package")
        self.assertEqual(deleted.status_code, 204, getattr(deleted, "data", None))
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual(refused.data["detail"], DELETED)
        self.assert_a_draft_with_the_pin_detached()

    def test_the_seal_waits_for_the_document_delete_and_refuses(self):
        self._race(Document, f"/api/documents/{self.extra.pk}/")

    def test_the_seal_waits_for_the_ancestor_folder_delete_and_refuses(self):
        self._race(Folder, f"/api/folders/{self.shelf.pk}/")
        self.assertFalse(Folder.objects.filter(pk__in=[self.shelf.pk, self.inner.pk]).exists())


class SealBetweenTheDeleteReadsTests(TwoConnectionBase):
    """The order the review replayed: the delete's first read sees a draft, the seal commits, then the delete locks."""

    def _race(self, path):
        hold = self.hold("delete")
        with held_after(document_views, "_refuse_if_sealed_evidence", hold):
            delete = self.call("delete", "delete", path)
            self.assertTrue(hold.reached.wait(WAIT), "the delete never made its first read")
            sealed = self.call("seal", "post", self.seal_url, {"assertion": ASSERTION}).outcome()
            hold.release()
            refused = delete.outcome()
        self.assertEqual(sealed.status_code, 200, sealed.data)
        self.assertEqual(refused.status_code, 409, getattr(refused, "data", None))
        return refused

    def test_the_document_delete_reads_the_seal_and_is_refused(self):
        self.assertEqual(self._race(f"/api/documents/{self.extra.pk}/").data["detail"], HELD_DOCUMENT)
        self.assert_sealed_bytes_intact()

    def test_the_ancestor_folder_delete_reads_the_seal_and_is_refused(self):
        self.assertEqual(self._race(f"/api/folders/{self.shelf.pk}/").data["detail"], HELD_FOLDER)
        self.assert_sealed_bytes_intact()


class MoveIntoADeleteTests(TwoConnectionBase):
    """Sealed evidence moved into a folder whose delete is under way: one of the two waits, and the evidence stays."""

    def setUp(self):
        super().setUp()
        self.seal_with_the_document_elsewhere()
        self.move_url = f"/api/documents/{self.extra.pk}/move/"

    def test_a_move_into_a_folder_whose_delete_holds_it_waits_and_finds_it_gone(self):
        hold = self.hold("delete")
        with held_before(Folder, "delete", hold):
            delete = self.call("delete", "delete", f"/api/folders/{self.shelf.pk}/")
            self.assertTrue(hold.reached.wait(WAIT), "the delete never reached its cascade")
            move = self.call("move", "post", self.move_url, {"folder": self.inner.pk})
            waited = self.waits_for_a_lock(move)
            hold.release()
            deleted, moved = delete.outcome(), move.outcome()
        self.assertTrue(waited, "the move went ahead while the delete held its destination")
        self.assertEqual(deleted.status_code, 204, getattr(deleted, "data", None))
        self.assertEqual(moved.status_code, 400, moved.data)
        self.assertEqual(moved.data, {"folder": "That folder was not found."})
        self.assertEqual(Document.objects.get(pk=self.extra.pk).folder_id, self.elsewhere.pk)
        self.assert_sealed_bytes_intact()

    def test_a_folder_delete_waits_for_a_move_holding_its_folder_then_sees_the_evidence_and_is_refused(self):
        hold = self.hold("move")
        with held_before(Document, "save", hold):
            move = self.call("move", "post", self.move_url, {"folder": self.inner.pk})
            self.assertTrue(hold.reached.wait(WAIT), "the move never reached its save")
            delete = self.call("delete", "delete", f"/api/folders/{self.shelf.pk}/")
            waited = self.waits_for_a_lock(delete)
            hold.release()
            moved, refused = move.outcome(), delete.outcome()
        self.assertTrue(waited, "the delete went ahead while the move held the folder")
        self.assertEqual(moved.status_code, 200, moved.data)
        self.assertEqual(refused.status_code, 409, getattr(refused, "data", None))
        self.assertEqual(refused.data["detail"], HELD_FOLDER)
        self.assertEqual(Document.objects.get(pk=self.extra.pk).folder_id, self.inner.pk)
        self.assert_sealed_bytes_intact()


class FolderMovedIntoADeleteTests(TwoConnectionBase):
    """The same with a folder holding the sealed evidence moved under the folder being deleted."""

    def setUp(self):
        super().setUp()
        self.seal_with_the_document_elsewhere()
        self.carton = self.elsewhere
        self.carton_url = f"/api/folders/{self.carton.pk}/"

    def test_a_folder_moved_into_a_folder_whose_delete_holds_it_waits_and_finds_it_gone(self):
        hold = self.hold("delete")
        with held_before(Folder, "delete", hold):
            delete = self.call("delete", "delete", f"/api/folders/{self.shelf.pk}/")
            self.assertTrue(hold.reached.wait(WAIT), "the delete never reached its cascade")
            move = self.call("move", "patch", self.carton_url, {"parent": self.inner.pk})
            waited = self.waits_for_a_lock(move)
            hold.release()
            deleted, moved = delete.outcome(), move.outcome()
        self.assertTrue(waited, "the move went ahead while the delete held its destination")
        self.assertEqual(deleted.status_code, 204, getattr(deleted, "data", None))
        self.assertEqual(moved.status_code, 400, moved.data)
        self.assertIn("parent", moved.data)
        self.assertIsNone(Folder.objects.get(pk=self.carton.pk).parent_id)
        self.assert_sealed_bytes_intact()

    def test_a_folder_delete_waits_for_a_folder_move_into_it_then_sees_the_evidence_and_is_refused(self):
        hold = self.hold("move")
        with held_before(Folder, "save", hold):
            move = self.call("move", "patch", self.carton_url, {"parent": self.inner.pk})
            self.assertTrue(hold.reached.wait(WAIT), "the move never reached its save")
            delete = self.call("delete", "delete", f"/api/folders/{self.shelf.pk}/")
            waited = self.waits_for_a_lock(delete)
            hold.release()
            moved, refused = move.outcome(), delete.outcome()
        self.assertTrue(waited, "the delete went ahead while the move held the folder")
        self.assertEqual(moved.status_code, 200, moved.data)
        self.assertEqual(refused.status_code, 409, getattr(refused, "data", None))
        self.assertEqual(refused.data["detail"], HELD_FOLDER)
        self.assertEqual(Folder.objects.get(pk=self.carton.pk).parent_id, self.inner.pk)
        self.assert_sealed_bytes_intact()


class ReferrerFirstTests(TwoConnectionBase):
    """Code that holds a row pointing at a document and then the document (in Pro: an approval decision, an accepted
    evidence request) against a delete of it. The delete holds such rows before the document, as its cascade writes
    them, so it waits for that code instead of holding the document while that code waits for it."""

    def _hold_link_then_document(self, hold):
        with transaction.atomic():
            ControlEvidence.objects.select_for_update().get(document=self.extra)
            hold()
            Document.objects.select_for_update().get(pk=self.extra.pk)
        return "held both"

    def _race(self, path):
        hold = self.hold("holder")
        holder = Work("holder", tenancy.default_workspace(), lambda: self._hold_link_then_document(hold))
        self._calls.append(holder)
        holder.start()
        self.assertTrue(hold.reached.wait(WAIT), "the holder never took the link")
        delete = self.call("delete", "delete", path)
        waited = self.waits_for_a_lock(delete)
        hold.release()
        held, deleted = holder.outcome(), delete.outcome()
        self.assertTrue(waited, "the delete went ahead while the link was held")
        self.assertEqual(held, "held both")
        self.assertEqual(deleted.status_code, 204, getattr(deleted, "data", None))
        self.assertFalse(Document.objects.filter(pk=self.extra.pk).exists())

    def test_a_document_delete_waits_for_the_holder_and_then_goes_ahead(self):
        self._race(f"/api/documents/{self.extra.pk}/")

    def test_a_folder_delete_waits_for_the_holder_and_then_goes_ahead(self):
        self._race(f"/api/folders/{self.shelf.pk}/")


class ConcurrentFolderMovesTests(TwoConnectionBase):
    """Two moves that close a loop only between them: X under Y while Z goes under W, with Y below Z and W below X. Each
    holds its destination's whole chain, so they share folders, the second waits, and then sees the loop."""

    def setUp(self):
        super().setUp()
        top = Folder.objects.create(name="Top")
        self.z = Folder.objects.create(name="Z", parent=top)
        self.y = Folder.objects.create(name="Y", parent=self.z)
        self.x = Folder.objects.create(name="X", parent=top)
        self.w = Folder.objects.create(name="W", parent=self.x)
        self.top = top

    def test_the_second_move_waits_and_is_refused(self):
        hold = self.hold("first")
        with held_before(Folder, "save", hold):
            first = self.call("first", "patch", f"/api/folders/{self.x.pk}/", {"parent": self.y.pk})
            self.assertTrue(hold.reached.wait(WAIT), "the first move never reached its save")
            second = self.call("second", "patch", f"/api/folders/{self.z.pk}/", {"parent": self.w.pk})
            waited = self.waits_for_a_lock(second)
            hold.release()
            moved, refused = first.outcome(), second.outcome()
        self.assertTrue(waited, "the second move went ahead while the first held the chain")
        self.assertEqual(moved.status_code, 200, moved.data)
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual([str(m) for m in refused.data["parent"]],
                         ["A folder cannot be moved inside itself or one of its subfolders."])
        self.assertEqual(Folder.objects.get(pk=self.x.pk).parent_id, self.y.pk)
        self.assertEqual(Folder.objects.get(pk=self.z.pk).parent_id, self.top.pk)
        for folder in Folder.objects.all():
            folder.ancestors()  # raises on a loop


class AdminDeleteAgainstSealTests(TwoConnectionBase):
    """The Django admin's delete, paused after its confirmation check found nothing sealed, while a seal commits on
    another connection: the delete takes the seal's locks, reads the package sealed, and is refused."""

    def test_the_admin_delete_is_refused_and_the_seal_keeps_its_bytes(self):
        from django.contrib.admin.models import DELETION, LogEntry
        from django.test import Client

        from audit.models import AuditLog
        from documents.admin import DocumentAdmin

        admin = make_user("ada", make_roles()["Administrator"], superuser=True)
        path = f"/admin/documents/document/{self.extra.pk}/delete/"

        def admin_delete():
            page = Client()
            page.force_login(admin)
            return page.post(path, {"post": "yes"})

        hold = self.hold("admin")
        with held_before(DocumentAdmin, "log_deletions", hold):
            delete = Work("admin", tenancy.default_workspace(), admin_delete)
            self._calls.append(delete)
            delete.start()
            self.assertTrue(hold.reached.wait(WAIT), "the admin delete never passed its confirmation check")
            sealed = self.call("seal", "post", self.seal_url, {"assertion": ASSERTION}).outcome()
            hold.release()
            refused = delete.outcome()
        self.assertEqual(sealed.status_code, 200, sealed.data)
        # Phase B (B-K2): an admin page with the reason as a message, not a bare 403.
        self.assertContains(refused, DocumentAdmin.refused, status_code=409)
        self.assertFalse(AuditLog.objects.filter(action="delete", object_type__startswith="admin:").exists())
        self.assertFalse(LogEntry.objects.filter(action_flag=DELETION).exists())
        self.assert_sealed_bytes_intact()
