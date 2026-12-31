from django import forms
from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.admin.forms import AdminPasswordChangeForm as AdminOwnPasswordChangeForm
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminPasswordChangeForm, UserChangeForm
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import reverse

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

class _SavesThePasswordOnly:
    """Django's password forms save the whole account as the request read it, which would undo a deactivation, a
    demotion or a removed capability made in between: these save the password and nothing else."""

    def save(self, commit=True):
        user = super().save(commit=False)
        if commit:
            user.save(update_fields=["password"])
        return user


class OwnPasswordChangeForm(_SavesThePasswordOnly, AdminOwnPasswordChangeForm):
    """The admin's own "Change password" page."""


class UserPasswordForm(_SavesThePasswordOnly, AdminPasswordChangeForm):
    """The user admin's password page."""


def _password_change(request, extra_context=None):
    """The admin's own "Change password" page: Django's view, with a form that saves only the password. The
    session-ending hook lives here, as on the user admin's password page; it acts only on a saved form (a 302)."""
    from django.contrib.auth.views import PasswordChangeView
    from django.urls import reverse

    site = admin.site
    defaults = {
        "form_class": OwnPasswordChangeForm,
        "success_url": reverse("admin:password_change_done", current_app=site.name),
        "extra_context": {**site.each_context(request), **(extra_context or {})},
    }
    if site.password_change_template is not None:
        defaults["template_name"] = site.password_change_template
    request.current_app = site.name
    response = PasswordChangeView.as_view(**defaults)(request)
    if request.method == "POST" and response.status_code == 302 and request.user.is_authenticated:
        from accounts.session_views import end_all_sessions
        from audit.events import record_auth_event

        revoked = end_all_sessions(request.user)
        record_auth_event(request, request.user, "password",
                          f"password changed in the admin; {count_of(revoked, 'refresh token')} revoked and issued "
                          f"access tokens refused")
    return response


admin.site.password_change = _password_change


class SavesOnlyWhatChanged:
    """A change saved on the admin site writes only the fields the person changed on the page: a full save writes every
    other field back as the page read it, undoing a deactivation, a demotion or a removed capability made in between.
    Shared with the control, calendar and Jira pages."""

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if obj is not None:
            # The page carries the values it was opened with, and "changed" is measured against those, not against
            # the record as it stands when the page is sent back.
            for field in form.base_fields.values():
                if not field.disabled:  # a disabled field (the password hash) is never put in the page
                    field.show_hidden_initial = True
        return form

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        obj.save(update_fields=self.fields_to_save(obj, form.changed_data))

    @staticmethod
    def fields_to_save(obj, changed):
        """The concrete fields in ``changed``, with any ``auto_now`` stamp (an "updated at") once there is one."""
        concrete = {field.name for field in obj._meta.concrete_fields}
        names = [name for name in changed if name in concrete]
        if names:
            names += [field.name for field in obj._meta.concrete_fields
                      if getattr(field, "auto_now", False) and field.name not in names]
        return names


class SavesOnlyWhatChangedInline:
    """The same rule for the rows an inline edits on a parent's page: each existing row writes only the fields changed
    in it, measured against the values the page was opened with. A row nobody touched is not saved at all."""

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        for field in formset.form.base_fields.values():
            if not field.disabled:
                field.show_hidden_initial = True

        class OnlyWhatChanged(formset):
            def save_existing(self, form, obj, commit=True):
                if not commit:
                    return super().save_existing(form, obj, commit=commit)
                # The form has already put its values on ``obj``; only the changed ones are written.
                obj.save(update_fields=SavesOnlyWhatChanged.fields_to_save(obj, form.changed_data))
                return obj

        return OnlyWhatChanged


class _LastAdministrator(Exception):
    """A deletion the last-administrator rule refused. Raised inside the admin's transaction, so its log entries go
    with it, and answered outside it with the admin's own error message."""


def _delete_selected_keeping_an_administrator(modeladmin, request, queryset):
    """The admin's own "delete selected", in one transaction: a deletion the last-administrator rule refuses takes its
    log entries back with it, nothing is deleted, and the page says why."""
    try:
        with transaction.atomic():
            return delete_selected(modeladmin, request, queryset)
    except _LastAdministrator as exc:
        modeladmin.message_user(request, f"{exc} Nothing was deleted.", messages.ERROR)
        return None


