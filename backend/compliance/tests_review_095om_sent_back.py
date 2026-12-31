"""0.9.5om review, phase B gap fixes: framework and responsibility edits write only what the request changes.

Both saved the whole row as the request had read it, so a change another person committed in between was written
back to what it had been."""
from unittest import mock

from compliance import responsibility_views, views as compliance_views
from compliance.models import Framework, Responsibility
from testutils import APITestBase


def committed_after_the_read(viewset, model, pk, **fields):
    original = viewset.perform_update

    def late(view, serializer):
        model.objects.filter(pk=pk).update(**fields)
        return original(view, serializer)

    return mock.patch.object(viewset, "perform_update", late)


class FrameworkEditTests(APITestBase):
    def test_a_rename_keeps_a_description_set_meanwhile(self):
        framework = self.tree.framework
        with committed_after_the_read(compliance_views.FrameworkViewSet, Framework, framework.pk,
                                      description="Our own reading of it."):
            response = self.client_for(self.manager).patch(f"/api/frameworks/{framework.key}/",
                                                           {"name": "Test Framework (internal)"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        framework.refresh_from_db()
        self.assertEqual((framework.name, framework.description),
                         ("Test Framework (internal)", "Our own reading of it."))


class ResponsibilityEditTests(APITestBase):
    def test_a_note_keeps_a_role_set_meanwhile(self):
        row = Responsibility.objects.create(control=self.tree.c1, user=self.owner, role="responsible", note="")
        with committed_after_the_read(responsibility_views.ResponsibilityViewSet, Responsibility, row.pk,
                                      role="consulted"):
            response = self.client_for(self.manager).patch(f"/api/responsibilities/{row.pk}/",
                                                           {"note": "Runs the review"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        row.refresh_from_db()
        self.assertEqual((row.note, row.role), ("Runs the review", "consulted"))
