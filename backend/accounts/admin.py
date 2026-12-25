from django import forms
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.admin import UserAdmin
from django.core.cache import cache
from django.core.exceptions import ValidationError

from notifications.wording import count_of

from .models import Role, User, WebAuthnCredential, Workspace


class MfaAdminAuthenticationForm(AdminAuthenticationForm):
    """The admin sign-in held to the application's bar: Django's form checks a password only, and the resulting session
    authenticates the whole API. Adds the second factor, the archived-workspace refusal and a per-client rate limit."""

    otp = forms.CharField(
        label="Two-factor code", required=False, strip=True,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
        help_text="From your two-factor app, or one of your backup codes.",
    )

    ATTEMPTS = 8
    WINDOW = 60  # seconds

    def _throttle_key(self):
        from audit.middleware import _client_ip

        return f"admin-login:{_client_ip(self.request) if self.request else 'unknown'}"

    def clean(self):
        # Every outcome reaches the audit trail; a rate-limit refusal is recorded once per client and window.
        from audit.events import record_admin_sign_in

        key = self._throttle_key()
        username = (self.data.get("username") or "") if self.data else ""
        if (cache.get(key) or 0) >= self.ATTEMPTS:
            if cache.add(f"{key}:audited", 1, self.WINDOW):
                record_admin_sign_in(self.request, username, "throttled")
            raise ValidationError("Too many sign-in attempts. Try again in a minute.")
        try:
            cleaned = super().clean()
        except ValidationError:
            cache.set(key, (cache.get(key) or 0) + 1, self.WINDOW)
            record_admin_sign_in(self.request, username, "invalid credentials or not a staff account")
            raise

        user = self.get_user()
        if user is not None:
            workspace = getattr(user, "workspace", None)
            if workspace is not None and not workspace.is_active and not user.is_superuser:
                record_admin_sign_in(self.request, username, "workspace archived")
                raise ValidationError("This workspace is archived.")
            if user.mfa_enabled:
                code = (self.cleaned_data.get("otp") or "").strip()
                device = getattr(user, "mfa_device", None)
                ok = bool(code) and (
                    (device is not None and device.enabled and device.verify(code))
                    or user.verify_backup_code(code)
                )
                if not ok:
                    cache.set(key, (cache.get(key) or 0) + 1, self.WINDOW)
                    from audit.events import record_auth_event

                    record_auth_event(self.request, user, "mfa",
                                      "admin sign-in refused: two-factor code missing or wrong")
                    raise ValidationError(
                        "Enter a two-factor code or a backup code."
                    )
        record_admin_sign_in(self.request, username)
        return cleaned


admin.site.login_form = MfaAdminAuthenticationForm
admin.site.login_template = None

_stock_password_change = admin.site.password_change


def _password_change(request, extra_context=None):
    """The admin's own "Change password" page. Django's view saves through its own form, so the session-ending hook
    lives here, as on the user admin's password page; it acts only on a saved form (a 302)."""
    response = _stock_password_change(request, extra_context)
    if request.method == "POST" and response.status_code == 302 and request.user.is_authenticated:
        from accounts.session_views import end_all_sessions
        from audit.events import record_auth_event

        revoked = end_all_sessions(request.user)
        record_auth_event(request, request.user, "password",
                          f"password changed in the admin; {count_of(revoked, 'refresh token')} revoked and issued "
                          f"access tokens refused")
    return response


admin.site.password_change = _password_change

admin.site.register(Role)


@admin.register(Workspace)
class WorkspaceAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "created_at")
    # The fields decrypt on access, so a default form would show each organisation's webhook URL in plain text, and the
    # URL is the credential: set it through the API, which never reads it back.
    exclude = ("slack_webhook_url", "teams_webhook_url")

    # A workspace is archived, never deleted: deleting one takes every row it owns with it, its audit trail included.
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(WebAuthnCredential)
class WebAuthnCredentialAdmin(admin.ModelAdmin):
    list_display = ("user", "name", "algorithm", "sign_count", "created_at", "last_used_at", "suspect_at")
    readonly_fields = ("credential_id", "public_key", "algorithm", "sign_count", "aaguid",
                       "transports", "created_at", "last_used_at", "suspect_at", "suspect_reason")


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Compliance", {"fields": ("role", "job_title")}),)
    list_display = ("username", "email", "first_name", "last_name", "role", "is_staff")

    def user_change_password(self, request, id, form_url=""):
        """A password set here ends the account's sessions and is audited. This view saves through its own form without
        ``save_model``, so the session-ending hook lives here; it acts only on a saved form (a 302)."""
        from django.contrib.admin.utils import unquote

        response = super().user_change_password(request, id, form_url)
        if request.method == "POST" and response.status_code == 302:
            from accounts.session_views import end_all_sessions
            from audit.events import record_auth_event

            user = self.get_object(request, unquote(id))
            if user is not None:
                revoked = end_all_sessions(user)
                record_auth_event(request, user, "password",
                                  f"password set in the admin by {request.user.get_username()}; "
                                  f"{count_of(revoked, 'refresh token')} revoked and issued access tokens refused")
        return response
