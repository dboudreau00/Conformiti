"""0.9.5om review, R1 in remove_demo_data: a sample document that an audit package of the organisation's own sealed or
withdrew stays, with every pin of that package; the demo's own package goes first, and what only it pinned goes too.
A package is the demo's only when a demo account made it or it carries everything the seeder wrote on it."""
import os
import tempfile
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.management.commands.bootstrap_demo import DEMO_PACKAGE_NAME, SEEDED_OBJECT_TYPE
from attestations import locking
from attestations.models import EvidencePackage, PackageEvidence
from audit.models import AuditLog
from compliance.models import ControlEvidence
from documents.models import Document, Folder
from testutils import make_doc, make_user

ASSERTION = ("Management asserts that the controls described in this package operated throughout the period "
             "stated, and that the evidence attached is complete.")
KEPT = "Sample documents kept, as evidence in a sealed or withdrawn audit package of your own: "
WOULD_KEEP = "Sample documents that would be kept, as evidence in a sealed or withdrawn audit package of your own: "
PACKAGE_KEPT = f'Evidence packages named "{DEMO_PACKAGE_NAME}" kept, as nothing shows the demo made them: '
PACKAGE_WOULD_KEEP = (f'Evidence packages named "{DEMO_PACKAGE_NAME}" that would be kept, as nothing shows the demo '
                      f'made them: ')


class DemoBase(TestCase):
    """The demo seeded as the entrypoint seeds it, and an administrator of the organisation's own, as in tests_demo.py.
    A base of its own: one that defines tests would run them all again under each class here."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"DEMO_PASSWORD": "DemoPass123!"})
        env.start()
        self.addCleanup(env.stop)
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        media_root = override_settings(MEDIA_ROOT=media.name)
        media_root.enable()
        self.addCleanup(media_root.disable)
        call_command("seed_frameworks", "--with-folders", verbosity=0, stdout=StringIO())
        call_command("bootstrap_demo", stdout=StringIO())
        # remove_demo_data refuses to leave the workspace without an administrator of its own.
        self.boss = make_user("realadmin", superuser=True)

    @staticmethod
    def remove(*args):
        out = StringIO()
        call_command("remove_demo_data", *args, stdout=out)
        return out.getvalue()


class OwnPackageOverSampleTests(DemoBase):
    """A real administrator packages a control whose evidence is a sample document."""

    def setUp(self):
        super().setUp()
        self.client_ = APIClient()
        self.client_.force_authenticate(self.boss)
        link = ControlEvidence.objects.select_related("control__category__framework").order_by("pk").first()
        self.control = link.control
        self.package = EvidencePackage.objects.create(
            name="Our own fieldwork", framework=self.control.category.framework, created_by=self.boss,
            created_by_name="Real Admin")
        added = self.client_.post(f"/api/evidence-packages/{self.package.pk}/add_controls/",
                                  {"controls": [self.control.pk]}, format="json")
        self.assertEqual(added.status_code, 201, added.data)
        self.pins = PackageEvidence.objects.filter(package_control__package=self.package)
        self.held = set(self.pins.values_list("document_id", flat=True))
        self.assertTrue(self.held)

    def seal(self):
        r = self.client_.post(f"/api/evidence-packages/{self.package.pk}/seal/", {"assertion": ASSERTION},
                              format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def assert_package_whole(self):
        self.package.refresh_from_db()
        self.assertEqual(self.package.status, EvidencePackage.Status.SEALED)
        self.assertFalse(self.pins.filter(document__isnull=True).exists(), "a sealed pin lost its document")
        verify = self.client_.get(f"/api/evidence-packages/{self.package.pk}/verify/")
        self.assertEqual(verify.status_code, 200, verify.data)
        self.assertTrue(verify.data["ok"], verify.data)

    def test_the_package_keeps_its_evidence_and_the_rest_of_the_demo_goes(self):
        self.seal()
        out = self.remove()
        self.assert_package_whole()
        self.assertEqual(set(Document.objects.values_list("pk", flat=True)), self.held)
        self.assertIn(f"{KEPT}{len(self.held)}", out)
        self.assertFalse(EvidencePackage.objects.filter(name=DEMO_PACKAGE_NAME).exists())

    def test_a_withdrawn_package_keeps_its_evidence_too(self):
        self.seal()
        r = self.client_.post(f"/api/evidence-packages/{self.package.pk}/withdraw/", {"reason": "superseded"},
                              format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.remove()
        self.assertFalse(self.pins.filter(document__isnull=True).exists())
        self.assertEqual(set(Document.objects.values_list("pk", flat=True)), self.held)

    def test_a_draft_holds_nothing_back(self):
        out = self.remove()
        self.assertFalse(Document.objects.exists())
        self.assertNotIn(KEPT, out)

    def test_the_dry_run_names_what_it_would_keep_and_changes_nothing(self):
        self.seal()
        before = Document.objects.count()
        out = self.remove("--dry-run")
        self.assertIn(f"{WOULD_KEEP}{len(self.held)}", out)
        self.assertIn(f"Sample documents that would be deleted: {before - len(self.held)}", out)
        self.assertEqual(Document.objects.count(), before)
        self.assertTrue(EvidencePackage.objects.filter(name=DEMO_PACKAGE_NAME).exists())

    def test_a_package_sealed_after_the_count_still_keeps_its_evidence(self):
        """Sealed between the command's count and its deletes: each delete takes the lock order a seal shares."""
        original = locking.delete_document
        sealed = []

        def seal_first(document):
            if not sealed:
                sealed.append(True)
                self.seal()
            return original(document)

        with mock.patch.object(locking, "delete_document", seal_first):
            self.remove()
        self.assertTrue(sealed)
        self.assert_package_whole()
        self.assertEqual(set(Document.objects.values_list("pk", flat=True)), self.held)


