from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from rest_framework import viewsets
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from config.saving import drop_unchanged
from notifications.wording import count_of

from .models import MfaDevice, Role
from . import mfa as mfa_lib
from .permissions import CanManageUsers
from .reauth import reauthenticated
from .serializers import (
    PasswordChangeSerializer,
    ProfileUpdateSerializer,
    RoleSerializer,
    UserSerializer,
    UserWriteSerializer,
)

User = get_user_model()


def lock_administrators():
    """Row-lock the active administrators before a check that one of them can go. Two requests that each remove an
    administrator are then taken one after the other, and the second looks again at what the first left. The check and
    the write run in the same transaction. SQLite takes no row locks, and already runs one writer at a time.

    NO KEY UPDATE: it still makes those requests, and any change to or deletion of an administrator, wait, but not a
    row elsewhere that names an administrator (an audit entry by them, say), whose reference PostgreSQL checks at
    commit with a lock FOR UPDATE would block: that request could be holding the very row this one waits for."""
    return list(
        User.objects.select_for_update(of=("self",), no_key=True).filter(is_active=True)
        .filter(Q(is_superuser=True) | Q(role__can_manage_users=True, role__is_auditor=False))
        .values_list("pk", flat=True)
    )


def current_user(pk):
    """The user as it stands now, read inside the caller's transaction after the locks it took. A change that waited on
    lock_administrators() decides and saves from this, not from the copy it read before waiting, which would write back
    what the change it waited for had just changed. No lock of its own: an administrator's row is already held by
    lock_administrators(), and the write that follows saves only the fields it sets."""
    return User.objects.select_related("role").filter(pk=pk).first()


def other_active_administrator(user):
    """Whether an active superuser or non-auditor user manager other than ``user`` is left in this workspace: the
    last-administrator test every path that can remove one shares."""
    return (
        User.objects.filter(is_active=True)
        .exclude(pk=user.pk)
        .filter(Q(is_superuser=True) | Q(role__can_manage_users=True, role__is_auditor=False))
        .exists()
    )


LAST_ADMINISTRATOR = "This is the last active administrator. Assign the role to someone else before removing it."
LAST_ADMINISTRATOR_DELETE = "This is the last active administrator and cannot be deleted."
KEEP = object()  # a value the change leaves as it is


def administrator_role(role):
    """Whether holding ``role`` makes an account an administrator: it manages users and is not an auditor role, which
    holds no capability whatever it stores (``User._cap``). The test other_active_administrator() makes in SQL."""
    return bool(role and role.can_manage_users and not role.is_auditor)


def last_administrator_would_go(current, *, active=True, role=KEEP, superuser=KEEP):
    """Whether a change to ``current`` would take away the workspace's last active administrator: the rule the API and
    the Django admin share. ``current`` is the user as it stands now, read after lock_administrators(); the keywords
    are what the change sets (``active=False`` for a deactivation or a deletion; ``superuser=False`` for a deletion or
    a demotion), and anything left as KEEP stays as it is. A superuser who stays one is not judged: the API never
    changes or deletes one through this rule."""
    superuser = current.is_superuser if superuser is KEEP else superuser
    if current.is_superuser and superuser:
        return False
    if not (current.is_superuser or administrator_role(current.role)):
        return False
    role = current.role if role is KEEP else role
    stays = active and (superuser or administrator_role(role))
    return not stays and not other_active_administrator(current)


ROLE_LAST_ADMINISTRATOR = ("Removing user management from this role would leave no active administrator. Give "
                           "another account a role that manages users first.")
ROLE_LAST_ADMINISTRATOR_DELETE = ("Deleting this role would leave no active administrator. Give another account a "
                                  "role that manages users first.")


def administrator_remains_without(role):
    """Whether an active superuser, or an active account whose role is another one that manages users, is left."""
    return (
        User.objects.filter(is_active=True)
        .filter(Q(is_superuser=True)
                | (Q(role__can_manage_users=True, role__is_auditor=False) & ~Q(role=role)))
        .exists()
    )


