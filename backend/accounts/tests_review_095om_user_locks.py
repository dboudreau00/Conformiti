"""0.9.5om review, user writes that wait: a change on the Users page that waited for the administrator lock, or read the
user before another change committed, decides from the user as it is now and writes only the fields it sets. Before,
it saved the copy it had read, so a deactivation could write back a role another change had just taken away, and a
role change could switch a deactivated account back on. A person saving their own profile, and an edit of a role,
had the same fault: the profile save could switch a deactivated account back on, restore a role or bring back a
reset password, and a role edit could restore a capability another edit had removed. The Django admin's user and
role pages and its two password pages saved whole records too.

The single-connection tests make the other change land at the moment the request would have waited. The two-connection
tests run each request on its own PostgreSQL connection and hold the first while it holds the lock; they are skipped
unless the tests run on PostgreSQL."""
import threading
import time
from contextlib import contextmanager
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from accounts import tenancy
from accounts import views as account_views
from testutils import make_roles, make_user

User = get_user_model()
# Generous: a run that behaves never comes near it, and a wrong one fails rather than hangs.
WAIT = 20


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class StaleCopyTests(TestCase):
    """One connection: the other change is made where the request would have waited, or just after it read the user."""

    def setUp(self):
        self.roles = make_roles()
        self.admin = make_user("admin", self.roles["Administrator"])
        self.second = make_user("second", self.roles["Administrator"])

    def other_change_at_the_lock(self, user, **fields):
        """lock_administrators() as if another request committed ``fields`` on ``user`` while this one waited."""
        original = account_views.lock_administrators

        def waited():
            User.objects.filter(pk=user.pk).update(**fields)
            return original()

        return mock.patch.object(account_views, "lock_administrators", waited)

    def other_change_after_the_read(self, method, changes):
        """The view's ``method`` as if other requests committed ``changes`` ({user: fields}) after this one read the
        user."""
        original = getattr(account_views.UserViewSet, method)

        def late(view, arg):
            for user, fields in changes.items():
                User.objects.filter(pk=user.pk).update(**fields)
            return original(view, arg)

        return mock.patch.object(account_views.UserViewSet, method, late)

    def test_a_deactivation_that_waited_keeps_the_role_the_other_change_set(self):
        with self.other_change_at_the_lock(self.second, role=self.roles["Viewer"]):
            response = client_for(self.admin).patch(f"/api/users/{self.second.pk}/", {"is_active": False},
                                                    format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.second.refresh_from_db()
        self.assertEqual((self.second.is_active, self.second.role.name), (False, "Viewer"))

    def test_a_role_change_that_waited_does_not_switch_the_account_back_on(self):
        with self.other_change_at_the_lock(self.second, is_active=False):
            response = client_for(self.admin).patch(f"/api/users/{self.second.pk}/",
                                                    {"role": self.roles["Viewer"].pk}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.second.refresh_from_db()
        self.assertEqual((self.second.is_active, self.second.role.name), (False, "Viewer"))

    def test_a_profile_edit_writes_only_its_own_fields(self):
        changes = {self.second: {"role": self.roles["Viewer"], "is_active": False}}
        with self.other_change_after_the_read("perform_update", changes):
            response = client_for(self.admin).patch(f"/api/users/{self.second.pk}/", {"job_title": "Lead"},
                                                    format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.second.refresh_from_db()
        self.assertEqual((self.second.job_title, self.second.role.name, self.second.is_active),
                         ("Lead", "Viewer", False))

    def test_a_user_deleted_while_the_edit_waited_is_not_found(self):
        original = account_views.lock_administrators

        def waited():
            User.objects.filter(pk=self.second.pk).delete()
            return original()

        with mock.patch.object(account_views, "lock_administrators", waited):
            response = client_for(self.admin).patch(f"/api/users/{self.second.pk}/", {"is_active": False},
                                                    format="json")
        # On one connection the stand-in delete is part of this request's transaction, so the 404 rolls it back.
        self.assertEqual(response.status_code, 404, response.content)

    def test_the_last_administrator_rule_reads_the_current_state(self):
        # The only other administrator, the actor, is demoted while the request waits: the demotion is refused.
        with self.other_change_at_the_lock(self.admin, role=self.roles["Viewer"]):
            response = client_for(self.admin).patch(f"/api/users/{self.second.pk}/",
                                                    {"role": self.roles["Viewer"].pk}, format="json")
        self.assertEqual(response.status_code, 403, response.content)
        self.second.refresh_from_db()
        self.assertEqual(self.second.role.name, "Administrator")

    def test_a_deletion_decides_from_the_current_role(self):
        # Read as a Viewer; by the time the delete runs, it is the only active administrator left.
        viewer = make_user("viewer", self.roles["Viewer"])
        changes = {viewer: {"role": self.roles["Administrator"]}, self.second: {"is_active": False},
                   self.admin: {"role": self.roles["Viewer"]}}
        with self.other_change_after_the_read("perform_destroy", changes):
            response = client_for(self.admin).delete(f"/api/users/{viewer.pk}/")
        self.assertEqual(response.status_code, 403, response.content)
        self.assertTrue(User.objects.filter(pk=viewer.pk).exists())


class OwnProfileTests(TestCase):
    """A person saving their own profile with the copy of their account their sign-in read, after an administrator
    changed it: the save writes only the profile's fields."""

    def setUp(self):
        self.roles = make_roles()
        make_user("admin", self.roles["Administrator"])
        self.person = make_user("person", self.roles["Compliance Manager"], password="Old-Long-Passw0rd!")
        # What the request's sign-in read, before the administrator's change below.
        self.signed_in = User.objects.get(pk=self.person.pk)

    def save_profile(self):
        response = client_for(self.signed_in).patch("/api/users/me/", {"job_title": "Lead"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.person.refresh_from_db()
        self.assertEqual(self.person.job_title, "Lead")

    def test_it_does_not_switch_a_deactivated_account_back_on(self):
        User.objects.filter(pk=self.person.pk).update(is_active=False)
        self.save_profile()
        self.assertFalse(self.person.is_active)

    def test_it_does_not_give_back_a_role_taken_away(self):
        User.objects.filter(pk=self.person.pk).update(role=self.roles["Viewer"])
        self.save_profile()
        self.assertEqual(self.person.role.name, "Viewer")

    def test_it_does_not_bring_back_a_reset_password_or_its_sessions(self):
        from django.contrib.auth.hashers import make_password
        from django.utils import timezone

        cut_off = timezone.now().replace(microsecond=0)
        User.objects.filter(pk=self.person.pk).update(password=make_password("New-Long-Passw0rd!"),
                                                      sessions_valid_from=cut_off)
        self.save_profile()
        self.assertTrue(self.person.check_password("New-Long-Passw0rd!"))
        self.assertFalse(self.person.check_password("Old-Long-Passw0rd!"))
        self.assertEqual(self.person.sessions_valid_from, cut_off)


class RoleEditTests(TestCase):
    """An edit of a role that read it before another edit committed: it checks and saves from the role as it is now."""

    def setUp(self):
        from accounts.models import Role

        self.roles = make_roles()
        self.admin = make_user("admin", self.roles["Administrator"])
        self.Role = Role

    def other_edit_after_the_read(self, role, **fields):
        original = account_views.RoleViewSet.perform_update

        def late(view, serializer):
            self.Role.objects.filter(pk=role.pk).update(**fields)
            return original(view, serializer)

        return mock.patch.object(account_views.RoleViewSet, "perform_update", late)

    def test_an_edit_keeps_what_another_edit_took_away(self):
        role = self.Role.objects.create(name="Reviewers", can_view_all=True, can_manage_documents=True)
        with self.other_edit_after_the_read(role, can_view_all=False, can_manage_documents=False):
            response = client_for(self.admin).patch(f"/api/roles/{role.pk}/", {"description": "Quarterly"},
                                                    format="json")
        self.assertEqual(response.status_code, 200, response.content)
        role.refresh_from_db()
        self.assertEqual((role.description, role.can_view_all, role.can_manage_documents), ("Quarterly", False, False))

    def test_the_auditor_rule_reads_the_role_as_it_is(self):
        # Made an auditor role while another edit gave it a capability: the mix is refused, and the other edit stands.
        role = self.Role.objects.create(name="Readers")
        with self.other_edit_after_the_read(role, can_view_all=True):
            response = client_for(self.admin).patch(f"/api/roles/{role.pk}/", {"is_auditor": True}, format="json")
        self.assertEqual(response.status_code, 400, response.content)
        role.refresh_from_db()
        self.assertEqual((role.is_auditor, role.can_view_all), (False, True))


def admin_form_data(form):
    """What the admin's change page would post back for ``form`` as it was shown, the hidden values it was opened with
    included (``initial-<name>``)."""
    from django.contrib.admin.widgets import AdminSplitDateTime
    from django.forms import CheckboxInput
    from django.utils import timezone

    data = {}
    for bound in form:
        if bound.field.disabled:
            continue
        widget = getattr(bound.field.widget, "widget", bound.field.widget)
        value = bound.value()
        names = [bound.html_name] + ([bound.html_initial_name] if bound.field.show_hidden_initial else [])
        for name in names:
            if isinstance(widget, AdminSplitDateTime):
                local = timezone.localtime(value) if value else None
                data[f"{name}_0"] = local.date().isoformat() if local else ""
                data[f"{name}_1"] = local.time().strftime("%H:%M:%S") if local else ""
            elif isinstance(widget, CheckboxInput):
                if value:
                    data[name] = "on"
            elif isinstance(value, (list, tuple)):
                data[name] = [str(getattr(v, "pk", v)) for v in value]
            else:
                data[name] = "" if value is None else str(value)
    return data


class DjangoAdminTests(TestCase):
    """The Django admin's user and role pages, and its two password pages, with another change landing between the
    page reading the record and saving it: only what the page changed is written."""

    def setUp(self):
        from accounts.models import Role
        from testutils import PASSWORD

        self.Role, self.password = Role, PASSWORD
        self.roles = make_roles()
        self.root = make_user("root", self.roles["Administrator"], superuser=True)
        self.client.force_login(self.root)

    def save_on_the_change_page(self, model, obj, change, late):
        from django.contrib import admin

        url = f"/admin/accounts/{model._meta.model_name}/{obj.pk}/change/"
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context["adminform"].form)
        data.update(change)
        model_admin = admin.site._registry[model]
        original = model_admin.save_model

        def waited(*args, **kwargs):
            late()
            return original(*args, **kwargs)

        with mock.patch.object(model_admin, "save_model", waited):
            response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)

    def password_saved_after(self, late):
        """Django's forms set the password here on both password pages; ``late`` lands just before."""
        from django.contrib.auth import forms as auth_forms

        original = auth_forms.SetPasswordMixin.set_password_and_save

        def waited(form, user, *args, **kwargs):
            late()
            return original(form, user, *args, **kwargs)

        return mock.patch.object(auth_forms.SetPasswordMixin, "set_password_and_save", waited)

    def opened_then_saved(self, model, obj, change, meanwhile):
        """Opens the change page, lets ``meanwhile`` change the record, then sends the page back with ``change``. The
        admin log's message for the save."""
        from django.contrib.admin.models import LogEntry

        url = f"/admin/accounts/{model._meta.model_name}/{obj.pk}/change/"
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context["adminform"].form)
        meanwhile()
        data.update(change)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)
        return (LogEntry.objects.filter(object_id=str(obj.pk), content_type__model=model._meta.model_name)
                .latest("pk").get_change_message())

    def test_a_user_page_opened_before_another_change_does_not_write_it_back(self):
        target = make_user("target", self.roles["Compliance Manager"])
        message = self.opened_then_saved(User, target, {"job_title": "Lead"}, lambda: User.objects.filter(
            pk=target.pk).update(is_active=False, role=self.roles["Viewer"]))
        target.refresh_from_db()
        self.assertEqual((target.job_title, target.is_active, target.role.name), ("Lead", False, "Viewer"))
        self.assertEqual(message, "Changed Job title.")

    def test_a_role_page_opened_before_another_change_does_not_write_it_back(self):
        role = self.Role.objects.create(name="Reviewers", can_view_all=True)
        message = self.opened_then_saved(self.Role, role, {"description": "Quarterly"},
                                         lambda: self.Role.objects.filter(pk=role.pk).update(can_view_all=False))
        role.refresh_from_db()
        self.assertEqual((role.description, role.can_view_all), ("Quarterly", False))
        self.assertEqual(message, "Changed Description.")

    def test_the_user_page_carries_what_it_showed_but_never_the_password_hash(self):
        target = make_user("target", self.roles["Compliance Manager"])
        content = self.client.get(f"/admin/accounts/user/{target.pk}/change/").content.decode()
        self.assertIn('name="initial-job_title"', content)
        self.assertNotIn('name="initial-password"', content)
        self.assertNotIn(target.password, content)

    def test_the_user_page_writes_only_what_it_changed(self):
        target = make_user("target", self.roles["Compliance Manager"])
        self.save_on_the_change_page(User, target, {"job_title": "Lead"}, lambda: User.objects.filter(
            pk=target.pk).update(is_active=False, role=self.roles["Viewer"]))
        target.refresh_from_db()
        self.assertEqual((target.job_title, target.is_active, target.role.name), ("Lead", False, "Viewer"))

    def test_the_role_page_writes_only_what_it_changed(self):
        role = self.Role.objects.create(name="Reviewers", can_view_all=True)
        self.save_on_the_change_page(self.Role, role, {"description": "Quarterly"},
                                     lambda: self.Role.objects.filter(pk=role.pk).update(can_view_all=False))
        role.refresh_from_db()
        self.assertEqual((role.description, role.can_view_all), ("Quarterly", False))

    def test_the_user_password_page_writes_only_the_password(self):
        target = make_user("target", self.roles["Compliance Manager"])
        new = "Another-Long-Passw0rd!"
        with self.password_saved_after(lambda: User.objects.filter(pk=target.pk).update(
                is_active=False, role=self.roles["Viewer"])):
            response = self.client.post(f"/admin/accounts/user/{target.pk}/password/",
                                        {"password1": new, "password2": new, "usable_password": "true"})
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["adminform"].form.errors)
        target.refresh_from_db()
        self.assertTrue(target.check_password(new))
        self.assertEqual((target.is_active, target.role.name), (False, "Viewer"))

    def test_the_admins_own_password_page_writes_only_the_password(self):
        new = "Another-Long-Passw0rd!"
        with self.password_saved_after(lambda: User.objects.filter(pk=self.root.pk).update(
                role=self.roles["Viewer"], job_title="Moved")):
            response = self.client.post("/admin/password_change/", {
                "old_password": self.password, "new_password1": new, "new_password2": new})
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["form"].errors)
        self.root.refresh_from_db()
        self.assertTrue(self.root.check_password(new))
        self.assertEqual((self.root.role.name, self.root.job_title), ("Viewer", "Moved"))


