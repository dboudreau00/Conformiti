"""0.9.5om review, owner decision: an access review's revocations ask the same last-administrator rule as the user
API and the Django admin (accounts.views.last_administrator_would_go) instead of a copy of it. What a review keeps,
and the reason it gives, are unchanged; tests_review_095oc.py holds those."""
from unittest import mock

from accounts import views as account_views
from governance.tests_review_095oc import LastAdministratorTests
from testutils import APITestBase


class SharedRuleTests(APITestBase):
    def test_each_revocation_asks_the_shared_rule_and_the_last_administrator_is_kept(self):
        with mock.patch.object(account_views, "last_administrator_would_go",
                               wraps=account_views.last_administrator_would_go) as rule:
            # The review tests_review_095oc builds: two administrators of Beta, both marked revoke.
            beta, _, _, applied = LastAdministratorTests.review_other_workspace(self, {"bea", "bex"})
        self.assertEqual([call.kwargs for call in rule.call_args_list], [{"active": False}, {"active": False}])
        self.assertEqual(len(applied["revoked"]), 1)
        self.assertEqual(applied["skipped"], [{"username": applied["skipped"][0]["username"],
                                               "reason": "this is the last active administrator"}])
        self.assertEqual(sum(LastAdministratorTests.active(self, beta, n) for n in ("bea", "bex")), 1)
