"""0.9.5om review, phase B gap fixes: on the user and role edits, a value sent back as it was read is no change.

Both edits lock and re-read their row before saving, and handed that fresh row to save_changed, which then compared
the request with the fresh row: a field a form sent back unchanged looked like a change and overwrote what another
edit had committed meanwhile. What the request changes is now judged against the copy it read, before the fresh row
is swapped in."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts import views as account_views
from accounts.models import Role
from testutils import make_roles, make_user

User = get_user_model()


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def committed_after_the_read(viewset, model, pk, **fields):
    """``viewset.perform_update`` as if another edit committed ``fields`` after this request read the row."""
    original = viewset.perform_update

    def late(view, serializer):
        model.objects.filter(pk=pk).update(**fields)
        return original(view, serializer)

    return mock.patch.object(viewset, "perform_update", late)


class UserSentBackTests(TestCase):
    def setUp(self):
        self.roles = make_roles()
        self.admin = make_user("admin", self.roles["Administrator"])
        self.target = make_user("target", self.roles["Viewer"], job_title="Analyst")

    def test_a_job_title_sent_back_does_not_undo_one_set_meanwhile(self):
        with committed_after_the_read(account_views.UserViewSet, User, self.target.pk, job_title="Lead analyst"):
            response = client_for(self.admin).patch(
                f"/api/users/{self.target.pk}/", {"first_name": "Tess", "job_title": "Analyst"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.target.refresh_from_db()
        self.assertEqual((self.target.first_name, self.target.job_title), ("Tess", "Lead analyst"))

    def test_a_role_sent_back_does_not_undo_a_demotion_made_meanwhile(self):
        editor = make_user("editor", self.roles["Compliance Manager"])
        with committed_after_the_read(account_views.UserViewSet, User, editor.pk, role=self.roles["Viewer"]):
            response = client_for(self.admin).patch(
                f"/api/users/{editor.pk}/", {"role": self.roles["Compliance Manager"].pk, "job_title": "Lead"},
                format="json")
        self.assertEqual(response.status_code, 200, response.content)
        editor.refresh_from_db()
        self.assertEqual((editor.job_title, editor.role.name), ("Lead", "Viewer"))

    def test_a_password_is_still_set_with_everything_else_sent_back(self):
        response = client_for(self.admin).patch(
            f"/api/users/{self.target.pk}/", {"job_title": "Analyst", "password": "Another-Horse-Battery-7"},
            format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password("Another-Horse-Battery-7"))

    def test_the_last_administrator_is_still_kept_when_the_role_is_sent_back(self):
        """Deactivating the workspace's only administrator is refused, with or without its unchanged role in the
        request. The actor works across workspaces, so it is not one of this workspace's administrators."""
        platform = make_user("root", superuser=True)
        User.objects.filter(pk=platform.pk).update(workspace=None)
        platform.refresh_from_db()
        for body in ({"is_active": False}, {"is_active": False, "role": self.roles["Administrator"].pk}):
            with self.subTest(body=body):
                response = client_for(platform).patch(f"/api/users/{self.admin.pk}/", body, format="json")
                self.assertEqual(response.status_code, 403, response.content)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)


class RoleSentBackTests(TestCase):
    def setUp(self):
        self.roles = make_roles()
        self.admin = make_user("admin", self.roles["Administrator"])

    def test_a_description_sent_back_does_not_undo_one_set_meanwhile(self):
        role = Role.objects.create(name="Reviewers", description="Quarterly")
        with committed_after_the_read(account_views.RoleViewSet, Role, role.pk, description="Monthly"):
            response = client_for(self.admin).patch(
                f"/api/roles/{role.pk}/", {"name": "Access reviewers", "description": "Quarterly"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        role.refresh_from_db()
        self.assertEqual((role.name, role.description), ("Access reviewers", "Monthly"))

    def test_a_capability_sent_back_does_not_undo_one_removed_meanwhile(self):
        role = Role.objects.create(name="Reviewers", can_view_all=True)
        with committed_after_the_read(account_views.RoleViewSet, Role, role.pk, can_view_all=False):
            response = client_for(self.admin).patch(
                f"/api/roles/{role.pk}/", {"description": "Quarterly", "can_view_all": True}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        role.refresh_from_db()
        self.assertEqual((role.description, role.can_view_all), ("Quarterly", False))