class Call(threading.Thread):
    """One request on its own thread, so on its own database connection."""

    def __init__(self, name, send):
        super().__init__(name=name, daemon=True)
        self.send = send
        self.pid = None
        self.connected = threading.Event()
        self.response = None
        self.error = None

    def run(self):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                self.pid = cursor.fetchone()[0]
                # A lock that is never released fails the request instead of hanging the run.
                cursor.execute("SET lock_timeout = '30s'")
            self.connected.set()
            self.response = self.send()
        except BaseException as exc:  # noqa: BLE001 - raised again on the test's thread by outcome()
            self.error = exc
        finally:
            self.connected.set()
            connections.close_all()

    def outcome(self):
        self.join(WAIT * 2)
        if self.is_alive():
            raise AssertionError(f"the {self.name} request never finished")
        if self.error is not None:
            raise self.error
        return self.response


class Hold:
    """Stops the named thread the first time it gets here, until ``release()``."""

    def __init__(self, thread_name):
        self.thread_name = thread_name
        self.reached = threading.Event()
        self._released = threading.Event()
        self._used = False

    def __call__(self):
        if threading.current_thread().name != self.thread_name or self._used:
            return
        self._used = True
        self.reached.set()
        if not self._released.wait(WAIT):
            raise RuntimeError(f"the {self.thread_name} request was never released")

    def release(self):
        self._released.set()