class DeletesKeepingAnAdministrator:
    """Deletions on an admin page (the delete page and "delete selected") held to the API's last-administrator rule.
    ``delete_keeping_an_administrator`` takes the API's lock, then judges and deletes one row at a time, so each check
    sees the rows deleted before it; a refusal raises _LastAdministrator and nothing is deleted."""

    def delete_keeping_an_administrator(self, objs):
        raise NotImplementedError

    def delete_model(self, request, obj):
        self.delete_keeping_an_administrator([obj])

    def delete_queryset(self, request, queryset):
        self.delete_keeping_an_administrator(queryset)

    def delete_view(self, request, object_id, extra_context=None):
        try:
            return super().delete_view(request, object_id, extra_context)
        except _LastAdministrator as exc:
            # The delete ran in the admin's transaction, which the refusal has rolled back.
            self.message_user(request, str(exc), messages.ERROR)
            opts = self.opts
            return HttpResponseRedirect(reverse(f"admin:{opts.app_label}_{opts.model_name}_change",
                                                args=(object_id,), current_app=self.admin_site.name))

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            _func, name, description = actions["delete_selected"]
            actions["delete_selected"] = (_delete_selected_keeping_an_administrator, name, description)
        return actions


class RoleChangeKeepsAnAdministrator(forms.ModelForm):
    """The role page's form: taking user management away from a role (unticking it, or making the role an auditor
    role) is judged by the API's rule after the API's locks, in the API's order, and refused with the API's words."""

    def clean(self):
        cleaned = super().clean()
        changed = set(self.changed_data)
        if self.instance.pk and changed & {"can_manage_users", "is_auditor"}:
            from accounts import views

            views.lock_administrators()
            current = Role.objects.select_for_update(no_key=True).filter(pk=self.instance.pk).first()
            if current is None:
                raise forms.ValidationError("This role was deleted while the page was open.")
            if views.administrator_role_would_go(
                    current,
                    manages=cleaned.get("can_manage_users") if "can_manage_users" in changed else views.KEEP,
                    auditor=cleaned.get("is_auditor") if "is_auditor" in changed else views.KEEP):
                raise forms.ValidationError(views.ROLE_LAST_ADMINISTRATOR)
        return cleaned


@admin.register(Role)
class RoleAdmin(DeletesKeepingAnAdministrator, SavesOnlyWhatChanged, admin.ModelAdmin):
    """The role pages hold to the API's last-administrator rule, as the user pages do."""

    form = RoleChangeKeepsAnAdministrator

    def delete_keeping_an_administrator(self, roles):
        from accounts import views

        views.lock_administrators()
        for role in roles:
            current = Role.objects.select_for_update().filter(pk=role.pk).first()
            if current is None:
                continue
            if views.administrator_role_would_go(current, deleted=True):
                raise _LastAdministrator(f"{current.name}: {views.ROLE_LAST_ADMINISTRATOR_DELETE}")
            current.delete()


# Saves only what changed, like the user and role pages: a whole save writes back every field as the page was opened,
# undoing an archive or a renamed slug made meanwhile.
@admin.register(Workspace)
class WorkspaceAdmin(SavesOnlyWhatChanged, admin.ModelAdmin):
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


def _removes_last_administrator(pk, cleaned, changed):
    """The API's rule (``accounts.views.last_administrator_would_go``) for a change saved on the user page, judged after
    the same lock, in the same order: lock the administrators, read the user as it stands, then decide. The page's
    transaction holds the lock until the save that follows."""
    from accounts import views

    views.lock_administrators()
    current = views.current_user(pk)
    if current is None:
        raise forms.ValidationError("This account was deleted while the page was open.")
    return views.last_administrator_would_go(
        current,
        active=not ("is_active" in changed and cleaned.get("is_active") is False),
        role=cleaned.get("role") if "role" in changed else views.KEEP,
        superuser=cleaned.get("is_superuser") if "is_superuser" in changed else views.KEEP,
    )


class UserChangeKeepsAnAdministrator(UserChangeForm):
    """The user page's form: a change to the active flag, the role or superuser status is judged by the API's rule
    before it is saved, and refused with the API's words."""

    def clean(self):
        cleaned = super().clean()
        changed = set(self.changed_data)
        if self.instance.pk and changed & {"is_active", "role", "is_superuser"}:
            from accounts.views import LAST_ADMINISTRATOR

            if _removes_last_administrator(self.instance.pk, cleaned, changed):
                raise forms.ValidationError(LAST_ADMINISTRATOR)
        return cleaned


@admin.register(User)
class CustomUserAdmin(DeletesKeepingAnAdministrator, SavesOnlyWhatChanged, UserAdmin):
    """The user pages hold to the API's rules for administrators: a save or a deletion that would leave the workspace
    without an active administrator is refused, after the same lock and by the same rule."""

    fieldsets = UserAdmin.fieldsets + (("Compliance", {"fields": ("role", "job_title")}),)
    list_display = ("username", "email", "first_name", "last_name", "role", "is_staff")
    change_password_form = UserPasswordForm

    form = UserChangeKeepsAnAdministrator

    def delete_keeping_an_administrator(self, users):
        from accounts import views

        views.lock_administrators()
        for user in users:
            current = views.current_user(user.pk)
            if current is None:
                continue
            if views.last_administrator_would_go(current, active=False, superuser=False):
                raise _LastAdministrator(f"{current.get_username()}: {views.LAST_ADMINISTRATOR_DELETE}")
            current.delete()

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
