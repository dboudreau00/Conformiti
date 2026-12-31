"""0.9.5om review, phase B fix round 2: the trail records a Django admin save only when the admin saved something.

Any admin POST answered with a redirect was written down as a saved change. The admin also redirects, with a message,
when it refuses: an object deleted meanwhile, an action with no item selected. Those were recorded as a change or a
deletion that never happened. An admin save is now recorded only when the admin wrote its own log entry in the same
request, which it does for every add, change and deletion it saves."""
from django.test import TestCase

from audit.models import AuditLog
from calendar_app.models import CalendarEvent
from testutils import make_user


class AdminSaveTrailTests(TestCase):
    def setUp(self):
        self.root = make_user("root", superuser=True)
        self.client.force_login(self.root)
        self.event = CalendarEvent.objects.create(title="Fieldwork", date="2026-03-02")

    def admin_rows(self):
        return list(AuditLog.objects.filter(object_type__startswith="admin:").values_list("action", "detail"))

    def test_a_refused_delete_records_nothing(self):
        response = self.client.post("/admin/calendar_app/calendarevent/999999/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.admin_rows(), [])

    def test_a_change_to_an_object_gone_records_nothing(self):
        response = self.client.post("/admin/calendar_app/calendarevent/999999/change/", {"title": "x"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.admin_rows(), [])

    def test_an_action_with_nothing_selected_records_nothing(self):
        response = self.client.post("/admin/calendar_app/calendarevent/", {"action": "delete_selected", "index": "0"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.admin_rows(), [])
        self.assertTrue(CalendarEvent.objects.filter(pk=self.event.pk).exists())

    def test_a_change_is_still_recorded(self):
        url = f"/admin/calendar_app/calendarevent/{self.event.pk}/change/"
        response = self.client.post(url, {"title": "Audit fieldwork", "event_type": "custom", "date": "2026-03-02",
                                           "all_day": "on"})
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)
        self.assertEqual(len(self.admin_rows()), 1)
        action, detail = self.admin_rows()[0]
        self.assertEqual(action, "update")
        self.assertTrue(detail.startswith(f"changed calendarevent {self.event.pk} in the Django admin"), detail)

    def test_a_delete_is_still_recorded(self):
        response = self.client.post(f"/admin/calendar_app/calendarevent/{self.event.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CalendarEvent.objects.filter(pk=self.event.pk).exists())
        self.assertEqual([action for action, _detail in self.admin_rows()], ["delete"])

    def test_a_bulk_delete_is_still_recorded(self):
        other = CalendarEvent.objects.create(title="Surveillance", date="2026-04-02")
        response = self.client.post("/admin/calendar_app/calendarevent/", {
            "action": "delete_selected", "index": "0", "post": "yes",
            "_selected_action": [str(self.event.pk), str(other.pk)]})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CalendarEvent.objects.exists())
        rows = self.admin_rows()
        self.assertEqual([action for action, _detail in rows], ["delete"])
        self.assertTrue(rows[0][1].startswith("delete selected on 2 calendarevent records in the Django admin"), rows)
