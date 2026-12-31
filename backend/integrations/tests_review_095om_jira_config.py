"""0.9.5om review, phase B: an edit of the Jira settings saves from the settings as they stand.

The settings were saved whole, from the copy the request read, so a token another administrator had just replaced was
written back with the old one. The edit now re-reads the row under a lock, and keeps or clears the token by the
address that row holds.

The Django admin's Jira page (fix round) kept the saved token and left the connection on when its address moved to
another host, so the next request sent the token there, and it saved the whole row as the page was opened. It now
clears the token and turns the connection off on a host change, and otherwise writes only the fields changed on it."""
from unittest import mock

from django.test import TestCase

from accounts.tests_review_095om_user_locks import admin_form_data
from integrations.models import JiraIntegration
from testutils import APITestBase, make_user


class JiraConfigEditTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.client_for(self.admin).patch("/api/integrations/jira/config/", {
            "base_url": "https://team.atlassian.net", "email": "a@b.co", "api_token": "old-token", "enabled": True,
        }, format="json")

    def read_before(self, change):
        """get_solo() as if it handed back the settings read before another request committed ``change``."""
        stale = JiraIntegration.get_solo()
        _ = stale.api_token  # read, as the request would have
        change()
        return mock.patch.object(JiraIntegration, "get_solo", return_value=stale)

    def test_a_token_replaced_meanwhile_is_not_written_back(self):
        def replace():
            current = JiraIntegration.get_solo()
            current.api_token = "new-token"
            current.save(update_fields=["api_token"])

        with self.read_before(replace):
            response = self.client_for(self.admin).patch("/api/integrations/jira/config/", {"email": "ops@b.co"},
                                                         format="json")
        self.assertEqual(response.status_code, 200, response.content)
        current = JiraIntegration.objects.order_by("pk").first()
        self.assertEqual((current.email, current.api_token), ("ops@b.co", "new-token"))

    def test_an_address_moved_meanwhile_is_kept_with_its_token(self):
        def move():
            JiraIntegration.objects.update(base_url="https://other.atlassian.net", api_token="")

        with self.read_before(move):
            response = self.client_for(self.admin).patch("/api/integrations/jira/config/", {"enabled": False},
                                                         format="json")
        self.assertEqual(response.status_code, 200, response.content)
        current = JiraIntegration.objects.order_by("pk").first()
        self.assertEqual((current.base_url, current.api_token, current.enabled),
                         ("https://other.atlassian.net", "", False))


class JiraAdminPageTests(TestCase):
    def setUp(self):
        self.jira = JiraIntegration.get_solo()
        JiraIntegration.objects.filter(pk=self.jira.pk).update(base_url="https://team.atlassian.net", email="a@b.co",
                                                               enabled=True)
        self.jira.refresh_from_db()
        self.jira.api_token = "saved-token"
        self.jira.save(update_fields=["api_token"])
        self.client.force_login(make_user("root", superuser=True))
        self.url = f"/admin/integrations/jiraintegration/{self.jira.pk}/change/"

    def opened(self):
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        return admin_form_data(page.context["adminform"].form)

    def send(self, data):
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)
        return JiraIntegration.objects.get(pk=self.jira.pk)

    def test_moving_to_another_host_clears_the_token_and_turns_it_off(self):
        data = self.opened()
        data["base_url"] = "https://elsewhere.example.com"
        saved = self.send(data)
        self.assertEqual((saved.base_url, saved.api_token, saved.enabled), ("https://elsewhere.example.com", "", False))

    def test_a_new_path_on_the_same_host_keeps_the_token(self):
        data = self.opened()
        data["base_url"] = "https://team.atlassian.net/jira"
        saved = self.send(data)
        self.assertEqual((saved.base_url, saved.api_token, saved.enabled),
                         ("https://team.atlassian.net/jira", "saved-token", True))

    def test_a_page_opened_before_another_change_does_not_write_it_back(self):
        data = self.opened()
        JiraIntegration.objects.filter(pk=self.jira.pk).update(enabled=False)
        data["email"] = "ops@b.co"
        saved = self.send(data)
        self.assertEqual((saved.email, saved.enabled, saved.api_token), ("ops@b.co", False, "saved-token"))
        self.assertGreater(saved.updated_at, self.jira.updated_at)
