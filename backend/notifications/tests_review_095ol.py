"""0.9.5ol audit, notifications: text typed by a vendor or an auditor is text in a Teams card, never a link."""
from django.test import TestCase

from notifications import webhooks


class TeamsCardTextTests(TestCase):
    def test_markdown_typed_into_a_name_reaches_the_card_escaped(self):
        planted = "[Open the answers](https://evil.example/x)"
        card = webhooks.teams_payload(planted, f"Returned by {planted}", facts=[("By", planted)])
        text = str(card)
        self.assertNotIn("](https://evil.example", text)
        self.assertIn(r"\[Open the answers\]\(https://evil.example/x\)", str(card).replace("\\\\", "\\"))

    def test_plain_text_is_unchanged(self):
        card = webhooks.teams_payload("Package withdrawn: SOC 2", "Withdrawn by Mia.", facts=[("Control", "TC1.1")])
        self.assertIn("Package withdrawn: SOC 2", str(card))
        self.assertIn("TC1.1", str(card))


class DismissedNoticesReturnTests(TestCase):
    """A dismissal is of one occurrence of a notice: the next time the notice applies, it is shown again."""

    @classmethod
    def setUpTestData(cls):
        from testutils import Tree, make_roles, make_user

        cls.roles = make_roles()
        cls.owner = make_user("owen", cls.roles["Control Owner"])
        cls.tree = Tree()

    def setUp(self):
        from django.core.cache import cache
        from rest_framework.test import APIClient

        from testutils import make_doc

        cache.clear()
        self.doc = make_doc(self.tree.ctrl1, owner=self.owner, name="Late policy", days=-3)
        self.c = APIClient()
        self.c.force_authenticate(self.owner)
        self.key = f"doc-overdue:{self.doc.pk}"

    def keys(self):
        return [i["key"] for i in self.c.get("/api/notifications/").data["results"]]

    def dismiss(self):
        # By the occurrence the feed gives, as the bell sends it since R8 (2026-12-27); the subject key alone is refused.
        item = [i for i in self.c.get("/api/notifications/").data["results"] if i["key"] == self.key][0]
        return self.c.post("/api/notifications/dismiss/", {"id": item["id"]}, format="json")

    def test_next_years_overdue_notice_is_not_silenced_by_this_years_dismissal(self):
        from django.utils import timezone

        self.assertIn(self.key, self.keys())
        self.assertEqual(self.dismiss().status_code, 200)
        self.assertNotIn(self.key, self.keys())
        # Reviewed, and a cadence later it is overdue again.
        type(self.doc).objects.filter(pk=self.doc.pk).update(
            next_review_date=timezone.localdate() - timezone.timedelta(days=1))
        self.assertIn(self.key, self.keys())

    def test_a_dismissal_holds_while_the_notice_is_about_the_same_date(self):
        self.assertEqual(self.dismiss().status_code, 200)
        self.assertNotIn(self.key, self.keys())
        self.assertNotIn(self.key, self.keys())

    def test_a_read_notice_that_comes_round_again_is_unread(self):
        from django.utils import timezone

        self.c.post("/api/notifications/mark-read/")
        first = [i for i in self.c.get("/api/notifications/").data["results"] if i["key"] == self.key][0]
        self.assertTrue(first["read"])
        self.assertNotIn("occurrence", first)
        type(self.doc).objects.filter(pk=self.doc.pk).update(
            next_review_date=timezone.localdate() - timezone.timedelta(days=1))
        again = [i for i in self.c.get("/api/notifications/").data["results"] if i["key"] == self.key][0]
        self.assertFalse(again["read"])
