"""0.9.5om review, phase B: an edit of a calendar event writes only the fields it sets.

The event was saved whole, as the request had read it, so a change another person saved in between (the event marked
done, a new date) was written back to what it had been. Saving only the fields set let two edits leave the event ending
before it starts (fix round): a change of either date is now checked against the event as it stands, under a lock.
The Django admin's event page also writes only the fields changed on it."""
from unittest import mock

from django.test import TestCase

from accounts.tests_review_095om_user_locks import admin_form_data
from calendar_app import views as calendar_views
from calendar_app.models import CalendarEvent
from testutils import APITestBase, make_user


class EventEditTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.event = CalendarEvent.objects.create(title="Fieldwork", date="2026-03-02")

    def other_change_after_the_read(self, **fields):
        original = calendar_views.CalendarEventViewSet.perform_update

        def late(view, serializer):
            CalendarEvent.objects.filter(pk=self.event.pk).update(**fields)
            return original(view, serializer)

        return mock.patch.object(calendar_views.CalendarEventViewSet, "perform_update", late)

    def test_a_rename_keeps_a_completion_saved_meanwhile(self):
        with self.other_change_after_the_read(completed=True):
            response = self.client_for(self.manager).patch(f"/api/calendar/{self.event.pk}/",
                                                           {"title": "Audit fieldwork"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.event.refresh_from_db()
        self.assertEqual((self.event.title, self.event.completed), ("Audit fieldwork", True))

    def test_the_end_date_rule_still_holds(self):
        response = self.client_for(self.manager).patch(f"/api/calendar/{self.event.pk}/", {"end_date": "2026-03-01"},
                                                       format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.data)

    def test_an_end_date_before_a_start_moved_meanwhile_is_refused(self):
        with self.other_change_after_the_read(date="2026-03-10"):
            response = self.client_for(self.manager).patch(f"/api/calendar/{self.event.pk}/",
                                                           {"end_date": "2026-03-05"}, format="json")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("end_date", response.data)
        self.event.refresh_from_db()
        self.assertEqual((str(self.event.date), self.event.end_date), ("2026-03-10", None))

    def test_a_start_after_an_end_set_meanwhile_is_refused(self):
        with self.other_change_after_the_read(end_date="2026-03-04"):
            response = self.client_for(self.manager).patch(f"/api/calendar/{self.event.pk}/",
                                                           {"date": "2026-03-08"}, format="json")
        self.assertEqual(response.status_code, 400, response.content)
        self.event.refresh_from_db()
        self.assertEqual((str(self.event.date), str(self.event.end_date)), ("2026-03-02", "2026-03-04"))

    def test_dates_that_still_agree_are_saved(self):
        with self.other_change_after_the_read(completed=True):
            response = self.client_for(self.manager).patch(f"/api/calendar/{self.event.pk}/",
                                                           {"end_date": "2026-03-06"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.event.refresh_from_db()
        self.assertEqual((str(self.event.end_date), self.event.completed), ("2026-03-06", True))

    def test_a_start_sent_back_does_not_undo_one_moved_meanwhile(self):
        """Gap fix: the date sent back as it was read is no change, so the end is checked against the moved start."""
        with self.other_change_after_the_read(date="2026-03-05"):
            response = self.client_for(self.manager).patch(f"/api/calendar/{self.event.pk}/",
                                                           {"date": "2026-03-02", "end_date": "2026-03-09"},
                                                           format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.event.refresh_from_db()
        self.assertEqual((str(self.event.date), str(self.event.end_date)), ("2026-03-05", "2026-03-09"))

    def test_an_end_before_a_start_moved_meanwhile_is_refused_when_the_start_is_sent_back(self):
        with self.other_change_after_the_read(date="2026-03-05"):
            response = self.client_for(self.manager).patch(f"/api/calendar/{self.event.pk}/",
                                                           {"date": "2026-03-02", "end_date": "2026-03-03"},
                                                           format="json")
        self.assertEqual(response.status_code, 400, response.content)
        self.event.refresh_from_db()
        self.assertEqual((str(self.event.date), self.event.end_date), ("2026-03-05", None))


class EventAdminPageTests(TestCase):
    def setUp(self):
        self.event = CalendarEvent.objects.create(title="Fieldwork", date="2026-03-02")
        self.client.force_login(make_user("root", superuser=True))

    def test_a_page_opened_before_a_completion_does_not_undo_it(self):
        url = f"/admin/calendar_app/calendarevent/{self.event.pk}/change/"
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context["adminform"].form)
        CalendarEvent.objects.filter(pk=self.event.pk).update(completed=True)
        data["title"] = "Audit fieldwork"
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)
        self.event.refresh_from_db()
        self.assertEqual((self.event.title, self.event.completed), ("Audit fieldwork", True))
