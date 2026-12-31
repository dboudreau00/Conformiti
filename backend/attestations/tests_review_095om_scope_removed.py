"""Phase B round 2 (B-K2): a framework, category or control removed while a package write that names it commits (a
control set switched off at the same moment) fails the foreign key at commit. That is a 409 and nothing is saved, not
a 500 with a half-written package left behind. One connection: the row is removed after the request's checks, just
before its write, with a raw delete that skips the cascade as another transaction's delete would be invisible to it."""
import shutil
import tempfile
from contextlib import contextmanager
from unittest import mock

from django.core.cache import cache
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from accounts import tenancy
from compliance.models import Control, ControlCategory
from testutils import Tree, make_roles, make_user

from . import rollforward
from . import views as package_views
from .models import EvidencePackage, PackageControl
from .serializers import EvidencePackageSerializer
from .tests import ASSERTION

REMOVED = "A framework, category or control it names was removed meanwhile. Reload and try again."


def gone(model, pk):
    """Delete the row only, as another transaction's committed delete looks from here."""
    model.objects.filter(pk=pk)._raw_delete(model.objects.db)


@contextmanager
def removed_before(target, name, model, pk):
    original = getattr(target, name)
    done = []

    def wrapper(*args, **kwargs):
        if not done:
            done.append(True)
            gone(model, pk)
        return original(*args, **kwargs)

    with mock.patch.object(target, name, wrapper):
        yield


class ScopeRemovedTests(TransactionTestCase):
    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp(prefix="conformiti-test-media-")
        self.addCleanup(shutil.rmtree, media, True)
        overridden = override_settings(MEDIA_ROOT=media, AUTH_TRANSPORT="header")
        overridden.enable()
        self.addCleanup(overridden.disable)
        cache.clear()
        scope = tenancy.scoped(tenancy.default_workspace())
        scope.__enter__()
        self.addCleanup(scope.__exit__, None, None, None)
        self.manager = make_user("mia", make_roles()["Compliance Manager"])
        self.tree = Tree()
        self.empty = ControlCategory.objects.create(framework=self.tree.framework, key="EM", name="Empty", order=9)
        self.c = APIClient()
        self.c.force_authenticate(self.manager)

    def assert_removed(self, r):
        self.assertEqual(r.status_code, 409, getattr(r, "data", None))
        self.assertEqual(str(r.data["detail"]), REMOVED)

    def test_creating_a_package_whose_category_is_removed_meanwhile(self):
        with removed_before(EvidencePackageSerializer, "create", ControlCategory, self.empty.pk):
            r = self.c.post("/api/evidence-packages/", {
                "name": "FY27", "framework": self.tree.framework.pk, "scope": [self.empty.pk]}, format="json")
        self.assert_removed(r)
        self.assertFalse(EvidencePackage.objects.filter(name="FY27").exists())

    def test_changing_the_scope_to_a_category_removed_meanwhile(self):
        package = EvidencePackage.objects.create(name="FY27", framework=self.tree.framework, created_by=self.manager)
        with removed_before(EvidencePackageSerializer, "update", ControlCategory, self.empty.pk):
            r = self.c.patch(f"/api/evidence-packages/{package.pk}/", {"scope": [self.empty.pk], "name": "FY27b"},
                             format="json")
        self.assert_removed(r)
        package.refresh_from_db()
        self.assertEqual((package.name, package.scope.count()), ("FY27", 0))

    def test_rolling_forward_a_package_whose_category_is_removed_meanwhile(self):
        prior = EvidencePackage.objects.create(name="FY26", framework=self.tree.framework, created_by=self.manager)
        prior.scope.set([self.empty])
        added = self.c.post(f"/api/evidence-packages/{prior.pk}/add_controls/", {"controls": [self.tree.c1.pk]},
                            format="json")
        self.assertEqual(added.status_code, 201, added.data)
        sealed = self.c.post(f"/api/evidence-packages/{prior.pk}/seal/", {"assertion": ASSERTION}, format="json")
        self.assertEqual(sealed.status_code, 200, sealed.data)
        with removed_before(rollforward, "snapshot_control", ControlCategory, self.empty.pk):
            r = self.c.post(f"/api/evidence-packages/{prior.pk}/roll_forward/", {}, format="json")
        self.assert_removed(r)
        self.assertEqual(EvidencePackage.objects.count(), 1)

    def test_adding_a_control_removed_meanwhile(self):
        package = EvidencePackage.objects.create(name="FY27", framework=self.tree.framework, created_by=self.manager)
        spare = Control.objects.create(category=self.empty, control_id="EM1.1", title="Spare control")
        with removed_before(package_views, "snapshot_control", Control, spare.pk):
            r = self.c.post(f"/api/evidence-packages/{package.pk}/add_controls/", {"controls": [spare.pk]},
                            format="json")
        self.assert_removed(r)
        self.assertFalse(PackageControl.objects.filter(package=package).exists())

    def test_packages_are_written_as_before(self):
        r = self.c.post("/api/evidence-packages/", {
            "name": "FY27", "framework": self.tree.framework.pk, "scope": [self.empty.pk]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(list(EvidencePackage.objects.get(name="FY27").scope.all()), [self.empty])
