"""0.9.5om review, owner decision 19: the Django admin's user and role pages hold to the API's rules for administrators.

Saving a user (the change page), deleting one (the delete page) and the bulk "delete selected" action could take away a
workspace's last active administrator, which the API refuses. They now take the same lock as the API, in the same
order, and ask the same rule (accounts.views.last_administrator_would_go). A refusal is the admin's own error message,
nothing is saved or deleted, and the audit trail records nothing, as for a refused API call. The role pages follow:
unticking "can manage users", making the role an auditor role, or deleting it (one or several) is judged by the API's
role rule (accounts.views.administrator_role_would_go) after the API's locks."""
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import TestCase

from accounts import views as account_views
from accounts.models import Role
from accounts.tests_review_095om_user_locks import admin_form_data
from audit.models import AuditLog
from testutils import make_roles, make_user

User = get_user_model()


def staff_operator(roles):
    """A staff account allowed the admin's user and role pages whose own role manages nobody, so it is not one of the
    workspace's administrators."""
    from django.contrib.auth.models import Permission

    operator = make_user("operator", roles["Viewer"])
    User.objects.filter(pk=operator.pk).update(is_staff=True)
    operator.user_permissions.add(*Permission.objects.filter(
        content_type__app_label="accounts",
        codename__in=["view_user", "change_user", "delete_user", "view_role", "change_role", "delete_role"]))
    return operator