def administrator_role_would_go(current, *, manages=KEEP, auditor=KEEP, deleted=False):
    """Whether a change to role ``current`` (or its deletion) would leave the workspace with no active administrator:
    the rule the API and the Django admin share. ``current`` is the role as it stands, read after
    lock_administrators(). Judged only when the change takes user management away: ``manages=False``, ``auditor=True``
    on a role that was not an auditor role, or ``deleted``; anything left as KEEP stays as it is."""
    takes_away = deleted or manages is False or (auditor is True and not current.is_auditor)
    if not (administrator_role(current) and takes_away):
        return False
    return not administrator_remains_without(current)


class RoleViewSet(viewsets.ModelViewSet):
    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = [CanManageUsers]

    def perform_update(self, serializer):
        # Built-in roles are the documented baseline: their capability flags cannot be rewritten through the API.
        if serializer.instance.is_system:
            changed = {
                k for k, v in serializer.validated_data.items()
                if k.startswith(("can_", "is_")) and getattr(serializer.instance, k) != v
            }
            if changed:
                raise PermissionDenied(
                    "The capabilities of built-in roles are fixed. Create a custom role "
                    "with the capabilities you need and assign it instead."
                )
        # No change may leave the workspace without an active administrator; dropping can_manage_users from a custom
        # role would otherwise bypass the user-level guard.
        role = serializer.instance
        # Judged against the copy this request read, before the fresh one is swapped in below: a value sent back as it
        # was read is no change, and must not overwrite what another edit committed meanwhile.
        drop_unchanged(role, serializer.validated_data)
        removing = serializer.validated_data.get("can_manage_users", True) is False
        with transaction.atomic():
            if removing:
                lock_administrators()
            # The role as it stands now, held until this edit commits: two edits of one role take turns, and each
            # checks and saves from what the other left, not from the copy it read before.
            current = Role.objects.select_for_update(no_key=True).filter(pk=role.pk).first()
            if current is None:
                raise NotFound()
            if administrator_role_would_go(current, manages=serializer.validated_data.get("can_manage_users", KEEP)):
                raise PermissionDenied(ROLE_LAST_ADMINISTRATOR)
            serializer.instance = current
            # The auditor rule again, against the role as it is now.
            serializer.validate(dict(serializer.validated_data))
            serializer.save()

    def perform_destroy(self, instance):
        if instance.is_system:
            raise PermissionDenied("Built-in roles cannot be deleted.")
        if instance.users.exists():
            raise ValidationError(
                {"detail": "This role is assigned to users. Reassign them first."}
            )
        instance.delete()


class _MfaThrottle(SimpleRateThrottle):
    """Per-identity limit on the routes that take the password or a code as proof: the MFA endpoints and the password
    change. Not ScopedRateThrottle, which reads ``throttle_scope`` from a view and would silently not apply to these
    APIViews."""
    scope = "mfa"

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = request.user.pk
        else:
            ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


def _platform_account(user):
    """A superuser, or a staff account: either signs in to the Django admin, which sees every workspace."""
    return user.is_superuser or user.is_staff


