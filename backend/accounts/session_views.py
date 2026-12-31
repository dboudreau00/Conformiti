"""Endpoints cookie mode needs. LogoutView requires authentication, but once the access cookie expires the SPA cannot
clear the HttpOnly refresh cookie, so sign-out takes anyone (CSRF-protected) and revokes opportunistically."""
from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from . import cookie_auth


class SessionView(APIView):
    """Tolerant probe: an anonymous visitor gets 200, not a 401 that would log a console error on every cold load."""
    authentication_classes = [cookie_auth.CookieJWTAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = []

    def get(self, request):
        user = request.user
        authenticated = bool(user and user.is_authenticated)
        # Dead access cookie plus live refresh cookie. A browser never sends that cookie here (its path is narrower),
        # so the SPA renews through POST /api/auth/token/renew/; this reports it to a client that does send it.
        renewable = bool(
            cookie_auth.cookie_mode()
            and not authenticated
            and request.COOKIES.get(cookie_auth.refresh_cookie_name())
        )
        response = Response({
            "transport": cookie_auth.transport(),
            "authenticated": authenticated,
            "renewable": renewable,
            "username": user.get_username() if authenticated else None,
        })
        # Seeds the readable CSRF cookie, so the first write after a cold load has a token to echo.
        if cookie_auth.cookie_mode():
            from django.middleware.csrf import get_token
            get_token(request)
        return response


class _SignOutAuthentication(cookie_auth.CookieJWTAuthentication):
    """An access cookie that is present but refused (superseded, its account deleted, its workspace archived) leaves
    the caller anonymous here. Raised, the refusal would answer 401 before the view ran, and the sign-out would clear
    no cookie and revoke no refresh token."""

    def authenticate(self, request):
        # A Bearer header is the caller's own to send or leave off, and a dead one is still refused: this is for the
        # cookie, which the browser attaches whatever state it is in.
        if self.get_header(request) is not None:
            return super().authenticate(request)
        try:
            return super().authenticate(request)
        except AuthenticationFailed:
            return None


class SessionClearView(APIView):
    """Sign out from any state (expired, absent, refused or live session); 200 whenever the CSRF check passes."""
    authentication_classes = [_SignOutAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = []

    def post(self, request):
        from audit.events import record_logout

        # Needs its own CSRF check: the one in cookie authentication only runs after an access cookie authenticates,
        # and this endpoint exists for when that cookie is gone. SameSite=Lax misses Chrome's 2-minute Lax+POST window.
        refused = cookie_auth.csrf_required(request)
        if refused:
            return cookie_auth.csrf_refusal(refused)

        revoked = 0
        token = None
        raw = (request.data.get("refresh")
               or request.COOKIES.get(cookie_auth.refresh_cookie_name()))
        if raw:
            try:
                token = RefreshToken(raw)
                token.blacklist()
                revoked = 1
            except TokenError:
                token = None
        # Also revoke the user's other outstanding tokens, so siblings do not outlive an expired access cookie.
        if request.user and request.user.is_authenticated:
            revoked += _blacklist_all(request.user)
            record_logout(request)
        elif token is not None:
            # Only the refresh token arrived (the access token had expired): still leave the sign-out in the trail.
            _record_logout_of(request, token)

        response = Response({"revoked": revoked, "detail": "Session cleared."})
        cookie_auth.clear_auth_cookies(response)
        cookie_auth.rotate_csrf(request)
        return response


def _record_logout_of(request, token):
    from django.contrib.auth import get_user_model
    from rest_framework_simplejwt.settings import api_settings

    from audit.events import LOGOUT, record_auth_event
    from . import tenancy

    with tenancy.unscoped():
        owner = get_user_model().objects.filter(
            **{api_settings.USER_ID_FIELD: token.payload.get(api_settings.USER_ID_CLAIM)}).first()
    if owner is not None:
        record_auth_event(request, owner, LOGOUT, "signed out")


def end_all_sessions(user):
    """End every session of the account, refresh and access halves: for the recovery paths (password change or reset,
    MFA reset), where a hijacked tab's access token must stop too (M-4). Sign-out uses ``_blacklist_all`` instead."""
    from django.contrib.auth import get_user_model
    from django.db import transaction
    from django.utils import timezone

    with transaction.atomic():
        # The account's row is held while its tokens are revoked, and a refresh holds it while it rotates one
        # (config/urls.py): a rotation in flight either finishes first, and its new token is revoked here, or waits
        # and finds its own token revoked. Unheld, it could hand out a fresh token just after this list was read.
        get_user_model()._base_manager.select_for_update().filter(pk=user.pk).first()
        # Floored to the second: ``iat`` is whole seconds, so a stamp with microseconds would refuse the token minted
        # in the same second, which is the one the person signing in again has just been handed.
        user.sessions_valid_from = timezone.now().replace(microsecond=0)
        user.save(update_fields=["sessions_valid_from"])
        return _blacklist_all(user)


def _blacklist_all(user):
    """Revoke every refresh token the account holds. Access tokens already issued keep working until they expire."""
    try:
        from rest_framework_simplejwt.token_blacklist.models import (
            BlacklistedToken, OutstandingToken,
        )
    except ImportError:  # pragma: no cover - the app is always installed here
        return 0
    # Two queries, not a few per token: an account that renews its session hourly holds a week or two of them, and
    # this runs at every sign-out. A token another request revokes between the two is left as it is (ignore_conflicts)
    # but is still counted in the number returned.
    pending = [BlacklistedToken(token_id=pk) for pk in
               OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True).values_list("pk", flat=True)]
    BlacklistedToken.objects.bulk_create(pending, ignore_conflicts=True)
    return len(pending)


class AuthConfigView(APIView):
    """What the SPA needs before anyone can sign in. Also where the CSRF cookie comes from: the login endpoint checks
    CSRF in cookie mode, and a visitor with no session has no token until this request sets one."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        from .oidc import config as oidc_config
        from .saml import config as saml_config

        sso = oidc_config()
        saml = saml_config()
        return Response({
            "transport": cookie_auth.transport(),
            "mfa": True,
            "password_min_length": getattr(settings, "PASSWORD_MIN_LENGTH", 12),
            "oidc": {"enabled": sso.enabled, "label": sso.label if sso.enabled else ""},
            "saml": {"enabled": saml.enabled, "label": saml.label if saml.enabled else ""},
        })
