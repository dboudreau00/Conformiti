"""0.9.5ol audit, accounts: every way of setting a password ends the sessions, the password check is throttled, staff
accounts are platform accounts, and a refused or deleted session still signs out cleanly."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import Client, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts import cookie_auth
from accounts.models import MfaDevice, Workspace
from accounts.views import _MfaThrottle
from audit.models import AuditLog
from testutils import PASSWORD, APITestBase, make_user

NEW = "Another-Staple-Battery-7"


def earlier_access(user):
    """Issued before the change: the stamp is floored to the second, so a token of the same second would pass."""
    token = AccessToken.for_user(user)
    token.set_iat(at_time=timezone.now() - timedelta(seconds=5))
    return str(token)


def bearer(token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


class AdminOwnPasswordPageTests(APITestBase):
    """The admin site's own "Change password" page ends the account's sessions, as the user admin's page does."""

    def test_changing_the_password_there_ends_sessions_and_is_audited(self):
        access = earlier_access(self.admin)
        refresh = RefreshToken.for_user(self.admin)
        page = Client()
        page.force_login(self.admin)
        r = page.post("/admin/password_change/",
                      {"old_password": PASSWORD, "new_password1": NEW, "new_password2": NEW})
        self.assertEqual(r.status_code, 302, r.content[:300])
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password(NEW))
        self.assertEqual(bearer(access).get("/api/users/me/").status_code, 401)
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists())
        entry = AuditLog.objects.filter(action="password", user=self.admin).first()
        self.assertIsNotNone(entry)
        self.assertNotIn(NEW, entry.detail)

    def test_a_refused_change_ends_nothing(self):
        access = earlier_access(self.admin)
        page = Client()
        page.force_login(self.admin)
        r = page.post("/admin/password_change/",
                      {"old_password": "wrong", "new_password1": NEW, "new_password2": NEW})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(bearer(access).get("/api/users/me/").status_code, 200)
        self.assertFalse(AuditLog.objects.filter(action="password", user=self.admin).exists())


class ChangePasswordCommandTests(APITestBase):
    def test_the_command_ends_sessions_and_is_audited(self):
        access = earlier_access(self.viewer)
        refresh = RefreshToken.for_user(self.viewer)
        with mock.patch("django.contrib.auth.management.commands.changepassword.getpass.getpass", return_value=NEW):
            call_command("changepassword", "val", stdout=StringIO(), stderr=StringIO())
        self.viewer.refresh_from_db()
        self.assertTrue(self.viewer.check_password(NEW))
        self.assertEqual(bearer(access).get("/api/users/me/").status_code, 401)
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists())
        entry = AuditLog.objects.filter(action="password", object_id=str(self.viewer.pk)).first()
        self.assertIsNotNone(entry)
        self.assertIn("command line", entry.detail)
        self.assertNotIn(NEW, entry.detail)


class PasswordCheckThrottleTests(APITestBase):
    """The current-password check shares the reauth routes' per-account limit."""

    def test_guesses_through_change_password_are_limited_per_account(self):
        c = self.client_for(self.viewer)
        with mock.patch.object(_MfaThrottle, "THROTTLE_RATES", {"mfa": "3/min"}):
            codes = [c.post("/api/users/change_password/", {"current_password": "guess", "new_password": NEW},
                            format="json").status_code for _ in range(4)]
            self.assertEqual(codes, [400, 400, 400, 429])
            # One bucket: the guesses spent the allowance of the routes that take the password as proof.
            self.assertEqual(c.post("/api/auth/mfa/disable/", {"password": "guess"}, format="json").status_code, 429)
            # Per account, not per address.
            other = self.client_for(self.owner).post(
                "/api/users/change_password/", {"current_password": "guess", "new_password": NEW}, format="json")
            self.assertEqual(other.status_code, 400)

    def test_a_correct_change_still_works(self):
        r = self.client_for(self.viewer).post(
            "/api/users/change_password/", {"current_password": PASSWORD, "new_password": NEW}, format="json")
        self.assertEqual(r.status_code, 200, r.data)


