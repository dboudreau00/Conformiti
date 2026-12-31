"""0.9.5om review, phase B fix round: a bulk write on a tenant queryset touches only the active workspace's rows.

``update()`` reaches the database without deriving a queryset, so one built with nothing active (a class attribute, a
helper called from a job) and run inside a workspace changed every organisation's rows. ``delete()`` and
``bulk_update()`` derive one first and were pinned through it; they are pinned in their own right now, and tested."""
from django.test import TestCase

from accounts import tenancy
from accounts.models import Workspace
from governance.models import Risk


class TenantWriteScopingTests(TestCase):
    def setUp(self):
        self.alpha = tenancy.current()
        self.beta = Workspace.objects.create(name="Beta Ltd", slug="beta")
        self.alpha_risk = Risk.objects.create(title="Alpha risk")
        with tenancy.scoped(self.beta):
            self.beta_risk = Risk.objects.create(title="Beta risk")

    @staticmethod
    def built_unscoped():
        with tenancy.unscoped():
            return Risk.objects.all()

    def titles(self):
        with tenancy.unscoped():
            return dict(Risk.objects.values_list("pk", "title"))

    def test_update_changes_only_the_active_workspaces_rows(self):
        built = self.built_unscoped()
        with tenancy.scoped(self.beta):
            self.assertEqual(built.update(title="Changed"), 1)
        self.assertEqual(self.titles(), {self.alpha_risk.pk: "Alpha risk", self.beta_risk.pk: "Changed"})

    def test_delete_removes_only_the_active_workspaces_rows(self):
        built = self.built_unscoped()
        with tenancy.scoped(self.beta):
            built.delete()
        self.assertEqual(self.titles(), {self.alpha_risk.pk: "Alpha risk"})

    def test_bulk_update_leaves_another_workspaces_rows_alone(self):
        built = self.built_unscoped()
        self.alpha_risk.title = "From Beta"
        self.beta_risk.title = "Beta again"
        with tenancy.scoped(self.beta):
            self.assertEqual(built.bulk_update([self.alpha_risk, self.beta_risk], ["title"]), 1)
        self.assertEqual(self.titles(), {self.alpha_risk.pk: "Alpha risk", self.beta_risk.pk: "Beta again"})

    def test_with_nothing_active_the_writes_still_reach_every_workspace(self):
        """Jobs that walk every organisation write unscoped on purpose."""
        with tenancy.unscoped():
            self.assertEqual(Risk.objects.all().update(title="All"), 2)
        self.assertEqual(set(self.titles().values()), {"All"})

    def test_a_queryset_built_in_a_workspace_still_writes_there(self):
        with tenancy.scoped(self.beta):
            self.assertEqual(Risk.objects.filter(title="Beta risk").update(title="Beta, renamed"), 1)
        self.assertEqual(self.titles()[self.beta_risk.pk], "Beta, renamed")