class UserViewSet(viewsets.ModelViewSet):
    # Ordered because the list is paginated: unordered, a page boundary can repeat or skip a person.
    # With what each row reads (workspace, authenticator, passkeys): every owner and assignee picker fetches this list.
    queryset = (User.objects.select_related("role", "workspace", "mfa_device").prefetch_related("passkeys")
                .order_by("username", "pk"))
    permission_classes = [CanManageUsers]
    search_fields = ["username", "email", "first_name", "last_name"]
    filterset_fields = ["role", "is_active"]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return UserWriteSerializer
        return UserSerializer

    def perform_update(self, serializer):
        target = serializer.instance
        actor = self.request.user
        data = serializer.validated_data

        if _platform_account(target) and not actor.is_superuser:
            raise PermissionDenied("Only an administrator who works across workspaces can change this account.")

        if target.pk == actor.pk:
            # Setting a password here asks for no proof, so on the caller's own account it would step around the
            # current-password check: a stolen session could take the account over with one request.
            if data.get("password"):
                raise PermissionDenied("Change your own password in Settings, where it asks for the current one.")
            if "is_active" in data and data["is_active"] is False:
                raise PermissionDenied("You cannot deactivate your own account.")
            if "role" in data and data["role"] != target.role:
                raise PermissionDenied("You cannot change your own role. Ask another administrator.")

        # Only what this request changes against the copy it read; the password is always a change. Done before the
        # account is re-read below, so a value sent back as it was read cannot overwrite a change made meanwhile.
        drop_unchanged(target, data, keep=("password",))
        deactivating = data.get("is_active") is False
        with transaction.atomic():
            # Taken for any deactivation or role change, whatever the copy read before says the role is, so the check
            # below reads a role no other removal is changing.
            if (deactivating or "role" in data) and not target.is_superuser:
                lock_administrators()
            # Decided and saved from the user as it is now, not as it was read before any wait.
            current = current_user(target.pk)
            if current is None:
                raise NotFound()
            if last_administrator_would_go(current, active=not deactivating, role=data.get("role", KEEP)):
                raise PermissionDenied(LAST_ADMINISTRATOR)
            serializer.instance = current
            serializer.save()

    @action(detail=True, methods=["post"])
    def reset_mfa(self, request, pk=None):
        target = self.get_object()
        if _platform_account(target) and not request.user.is_superuser:
            raise PermissionDenied(
                "Only an administrator who works across workspaces can reset two-factor for this account.")
        # The caller's own factors come off in Settings, which asks for the password or a code first.
        if target.pk == request.user.pk:
            raise PermissionDenied("Turn off your own two-factor in Settings, where it asks you to confirm first.")
        device = getattr(target, "mfa_device", None)
        if device:
            device.delete()
        # Passkeys go too: the recovery path for a person whose only remaining key was flagged as cloned.
        removed = target.passkeys.count()
        target.passkeys.all().delete()
        target.backup_codes.all().delete()
        from accounts.session_views import end_all_sessions
        from audit.events import record_auth_event

        # A compromised or lost second factor: the existing sessions go too.
        end_all_sessions(target)
        record_auth_event(request, target, "mfa",
                          f"two-factor reset by {request.user.get_username()}: two-factor app "
                          f"{'removed' if device else 'absent'}, {count_of(removed, 'passkey')} removed, "
                          f"sessions revoked")
        return Response({"detail": f"Two-factor reset for {target.get_username()}.", "mfa_enabled": False})

    def perform_destroy(self, instance):
        actor = self.request.user
        if instance.pk == actor.pk:
            raise PermissionDenied("You cannot delete your own account.")
        if instance.is_superuser:
            raise PermissionDenied(
                "An administrator who works across workspaces cannot be deleted here. Deactivate the account instead.")
        if instance.is_staff and not actor.is_superuser:
            raise PermissionDenied("Only an administrator who works across workspaces can delete this account.")
        with transaction.atomic():
            # Always, and before anything the delete reaches: the check reads a role no other removal is changing.
            lock_administrators()
            current = current_user(instance.pk)
            if current is None:
                return
            if last_administrator_would_go(current, active=False):
                raise PermissionDenied(LAST_ADMINISTRATOR_DELETE)
            current.delete()

    @action(detail=False, methods=["get", "patch"], permission_classes=[IsAuthenticated])
    def me(self, request):
        """The caller's own profile. PATCH touches only safe fields: role and active status never change here."""
        if request.method == "PATCH":
            ser = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
            ser.is_valid(raise_exception=True)
            ser.save()
        return Response(UserSerializer(request.user).data)

    # Throttled with the reauth routes: the current-password check here is the same proof they take.
    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated], throttle_classes=[_MfaThrottle])
    def change_password(self, request):
        ser = PasswordChangeSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response({"detail": "Password updated."})


