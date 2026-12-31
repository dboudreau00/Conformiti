"""0.9.5om review, phase B: the issues proxy reads Jira's answer as another server's.

The rows were built assuming every field had Jira's documented type. A key that was a number failed building the link,
and a status, type, priority or assignee sent as text instead of an object failed reading its name: either answered
500 instead of a row. Now a value of the wrong type reads as empty, and every text field is text."""
from unittest import mock

from integrations.models import JiraIntegration
from testutils import APITestBase


class OddJiraAnswerTests(APITestBase):
    def setUp(self):
        super().setUp()
        a = self.client_for(self.admin)
        a.patch("/api/integrations/jira/config/", {
            "base_url": "https://team.atlassian.net", "email": "a@b.co", "api_token": "tok", "enabled": True,
        }, format="json")
        self.board = a.post("/api/integrations/jira/boards/",
                            {"board_id": 12, "name": "Security backlog"}, format="json").data

    def issues(self, payload):
        with mock.patch("integrations.jira._request", return_value=payload):
            return self.client_for(self.viewer).get(f"/api/integrations/jira/boards/{self.board['id']}/issues/")

    def test_fields_of_the_wrong_type_read_as_empty(self):
        r = self.issues({"total": "many", "issues": [
            {"key": 1042, "fields": {
                "summary": {"text": "an object"}, "status": "Done", "issuetype": ["Bug"], "priority": 3,
                "assignee": "Ada", "updated": 20260901}},
            {"key": ["SEC-2"], "fields": "not an object"},
        ]})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["total"], 2)
        for row in r.data["issues"]:
            self.assertEqual(row, {"key": "", "url": "", "summary": "", "type": "", "status": "", "assignee": None,
                                   "priority": "", "updated": ""})

    def test_a_well_formed_answer_is_unchanged(self):
        r = self.issues({"total": 7, "issues": [{"key": "SEC-1", "fields": {
            "summary": "Rotate the key", "status": {"name": "Done"}, "issuetype": {"name": "Task"},
            "priority": {"name": "High"}, "assignee": {"displayName": "Ada"}, "updated": "2026-09-01"}}]})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data, {"total": 7, "issues": [{
            "key": "SEC-1", "url": "https://team.atlassian.net/browse/SEC-1", "summary": "Rotate the key",
            "type": "Task", "status": "Done", "assignee": "Ada", "priority": "High", "updated": "2026-09-01"}]})

    def test_the_connection_test_names_no_object(self):
        from integrations import jira

        config = JiraIntegration(base_url="https://team.atlassian.net", email="a@b.co", api_token="tok", enabled=True)
        with mock.patch.object(jira, "_request", return_value={"displayName": {"x": 1}, "emailAddress": "a@b.co"}):
            self.assertEqual(jira.verify(config), "Connected to Jira as a@b.co.")
