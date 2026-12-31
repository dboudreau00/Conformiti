"""Phase B review (B-K2) of the 0.9.5om round. An edit writes only the fields it sets: a full save of the copy read at
the start of the request wrote every other column back as it stood then, undoing what another writer committed in
between. Each test commits that other write between the request's read and its save, on the one connection.

Also: a folder move checks the depth ceiling again once it holds its locks, as it already checked for a loop."""
from contextlib import contextmanager
from unittest import mock

from django.core.files.base import ContentFile
from django.utils import timezone

from attestations import locking
from testutils import APITestBase, make_doc

from .models import MAX_FOLDER_DEPTH, Document, Folder, FormTemplate
from .views import DocumentViewSet, FolderPermissionViewSet, FolderViewSet, FormTemplateViewSet

NESTED = f"Folders can be nested at most {MAX_FOLDER_DEPTH} levels deep."


@contextmanager
def committed_after_read(viewset, then):
    """Run ``then(instance)`` once, just after the view has read the row it is about to save."""
    original = viewset.get_object
    done = []

    def wrapper(view_self):
        instance = original(view_self)
        if not done:
            done.append(True)
            then(instance)
        return instance

    with mock.patch.object(viewset, "get_object", wrapper):
        yield


class DocumentEditTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.c = self.client_for(self.manager)
        self.doc = make_doc(self.tree.ctrl1, self.owner, name="Access policy", content=b"version one")

    def patch(self, body):
        return self.c.patch(f"/api/documents/{self.doc.pk}/", body, format="json")

    def test_an_edit_keeps_a_new_version_uploaded_meanwhile(self):
        def new_version(doc):
            # As new_version commits it: the next number and the new file on the row.
            Document.objects.filter(pk=doc.pk).update(version=2, file="documents/new-file.txt")

        with committed_after_read(DocumentViewSet, new_version):
            r = self.patch({"description": "Edited"})
        self.assertEqual(r.status_code, 200, r.data)
        row = Document.objects.get(pk=self.doc.pk)
        self.assertEqual((row.version, row.file.name, row.description), (2, "documents/new-file.txt", "Edited"))

    def test_an_edit_keeps_a_quarantine_recorded_meanwhile(self):
        def quarantine(doc):
            Document.objects.filter(pk=doc.pk).update(
                scan_status=Document.Scan.INFECTED, scan_signature="Eicar-Test-Signature",
                quarantined_at=timezone.now())

        with committed_after_read(DocumentViewSet, quarantine):
            r = self.patch({"name": "Access policy v2"})
        self.assertEqual(r.status_code, 200, r.data)
        row = Document.objects.get(pk=self.doc.pk)
        self.assertIsNotNone(row.quarantined_at)
        self.assertEqual((row.scan_status, row.name), (Document.Scan.INFECTED, "Access policy v2"))
        self.assertEqual(self.c.get(f"/api/documents/{self.doc.pk}/download/").status_code, 403)

    def test_an_edit_still_stamps_the_row(self):
        before = Document.objects.get(pk=self.doc.pk).updated_at
        r = self.patch({"description": "Edited"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertGreater(Document.objects.get(pk=self.doc.pk).updated_at, before)


class FolderRenameTests(APITestBase):
    def test_a_rename_does_not_put_back_a_parent_moved_meanwhile(self):
        """A sits under X. Meanwhile A goes to the top and X under A, two valid moves. A rename of A that saved the parent
        it read put A back under X: a loop no check saw, which every access check below it then refuses."""
        x = Folder.objects.create(name="X")
        a = Folder.objects.create(name="A", parent=x)

        def two_moves(folder):
            Folder.objects.filter(pk=a.pk).update(parent=None)
            Folder.objects.filter(pk=x.pk).update(parent=a)

        with committed_after_read(FolderViewSet, two_moves):
            r = self.client_for(self.manager).patch(f"/api/folders/{a.pk}/", {"name": "A renamed"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        a.refresh_from_db()
        self.assertEqual((a.name, a.parent_id), ("A renamed", None))
        for folder in Folder.objects.all():
            folder.ancestors()  # raises on a loop


class FormTemplateEditTests(APITestBase):
    def test_a_rename_keeps_a_quarantine_recorded_meanwhile(self):
        template = FormTemplate(name="Visitor log")
        template.file.save("visitor-log.txt", ContentFile(b"log"), save=False)
        template.save()

        def quarantine(row):
            FormTemplate.objects.filter(pk=row.pk).update(scan_status="infected", quarantined_at=timezone.now())

        c = self.client_for(self.manager)
        with committed_after_read(FormTemplateViewSet, quarantine):
            r = c.patch(f"/api/form-templates/{template.pk}/", {"name": "Visitors"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNotNone(FormTemplate.objects.get(pk=template.pk).quarantined_at)
        self.assertEqual(c.get(f"/api/form-templates/{template.pk}/download/").status_code, 403)


@contextmanager
def before_first_call(target, name, then):
    original = getattr(target, name)
    done = []

    def wrapper(*args, **kwargs):
        if not done:
            done.append(True)
            then()
        return original(*args, **kwargs)

    with mock.patch.object(target, name, wrapper):
        yield


class MoveDepthUnderLocksTests(APITestBase):
    """F is moved under a destination near the ceiling; meanwhile a branch is moved under F. Each move is within the
    ceiling alone, and the serializer passed F's when F was shallow. Together they pass it, so the second to take the
    locks must read the tree again and refuse."""

    def chain(self, name, length, parent=None):
        """``length`` folders, each under the one before; returns them top first."""
        made = []
        for i in range(length):
            parent = Folder.objects.create(name=f"{name}{i}", parent=parent)
            made.append(parent)
        return made

    def move(self, folder, parent):
        return self.client_for(self.manager).patch(f"/api/folders/{folder.pk}/", {"parent": parent.pk},
                                                   format="json")

    def test_a_branch_moved_under_the_folder_meanwhile_is_counted(self):
        deep = self.chain("D", MAX_FOLDER_DEPTH - 4)      # the destination is the last: 27 folders above it
        f = Folder.objects.create(name="F")
        g = Folder.objects.create(name="G", parent=f)
        branch = self.chain("B", 4)                         # 4 levels, moved under G

        def branch_under_g():
            r = self.move(branch[0], g)
            self.assertEqual(r.status_code, 200, r.data)

        with before_first_call(locking, "hold_folders", branch_under_g):
            r = self.move(f, deep[-1])
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual([str(m) for m in r.data["parent"]], [NESTED])
        self.assertIsNone(Folder.objects.get(pk=f.pk).parent_id)
        for folder in Folder.objects.all():
            folder.ancestors()  # raises past the ceiling

    def test_a_move_within_the_ceiling_still_goes_through(self):
        deep = self.chain("D", MAX_FOLDER_DEPTH - 4)
        f = Folder.objects.create(name="F")
        Folder.objects.create(name="G", parent=f)
        r = self.move(f, deep[-1])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Folder.objects.get(pk=f.pk).parent_id, deep[-1].pk)


class FixRoundTests(APITestBase):
    """Phase B fix round (B-K2): a value sent as it was read is no change, a row deleted meanwhile is a 404, and the
    review clock is computed from the row as it stands."""

    def setUp(self):
        super().setUp()
        self.c = self.client_for(self.manager)
        self.doc = make_doc(self.tree.ctrl1, self.owner, name="Access policy", content=b"version one")

    def test_an_edit_of_a_document_deleted_meanwhile_is_a_404_and_does_not_bring_it_back(self):
        def deleted(doc):
            Document.objects.filter(pk=doc.pk).delete()

        with committed_after_read(DocumentViewSet, deleted):
            r = self.c.patch(f"/api/documents/{self.doc.pk}/", {"description": "Edited"}, format="json")
        self.assertEqual(r.status_code, 404, getattr(r, "data", None))
        self.assertFalse(Document.objects.filter(pk=self.doc.pk).exists())

    def test_a_document_sent_back_with_the_folder_it_read_stays_where_it_was_moved(self):
        elsewhere = Folder.objects.create(name="Elsewhere")

        def moved(doc):
            Document.objects.filter(pk=doc.pk).update(folder=elsewhere)

        with committed_after_read(DocumentViewSet, moved):
            r = self.c.patch(f"/api/documents/{self.doc.pk}/", {"folder": self.tree.ctrl1.pk, "description": "Edited"},
                             format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = Document.objects.get(pk=self.doc.pk)
        self.assertEqual((row.folder_id, row.description), (elsewhere.pk, "Edited"))

    def test_a_folder_sent_back_with_the_parent_it_read_does_not_close_a_loop(self):
        """The two moves land after the request's checks, just before its save."""
        from .serializers import FolderSerializer

        x = Folder.objects.create(name="X")
        a = Folder.objects.create(name="A", parent=x)
        original = FolderSerializer.update

        def two_moves_then_save(serializer, instance, validated_data):
            Folder.objects.filter(pk=a.pk).update(parent=None)
            Folder.objects.filter(pk=x.pk).update(parent=a)
            return original(serializer, instance, validated_data)

        with mock.patch.object(FolderSerializer, "update", two_moves_then_save):
            r = self.c.patch(f"/api/folders/{a.pk}/", {"name": "A renamed", "parent": x.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        a.refresh_from_db()
        self.assertEqual((a.name, a.parent_id), ("A renamed", None))
        for folder in Folder.objects.all():
            folder.ancestors()  # raises on a loop

    def test_an_owner_sent_back_as_it_was_read_does_not_undo_a_new_owner(self):
        from testutils import grant

        from .models import EDIT

        shelf = Folder.objects.create(name="Shelf", owner=self.viewer)
        grant(shelf, user=self.owner, level=EDIT)

        def new_owner(folder):
            Folder.objects.filter(pk=shelf.pk).update(owner=self.manager)

        with committed_after_read(FolderViewSet, new_owner):
            r = self.client_for(self.owner).patch(f"/api/folders/{shelf.pk}/",
                                                  {"name": "Shelf A", "owner": self.viewer.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        shelf.refresh_from_db()
        self.assertEqual((shelf.name, shelf.owner_id), ("Shelf A", self.manager.pk))

    def test_the_review_date_counts_a_cadence_set_meanwhile(self):
        def monthly(doc):
            Document.objects.filter(pk=doc.pk).update(review_cadence="monthly")

        with committed_after_read(DocumentViewSet, monthly):
            r = self.c.patch(f"/api/documents/{self.doc.pk}/", {"last_reviewed": "2026-06-01"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = Document.objects.get(pk=self.doc.pk)
        self.assertEqual((row.review_cadence, str(row.next_review_date)), ("monthly", "2026-07-01"))
        self.assertEqual(r.data["next_review_date"], "2026-07-01")

    def test_an_edit_whose_receiver_swallowed_a_database_error_is_a_409_not_a_success(self):
        """Guard for this round's savepoint in save_changed: it must not roll back with no error."""
        from django.db import IntegrityError
        from django.db.models.signals import post_save

        bystander = make_doc(Folder.objects.create(name="Aside"), self.owner, name="Bystander")

        def receiver(**_kwargs):
            try:
                Document.objects.filter(pk=bystander.pk).update(name=None)
            except IntegrityError:
                pass

        post_save.connect(receiver, sender=Document, dispatch_uid="k2_swallow", weak=False)
        self.addCleanup(post_save.disconnect, sender=Document, dispatch_uid="k2_swallow")
        r = self.c.patch(f"/api/documents/{self.doc.pk}/", {"description": "Edited"}, format="json")
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(Document.objects.get(pk=self.doc.pk).description, "")


class FolderPermissionEditTests(APITestBase):
    """Phase B final gaps (B-K2): a grant edit saves only what it changes; when it changes who the grant is to, it
    writes both the role and the person as it chose them, so a grant never holds both."""

    def setUp(self):
        super().setUp()
        from testutils import grant

        self.c = self.client_for(self.manager)
        self.shelf = Folder.objects.create(name="Shelf")
        self.other = Folder.objects.create(name="Other")
        self.grant = grant(self.shelf, user=self.viewer)

    def test_a_level_edit_keeps_a_folder_set_meanwhile(self):
        from .models import FolderPermission

        def moved(row):
            FolderPermission.objects.filter(pk=row.pk).update(folder=self.other)

        with committed_after_read(FolderPermissionViewSet, moved):
            r = self.c.patch(f"/api/folder-permissions/{self.grant.pk}/", {"access_level": "edit"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = FolderPermission.objects.get(pk=self.grant.pk)
        self.assertEqual((row.folder_id, row.access_level), (self.other.pk, "edit"))

    def test_a_new_person_meets_a_role_set_meanwhile_and_the_grant_holds_one_of_them(self):
        from .models import FolderPermission

        def to_a_role(row):
            FolderPermission.objects.filter(pk=row.pk).update(user=None, role=self.roles["Viewer"])

        with committed_after_read(FolderPermissionViewSet, to_a_role):
            r = self.c.patch(f"/api/folder-permissions/{self.grant.pk}/", {"user": self.owner.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = FolderPermission.objects.get(pk=self.grant.pk)
        self.assertEqual((row.user_id, row.role_id), (self.owner.pk, None))