class LogoutView(APIView):
    """Blacklist the caller's refresh token; the access token expires on its own. Idempotent: an already-revoked or
    malformed token still answers 200, so the client can always finish clearing its local state."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from audit.events import record_logout

        refresh = request.data.get("refresh")
        revoked = False
        if refresh:
            try:
                RefreshToken(refresh).blacklist()
                revoked = True
            except TokenError:
                pass
        record_logout(request)
        return Response({"detail": "Signed out.", "refresh_revoked": revoked})


WRONG_CODE = "That code isn't valid. Check the code and try again."
REAUTH_OR_CODE = "Confirm your password, or enter a two-factor code."


def _reauth_required(detail):
    return Response({"detail": detail, "code": "reauth_required"}, status=403)


class MfaStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from . import passkeys

        device = getattr(request.user, "mfa_device", None)
        factors = passkeys.factors(request.user)
        return Response({
            "enabled": bool(device and device.enabled),
            "pending": bool(device and not device.enabled),
            "backup_codes_remaining": request.user.backup_codes_remaining,
            "passkeys": request.user.passkeys.count(),
            "passkeys_suspect": factors["passkey_suspect"],
            # Whether signing in takes a second factor at all.
            "second_factor": request.user.mfa_enabled,
        })


class MfaSetupView(APIView):
    """Begin enrollment: (re)issue a pending secret and its otpauth URI; the device stays disabled until verified."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [_MfaThrottle]

    def post(self, request):
        device = getattr(request.user, "mfa_device", None)
        if device and device.enabled:
            return Response({"detail": "Two-factor is already on. Turn it off first to set it up again."}, status=400)
        # Asked here as well as at /verify/, so nobody scans a QR code only to be turned away. Without it a hijacked
        # session could enrol the attacker's authenticator and lock the owner out. A passkey enrolment asks the same.
        if not reauthenticated(request):
            return _reauth_required("Confirm your password to set up two-factor.")
        secret = mfa_lib.generate_secret()
        if device:
            device.secret = secret
            device.confirmed_at = None
            device.save(update_fields=["secret", "confirmed_at"])
        else:
            device = MfaDevice.objects.create(user=request.user, secret=secret)
        account = request.user.email or request.user.get_username()
        return Response({
            "secret": secret,
            "otpauth_uri": mfa_lib.otpauth_uri(secret, account),
        })


class MfaVerifyView(APIView):
    """Confirm a code to switch two-factor on; returns the backup codes, shown exactly once."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [_MfaThrottle]

    def post(self, request):
        device = getattr(request.user, "mfa_device", None)
        if not device:
            return Response({"detail": "Start setup first."}, status=400)
        if device.enabled:
            return Response({"detail": "Two-factor is already on."}, status=400)
        if not reauthenticated(request):
            return _reauth_required("Confirm your password to turn on two-factor.")
        code = str(request.data.get("code") or "").strip()
        # device.verify, not mfa_lib.verify: it spends the time step, so the code that switched the factor on cannot
        # be replayed to sign in.
        if not device.verify(code):
            return Response({"detail": WRONG_CODE}, status=400)
        from django.utils import timezone
        device.enabled = True
        device.confirmed_at = timezone.now()
        device.save(update_fields=["enabled", "confirmed_at"])
        # Codes belong to the account: unused ones from a passkey enrolment are kept, not silently replaced.
        codes = None
        if request.user.backup_codes_remaining == 0:
            codes = request.user.issue_backup_codes()
        from audit.events import record_auth_event

        record_auth_event(request, request.user, "mfa",
                          "two-factor app enrolled" + ("; backup codes issued" if codes else ""))
        return Response({"enabled": True, "backup_codes": codes,
                         "backup_codes_remaining": request.user.backup_codes_remaining})


class MfaDisableView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [_MfaThrottle]

    def post(self, request):
        if not reauthenticated(request):
            return _reauth_required(REAUTH_OR_CODE)
        device = getattr(request.user, "mfa_device", None)
        if device:
            device.delete()
        # With no second factor left, backup codes have nothing to back up.
        codes_gone = not request.user.passkeys.exists()
        if codes_gone:
            request.user.backup_codes.all().delete()
        from audit.events import record_auth_event

        record_auth_event(request, request.user, "mfa",
                          ("two-factor app removed" if device else "two-factor app off (none enrolled)")
                          + ("; backup codes deleted" if codes_gone else ""))
        return Response({"enabled": False})


class MfaBackupCodesView(APIView):
    """Regenerate backup codes, invalidating the old set, for anyone with a second factor (app or passkey)."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [_MfaThrottle]

    def post(self, request):
        if not request.user.mfa_enabled:
            return Response({"detail": "Set up two-factor or add a passkey first."}, status=400)
        if not reauthenticated(request):
            return _reauth_required(REAUTH_OR_CODE)
        codes = request.user.issue_backup_codes()
        from audit.events import record_auth_event

        record_auth_event(request, request.user, "mfa",
                          "backup codes regenerated (the previous set no longer works)")
        return Response({"backup_codes": codes})
