"""0.9.5om review, phase B fix round 2: accounts saves through the one "save only what was set" helper.

Phase A's ``save_only`` wrote every field a request carried, so a form that sends its fields back unchanged undid what
another writer committed meanwhile, and a role edit rewrote the workspace column. ``config.saving.save_changed``
(moved from documents) writes only what the request changes, never the workspace, turns a row deleted meanwhile into
a 404 and an edit whose receiver swallowed a database error into a 409. The Phase A guarantees are held by
tests_review_095om_user_locks.py; these cover what the shared helper adds."""
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.db.models.signals import post_save
from django.test import TestCase
from rest_framework.test import APIClient

from testutils import make_roles, make_user

User = get_user_model()


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class ProfileSentBackTests(TestCase):
    def setUp(self):
        self.roles = make_roles()
        make_user("admin", self.roles["Administrator"])
        self.person = make_user("person", self.roles["Compliance Manager"], job_title="Analyst")
        # The account as the request's sign-in read it, before the administrator's change below.
        self.signed_in = User.objects.get(pk=self.person.pk)

    def test_a_field_sent_back_as_it_was_read_does_not_undo_a_change_made_meanwhile(self):
        User.objects.filter(pk=self.person.pk).update(job_title="Lead analyst")
        response = client_for(self.signed_in).patch(
            "/api/users/me/", {"first_name": "Pat", "job_title": "Analyst"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.person.refresh_from_db()
        self.assertEqual((self.person.first_name, self.person.job_title), ("Pat", "Lead analyst"))


class UserEditTests(TestCase):
    def setUp(self):
        self.roles = make_roles()
        self.admin = make_user("admin", self.roles["Administrator"])
        self.target = make_user("target", self.roles["Viewer"])

    def test_a_password_is_still_judged_against_the_names_this_request_sets(self):
        response = client_for(self.admin).patch(
            f"/api/users/{self.target.pk}/", {"first_name": "Quillmaster", "password": "Quillmaster-2026"},
            format="json")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("password", response.data)
        self.target.refresh_from_db()
        self.assertNotEqual(self.target.first_name, "Quillmaster")

    def test_a_password_and_a_name_are_both_saved(self):
        response = client_for(self.admin).patch(
            f"/api/users/{self.target.pk}/", {"first_name": "Tess", "password": "Another-Horse-Battery-7"},
            format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.target.refresh_from_db()
        self.assertEqual(self.target.first_name, "Tess")
        self.assertTrue(self.target.check_password("Another-Horse-Battery-7"))

    def test_an_edit_whose_receiver_swallowed_a_database_error_is_a_409_not_a_success(self):
        bystander = make_user("bystander", self.roles["Viewer"])

        def receiver(instance, **_kwargs):
            if instance.pk == self.target.pk:
                try:
                    User.objects.filter(pk=bystander.pk).update(username=None)
                except IntegrityError:
                    pass

        post_save.connect(receiver, sender=User, dispatch_uid="k1_swallow", weak=False)
        self.addCleanup(post_save.disconnect, sender=User, dispatch_uid="k1_swallow")
        response = client_for(self.admin).patch(f"/api/users/{self.target.pk}/", {"job_title": "Lead"},
                                                format="json")
        self.assertEqual(response.status_code, 409, response.content)
        self.target.refresh_from_db()
        self.assertEqual(self.target.job_title, "")

