"""0.9.5om review, phase B: ``iterator()`` reads only the active workspace's rows.

A tenant queryset takes its workspace condition when it is first derived, or when it is read through ``_fetch_all``,
``count``, ``exists`` or ``aggregate``. ``iterator()`` reads in chunks through none of those, so a queryset built with
nothing active (a class attribute, a helper called from a job) and then read with ``iterator()`` inside a workspace
returned every organisation's rows."""
from django.test import TestCase

from accounts import tenancy
from accounts.models import Workspace
from governance.models import Risk


class IteratorScopingTests(TestCase):
    def setUp(self):
        self.alpha = tenancy.current()
        self.beta = Workspace.objects.create(name="Beta Ltd", slug="beta")
        Risk.objects.create(title="Alpha risk")
        with tenancy.scoped(self.beta):
            Risk.objects.create(title="Beta risk")

    def test_a_queryset_built_with_nothing_active_iterates_in_the_workspace_it_runs_in(self):
        with tenancy.unscoped():
            built = Risk.objects.all()
        with tenancy.scoped(self.beta):
            self.assertEqual([r.title for r in built.iterator()], ["Beta risk"])
        with tenancy.unscoped():
            again = Risk.objects.all()
        with tenancy.scoped(self.alpha):
            self.assertEqual([r.title for r in again.iterator(chunk_size=1)], ["Alpha risk"])

    def test_with_nothing_active_it_still_reads_every_workspace(self):
        """Jobs that walk every organisation read unscoped on purpose."""
        with tenancy.unscoped():
            self.assertEqual(sorted(r.title for r in Risk.objects.all().iterator()), ["Alpha risk", "Beta risk"])

    def test_a_sliced_queryset_built_with_nothing_active_is_refused_not_read_whole(self):
        with tenancy.unscoped():
            built = Risk.objects.all()[:5]
        with tenancy.scoped(self.beta):
            with self.assertRaises(tenancy.UnscopedRead):
                list(built.iterator())