class StaffAccountTests(APITestBase):
    """A staff account signs in to the Django admin, so a workspace administrator may not take it over."""

    def setUp(self):
        super().setUp()
        self.org_admin = make_user("olga", self.roles["Administrator"])
        self.staff = make_user("stan", self.roles["Viewer"])
        type(self.staff).objects.filter(pk=self.staff.pk).update(is_staff=True)
        self.staff.refresh_from_db()
        MfaDevice.objects.create(user=self.staff, secret="JBSWY3DPEHPK3PXP", enabled=True)
        self.c = self.client_for(self.org_admin)

    def test_a_workspace_administrator_cannot_set_its_password(self):
        r = self.c.patch(f"/api/users/{self.staff.pk}/", {"password": NEW}, format="json")
        self.assertEqual(r.status_code, 403, r.data)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(PASSWORD))

    def test_nor_reset_its_two_factor(self):
        r = self.c.post(f"/api/users/{self.staff.pk}/reset_mfa/")
        self.assertEqual(r.status_code, 403, r.data)
        self.assertTrue(MfaDevice.objects.filter(user=self.staff).exists())

    def test_nor_delete_it(self):
        self.assertEqual(self.c.delete(f"/api/users/{self.staff.pk}/").status_code, 403)

    def test_a_superuser_still_can(self):
        c = self.client_for(self.admin)
        self.assertEqual(c.patch(f"/api/users/{self.staff.pk}/", {"password": NEW}, format="json").status_code, 200)
        self.assertEqual(c.post(f"/api/users/{self.staff.pk}/reset_mfa/").status_code, 200)

    def test_an_ordinary_account_is_managed_as_before(self):
        self.assertEqual(self.c.patch(f"/api/users/{self.viewer.pk}/", {"password": NEW}, format="json").status_code,
                         200)


