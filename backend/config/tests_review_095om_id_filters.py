"""0.9.5om review, phase B: an id filter with a number no row can hold answers an empty page, not 500.

Every list filters a relation by a plain id (``IdFilterSet``, ``person``). A number past the database's integer range
reached the query as it was, and SQLite cannot bind it: ``?owner=99999999999999999999999`` on the control register, the
audit trail, the calendar, the documents and every other list answered 500. A fraction matched the id below it. Both
now filter to an empty page, as an id nobody holds does, and a real id filters as before."""
from rest_framework.test import APIClient

from calendar_app.models import CalendarEvent
from compliance.models import Control
from testutils import APITestBase

BIG = "99999999999999999999999"
UNHOLDABLE = (BIG, f"-{BIG}", "9223372036854775808", "1.5")


class IdFilterRangeTests(APITestBase):
    def setUp(self):
        super().setUp()
        Control.objects.filter(pk=self.tree.c1.pk).update(owner=self.owner)
        CalendarEvent.objects.create(title="Fieldwork", date="2026-01-05", assignee=self.owner)
        self.api = APIClient(raise_request_exception=False)
        self.api.force_authenticate(self.admin)

    def rows(self, url):
        response = self.api.get(url)
        self.assertEqual(response.status_code, 200, (url, response.status_code))
        data = response.data
        return data["results"] if isinstance(data, dict) and "results" in data else data

    def test_a_number_no_row_can_hold_filters_to_an_empty_page(self):
        lists = ["/api/controls/?owner={}", "/api/controls/?category={}", "/api/calendar/?assignee={}",
                 "/api/responsibilities/?control={}", "/api/audit-log/?user={}", "/api/users/?role={}",
                 "/api/control-evidence/?document={}", "/api/documents/?folder={}", "/api/risks/?owner={}"]
        for template in lists:
            for value in UNHOLDABLE:
                url = template.format(value)
                with self.subTest(url=url):
                    self.assertEqual(self.rows(url), [])

    def test_a_real_id_still_filters(self):
        self.assertEqual([r["id"] for r in self.rows(f"/api/controls/?owner={self.owner.pk}")], [self.tree.c1.pk])
        self.assertEqual([r["title"] for r in self.rows(f"/api/calendar/?assignee={self.owner.pk}")], ["Fieldwork"])
        self.assertEqual(self.rows(f"/api/controls/?owner={self.owner.pk}.0")[0]["id"], self.tree.c1.pk)
        self.assertEqual(len(self.rows("/api/controls/?owner=")), 2)

    def test_a_value_that_is_not_a_number_is_still_a_400(self):
        self.assertEqual(self.api.get("/api/controls/?owner=abc").status_code, 400)
