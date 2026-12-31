"""0.9.5om review, phase B: an edit of a workspace saves from the workspace as it stands.

The edit saved the copy the request read, every field of it, so a change another request made in between came undone:
an archive (which refuses the organisation's people at sign-in) switched back on, or a webhook URL that was just
removed (a credential) written back. The edit now re-reads the row under a lock before it saves. The Django admin's
workspace page wrote back every field as the page was opened, undoing an archive made meanwhile; it now writes only
the fields changed on it, as its user and role pages do."""
from unittest import mock

from django.test import TestCase

from accounts import workspace_views
from accounts.models import Workspace
from accounts.tests_review_095om_user_locks import admin_form_data
from testutils import APITestBase, make_user

SLACK = "https://hooks.slack.com/services/T000/B000/abcdefghijklmnop"


class WorkspaceEditTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.beta = Workspace.objects.create(name="Beta", slug="beta", slack_webhook_url=SLACK)

    def other_change_after_the_read(self, **fields):
        """perform_update as if another request committed ``fields`` on Beta after this one read it."""
        original = workspace_views.WorkspaceViewSet.perform_update

        def late(view, serializer):
            Workspace.objects.filter(pk=self.beta.pk).update(**fields)
            return original(view, serializer)

        return mock.patch.object(workspace_views.WorkspaceViewSet, "perform_update", late)

    def rename(self):
        return self.client_for(self.admin).patch(f"/api/workspaces/{self.beta.pk}/", {"name": "Beta Ltd"},
                                                 format="json")

    def test_a_rename_does_not_undo_an_archive_made_meanwhile(self):
        with self.other_change_after_the_read(is_active=False):
            response = self.rename()
        self.assertEqual(response.status_code, 200, response.content)
        self.beta.refresh_from_db()
        self.assertEqual((self.beta.name, self.beta.is_active), ("Beta Ltd", False))
        self.assertFalse(response.data["is_active"])

    def test_a_rename_does_not_put_back_a_webhook_removed_meanwhile(self):
        with self.other_change_after_the_read(slack_webhook_url=""):
            response = self.rename()
        self.assertEqual(response.status_code, 200, response.content)
        self.beta.refresh_from_db()
        self.assertEqual((self.beta.name, self.beta.slack_webhook_url), ("Beta Ltd", ""))
        self.assertFalse(response.data["slack_configured"])

    def test_the_webhook_still_changes_and_reads_back(self):
        other = "https://hooks.slack.com/services/T111/B111/qrstuvwxyzabcdef"
        response = self.client_for(self.admin).patch(f"/api/workspaces/{self.beta.pk}/",
                                                     {"slack_webhook_url": other}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.beta.refresh_from_db()
        self.assertEqual(self.beta.slack_webhook_url, other)

    def test_archiving_the_default_is_still_refused(self):
        default = Workspace.objects.get(slug="default")
        other = self.client_for(self.admin)
        other.credentials(HTTP_X_WORKSPACE="beta")
        response = other.patch(f"/api/workspaces/{default.pk}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 403, response.content)
        default.refresh_from_db()
        self.assertTrue(default.is_active)


class WorkspaceAdminPageTests(TestCase):
    def setUp(self):
        self.beta = Workspace.objects.create(name="Beta", slug="beta", slack_webhook_url=SLACK)
        self.client.force_login(make_user("root", superuser=True))

    def opened_then_saved(self, change, meanwhile):
        url = f"/admin/accounts/workspace/{self.beta.pk}/change/"
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context["adminform"].form)
        meanwhile()
        data.update(change)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)

    def test_a_page_opened_before_an_archive_does_not_undo_it(self):
        self.opened_then_saved({"name": "Beta Ltd"},
                               lambda: Workspace.objects.filter(pk=self.beta.pk).update(is_active=False))
        self.beta.refresh_from_db()
        self.assertEqual((self.beta.name, self.beta.is_active), ("Beta Ltd", False))

    def test_a_page_opened_before_a_webhook_was_removed_does_not_put_it_back(self):
        """The page never shows the webhooks; saving it must leave them as they are now."""
        self.opened_then_saved({"notification_email": "grc@beta.test"},
                               lambda: Workspace.objects.filter(pk=self.beta.pk).update(slack_webhook_url=""))
        self.beta.refresh_from_db()
        self.assertEqual((self.beta.notification_email, self.beta.slack_webhook_url), ("grc@beta.test", ""))

    def test_the_page_still_archives(self):
        url = f"/admin/accounts/workspace/{self.beta.pk}/change/"
        data = admin_form_data(self.client.get(url).context["adminform"].form)
        data.pop("is_active")  # the box unticked
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.beta.refresh_from_db()
        self.assertFalse(self.beta.is_active)
        self.assertEqual(self.beta.slack_webhook_url, SLACK)