class OwnAccountThroughUserManagementTests(APITestBase):
    """The user-management routes ask for no proof, so they do not act on the caller's own password or factors."""

    def setUp(self):
        super().setUp()
        self.org_admin = make_user("olga", self.roles["Administrator"])
        self.c = self.client_for(self.org_admin)

    def test_an_administrator_cannot_set_their_own_password_without_the_current_one(self):
        r = self.c.patch(f"/api/users/{self.org_admin.pk}/", {"password": NEW}, format="json")
        self.assertEqual(r.status_code, 403, r.data)
        self.org_admin.refresh_from_db()
        self.assertTrue(self.org_admin.check_password(PASSWORD))

    def test_nor_reset_their_own_two_factor(self):
        MfaDevice.objects.create(user=self.org_admin, secret="JBSWY3DPEHPK3PXP", enabled=True)
        r = self.c.post(f"/api/users/{self.org_admin.pk}/reset_mfa/")
        self.assertEqual(r.status_code, 403, r.data)
        self.assertTrue(MfaDevice.objects.filter(user=self.org_admin).exists())

    def test_their_own_profile_fields_still_save_there(self):
        r = self.c.patch(f"/api/users/{self.org_admin.pk}/", {"job_title": "Head of IT"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)


class WorkspaceSlugTests(APITestBase):
    def test_a_name_whose_slug_is_taken_is_a_400_naming_the_slug(self):
        c = self.client_for(self.admin)
        first = c.post("/api/workspaces/", {"name": "Acme Holdings", "with_frameworks": False}, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        again = c.post("/api/workspaces/", {"name": "Acme  Holdings!", "with_frameworks": False}, format="json")
        self.assertEqual(again.status_code, 400, again.data)
        self.assertIn("slug", again.data)
        self.assertEqual(Workspace.objects.filter(slug="acme-holdings").count(), 1)


class DeletedAccountRefreshTests(APITestBase):
    """A refresh token whose account is gone is a 401, which sends the browser to sign-in; never a 500."""

    def test_the_refresh_of_a_deleted_account_is_a_401(self):
        gone = make_user("gary", self.roles["Viewer"])
        refresh = str(RefreshToken.for_user(gone))
        self.assertEqual(self.client_for(self.admin).delete(f"/api/users/{gone.pk}/").status_code, 204)
        client = APIClient()
        client.raise_request_exception = False
        r = client.post("/api/auth/token/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(r.status_code, 401, getattr(r, "data", r.content[:200]))


@override_settings(AUTH_TRANSPORT="cookie")
class SignOutWithARefusedCookieTests(APITestBase):
    """Sign-out clears the cookies and revokes the refresh token even when the access cookie is no longer accepted."""

    def setUp(self):
        super().setUp()
        self.browser = APIClient(enforce_csrf_checks=True)
        self.browser.get("/api/auth/config/")
        csrf = self.csrf()
        r = self.browser.post("/api/auth/token/", {"username": "val", "password": PASSWORD}, format="json",
                              HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        self.refresh = r.cookies[cookie_auth.refresh_cookie_name()].value

    def csrf(self):
        return [v.value for k, v in self.browser.cookies.items() if k.endswith("csrftoken")][0]

    def _sign_out(self):
        return self.browser.post("/api/auth/token/clear/", {}, format="json", HTTP_X_CSRFTOKEN=self.csrf())

    def test_an_archived_workspace_does_not_block_sign_out(self):
        Workspace.objects.filter(pk=self.viewer.workspace_id).update(is_active=False)
        r = self._sign_out()
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        self.assertEqual(r.cookies[cookie_auth.access_cookie_name()].value, "")
        self.assertEqual(r.cookies[cookie_auth.refresh_cookie_name()].value, "")
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=RefreshToken(self.refresh, verify=False)["jti"])
                        .exists())

    def test_a_superseded_access_cookie_does_not_block_sign_out(self):
        self.browser.cookies[cookie_auth.access_cookie_name()] = earlier_access(self.viewer)
        from accounts.session_views import end_all_sessions

        end_all_sessions(self.viewer)
        r = self._sign_out()
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        self.assertEqual(r.cookies[cookie_auth.access_cookie_name()].value, "")


class NumericCodeTests(APITestBase):
    """A code sent as a JSON number is a wrong code, not a server error."""

    def test_a_numeric_otp_at_sign_in_is_refused_cleanly(self):
        MfaDevice.objects.create(user=self.viewer, secret="JBSWY3DPEHPK3PXP", enabled=True)
        client = APIClient()
        client.raise_request_exception = False
        r = client.post("/api/auth/token/", {"username": "val", "password": PASSWORD, "otp": 123456}, format="json")
        self.assertEqual(r.status_code, 401, getattr(r, "data", r.content[:200]))

    def test_a_numeric_code_at_enrolment_is_refused_cleanly(self):
        MfaDevice.objects.create(user=self.viewer, secret="JBSWY3DPEHPK3PXP", enabled=False)
        c = self.client_for(self.viewer)
        c.raise_request_exception = False
        r = c.post("/api/auth/mfa/verify/", {"code": 123456, "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 400, getattr(r, "data", r.content[:200]))


class RelinkedIdentityTests(APITestBase):
    """Linking an identity that sign-in already stored with a trailing "/" updates that row; it does not add a second."""

    ISSUER = "https://tenant.example.auth0.com/"

    def test_allow_privileged_reaches_the_row_sign_in_reads(self):
        from accounts import oidc
        from accounts.models import OidcIdentity

        boss = make_user("olga", self.roles["Administrator"])
        OidcIdentity.objects.create(user=boss, issuer=self.ISSUER, subject="sub-olga", privileged_ok=False)
        call_command("link_oidc_identity", "olga", "sub-olga", "--issuer", self.ISSUER, "--allow-privileged",
                     stdout=StringIO())
        rows = OidcIdentity.objects.filter(subject="sub-olga")
        self.assertEqual(rows.count(), 1)
        self.assertTrue(rows.get().privileged_ok)
        cfg = oidc.Config(issuer=self.ISSUER, client_id="", client_secret="", scopes="", label="", redirect_uri="",
                          allowed_domains=(), auto_provision=False, default_role="Viewer", link_by_email=False,
                          require_verified_email=False)
        user, _how = oidc.resolve_user({"iss": self.ISSUER, "sub": "sub-olga", "email": ""}, cfg)
        self.assertEqual(user, boss)


class SafeNextTests(APITestBase):
    def test_a_path_a_url_parser_would_read_as_another_site_is_refused(self):
        from accounts.oidc import _safe_next

        for bad in ("/\t/evil.example", "/\n/evil.example", "/\r/x", "/ /x", "/a\x7fb", "//evil.example", "/\\evil"):
            with self.subTest(path=repr(bad)):
                self.assertEqual(_safe_next(bad), "/")
        for good in ("/", "/controls", "/documents?folder=3#top"):
            with self.subTest(path=good):
                self.assertEqual(_safe_next(good), good)


class WorkspaceAdminFormTests(APITestBase):
    def test_the_admin_form_does_not_show_a_stored_webhook_url(self):
        from accounts import tenancy

        secret = "https://hooks.slack.com/services/T000/B000/sssshhhh"
        ws = tenancy.current() or Workspace.objects.order_by("pk").first()
        ws.slack_webhook_url = secret
        ws.save()
        page = Client()
        page.force_login(self.admin)
        r = page.get(f"/admin/accounts/workspace/{ws.pk}/change/")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("sssshhhh", r.content.decode())


class SessionRowsArePrunedTests(APITestBase):
    def test_the_weekly_task_clears_expired_sessions(self):
        from django.contrib.sessions.models import Session

        from accounts.tasks import flush_expired_tokens

        Session.objects.create(session_key="old", session_data="x", expire_date=timezone.now() - timedelta(days=2))
        Session.objects.create(session_key="live", session_data="x", expire_date=timezone.now() + timedelta(days=2))
        flush_expired_tokens()
        self.assertEqual(list(Session.objects.values_list("session_key", flat=True)), ["live"])


class UserListQueryCountTests(APITestBase):
    def test_the_list_costs_the_same_for_five_people_as_for_thirty(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        c = self.client_for(self.admin)

        def cost():
            with CaptureQueriesContext(connection) as seen:
                self.assertEqual(c.get("/api/users/").status_code, 200)
            return len(seen)

        few = cost()
        for i in range(25):
            make_user(f"extra{i}", self.roles["Viewer"])
        self.assertEqual(cost(), few)
