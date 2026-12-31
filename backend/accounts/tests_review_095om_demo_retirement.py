"""0.9.5om review, phase B, remove_demo_data and bootstrap_demo.

The demo's access review goes by the seeder's record once its accounts are deleted; one seeded before the record
existed, or a real review named for a quarter, stays and is reported, because the name alone is any quarter's review.
A retired demo account's sessions end with it, so ``bootstrap_demo --force`` gives it a new password without bringing
back the tokens it held, and the revival writes only the fields it sets."""
import os
import tempfile
import time
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from audit.models import AuditLog
from governance.models import AccessReview, AccessReviewItem
from testutils import make_user

User = get_user_model()
SEEDED = "demo-seeded"   # bootstrap_demo.SEEDED_OBJECT_TYPE
DEMO_USERNAMES = ["admin", "mia", "owen", "aria", "val"]
KEPT = "Access reviews named like the demo's kept, as nothing shows the demo made them: "
WOULD_KEEP = "Access reviews named like the demo's that would be kept, as nothing shows the demo made them: "


class DemoBase(TestCase):
    """The demo as the entrypoint seeds it, and an administrator of the organisation's own. No tests of its own: they
    would run again under each class here."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"DEMO_PASSWORD": "DemoPass123!"})
        env.start()
        self.addCleanup(env.stop)
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        media_root = override_settings(MEDIA_ROOT=media.name)
        media_root.enable()
        self.addCleanup(media_root.disable)
        call_command("seed_frameworks", "--with-folders", verbosity=0, stdout=StringIO())
        self.boot()
        # remove_demo_data refuses to leave the workspace without an administrator of its own.
        self.boss = make_user("realadmin", superuser=True)

    @staticmethod
    def boot(*args):
        out = StringIO()
        call_command("bootstrap_demo", *args, stdout=out)
        return out.getvalue()

    @staticmethod
    def remove(*args):
        out = StringIO()
        call_command("remove_demo_data", *args, stdout=out)
        return out.getvalue()

    @staticmethod
    def delete_demo_accounts():
        User.objects.filter(username__in=DEMO_USERNAMES).delete()


class DemoAccessReviewTests(DemoBase):
    def setUp(self):
        super().setUp()
        self.review = AccessReview.objects.get()
        self.assertGreaterEqual(self.review.items.count(), 5)

    def assert_review_gone(self):
        self.assertFalse(AccessReview.objects.filter(pk=self.review.pk).exists())
        self.assertFalse(AccessReviewItem.objects.filter(review_id=self.review.pk).exists())

    def test_the_seeder_records_the_review_it_makes(self):
        recorded = AuditLog.objects.filter(object_type=SEEDED, object_id="reviews").values_list("detail", flat=True)
        self.assertEqual(len(recorded), 1)
        self.assertTrue(recorded[0].endswith(f": {self.review.pk}"), recorded[0])

    def test_the_demo_review_goes_after_its_accounts_were_deleted(self):
        self.delete_demo_accounts()
        self.assertIsNone(AccessReview.objects.get(pk=self.review.pk).created_by_id)
        out = self.remove()
        self.assert_review_gone()
        self.assertIn("Seeded access reviews deleted: 1", out)
        self.assertNotIn(KEPT, out)

    def test_the_demo_review_goes_while_its_accounts_are_there(self):
        out = self.remove("--delete")
        self.assert_review_gone()
        self.assertIn("Seeded access reviews deleted: 1", out)

    def test_an_older_demos_review_is_reported_as_kept(self):
        """Seeded before the seeder recorded its rows, and its accounts deleted: nothing tells the review from a real
        one any more, so it stays and the operator is told."""
        AuditLog.objects.filter(object_type=SEEDED).delete()
        self.delete_demo_accounts()
        dry = self.remove("--dry-run")
        self.assertIn(f"{WOULD_KEEP}1", dry)
        self.assertIn("Seeded access reviews that would be deleted: 0", dry)
        out = self.remove()
        self.assertTrue(AccessReview.objects.filter(pk=self.review.pk).exists())
        self.assertIn(f"{KEPT}1", out)

    def test_a_review_seeded_before_reviews_were_recorded_is_reported_as_kept(self):
        """Seeded by a release that recorded the other rows but not the review: the same rule, the same report."""
        AuditLog.objects.filter(object_type=SEEDED, object_id="reviews").delete()
        self.delete_demo_accounts()
        out = self.remove()
        self.assertTrue(AccessReview.objects.filter(pk=self.review.pk).exists())
        self.assertIn(f"{KEPT}1", out)
        self.assertIn("Sample vendors deleted: 4", out)

    def test_a_real_review_named_for_a_quarter_stays_when_its_maker_is_gone(self):
        rosa = make_user("rosa", superuser=True)
        ours = AccessReview.objects.create(name="Q1 2025 access review", created_by=rosa)
        rosa.delete()
        self.delete_demo_accounts()
        out = self.remove()
        self.assertTrue(AccessReview.objects.filter(pk=ours.pk).exists(), "the organisation's own review was deleted")
        self.assert_review_gone()
        self.assertIn(f"{KEPT}1", out)

    def test_a_later_run_reports_nothing(self):
        """Once retired, what is left is the organisation's: a review with no maker is neither deleted nor reported."""
        self.remove()
        ours = AccessReview.objects.create(name="Q2 2025 access review", created_by=None)
        out = self.remove()
        self.assertTrue(AccessReview.objects.filter(pk=ours.pk).exists())
        self.assertNotIn(KEPT, out)