class DemoPackageTests(DemoBase):
    """Which package is the demo's once its accounts are gone. The seeder records none, so only what it wrote on the
    package tells it apart; anything short of that stays and is reported."""

    def delete_demo_accounts(self):
        get_user_model().objects.filter(username__in=["admin", "mia", "owen", "aria", "val"]).delete()
        self.assertTrue(EvidencePackage.objects.filter(name=DEMO_PACKAGE_NAME, created_by__isnull=True).exists())

    def assert_demo_gone(self):
        self.assertFalse(EvidencePackage.objects.filter(name=DEMO_PACKAGE_NAME).exists())
        self.assertFalse(Document.objects.exists())

    def own_package(self, maker, audit_firm):
        """The organisation's own package, named like the demo's: opened by ``maker`` and sealed over a document of its
        own through the API. The maker's account is then deleted, as the demo's may be."""
        folder = (Folder.objects.filter(control__isnull=False, control__evidence_links__isnull=True)
                  .select_related("control__category").order_by("pk").first())
        doc = make_doc(folder, self.boss, name="Our quarterly access review")
        ControlEvidence.objects.create(control=folder.control, document=doc, linked_by=self.boss)
        api = APIClient()
        api.force_authenticate(maker)
        opened = api.post("/api/evidence-packages/", {
            "name": DEMO_PACKAGE_NAME, "framework": folder.control.category.framework_id, "audit_firm": audit_firm,
        }, format="json")
        self.assertEqual(opened.status_code, 201, opened.data)
        pk = opened.data["id"]
        added = api.post(f"/api/evidence-packages/{pk}/add_controls/", {"controls": [folder.control_id]},
                         format="json")
        self.assertEqual(added.status_code, 201, added.data)
        sealed = api.post(f"/api/evidence-packages/{pk}/seal/", {"assertion": ASSERTION}, format="json")
        self.assertEqual(sealed.status_code, 200, sealed.data)
        maker.delete()
        package = EvidencePackage.objects.get(pk=pk)
        self.assertIsNone(package.created_by_id)
        self.assertEqual(list(PackageEvidence.objects.filter(package_control__package=package)
                              .values_list("document_id", flat=True)), [doc.pk])
        return package, doc

    def assert_kept_whole(self, package, doc):
        self.assertTrue(EvidencePackage.objects.filter(pk=package.pk, status=EvidencePackage.Status.SEALED).exists(),
                        "the organisation's own package was deleted")
        self.assertEqual(list(PackageEvidence.objects.filter(package_control__package=package)
                              .values_list("document_id", flat=True)), [doc.pk])
        api = APIClient()
        api.force_authenticate(self.boss)
        verify = api.get(f"/api/evidence-packages/{package.pk}/verify/")
        self.assertEqual(verify.status_code, 200, verify.data)
        self.assertTrue(verify.data["ok"], verify.data)

    def test_a_demo_seeded_before_records_whose_accounts_were_deleted(self):
        """No record and no creator: what the seeder wrote on the package is all that marks it, so this also fails if
        the command's copy of those marks drifts from the seeder."""
        AuditLog.objects.filter(object_type=SEEDED_OBJECT_TYPE).delete()
        self.delete_demo_accounts()
        out = self.remove()
        self.assert_demo_gone()
        self.assertNotIn(PACKAGE_KEPT, out)

    def test_a_recorded_demo_whose_accounts_were_deleted(self):
        self.delete_demo_accounts()
        self.remove()
        self.assert_demo_gone()

    def test_an_ownerless_package_of_the_organisations_own_stays_on_an_older_demo(self):
        """Seeded before the seeder kept records, and every account involved deleted: having no creator is not enough
        to make a package the demo's."""
        AuditLog.objects.filter(object_type=SEEDED_OBJECT_TYPE).delete()
        ours, doc = self.own_package(make_user("rosa", superuser=True, first_name="Rosa", last_name="Real"),
                                     "Harbour and Finch LLP")
        self.delete_demo_accounts()
        out = self.remove()
        self.assert_kept_whole(ours, doc)
        self.assertEqual(list(EvidencePackage.objects.filter(name=DEMO_PACKAGE_NAME).values_list("pk", flat=True)),
                         [ours.pk], "the demo's own package should have gone")
        self.assertEqual(list(Document.objects.values_list("pk", flat=True)), [doc.pk])
        self.assertIn(f"{PACKAGE_KEPT}1", out)

    def test_a_package_made_by_a_real_person_named_like_a_demo_account_stays(self):
        namesake = make_user("mmanager", superuser=True, first_name="Mia", last_name="Manager",
                             email="mia.manager@ourco.test")
        ours, doc = self.own_package(namesake, "Harbour and Finch LLP")
        self.assertEqual(ours.created_by_name, "Mia Manager")
        out = self.remove()
        self.assert_kept_whole(ours, doc)
        self.assertIn(f"{PACKAGE_KEPT}1", out)

    def test_a_roll_forward_of_the_demo_package_by_a_namesake_stays(self):
        """A roll-forward copies the demo's firm and scope note, and may keep its name; the predecessor it names
        tells it apart."""
        demo = EvidencePackage.objects.get(name=DEMO_PACKAGE_NAME)
        namesake = make_user("mmanager", superuser=True, first_name="Mia", last_name="Manager",
                             email="mia.manager@ourco.test")
        api = APIClient()
        api.force_authenticate(namesake)
        rolled = api.post(f"/api/evidence-packages/{demo.pk}/roll_forward/", {"name": DEMO_PACKAGE_NAME},
                          format="json")
        self.assertEqual(rolled.status_code, 201, rolled.data)
        copy = EvidencePackage.objects.get(pk=rolled.data["id"])
        self.assertEqual((copy.name, copy.audit_firm, copy.scope_note, copy.created_by_name),
                         (demo.name, demo.audit_firm, demo.scope_note, "Mia Manager"))
        namesake.delete()
        out = self.remove()
        self.assertTrue(EvidencePackage.objects.filter(pk=copy.pk).exists(), "the roll-forward was deleted")
        self.assertFalse(EvidencePackage.objects.filter(pk=demo.pk).exists())
        self.assertIn(f"{PACKAGE_KEPT}1", out)

    def test_a_package_of_that_name_made_by_someone_else_stays(self):
        theirs = EvidencePackage.objects.create(name=DEMO_PACKAGE_NAME, created_by=None, created_by_name="Rosa Real")
        dry = self.remove("--dry-run")
        self.assertIn(f"{PACKAGE_WOULD_KEEP}1", dry)
        self.assertEqual(EvidencePackage.objects.filter(name=DEMO_PACKAGE_NAME).count(), 2)
        out = self.remove()
        self.assertTrue(EvidencePackage.objects.filter(pk=theirs.pk).exists())
        self.assertEqual(EvidencePackage.objects.filter(name=DEMO_PACKAGE_NAME).count(), 1)
        self.assertIn(f"{PACKAGE_KEPT}1", out)