class AdminLastAdministratorTests(TestCase):
    def setUp(self):
        self.roles = make_roles()
        # The workspace's only administrator.
        self.boss = make_user("boss", self.roles["Administrator"])
        self.client.force_login(staff_operator(self.roles))

    def change_url(self, user):
        return f"/admin/accounts/user/{user.pk}/change/"

    def opened(self, user):
        page = self.client.get(self.change_url(user))
        self.assertEqual(page.status_code, 200)
        return admin_form_data(page.context["adminform"].form)

    def nothing_recorded(self):
        self.assertFalse(AuditLog.objects.filter(object_type__startswith="admin:accounts.user").exists())
        self.assertFalse(LogEntry.objects.filter(content_type__model="user").exists())

    def messages_of(self, response):
        return [str(m) for m in get_messages(response.wsgi_request)]

    def test_deactivating_the_last_administrator_is_refused_on_the_change_page(self):
        data = self.opened(self.boss)
        data.pop("is_active")  # the box unticked
        response = self.client.post(self.change_url(self.boss), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(account_views.LAST_ADMINISTRATOR, response.context["adminform"].form.non_field_errors())
        self.boss.refresh_from_db()
        self.assertTrue(self.boss.is_active)
        self.nothing_recorded()

    def test_demoting_the_last_administrator_is_refused_on_the_change_page(self):
        data = self.opened(self.boss)
        data["role"] = str(self.roles["Viewer"].pk)
        response = self.client.post(self.change_url(self.boss), data)
        self.assertEqual(response.status_code, 200)
        self.boss.refresh_from_db()
        self.assertEqual(self.boss.role.name, "Administrator")

    def test_taking_away_superuser_from_the_last_administrator_is_refused(self):
        User.objects.filter(pk=self.boss.pk).update(role=self.roles["Viewer"], is_superuser=True, is_staff=True)
        data = self.opened(self.boss)
        data.pop("is_superuser")
        response = self.client.post(self.change_url(self.boss), data)
        self.assertEqual(response.status_code, 200)
        self.boss.refresh_from_db()
        self.assertTrue(self.boss.is_superuser)

    def test_the_change_page_takes_the_administrator_lock_first(self):
        make_user("second", self.roles["Administrator"])
        data = self.opened(self.boss)
        data.pop("is_active")
        with mock.patch.object(account_views, "lock_administrators",
                               wraps=account_views.lock_administrators) as locked:
            response = self.client.post(self.change_url(self.boss), data)
        self.assertEqual(response.status_code, 302, response.context and response.context["adminform"].form.errors)
        self.assertEqual(locked.call_count, 1)
        self.boss.refresh_from_db()
        self.assertFalse(self.boss.is_active)
        self.assertTrue(AuditLog.objects.filter(object_type="admin:accounts.user", action="update").exists())

    def test_an_edit_that_touches_no_administrator_field_is_saved_without_the_lock(self):
        data = self.opened(self.boss)
        data["job_title"] = "Head of security"
        with mock.patch.object(account_views, "lock_administrators") as locked:
            response = self.client.post(self.change_url(self.boss), data)
        self.assertEqual(response.status_code, 302)
        locked.assert_not_called()
        self.boss.refresh_from_db()
        self.assertEqual(self.boss.job_title, "Head of security")

    def test_deleting_the_last_administrator_is_refused_with_a_message(self):
        response = self.client.post(f"/admin/accounts/user/{self.boss.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], self.change_url(self.boss))
        self.assertIn(f"boss: {account_views.LAST_ADMINISTRATOR_DELETE}", self.messages_of(response))
        self.assertTrue(User.objects.filter(pk=self.boss.pk).exists())
        self.nothing_recorded()

    def test_deleting_an_administrator_when_another_remains_is_done_and_recorded(self):
        second = make_user("second", self.roles["Administrator"])
        response = self.client.post(f"/admin/accounts/user/{second.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=second.pk).exists())
        self.assertTrue(AuditLog.objects.filter(object_type="admin:accounts.user", action="delete").exists())

    def test_deleting_every_administrator_at_once_is_refused_and_nothing_goes(self):
        second = make_user("second", self.roles["Administrator"])
        viewer = make_user("viewer", self.roles["Viewer"])
        response = self.client.post("/admin/accounts/user/", {
            "action": "delete_selected", "index": "0", "post": "yes",
            "_selected_action": [str(self.boss.pk), str(second.pk), str(viewer.pk)]})
        self.assertEqual(response.status_code, 302)
        shown = self.messages_of(response)
        self.assertTrue(any("Nothing was deleted." in m for m in shown), shown)
        self.assertEqual(User.objects.filter(pk__in=[self.boss.pk, second.pk, viewer.pk]).count(), 3)
        self.nothing_recorded()

    def test_a_bulk_delete_that_leaves_an_administrator_is_done(self):
        viewer = make_user("viewer", self.roles["Viewer"])
        second = make_user("second", self.roles["Administrator"])
        response = self.client.post("/admin/accounts/user/", {
            "action": "delete_selected", "index": "0", "post": "yes",
            "_selected_action": [str(viewer.pk), str(second.pk)]})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk__in=[viewer.pk, second.pk]).exists())
        self.assertTrue(User.objects.filter(pk=self.boss.pk).exists())


class AdminRoleLastAdministratorTests(TestCase):
    def setUp(self):
        self.roles = make_roles()
        # The only administrator holds a custom role that manages users.
        self.leads = Role.objects.create(name="Security leads", can_manage_users=True)
        self.boss = make_user("boss", self.leads)
        self.client.force_login(staff_operator(self.roles))

    def change_url(self, role):
        return f"/admin/accounts/role/{role.pk}/change/"

    def opened(self, role):
        page = self.client.get(self.change_url(role))
        self.assertEqual(page.status_code, 200)
        return admin_form_data(page.context["adminform"].form)

    def nothing_recorded(self):
        self.assertFalse(AuditLog.objects.filter(object_type__startswith="admin:accounts.role").exists())
        self.assertFalse(LogEntry.objects.filter(content_type__model="role").exists())

    def messages_of(self, response):
        return [str(m) for m in get_messages(response.wsgi_request)]

    def test_unticking_user_management_on_the_last_administrators_role_is_refused(self):
        data = self.opened(self.leads)
        data.pop("can_manage_users")
        response = self.client.post(self.change_url(self.leads), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(account_views.ROLE_LAST_ADMINISTRATOR, response.context["adminform"].form.non_field_errors())
        self.leads.refresh_from_db()
        self.assertTrue(self.leads.can_manage_users)
        self.nothing_recorded()

    def test_making_the_last_administrators_role_an_auditor_role_is_refused(self):
        data = self.opened(self.leads)
        data["is_auditor"] = "on"
        response = self.client.post(self.change_url(self.leads), data)
        self.assertEqual(response.status_code, 200)
        self.leads.refresh_from_db()
        self.assertFalse(self.leads.is_auditor)

    def test_unticking_it_when_another_administrator_remains_is_saved_after_the_lock(self):
        make_user("second", self.roles["Administrator"])
        data = self.opened(self.leads)
        data.pop("can_manage_users")
        with mock.patch.object(account_views, "lock_administrators",
                               wraps=account_views.lock_administrators) as locked:
            response = self.client.post(self.change_url(self.leads), data)
        self.assertEqual(response.status_code, 302, response.context and response.context["adminform"].form.errors)
        self.assertEqual(locked.call_count, 1)
        self.leads.refresh_from_db()
        self.assertFalse(self.leads.can_manage_users)
        self.assertTrue(AuditLog.objects.filter(object_type="admin:accounts.role", action="update").exists())

    def test_deleting_the_last_administrators_role_is_refused_with_a_message(self):
        response = self.client.post(f"/admin/accounts/role/{self.leads.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], self.change_url(self.leads))
        self.assertIn(f"Security leads: {account_views.ROLE_LAST_ADMINISTRATOR_DELETE}", self.messages_of(response))
        self.assertTrue(Role.objects.filter(pk=self.leads.pk).exists())
        self.boss.refresh_from_db()
        self.assertEqual(self.boss.role_id, self.leads.pk)
        self.nothing_recorded()

    def test_deleting_every_administrator_role_at_once_is_refused_and_nothing_goes(self):
        others = Role.objects.create(name="Deputies", can_manage_users=True)
        make_user("deputy", others)
        response = self.client.post("/admin/accounts/role/", {
            "action": "delete_selected", "index": "0", "post": "yes",
            "_selected_action": [str(self.leads.pk), str(others.pk)]})
        self.assertEqual(response.status_code, 302)
        shown = self.messages_of(response)
        self.assertTrue(any("Nothing was deleted." in m for m in shown), shown)
        self.assertEqual(Role.objects.filter(pk__in=[self.leads.pk, others.pk]).count(), 2)
        self.nothing_recorded()

    def test_deleting_a_role_when_another_administrator_remains_is_done(self):
        make_user("second", self.roles["Administrator"])
        response = self.client.post(f"/admin/accounts/role/{self.leads.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Role.objects.filter(pk=self.leads.pk).exists())
        self.assertTrue(AuditLog.objects.filter(object_type="admin:accounts.role", action="delete").exists())


class AuditorRoleTwoStepTests(TestCase):
    """Verifier finding: an auditor role holds no capability, whatever it stores, yet the rule counted any role that
    manages users as keeping its holder an administrator. Two steps then left nobody able to manage users: make a spare
    role that manages users an auditor role while another administrator remains, then move the last administrator to
    it. The second step is now refused, on the admin's user page and through the API."""

    def setUp(self):
        self.roles = make_roles()
        self.boss = make_user("boss", self.roles["Administrator"])
        self.spare = Role.objects.create(name="Spare", can_manage_users=True)

    def test_the_admin_pages_refuse_the_second_step(self):
        self.client.force_login(staff_operator(self.roles))
        url = f"/admin/accounts/role/{self.spare.pk}/change/"
        page = self.client.get(url)
        data = admin_form_data(page.context["adminform"].form)
        data["is_auditor"] = "on"
        self.assertEqual(self.client.post(url, data).status_code, 302)  # step one: the boss is still an administrator
        self.spare.refresh_from_db()
        self.assertTrue(self.spare.is_auditor and self.spare.can_manage_users)

        url = f"/admin/accounts/user/{self.boss.pk}/change/"
        data = admin_form_data(self.client.get(url).context["adminform"].form)
        data["role"] = str(self.spare.pk)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn(account_views.LAST_ADMINISTRATOR, response.context["adminform"].form.non_field_errors())
        self.boss.refresh_from_db()
        self.assertEqual(self.boss.role.name, "Administrator")

    def test_the_api_refuses_moving_the_last_administrator_to_an_auditor_role(self):
        from rest_framework.test import APIClient

        Role.objects.filter(pk=self.spare.pk).update(is_auditor=True)
        # An operator who works across workspaces, so not one of this workspace's administrators.
        operator = make_user("operator", superuser=True)
        User.objects.filter(pk=operator.pk).update(workspace=None)
        operator.workspace_id = None
        api = APIClient()
        api.force_authenticate(operator)
        response = api.patch(f"/api/users/{self.boss.pk}/", {"role": self.spare.pk}, format="json")
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(str(response.data["detail"]), account_views.LAST_ADMINISTRATOR)
        self.boss.refresh_from_db()
        self.assertEqual(self.boss.role.name, "Administrator")

    def test_moving_someone_to_an_auditor_role_is_still_allowed_when_another_administrator_remains(self):
        from rest_framework.test import APIClient

        Role.objects.filter(pk=self.spare.pk).update(is_auditor=True)
        second = make_user("second", self.roles["Administrator"])
        api = APIClient()
        api.force_authenticate(second)
        response = api.patch(f"/api/users/{self.boss.pk}/", {"role": self.spare.pk}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
