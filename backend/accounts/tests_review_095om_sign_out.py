"""0.9.5om review, phase B: revoking an account's refresh tokens costs two queries, not a few per token.

Every sign-out, password change and session reset revoked the account's outstanding tokens one at a time, a lookup and
an insert apiece. An account that renews its session every hour holds a week or two of them until the weekly flush,
so a sign-out ran hundreds of queries. The count it reports is still the tokens it revoked."""
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.session_views import _blacklist_all, end_all_sessions
from testutils import APITestBase


class RevokeAllTests(APITestBase):
    def issue(self, user, n):
        return [RefreshToken.for_user(user) for _ in range(n)]

    def revoked_with_queries(self, user):
        with CaptureQueriesContext(connection) as queries:
            revoked = _blacklist_all(user)
        return revoked, len(queries.captured_queries)

    def test_the_queries_do_not_grow_with_the_tokens(self):
        self.issue(self.viewer, 2)
        _, few = self.revoked_with_queries(self.viewer)
        self.issue(self.viewer, 30)
        revoked, many = self.revoked_with_queries(self.viewer)
        self.assertEqual(revoked, 30)
        self.assertEqual(many, few)

    def test_every_token_is_revoked_once_and_counted_once(self):
        tokens = self.issue(self.viewer, 3)
        tokens[0].blacklist()
        other = self.issue(self.manager, 1)
        self.assertEqual(_blacklist_all(self.viewer), 2)
        self.assertEqual(BlacklistedToken.objects.filter(token__user=self.viewer).count(), 3)
        self.assertEqual(_blacklist_all(self.viewer), 0)
        self.assertFalse(BlacklistedToken.objects.filter(token__jti=other[0]["jti"]).exists())

    def test_a_revoked_token_no_longer_renews(self):
        refresh = str(self.issue(self.viewer, 1)[0])
        self.assertEqual(end_all_sessions(self.viewer), 1)
        response = self.client_for().post("/api/auth/token/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(OutstandingToken.objects.filter(user=self.viewer).count(), 1)
