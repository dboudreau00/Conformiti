from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from rest_framework.exceptions import APIException, AuthenticationFailed, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts import cookie_auth
from accounts.serializers import MFATokenObtainPairSerializer
from accounts.session_views import AuthConfigView, SessionClearView, SessionView
from accounts.views import LogoutView
from audit.events import record_login_attempt

from .health import HealthView


class LoginRateThrottle(SimpleRateThrottle):
    """Per-IP login limit. ``ScopedRateThrottle`` would read ``throttle_scope`` from views that do not define it,
    which would leave the endpoint unthrottled."""
    scope = "login"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class ThrottledTokenObtainPairView(TokenObtainPairView):
    """Login endpoint: per-IP throttle, optional TOTP, every attempt audited. In cookie mode it checks CSRF itself,
    because the usual check only guards a request that already carries a session (login CSRF)."""
    throttle_classes = [LoginRateThrottle]
    serializer_class = MFATokenObtainPairSerializer

    def throttled(self, request, wait):
        """DRF refuses a throttled attempt before ``post`` runs, so record it here, once per client address and minute
        so a flood of refused attempts is not a flood of writes."""
        from django.core.cache import cache

        ident = LoginRateThrottle().get_ident(request)
        if cache.add(f"login-throttled-audit:{ident}", 1, 60):
            record_login_attempt(request, Response(status=429))
        super().throttled(request, wait)

    def post(self, request, *args, **kwargs):
        refused = cookie_auth.csrf_required(request)
        if refused:
            return cookie_auth.csrf_refusal(refused)
        try:
            response = super().post(request, *args, **kwargs)
        except APIException as exc:
            # A rejected password or OTP is an exception, not a response: render it so the failure is still audited.
            response = self.handle_exception(exc)
        record_login_attempt(request, response)
        if cookie_auth.cookie_mode() and response.status_code == 200:
            cookie_auth.set_auth_cookies(
                response, response.data.get("access"), response.data.get("refresh"))
            # Tokens leave only in Set-Cookie: in the body too, they would hand script what HttpOnly hides.
            response.data = {"authenticated": True}
            cookie_auth.rotate_csrf(request)
        return response


class RefreshRateThrottle(SimpleRateThrottle):
    scope = "refresh"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = [RefreshRateThrottle]

    @staticmethod
    def _hold_account(request):
        """Hold the row of the account the token names while it is rotated, as ``end_all_sessions`` does while it
        revokes: the two then run one after the other. The token is only read here; the rotation verifies it."""
        from django.contrib.auth import get_user_model
        from rest_framework_simplejwt.exceptions import TokenError
        from rest_framework_simplejwt.settings import api_settings
        from rest_framework_simplejwt.tokens import RefreshToken

        try:
            claimed = RefreshToken(str(request.data.get("refresh") or ""), verify=False).payload.get(
                api_settings.USER_ID_CLAIM)
        except (TokenError, ValueError, TypeError, AttributeError):
            return
        if claimed is not None:
            try:
                get_user_model()._base_manager.select_for_update().filter(
                    **{api_settings.USER_ID_FIELD: claimed}).first()
            except (ValueError, TypeError):
                return

    def post(self, request, *args, **kwargs):
        refused = cookie_auth.csrf_required(request)
        if refused:
            return cookie_auth.csrf_refusal(refused)
        if cookie_auth.cookie_mode() and not request.data.get("refresh"):
            cookie = request.COOKIES.get(cookie_auth.refresh_cookie_name())
            if cookie:
                # A form body is an immutable QueryDict: work on a copy.
                data = request.data.copy()
                data["refresh"] = cookie
                request._full_data = data
        try:
            with transaction.atomic():
                self._hold_account(request)
                response = super().post(request, *args, **kwargs)
        except ObjectDoesNotExist:
            # The account was deleted since the token was issued. A 401 sends the person to sign-in; the lookup's own
            # error would be a 500, which a client reads as the server being down.
            raise InvalidToken("This session has ended. Sign in again.")
        if cookie_auth.cookie_mode() and response.status_code == 200:
            cookie_auth.set_auth_cookies(
                response, response.data.get("access"), response.data.get("refresh"))
            response.data = {"renewed": True}
        return response


class RenewRateThrottle(RefreshRateThrottle):
    """The refresh limit, counted only for requests that carry a refresh cookie: an anonymous cold load has nothing to
    guess at, and must not use up the allowance of everyone behind the same address."""

    def allow_request(self, request, view):
        if not request.COOKIES.get(cookie_auth.refresh_cookie_name()):
            return True
        return super().allow_request(request, view)


class TokenRenewView(ThrottledTokenRefreshView):
    """The cold-load renewal. The refresh cookie's path covers this URL and not ``/api/auth/session/``, so it is where
    a reload with a lapsed access cookie can trade the live refresh cookie for a new one. 200 for every outcome but a
    CSRF failure or the throttle: 'no session to renew' is the ordinary answer for a visitor, not an error for the
    console. A dead token leaves the cookies alone,
    because a second tab may have just rotated them."""
    throttle_classes = [RenewRateThrottle]

    def post(self, request, *args, **kwargs):
        if not cookie_auth.cookie_mode():
            return Response({"renewed": False})
        refused = cookie_auth.csrf_required(request)
        if refused:
            return cookie_auth.csrf_refusal(refused)
        if not request.COOKIES.get(cookie_auth.refresh_cookie_name()):
            return Response({"renewed": False})
        try:
            return super().post(request, *args, **kwargs)
        except (AuthenticationFailed, ValidationError, ObjectDoesNotExist):
            # A dead token (InvalidToken is an AuthenticationFailed), or an account deleted or switched off since the
            # cookie was issued: there is no session to renew either way.
            return Response({"renewed": False})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/auth/token/", ThrottledTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/auth/token/refresh/", ThrottledTokenRefreshView.as_view(), name="token_refresh"),
    path("api/auth/token/renew/", TokenRenewView.as_view(), name="token_renew"),
    path("api/auth/logout/", LogoutView.as_view(), name="logout"),
    path("api/auth/session/", SessionView.as_view(), name="session"),
    path("api/auth/session/clear/", SessionClearView.as_view(), name="session_clear"),
    # The refresh cookie's path covers only this URL, so it is the one sign-out that can revoke the token once the
    # access cookie has expired (REVIEWS.md (0.9.5 review), S-7).
    path("api/auth/token/clear/", SessionClearView.as_view(), name="token_clear"),
    path("api/auth/config/", AuthConfigView.as_view(), name="auth_config"),
    path("api/", include("accounts.urls")),
    path("api/", include("audit.urls")),
    path("api/", include("notifications.urls")),
    path("api/", include("compliance.urls")),
    path("api/", include("documents.urls")),
    path("api/", include("calendar_app.urls")),
    path("api/", include("analytics.urls")),
    path("api/", include("governance.urls")),
    path("api/", include("integrations.urls")),
    path("api/", include("attestations.urls")),
    path("api/", include("vendors.urls")),
]

if settings.DEBUG and not getattr(settings, "USE_S3", False):
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