@contextmanager
def held_after_the_lock(hold):
    original = account_views.lock_administrators

    def wrapper():
        result = original()
        hold()
        return result

    with mock.patch.object(account_views, "lock_administrators", wrapper):
        yield


@skipUnless(connection.vendor == "postgresql", "two connections that wait for each other need PostgreSQL")
class TwoEditsTests(TransactionTestCase):
    """Two administrators change the same administrator at once on the Users page."""

    def setUp(self):
        super().setUp()
        cache.clear()
        # A TransactionTestCase empties the tables after every test, the workspace included.
        scope = tenancy.scoped(tenancy.default_workspace())
        scope.__enter__()
        self.addCleanup(scope.__exit__, None, None, None)
        self.roles = make_roles()
        self.one = make_user("one", self.roles["Administrator"])
        self.two = make_user("two", self.roles["Administrator"])
        self.target = make_user("target", self.roles["Administrator"])
        self._holds, self._calls = [], []
        # Added last, so it runs first: even after a failed assertion no request is left holding a lock.
        self.addCleanup(self._finish)

    def _finish(self):
        for hold in self._holds:
            hold.release()
        for request in self._calls:
            request.join(WAIT * 2)

    def edit(self, thread_name, actor, body):
        def send():
            client = APIClient(raise_request_exception=False)
            client.force_authenticate(User.objects.get(pk=actor.pk))
            return client.patch(f"/api/users/{self.target.pk}/", body, format="json")

        request = Call(thread_name, send)
        self._calls.append(request)
        request.start()
        return request

    def waits_for_a_lock(self, request):
        request.connected.wait(WAIT)
        deadline = time.monotonic() + WAIT
        while time.monotonic() < deadline and request.is_alive():
            with connection.cursor() as cursor:
                cursor.execute("SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", [request.pid])
                row = cursor.fetchone()
            if row and row[0] == "Lock":
                return True
            time.sleep(0.02)
        return False

    def race(self, first, second):
        """``first`` takes the administrator lock and is held there; ``second`` must wait for it; both finish."""
        hold = Hold("first")
        self._holds.append(hold)
        with held_after_the_lock(hold):
            one = self.edit("first", self.one, first)
            self.assertTrue(hold.reached.wait(WAIT), "the first edit never took the lock")
            two = self.edit("second", self.two, second)
            waited = self.waits_for_a_lock(two)
            hold.release()
            responses = one.outcome(), two.outcome()
        self.assertEqual([r.status_code for r in responses], [200, 200], [r.content for r in responses])
        self.assertTrue(waited, "the second edit went ahead while the first held the lock")
        self.target.refresh_from_db()

    def test_a_role_change_that_waited_for_a_deactivation_keeps_it_off(self):
        self.race({"is_active": False}, {"role": self.roles["Viewer"].pk})
        self.assertEqual((self.target.is_active, self.target.role.name), (False, "Viewer"))

    def test_a_profile_edit_that_waited_for_a_demotion_keeps_the_new_role(self):
        self.race({"role": self.roles["Viewer"].pk}, {"job_title": "Lead"})
        self.assertEqual((self.target.job_title, self.target.role.name), ("Lead", "Viewer"))