class DemoSessionTests(DemoBase):
    def tokens(self, username):
        """A refresh token and an access token for the account, minted two minutes ago: a session from before the
        retirement, not one that shares its second."""
        user = User.objects.get(username=username)
        refresh = RefreshToken.for_user(user)
        access = refresh.access_token
        access.payload["iat"] = int(time.time()) - 120
        return str(refresh), str(access)

    @staticmethod
    def refresh_with(token):
        return APIClient().post("/api/auth/token/refresh/", {"refresh": token}, format="json")

    @staticmethod
    def read_with(access):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        return client.get("/api/users/me/")

    def test_a_session_from_before_the_retirement_does_not_come_back_with_force(self):
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

        refresh, access = self.tokens("mia")
        self.assertEqual(self.read_with(access).status_code, 200)
        self.remove()
        # Ended by the retirement itself, not only by the revival below.
        self.assertTrue(BlacklistedToken.objects.filter(token__user__username="mia").exists())
        self.assertIsNotNone(User.objects.get(username="mia").sessions_valid_from)
        self.boot("--force")
        self.assertTrue(User.objects.get(username="mia").is_active)
        self.assertEqual(self.refresh_with(refresh).status_code, 401)
        self.assertEqual(self.read_with(access).status_code, 401)

    def test_an_account_switched_off_by_hand_is_revived_without_its_old_sessions(self):
        """Switched off without remove_demo_data, as an older release or a person could: the revival's new password
        ends what the account held."""
        refresh, access = self.tokens("val")
        User.objects.filter(username__in=DEMO_USERNAMES).update(is_active=False)
        self.boot("--force")
        self.assertTrue(User.objects.get(username="val").is_active)
        self.assertEqual(self.refresh_with(refresh).status_code, 401)
        self.assertEqual(self.read_with(access).status_code, 401)

    def test_the_revival_writes_only_the_fields_it_sets(self):
        """A change made to the account after the seeder read it survives: the revival saves the password and the
        active flag, not the copy it read."""
        self.remove()
        original = User.set_password

        def changed_elsewhere(user, raw):
            if user.pk is not None and user.username == "owen":
                User.objects.filter(pk=user.pk).update(job_title="Changed elsewhere")
            return original(user, raw)

        with mock.patch.object(User, "set_password", changed_elsewhere):
            self.boot("--force")
        owen = User.objects.get(username="owen")
        self.assertEqual((owen.is_active, owen.job_title), (True, "Changed elsewhere"))
        self.assertTrue(owen.check_password("DemoPass123!"))
