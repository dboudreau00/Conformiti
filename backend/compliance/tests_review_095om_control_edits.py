"""0.9.5om review, phase B: an edit of a control writes only the fields it sets.

The register saved the whole control as the request read it, so a status or an owner another person set in between
was written back to what it had been. A failed entry for a recorded test date was also dropped without a word; it is
logged now, and cannot take the saved date with it."""
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from accounts.tests_review_095om_user_locks import admin_form_data

from compliance import views as compliance_views
from compliance.models import Control, ControlEvidence
from testutils import APITestBase, Tree, make_doc, make_user


class ControlEditTests(APITestBase):
    def other_change_after_the_read(self, control, **fields):
        """perform_update as if another request committed ``fields`` on ``control`` after this one read it."""
        original = compliance_views.ControlViewSet.perform_update

        def late(view, serializer):
            Control.objects.filter(pk=control.pk).update(**fields)
            return original(view, serializer)

        return mock.patch.object(compliance_views.ControlViewSet, "perform_update", late)

    def test_an_owner_change_keeps_a_status_set_meanwhile(self):
        control = self.tree.c1
        with self.other_change_after_the_read(control, status=Control.Status.IMPLEMENTED):
            response = self.client_for(self.manager).patch(f"/api/controls/{control.pk}/",
                                                           {"owner": self.owner.pk}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        control.refresh_from_db()
        self.assertEqual((control.status, control.owner_id), (Control.Status.IMPLEMENTED, self.owner.pk))

    def test_a_status_change_keeps_an_owner_set_meanwhile(self):
        control = self.tree.c2
        with self.other_change_after_the_read(control, owner=self.owner):
            response = self.client_for(self.manager).patch(f"/api/controls/{control.pk}/",
                                                           {"status": Control.Status.IN_PROGRESS}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        control.refresh_from_db()
        self.assertEqual((control.status, control.owner_id), (Control.Status.IN_PROGRESS, self.owner.pk))

    def test_a_recorded_test_date_is_stamped_and_saved(self):
        control = self.tree.c1
        day = timezone.localdate() - timezone.timedelta(days=3)
        response = self.client_for(self.manager).patch(f"/api/controls/{control.pk}/",
                                                       {"last_tested_on": day.isoformat()}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        control.refresh_from_db()
        self.assertEqual((control.last_tested_on, control.last_tested_by_id), (day, self.manager.pk))
        self.assertIsNotNone(control.last_tested_recorded_at)

    def test_a_failed_entry_for_a_test_date_is_logged_and_the_date_kept(self):
        control = self.tree.c2
        day = timezone.localdate() - timezone.timedelta(days=1)
        # Every logger: the request's own entry, written by the middleware afterwards, fails and is logged as well.
        with mock.patch("audit.events.write_entry", side_effect=RuntimeError("trail down")), \
                self.assertLogs(level="ERROR") as logged:
            response = self.client_for(self.manager).patch(f"/api/controls/{control.pk}/",
                                                           {"last_tested_on": day.isoformat()}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(any(line.startswith("ERROR:compliance.serializers:") for line in logged.output), logged.output)
        control.refresh_from_db()
        self.assertEqual(control.last_tested_on, day)


class BulkLinkControlIdTests(APITestBase):
    """The bulk link took any value Django could turn into a key: true linked to control 1, and so did 1.5."""

    def test_only_a_whole_id_names_a_control(self):
        doc = make_doc(self.tree.ctrl1, self.manager, name="Bulk policy")
        api = self.client_for(self.manager)
        for value in (True, 1.5, "1.5", [1], {"id": 1}, None, "", 2 ** 70, f"-{2 ** 70}"):
            with self.subTest(control=value):
                response = api.post("/api/control-evidence/bulk/", {"control": value, "documents": [doc.pk]},
                                    format="json")
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(str(response.data["control"]), "That control was not found.")
        self.assertFalse(ControlEvidence.objects.filter(document=doc).exists())

    def test_a_whole_id_as_a_number_or_text_still_links(self):
        doc = make_doc(self.tree.ctrl1, self.manager, name="Bulk policy")
        api = self.client_for(self.manager)
        for value in (self.tree.c2.pk, str(self.tree.c2.pk)):
            with self.subTest(control=value):
                response = api.post("/api/control-evidence/bulk/", {"control": value, "documents": [doc.pk]},
                                    format="json")
                self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(ControlEvidence.objects.filter(document=doc, control=self.tree.c2).exists())


class ControlAdminPageTests(TestCase):
    """The Django admin's control page (fix round) saved the whole row as the page was opened."""

    def test_a_page_opened_before_a_status_change_does_not_undo_it(self):
        control = Tree().c1
        self.client.force_login(make_user("root", superuser=True))
        url = f"/admin/compliance/control/{control.pk}/change/"
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context["adminform"].form)
        Control.objects.filter(pk=control.pk).update(status=Control.Status.IMPLEMENTED)
        data["objective"] = "Reworded objective."
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)
        control.refresh_from_db()
        self.assertEqual((control.objective, control.status), ("Reworded objective.", Control.Status.IMPLEMENTED))


class CategoryInlineTests(TestCase):
    """Fix round 2: the category page's control rows saved each changed row whole, as the page was opened."""

    def setUp(self):
        self.tree = Tree()
        self.client.force_login(make_user("root", superuser=True))
        self.url = f"/admin/compliance/controlcategory/{self.tree.category.pk}/change/"

    def opened(self):
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context["adminform"].form)
        for inline in page.context["inline_admin_formsets"]:
            formset = inline.formset
            data.update(admin_form_data(formset.management_form))
            for form in formset.forms:
                data.update(admin_form_data(form))
        return data

    def send(self, data):
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)

    def row_field(self, data, control, name):
        """The POST name of ``name`` in the inline row that holds ``control``."""
        prefix = next(key[:-3] for key, value in data.items() if key.endswith("-id") and value == str(control.pk))
        return f"{prefix}-{name}"

    def test_a_row_changed_on_the_page_keeps_a_status_set_meanwhile(self):
        data = self.opened()
        Control.objects.filter(pk=self.tree.c1.pk).update(status=Control.Status.IMPLEMENTED)
        data[self.row_field(data, self.tree.c1, "title")] = "First control, reworded"
        self.send(data)
        c1 = Control.objects.get(pk=self.tree.c1.pk)
        self.assertEqual((c1.title, c1.status), ("First control, reworded", Control.Status.IMPLEMENTED))

    def test_a_status_changed_on_the_page_is_saved(self):
        data = self.opened()
        data[self.row_field(data, self.tree.c2, "status")] = Control.Status.IN_PROGRESS
        self.send(data)
        self.assertEqual(Control.objects.get(pk=self.tree.c2.pk).status, Control.Status.IN_PROGRESS)
