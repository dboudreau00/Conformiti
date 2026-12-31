"""27 December release review, R7 and R8: the bell's limit and the occurrence a dismissal names.

R7: dismissed notices are taken out before the feed is cut to its limit, so they never take a visible place, and the
badge counts the unread notices on the page the bell shows (the same page opening the bell marks read).
R8: each notice carries the id of its occurrence; a dismissal or a mark-read names that id and is matched against the
caller's current feed, so a screen drawn before the notice moved on cannot silence the newer occurrence."""
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from attestations.tests_pbc import PbcBase
from calendar_app.models import CalendarEvent
from compliance.models import Control
from governance.models import Risk
from notifications.models import NotificationReceipt
from notifications.notifications import MAX_ITEMS
from notifications.tasks import digest_items
from testutils import APITestBase, make_doc, make_user
from vendors.models import QuestionnaireInvite, Vendor, VendorAssessment

FEED = "/api/notifications/"


class FeedMixin:
    def feed(self, user):
        response = self.client_for(user).get(FEED)
        self.assertEqual(response.status_code, 200)
        return response.data

    def dismiss(self, user, ident, field="id"):
        return self.client_for(user).post(FEED + "dismiss/", {field: ident}, format="json")

    def late_docs(self, owner, count, prefix="Late"):
        # Oldest first in the feed: index 0 is the newest, so with more than MAX_ITEMS it is the one past the limit.
        return [make_doc(self.tree.ctrl1, owner, name=f"{prefix} {n}", days=-n - 1) for n in range(count)]

    def item(self, user, key):
        found = [i for i in self.feed(user)["results"] if i["key"] == key]
        return found[0] if found else None

    def assert_a_stale_screen_cannot_dismiss_the_next_occurrence(self, user, key, move):
        """The review's ordering: the tray is drawn, the notice moves on, then the old row's dismissal arrives."""
        shown = self.item(user, key)
        self.assertIsNotNone(shown, f"{key} is not in the feed")
        move()
        now = self.item(user, key)
        self.assertIsNotNone(now, f"{key} left the feed when it moved")
        self.assertNotEqual(now["id"], shown["id"], f"{key} moved on but kept the same occurrence")
        receipts = NotificationReceipt.objects.filter(user=user).count()
        self.assertEqual(self.dismiss(user, shown["id"]).status_code, 404)
        after = self.item(user, key)
        self.assertIsNotNone(after, f"a stale dismissal of {key} silenced the new occurrence")
        self.assertFalse(after["read"])
        self.assertEqual(NotificationReceipt.objects.filter(user=user).count(), receipts)

    def assert_a_dismissal_lasts_until_the_notice_next_applies(self, user, key, *moves):
        """Dismissed, then the notice applies again (``moves`` take it there, through any states in between)."""
        shown = self.item(user, key)
        self.assertIsNotNone(shown, f"{key} is not in the feed")
        self.assertEqual(self.dismiss(user, shown["id"]).status_code, 200)
        self.assertIsNone(self.item(user, key))
        for move in moves:
            move()
        back = self.item(user, key)
        self.assertIsNotNone(back, f"the dismissal of {key} silenced its next occurrence")
        self.assertNotEqual(back["id"], shown["id"])
        self.assertFalse(back["read"])


class FeedCase(FeedMixin, APITestBase):
    pass


class DismissedNoticesLeaveTheLimitTests(FeedCase):
    def test_with_41_alerts_and_40_dismissed_the_last_comes_back_unread(self):
        docs = self.late_docs(self.owner, MAX_ITEMS + 1)
        first = self.feed(self.owner)
        self.assertEqual(len(first["results"]), MAX_ITEMS)
        self.assertNotIn(f"doc-overdue:{docs[0].pk}", [i["key"] for i in first["results"]])
        for item in first["results"]:
            self.assertEqual(self.dismiss(self.owner, item["id"]).status_code, 200)

        after = self.feed(self.owner)
        self.assertEqual([i["key"] for i in after["results"]], [f"doc-overdue:{docs[0].pk}"])
        self.assertFalse(after["results"][0]["read"])
        self.assertEqual(after["unread"], 1)
        self.assertEqual([i["key"] for i in digest_items(self.owner)], [f"doc-overdue:{docs[0].pk}"])

    def test_opening_the_bell_marks_the_page_only_so_the_alert_past_it_is_still_unread(self):
        docs = self.late_docs(self.owner, MAX_ITEMS + 1)
        c = self.client_for(self.owner)
        self.assertEqual(c.post(FEED + "mark-read/").data["unread"], 0)
        page = self.feed(self.owner)["results"]
        self.assertTrue(all(i["read"] for i in page))
        for item in page:
            self.assertEqual(self.dismiss(self.owner, item["id"]).status_code, 200)

        after = self.feed(self.owner)
        self.assertEqual([(i["key"], i["read"]) for i in after["results"]],
                         [(f"doc-overdue:{docs[0].pk}", False)])
        self.assertEqual(after["unread"], 1)

    def test_freed_places_fill_by_severity_and_another_persons_feed_is_untouched(self):
        today = timezone.localdate()
        self.late_docs(self.owner, MAX_ITEMS)
        soon = [make_doc(self.tree.ctrl2, self.owner, name=f"Soon {n}", days=n + 2) for n in range(3)]
        events = [CalendarEvent.objects.create(title=f"Walkthrough {n}", date=today + timedelta(days=n + 1),
                                               assignee=self.owner, created_by=self.manager) for n in range(2)]
        other = make_user("olga", self.roles["Viewer"])
        theirs = self.late_docs(other, MAX_ITEMS + 1, prefix="Theirs")

        page = self.feed(self.owner)["results"]
        self.assertEqual({i["severity"] for i in page}, {"high"})
        for item in page:
            self.assertEqual(self.dismiss(self.owner, item["id"]).status_code, 200)

        after = self.feed(self.owner)
        self.assertEqual(
            [(i["key"], i["severity"]) for i in after["results"]],
            # Others' late documents reach a Control Owner as one medium digest, dated today: it leads the band.
            [("digest-docs-overdue", "medium")]
            + [(f"doc-due:{d.pk}", "medium") for d in soon]
            + [(f"event-soon:{e.pk}", "low") for e in events],
        )
        self.assertEqual(after["unread"], 6)
        self.assertFalse(any(i["read"] for i in after["results"]))

        # The second person's receipts are their own: nothing the owner did reached them.
        mine = self.feed(other)
        self.assertEqual(len(mine["results"]), MAX_ITEMS)
        self.assertEqual(mine["unread"], MAX_ITEMS)
        self.assertNotIn(f"doc-overdue:{theirs[0].pk}", [i["key"] for i in mine["results"]])
        self.assertFalse(NotificationReceipt.objects.filter(user=other).exists())
        # And what they dismiss leaves the owner's feed as it was.
        self.assertEqual(self.dismiss(other, mine["results"][0]["id"]).status_code, 200)
        self.assertEqual(self.feed(self.owner)["results"], after["results"])

    def test_the_badge_counts_the_unread_notices_on_the_page(self):
        self.late_docs(self.owner, MAX_ITEMS + 5)
        c = self.client_for(self.owner)
        first = self.feed(self.owner)
        self.assertEqual((len(first["results"]), first["unread"]), (MAX_ITEMS, MAX_ITEMS))
        c.post(FEED + "mark-read/")
        read = self.feed(self.owner)
        self.assertEqual(read["unread"], 0)
        self.assertEqual(self.dismiss(self.owner, read["results"][0]["id"]).status_code, 200)

        after = self.feed(self.owner)
        self.assertEqual(len(after["results"]), MAX_ITEMS)
        self.assertEqual(after["unread"], sum(1 for i in after["results"] if not i["read"]))
        self.assertEqual(after["unread"], 1, "the notice that took the freed place has not been seen")

    def test_mark_read_names_what_the_bell_showed_and_a_later_notice_stays_unread(self):
        shown_doc = make_doc(self.tree.ctrl1, self.owner, name="Shown", days=-5)
        shown = self.feed(self.owner)["results"]
        later = make_doc(self.tree.ctrl1, self.owner, name="Arrived since", days=-2)
        before = NotificationReceipt.objects.count()

        c = self.client_for(self.owner)
        response = c.post(FEED + "mark-read/", {"ids": [i["id"] for i in shown] + ["made-up"]}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["unread"], 1)
        self.assertEqual(NotificationReceipt.objects.count(), before + 1, "a made-up id wrote a receipt")
        after = {i["key"]: i["read"] for i in self.feed(self.owner)["results"]}
        self.assertEqual(after, {f"doc-overdue:{shown_doc.pk}": True, f"doc-overdue:{later.pk}": False})
        self.assertEqual(c.post(FEED + "mark-read/", {"ids": "doc-overdue:1"}, format="json").status_code, 400)


class DismissalNamesItsOccurrenceTests(FeedCase):
    def once(self):
        # A vendor with no matrix yet: a standing state with nothing to date it, so its notice has no occurrence.
        vendor = Vendor.objects.create(name="Fabrikam", tier="low", status="active", owner=self.owner)
        return f"vendor-onboard:{vendor.pk}"

    def test_each_notice_carries_the_id_its_receipt_is_kept_under(self):
        doc = make_doc(self.tree.ctrl1, self.owner, name="Report", days=-10)
        recurring = self.item(self.owner, f"doc-overdue:{doc.pk}")
        once = self.item(self.owner, self.once())
        self.assertNotIn("occurrence", recurring)
        self.assertNotEqual(recurring["id"], recurring["key"])
        self.assertEqual(once["id"], once["key"], "a notice that does not recur is named by its key")
        self.assertEqual(self.dismiss(self.owner, recurring["id"]).status_code, 200)
        self.assertEqual(NotificationReceipt.objects.get(user=self.owner).key, recurring["id"])

    def test_a_dismissal_from_a_screen_older_than_a_date_change_does_nothing(self):
        doc = make_doc(self.tree.ctrl1, self.owner, name="Report", days=-10)
        shown = self.item(self.owner, f"doc-overdue:{doc.pk}")
        doc.next_review_date += timedelta(days=8)
        doc.save()

        self.assertEqual(self.dismiss(self.owner, shown["id"]).status_code, 404)
        now = self.item(self.owner, f"doc-overdue:{doc.pk}")
        self.assertIsNotNone(now, "the stale dismissal silenced the new occurrence")
        self.assertNotEqual(now["id"], shown["id"])
        self.assertFalse(now["read"])
        self.assertEqual(self.feed(self.owner)["unread"], 1)
        self.assertFalse(NotificationReceipt.objects.filter(user=self.owner).exists())

    def test_the_subject_key_alone_cannot_dismiss_a_notice_that_recurs(self):
        # What a tab still running the previous bundle sends: refused, and the tab reloads its tray.
        doc = make_doc(self.tree.ctrl1, self.owner, name="Report", days=-3)
        once = self.once()
        self.assertEqual(self.dismiss(self.owner, f"doc-overdue:{doc.pk}", field="key").status_code, 404)
        self.assertIsNotNone(self.item(self.owner, f"doc-overdue:{doc.pk}"))
        # A notice that does not recur has its key for an id, so the old field still reaches it (Pro's mentions).
        self.assertEqual(self.dismiss(self.owner, once, field="key").status_code, 200)
        self.assertIsNone(self.item(self.owner, once))

    def test_a_same_date_dismissal_holds_until_the_date_moves(self):
        doc = make_doc(self.tree.ctrl1, self.owner, name="Report", days=-3)
        shown = self.item(self.owner, f"doc-overdue:{doc.pk}")
        self.assertEqual(self.dismiss(self.owner, shown["id"]).status_code, 200)
        self.assertIsNone(self.item(self.owner, f"doc-overdue:{doc.pk}"))
        self.assertIsNone(self.item(self.owner, f"doc-overdue:{doc.pk}"))
        # A second click, a second tab or a retry: done already, so 200, and the receipt is not written again.
        first = NotificationReceipt.objects.get(user=self.owner)
        self.assertEqual(self.dismiss(self.owner, shown["id"]).status_code, 200)
        again = NotificationReceipt.objects.get(user=self.owner)
        self.assertEqual((again.dismissed_at, again.updated_at), (first.dismissed_at, first.updated_at))
        self.assertIsNone(self.item(self.owner, f"doc-overdue:{doc.pk}"))

        doc.next_review_date = timezone.localdate() - timedelta(days=1)
        doc.save()
        again = self.item(self.owner, f"doc-overdue:{doc.pk}")
        self.assertIsNotNone(again)
        self.assertFalse(again["read"])

    def outage(self, since):
        state = {"enabled": True, "reachable": False, "checked_at": timezone.now(), "latency_ms": None,
                 "down_since": since}
        return mock.patch("documents.monitor.probe", return_value=state)

    def test_a_recurring_outage_is_dismissed_one_outage_at_a_time(self):
        first_since = timezone.now() - timedelta(hours=3)
        with self.outage(first_since):
            first = self.item(self.admin, "scanner-down")
            self.assertEqual(self.dismiss(self.admin, first["id"]).status_code, 200)
            self.assertIsNone(self.item(self.admin, "scanner-down"))
        # Back up, then down again: a new outage is a new occurrence.
        with self.outage(timezone.now() - timedelta(minutes=10)):
            second = self.item(self.admin, "scanner-down")
            self.assertIsNotNone(second, "the first outage's dismissal silenced the second")
            self.assertNotEqual(second["id"], first["id"])
            self.assertFalse(second["read"])
            # The first outage's row sent again (a stale tab) is a dismissal already done: 200, and the second stays.
            self.assertEqual(self.dismiss(self.admin, first["id"]).status_code, 200)
            self.assertIsNotNone(self.item(self.admin, "scanner-down"))
            self.assertFalse(self.item(self.admin, "scanner-down")["read"])

    def test_another_persons_receipt_does_not_reach_this_feed(self):
        with self.outage(timezone.now() - timedelta(hours=1)):
            seen_by_manager = self.item(self.manager, "scanner-down")
            self.assertEqual(self.dismiss(self.manager, seen_by_manager["id"]).status_code, 200)
            mine = self.item(self.admin, "scanner-down")
            self.assertIsNotNone(mine, "the manager's dismissal reached the administrator")
            self.assertEqual(mine["id"], seen_by_manager["id"])
            self.assertFalse(mine["read"])
            # Someone the notice is not for cannot store a receipt against it.
            self.assertEqual(self.dismiss(self.owner, seen_by_manager["id"]).status_code, 404)
        doc = make_doc(self.tree.ctrl1, self.manager, name="Manager's report", days=-4)
        theirs = self.item(self.manager, f"doc-overdue:{doc.pk}")
        self.assertEqual(self.dismiss(self.owner, theirs["id"]).status_code, 404)
        self.assertFalse(NotificationReceipt.objects.filter(user=self.owner).exists())
        self.assertIsNotNone(self.item(self.manager, f"doc-overdue:{doc.pk}"))

    def test_a_body_that_is_not_an_object_is_refused_before_the_view(self):
        c = self.client_for(self.owner)
        for path in ("dismiss/", "mark-read/"):
            with self.subTest(path=path):
                response = c.post(FEED + path, ["doc-overdue:1"], format="json")
                self.assertEqual((response.status_code, response.data.get("code")), (400, "bad_body"))


class EveryMovableNoticeHasItsOccurrenceTests(FeedCase):
    """Round 2 of R8: every notice whose date or subject can move names its occurrence, so a stale screen cannot
    dismiss the newer one and a dismissal lasts only until the notice next applies."""

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def day(self, n):
        return self.today + timedelta(days=n)

    def event(self, days):
        return CalendarEvent.objects.create(title="Walkthrough", date=self.day(days), assignee=self.owner,
                                            created_by=self.manager)

    def move_event(self, event, days):
        return lambda: CalendarEvent.objects.filter(pk=event.pk).update(date=self.day(days))

    def test_an_overdue_event_moved_to_another_day(self):
        event = self.event(-3)
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(
            self.owner, f"event-overdue:{event.pk}", self.move_event(event, -1))

    def test_an_overdue_event_rescheduled_and_lapsing_again_comes_back(self):
        event = self.event(-3)
        key = f"event-overdue:{event.pk}"
        rescheduled = self.move_event(event, 3)

        def checked_and_lapsed():
            self.assertIsNone(self.item(self.owner, key))
            self.assertIsNotNone(self.item(self.owner, f"event-soon:{event.pk}"))
            self.move_event(event, -1)()

        self.assert_a_dismissal_lasts_until_the_notice_next_applies(self.owner, key, rescheduled, checked_and_lapsed)

    def test_an_upcoming_event_moved_to_another_day(self):
        event = self.event(5)
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(
            self.owner, f"event-soon:{event.pk}", self.move_event(event, 3))

    def high_risk(self, due=None):
        return Risk.objects.create(title="Stale accounts", owner=self.owner, likelihood=4, impact=3, due_date=due)

    def test_a_high_risk_given_a_new_due_date(self):
        risk = self.high_risk(self.day(30))
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(
            self.owner, f"risk-high:{risk.pk}", lambda: Risk.objects.filter(pk=risk.pk).update(due_date=self.day(40)))

    def test_a_high_risk_raised_to_critical_comes_back(self):
        risk = self.high_risk()
        self.assert_a_dismissal_lasts_until_the_notice_next_applies(
            self.owner, f"risk-high:{risk.pk}", lambda: Risk.objects.filter(pk=risk.pk).update(impact=4))
        self.assertTrue(self.item(self.owner, f"risk-high:{risk.pk}")["title"].startswith("Critical risk"))

    def vendor(self, tier="low"):
        return Vendor.objects.create(name="Northwind Cloud", tier=tier, status="active", owner=self.owner)

    def report(self, vendor, days):
        return VendorAssessment.objects.create(vendor=vendor, kind="soc2_type2", result="satisfactory",
                                               expires_at=self.day(days))

    def test_an_expiring_report_whose_date_is_edited(self):
        report = self.report(self.vendor(), 30)
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(
            self.owner, f"vendor-expiry:{report.pk}",
            lambda: VendorAssessment.objects.filter(pk=report.pk).update(expires_at=self.day(45)))

    def test_a_vendor_with_no_assurance_comes_back_when_a_report_filed_since_lapses(self):
        vendor = self.vendor(tier="critical")
        key = f"vendor-assurance:{vendor.pk}"
        filed = []

        def file_a_report():
            filed.append(self.report(vendor, 200))

        def covered_then_lapsed():
            self.assertIsNone(self.item(self.owner, key))
            VendorAssessment.objects.filter(pk=filed[0].pk).update(expires_at=self.day(-2))

        self.assert_a_dismissal_lasts_until_the_notice_next_applies(self.owner, key, file_a_report, covered_then_lapsed)

    def test_a_vendor_with_no_assurance_whose_report_lapses_while_the_tray_is_open(self):
        vendor = self.vendor(tier="critical")
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(
            self.owner, f"vendor-assurance:{vendor.pk}", lambda: self.report(vendor, -2))

    def test_a_new_control_with_no_evidence_brings_the_gap_back(self):
        def a_control():
            Control.objects.create(category=self.tree.category, control_id="TC1.3", title="Third control")

        self.assert_a_dismissal_lasts_until_the_notice_next_applies(self.manager, "digest-evidence-gap", a_control)

    def test_the_evidence_gap_grown_while_the_tray_is_open(self):
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(
            self.manager, "digest-evidence-gap",
            lambda: Control.objects.create(category=self.tree.category, control_id="TC1.3", title="Third control"))


class AuditorRequestNoticesHaveTheirOccurrenceTests(FeedMixin, PbcBase):
    def provide(self, line):
        r = self.manager_client.post(f"/api/pbc-requests/{line['id']}/provide/", {"response_note": "x"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def answered(self, hours_ago=0):
        line = self.raise_line(self.auditor_client).data
        self.provide(line)
        if hours_ago:
            # Answers a second apart name the same occurrence; the earlier one is set back so the order is plain.
            from attestations.models import PbcRequest

            PbcRequest.objects.filter(pk=line["id"]).update(
                provided_at=timezone.now() - timedelta(hours=hours_ago))
        return line

    def test_an_answer_provided_while_the_tray_is_open(self):
        self.answered(hours_ago=2)
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(
            self.auditor, f"pbc-awaiting:{self.package.pk}", self.answered)

    def test_a_later_answer_brings_the_notice_back_and_accepting_one_does_not(self):
        key = f"pbc-awaiting:{self.package.pk}"
        self.answered(hours_ago=3)
        newest = self.answered(hours_ago=2)
        shown = self.item(self.auditor, key)
        self.assertEqual(self.dismiss(self.auditor, shown["id"]).status_code, 200)
        self.assertEqual(self.auditor_client.post(f"/api/pbc-requests/{newest['id']}/accept/").status_code, 200)
        self.assertIsNone(self.item(self.auditor, key), "accepting an answer brought the dismissed notice back")
        self.answered()
        back = self.item(self.auditor, key)
        self.assertIsNotNone(back, "an answer provided after the dismissal stayed silent")
        self.assertFalse(back["read"])

    def unassigned(self):
        r = self.raise_line(self.manager_client, title="Unowned")
        self.assertEqual(r.status_code, 201, r.data)

    def test_requests_raised_without_an_owner_after_a_dismissal_bring_it_back(self):
        self.unassigned()
        self.assert_a_dismissal_lasts_until_the_notice_next_applies(self.manager, "digest-pbc-unassigned",
                                                                    self.unassigned)

    def test_a_request_without_an_owner_raised_while_the_tray_is_open(self):
        self.unassigned()
        self.assert_a_stale_screen_cannot_dismiss_the_next_occurrence(self.manager, "digest-pbc-unassigned",
                                                                      self.unassigned)


class FiledQuestionnaireAwaitingReviewTests(FeedCase):
    """A questionnaire filed here with no result is not assurance until reviewed; the feed asks for that review, for
    the people it asks about returned answers (verify_A8, issue 3)."""

    def setUp(self):
        super().setUp()
        self.vendor = Vendor.objects.create(name="Northwind Cloud", tier="critical", status="active",
                                            owner=self.owner)

    def filed(self, vendor=None, result="pending"):
        return VendorAssessment.objects.create(vendor=vendor or self.vendor, kind="questionnaire", result=result,
                                               answers={"soc2": {"answer": "yes"}})

    def keys(self, user):
        return [i["key"] for i in self.feed(user)["results"]]

    def test_the_owner_and_the_managers_are_asked_to_review_it(self):
        row = self.filed()
        key = f"vendor-questionnaire-filed:{row.pk}"
        item = self.item(self.owner, key)
        self.assertIsNotNone(item, "a questionnaire awaiting review raised nothing")
        self.assertEqual((item["severity"], item["to"]), ("medium", f"/vendors?vendor={self.vendor.pk}&tab=assessments"))
        self.assertEqual(item["title"], "Questionnaire awaiting review: Northwind Cloud")
        self.assertIn(key, self.keys(self.manager))
        other = make_user("olga", self.roles["Control Owner"])
        self.assertNotIn(key, self.keys(other))
        self.assertNotIn(key, self.keys(self.viewer))

    def test_a_result_ends_it_and_other_questionnaires_do_not_raise_it(self):
        row = self.filed()
        self.filed(result="satisfactory")
        gone = Vendor.objects.create(name="Old Hosting", tier="critical", status="offboarded", owner=self.owner)
        self.filed(vendor=gone)
        returned = self.filed()
        QuestionnaireInvite.objects.create(vendor=self.vendor, token_hash="f" * 64, sent_to="sec@northwind.example",
                                           expires_at=timezone.now() + timedelta(days=5),
                                           submitted_at=timezone.now(), assessment=returned)
        keys = [k for k in self.keys(self.owner) if k.startswith("vendor-questionnaire")]
        self.assertEqual(sorted(keys), sorted([f"vendor-questionnaire-filed:{row.pk}",
                                               f"vendor-questionnaire:{returned.pk}"]))
        VendorAssessment.objects.filter(pk=row.pk).update(result="exceptions")
        self.assertNotIn(f"vendor-questionnaire-filed:{row.pk}", self.keys(self.owner))

    def test_it_is_dismissed_like_any_other(self):
        row = self.filed()
        item = self.item(self.owner, f"vendor-questionnaire-filed:{row.pk}")
        self.assertEqual(item["id"], item["key"], "one filed questionnaire is one occurrence")
        self.assertEqual(self.dismiss(self.owner, item["id"]).status_code, 200)
        self.assertIsNone(self.item(self.owner, item["key"]))


class RoundThreeIdsTests(FeedCase):
    """Round 3: an id is checked for its shape before any query, and a bare key of a live notice is refused."""

    def raw(self, user, path, body):
        # Escaped JSON, as a crafted client would send it: the parser turns \ud800 into a lone surrogate.
        import json

        return self.client_for(user).post(FEED + path, data=json.dumps(body), content_type="application/json")

    def test_ids_no_feed_could_hold_are_refused_before_any_query(self):
        make_doc(self.tree.ctrl1, self.owner, name="Report", days=-3)
        for odd in ("doc-\ud800", "doc-overdue:1\x00", "doc overdue", "x" * 121, "d\u00e9j\u00e0"):
            for field in ("id", "key"):
                with self.subTest(odd=repr(odd), field=field):
                    self.assertEqual(self.raw(self.owner, "dismiss/", {field: odd}).status_code, 404)
        self.assertFalse(NotificationReceipt.objects.filter(user=self.owner).exists())

    def test_mark_read_ignores_ids_of_another_shape(self):
        doc = make_doc(self.tree.ctrl1, self.owner, name="Report", days=-3)
        response = self.raw(self.owner, "mark-read/", {"ids": ["doc-\ud800", "doc-overdue:1\x00", "x" * 121, 7]})
        self.assertEqual((response.status_code, response.data["unread"]), (200, 1))
        self.assertFalse(NotificationReceipt.objects.filter(user=self.owner).exists())
        self.assertFalse(self.item(self.owner, f"doc-overdue:{doc.pk}")["read"])

    def test_every_id_the_feed_gives_has_the_shape(self):
        from notifications.notifications import is_id

        make_doc(self.tree.ctrl1, self.owner, name="Report", days=-3)
        Risk.objects.create(title="Stale accounts", owner=self.manager, likelihood=4, impact=4,
                            due_date=timezone.localdate() + timedelta(days=9))
        CalendarEvent.objects.create(title="Walkthrough", date=timezone.localdate() + timedelta(days=2),
                                     assignee=self.manager, created_by=self.manager)
        Risk.objects.create(title="Late", owner=self.owner, due_date=timezone.localdate() - timedelta(days=2))
        ids = [i["id"] for user in (self.manager, self.owner, self.admin) for i in self.feed(user)["results"]]
        self.assertGreater(len(ids), 5)
        self.assertEqual([i for i in ids if not is_id(i)], [])

    def test_a_bare_key_of_a_live_notice_is_refused_even_with_an_old_dismissal_stored(self):
        event = CalendarEvent.objects.create(title="Walkthrough", date=timezone.localdate() - timedelta(days=1),
                                             assignee=self.owner, created_by=self.manager)
        bare = f"event-overdue:{event.pk}"
        # What 0.9.5ol stored when the notice had no occurrence.
        NotificationReceipt.objects.create(user=self.owner, key=bare, dismissed_at=timezone.now())
        self.assertIsNotNone(self.item(self.owner, bare))
        self.assertEqual(self.dismiss(self.owner, bare, field="key").status_code, 404)
        self.assertIsNotNone(self.item(self.owner, bare), "the old tab was told it worked; the notice is still there")


class RisingDigestsTests(FeedCase):
    """Round 3: a dismissed digest stays away while it shrinks and comes back when a newer member joins."""

    def test_the_evidence_gap(self):
        third = Control.objects.create(category=self.tree.category, control_id="TC1.3", title="Third control")
        shown = self.item(self.manager, "digest-evidence-gap")
        self.assertEqual(self.dismiss(self.manager, shown["id"]).status_code, 200)
        doc = make_doc(self.tree.ctrl1, self.owner, name="Evidence")
        from compliance.models import ControlEvidence

        ControlEvidence.objects.create(control=third, document=doc, linked_by=self.manager)
        self.assertIsNone(self.item(self.manager, "digest-evidence-gap"), "fixing the newest gap brought it back")
        ControlEvidence.objects.create(control=self.tree.c2, document=doc, linked_by=self.manager)
        self.assertIsNone(self.item(self.manager, "digest-evidence-gap"))
        Control.objects.create(category=self.tree.category, control_id="TC1.4", title="Fourth control")
        back = self.item(self.manager, "digest-evidence-gap")
        self.assertIsNotNone(back, "a new control without evidence stayed silent")
        self.assertFalse(back["read"])

    def late_risk(self, days, owner=None):
        return Risk.objects.create(title=f"Late {days}", owner=owner or self.owner,
                                   due_date=timezone.localdate() + timedelta(days=days))

    def test_the_overdue_risks(self):
        self.late_risk(-10)
        newest = self.late_risk(-2)
        shown = self.item(self.manager, "digest-risks-overdue")
        self.assertEqual(self.dismiss(self.manager, shown["id"]).status_code, 200)
        Risk.objects.filter(pk=newest.pk).update(due_date=timezone.localdate() + timedelta(days=30))
        self.assertIsNone(self.item(self.manager, "digest-risks-overdue"), "a risk dealt with brought it back")
        self.late_risk(-1)
        self.assertIsNotNone(self.item(self.manager, "digest-risks-overdue"), "a newly overdue risk stayed silent")

    def test_the_overdue_documents(self):
        make_doc(self.tree.ctrl1, self.owner, name="Older", days=-20)
        newest = make_doc(self.tree.ctrl1, self.owner, name="Newer", days=-3)
        shown = self.item(self.manager, "digest-docs-overdue")
        self.assertEqual(self.dismiss(self.manager, shown["id"]).status_code, 200)
        type(newest).objects.filter(pk=newest.pk).update(
            next_review_date=timezone.localdate() + timedelta(days=200))
        self.assertIsNone(self.item(self.manager, "digest-docs-overdue"), "a review done brought it back")
        make_doc(self.tree.ctrl1, self.owner, name="Newest", days=-1)
        self.assertIsNotNone(self.item(self.manager, "digest-docs-overdue"))

    def test_the_quarantine(self):
        older = make_doc(self.tree.ctrl1, self.owner, name="Flagged A")
        newer = make_doc(self.tree.ctrl1, self.owner, name="Flagged B")
        Document = type(older)
        now = timezone.now()
        Document.objects.filter(pk=older.pk).update(quarantined_at=now - timedelta(hours=5))
        Document.objects.filter(pk=newer.pk).update(quarantined_at=now - timedelta(hours=1))
        shown = self.item(self.admin, "digest-quarantined")
        self.assertEqual(self.dismiss(self.admin, shown["id"]).status_code, 200)
        Document.objects.filter(pk=newer.pk).update(quarantined_at=None)
        self.assertIsNone(self.item(self.admin, "digest-quarantined"), "a file cleared brought it back")
        Document.objects.filter(pk=newer.pk).update(quarantined_at=now)
        self.assertIsNotNone(self.item(self.admin, "digest-quarantined"), "a newly flagged file stayed silent")

    def test_a_held_digest_is_still_a_dismissal_when_the_old_row_is_sent_again(self):
        self.late_risk(-10)
        newest = self.late_risk(-2)
        shown = self.item(self.manager, "digest-risks-overdue")
        self.assertEqual(self.dismiss(self.manager, shown["id"]).status_code, 200)
        Risk.objects.filter(pk=newest.pk).update(due_date=timezone.localdate() + timedelta(days=30))
        self.assertEqual(self.dismiss(self.manager, shown["id"]).status_code, 200)
        self.assertEqual(NotificationReceipt.objects.filter(user=self.manager).count(), 1)


class RisingAuditorDigestsTests(FeedMixin, PbcBase):
    def test_requests_without_an_owner(self):
        self.raise_line(self.manager_client, title="Older")
        newest = self.raise_line(self.manager_client, title="Newer").data
        shown = self.item(self.manager, "digest-pbc-unassigned")
        self.assertEqual(self.dismiss(self.manager, shown["id"]).status_code, 200)
        r = self.manager_client.patch(f"/api/pbc-requests/{newest['id']}/", {"assignee": self.owner.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(self.item(self.manager, "digest-pbc-unassigned"), "assigning one brought it back")
        self.raise_line(self.manager_client, title="Newest")
        self.assertIsNotNone(self.item(self.manager, "digest-pbc-unassigned"))

    def test_overdue_requests_of_other_people(self):
        today = timezone.localdate()
        self.raise_line(self.manager_client, title="Older", assignee=self.owner.pk,
                        due_date=str(today - timedelta(days=9)))
        newest = self.raise_line(self.manager_client, title="Newer", assignee=self.owner.pk,
                                 due_date=str(today - timedelta(days=2))).data
        shown = self.item(self.manager, "digest-pbc-overdue")
        self.assertEqual(self.dismiss(self.manager, shown["id"]).status_code, 200)
        self.manager_client.patch(f"/api/pbc-requests/{newest['id']}/",
                                  {"due_date": str(today + timedelta(days=5))}, format="json")
        self.assertIsNone(self.item(self.manager, "digest-pbc-overdue"), "a request dealt with brought it back")
        self.raise_line(self.manager_client, title="Newest", assignee=self.owner.pk,
                        due_date=str(today - timedelta(days=1)))
        self.assertIsNotNone(self.item(self.manager, "digest-pbc-overdue"))

    def test_answers_waiting_stay_dismissed_when_the_latest_answer_is_taken_back(self):
        from attestations.models import PbcRequest

        older = self.raise_line(self.auditor_client).data
        newer = self.raise_line(self.auditor_client).data
        for line in (older, newer):
            self.manager_client.post(f"/api/pbc-requests/{line['id']}/provide/", {"response_note": "x"},
                                     format="json")
        PbcRequest.objects.filter(pk=older["id"]).update(provided_at=timezone.now() - timedelta(hours=3))
        key = f"pbc-awaiting:{self.package.pk}"
        self.assertEqual(self.dismiss(self.auditor, self.item(self.auditor, key)["id"]).status_code, 200)
        # As a detach does when it takes the last document off an answer: back to open, its time cleared.
        PbcRequest.objects.filter(pk=newer["id"]).update(status=PbcRequest.Status.OPEN, provided_at=None)
        self.assertIsNone(self.item(self.auditor, key))


class RoundThreeVendorNoticesTests(FeedCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def vendor(self, tier="critical", **extra):
        return Vendor.objects.create(name="Northwind Cloud", tier=tier, status="active", owner=self.owner, **extra)

    def test_answers_awaiting_review_leave_the_high_alert_in_place_and_say_so(self):
        vendor = self.vendor()
        row = VendorAssessment.objects.create(vendor=vendor, kind="questionnaire", result="pending",
                                              answers={"soc2": {"answer": "yes"}})
        alert = self.item(self.owner, f"vendor-assurance:{vendor.pk}")
        self.assertIsNotNone(alert, "a vendor's own unreviewed answers cleared the alert")
        self.assertEqual(alert["severity"], "high")
        self.assertEqual(alert["detail"], "Critical vendor with no reviewed assessment on file. "
                                          "Questionnaire answers on file are waiting for review.")
        self.assertIsNotNone(self.item(self.owner, f"vendor-questionnaire-filed:{row.pk}"))
        VendorAssessment.objects.filter(pk=row.pk).update(result="satisfactory")
        self.assertIsNone(self.item(self.owner, f"vendor-assurance:{vendor.pk}"))

    def test_a_lapsed_report_beside_answers_says_both(self):
        vendor = self.vendor()
        VendorAssessment.objects.create(vendor=vendor, kind="soc2_type2", result="satisfactory",
                                        expires_at=self.today - timedelta(days=30))
        VendorAssessment.objects.create(vendor=vendor, kind="questionnaire", result="pending")
        alert = self.item(self.owner, f"vendor-assurance:{vendor.pk}")
        self.assertEqual(alert["detail"], "Critical vendor with expired assessment on file. "
                                          "Questionnaire answers on file are waiting for review.")
        no_answers = Vendor.objects.create(name="Bare Ltd", tier="high", status="active", owner=self.owner)
        self.assertEqual(self.item(self.owner, f"vendor-assurance:{no_answers.pk}")["detail"],
                         "High vendor with no assessment on file")

    def test_unreviewed_answers_with_a_past_date_do_not_move_the_alert(self):
        vendor = self.vendor()
        VendorAssessment.objects.create(vendor=vendor, kind="soc2_type2", result="satisfactory",
                                        expires_at=self.today - timedelta(days=30))
        key = f"vendor-assurance:{vendor.pk}"
        self.assertEqual(self.dismiss(self.owner, self.item(self.owner, key)["id"]).status_code, 200)
        VendorAssessment.objects.create(vendor=vendor, kind="questionnaire", result="pending",
                                        expires_at=self.today - timedelta(days=5))
        self.assertIsNone(self.item(self.owner, key), "answers awaiting review counted as a lapse")

    def test_answers_awaiting_review_raise_no_expiry_notice(self):
        vendor = self.vendor(tier="low")
        pending = VendorAssessment.objects.create(vendor=vendor, kind="questionnaire", result="pending",
                                                  expires_at=self.today + timedelta(days=20))
        reviewed = VendorAssessment.objects.create(vendor=vendor, kind="questionnaire", result="satisfactory",
                                                   expires_at=self.today + timedelta(days=20))
        self.assertIsNone(self.item(self.owner, f"vendor-expiry:{pending.pk}"))
        self.assertIsNotNone(self.item(self.owner, f"vendor-expiry:{reviewed.pk}"))

    def test_an_onboarding_notice_comes_back_when_the_tier_rises(self):
        vendor = self.vendor(tier="low")
        key = f"vendor-onboard:{vendor.pk}"
        self.assert_a_dismissal_lasts_until_the_notice_next_applies(
            self.owner, key, lambda: Vendor.objects.filter(pk=vendor.pk).update(tier="critical"))
        self.assertEqual(self.item(self.owner, key)["severity"], "high")

    def test_a_bridge_letter_that_lapses_reopens_the_gap(self):
        vendor = self.vendor(tier="medium")
        VendorAssessment.objects.create(vendor=vendor, kind="soc2_type2", result="satisfactory",
                                        issued_at=self.today - timedelta(days=400),
                                        expires_at=self.today - timedelta(days=30))
        letter = []

        def file_a_letter():
            letter.append(VendorAssessment.objects.create(vendor=vendor, kind="bridge_letter", result="satisfactory",
                                                          expires_at=self.today + timedelta(days=60)))

        def covered_then_lapsed():
            self.assertIsNone(self.item(self.owner, f"vendor-bridge:{vendor.pk}"))
            VendorAssessment.objects.filter(pk=letter[0].pk).update(expires_at=self.today - timedelta(days=1))

        self.assert_a_dismissal_lasts_until_the_notice_next_applies(
            self.owner, f"vendor-bridge:{vendor.pk}", file_a_letter, covered_then_lapsed)


class DigestsKeepToTheirWorkspaceTests(FeedMixin, APITestBase):
    """Round 4: receipts are per person and one person can read several workspaces, whose digests share a key. A
    dismissal or a read mark in one workspace must not hold another's digest."""

    @classmethod
    def setUpTestData(cls):
        from accounts import tenancy
        from accounts.models import Workspace
        from testutils import Tree, make_roles

        super().setUpTestData()
        cls.beta = Workspace.objects.create(name="Beta Ltd", slug="beta")
        with tenancy.scoped(cls.beta):
            cls.b_roles = make_roles()
            cls.b_admin = make_user("bea", cls.b_roles["Administrator"])
            cls.b_tree = Tree()

    def in_beta(self):
        from accounts import tenancy

        return tenancy.scoped(self.beta)

    def item_in(self, user, key, beta=False):
        extra = {"HTTP_X_WORKSPACE": "beta"} if beta else {}
        found = [i for i in self.client_for(user).get(FEED, **extra).data["results"] if i["key"] == key]
        return found[0] if found else None

    def dismiss_in_beta(self, user, key):
        shown = self.item_in(user, key, beta=True)
        self.assertIsNotNone(shown, f"{key} is not in Beta's feed")
        r = self.client_for(user).post(FEED + "dismiss/", {"id": shown["id"]}, format="json",
                                       HTTP_X_WORKSPACE="beta")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.item_in(user, key, beta=True))

    def assert_still_in_alpha(self, key):
        alpha = self.item_in(self.admin, key)
        self.assertIsNotNone(alpha, f"a dismissal of Beta's {key} hid Alpha's")
        self.assertFalse(alpha["read"])

    def late_risk(self, days, owner):
        return Risk.objects.create(title=f"Late {days}", owner=owner,
                                   due_date=timezone.localdate() + timedelta(days=days))

    def test_overdue_risks_including_the_same_date(self):
        self.late_risk(-5, self.owner)
        with self.in_beta():
            self.late_risk(-1, self.b_admin)
        self.dismiss_in_beta(self.admin, "digest-risks-overdue")
        self.assert_still_in_alpha("digest-risks-overdue")
        # Alpha's newest on the very date Beta's was: the same marker before this round.
        self.late_risk(-1, self.owner)
        self.assert_still_in_alpha("digest-risks-overdue")

    def test_overdue_documents(self):
        make_doc(self.tree.ctrl1, self.owner, name="Alpha late", days=-10)
        with self.in_beta():
            make_doc(self.b_tree.ctrl1, self.b_admin, name="Beta late", days=-2)
        self.dismiss_in_beta(self.admin, "digest-docs-overdue")
        self.assert_still_in_alpha("digest-docs-overdue")

    def test_the_evidence_gap(self):
        # Beta's controls were made after Alpha's, so their ids are all higher.
        self.dismiss_in_beta(self.admin, "digest-evidence-gap")
        self.assert_still_in_alpha("digest-evidence-gap")

    def test_the_quarantine(self):
        now = timezone.now()
        doc = make_doc(self.tree.ctrl1, self.owner, name="Alpha flagged")
        type(doc).objects.filter(pk=doc.pk).update(quarantined_at=now - timedelta(hours=5))
        with self.in_beta():
            b_doc = make_doc(self.b_tree.ctrl1, self.b_admin, name="Beta flagged")
            type(b_doc).objects.filter(pk=b_doc.pk).update(quarantined_at=now - timedelta(hours=1))
        self.dismiss_in_beta(self.admin, "digest-quarantined")
        self.assert_still_in_alpha("digest-quarantined")

    def test_reading_beta_leaves_alphas_digest_unread(self):
        self.late_risk(-5, self.owner)
        with self.in_beta():
            self.late_risk(-1, self.b_admin)
        self.client_for(self.admin).post(FEED + "mark-read/", HTTP_X_WORKSPACE="beta")
        self.assertTrue(self.item_in(self.admin, "digest-risks-overdue", beta=True)["read"])
        self.assert_still_in_alpha("digest-risks-overdue")

    def test_a_dismissal_stored_before_digests_named_their_workspace_comes_back_once(self):
        late = self.late_risk(-3, self.owner)
        NotificationReceipt.objects.create(user=self.manager, key=f"digest-risks-overdue@{late.due_date.isoformat()}",
                                           dismissed_at=timezone.now())
        item = self.item(self.manager, "digest-risks-overdue")
        self.assertIsNotNone(item)
        self.assertFalse(item["read"])
        self.assertEqual(self.dismiss(self.manager, item["id"]).status_code, 200)
        self.assertIsNone(self.item(self.manager, "digest-risks-overdue"))


class RoundFourHoldTests(FeedCase):
    def test_a_read_digest_that_only_shrinks_stays_read(self):
        from compliance.models import ControlEvidence

        third = Control.objects.create(category=self.tree.category, control_id="TC1.3", title="Third control")
        c = self.client_for(self.manager)
        c.post(FEED + "mark-read/")
        self.assertEqual(self.feed(self.manager)["unread"], 0)
        doc = make_doc(self.tree.ctrl1, self.owner, name="Evidence")
        ControlEvidence.objects.create(control=third, document=doc, linked_by=self.manager)
        after = self.feed(self.manager)
        self.assertTrue(self.item(self.manager, "digest-evidence-gap")["read"], "fixing the newest gap made it unread")
        self.assertEqual(after["unread"], 0)
        Control.objects.create(category=self.tree.category, control_id="TC1.4", title="Fourth control")
        self.assertFalse(self.item(self.manager, "digest-evidence-gap")["read"])
        self.assertEqual(self.feed(self.manager)["unread"], 1)

    def test_a_thousand_packages_waiting_do_not_overflow_the_query(self):
        from notifications import notifications as feed

        today = timezone.localdate()
        waiting = [feed._n(f"pbc-awaiting:{n}", "pbc", "medium", f"1 answer to review in Package {n}",
                           "Provided by the organisation; accept or return each one", "/packages", today,
                           occurrence="2026-12-27T12:00:00+00:00") for n in range(1, 1101)]
        NotificationReceipt.objects.create(user=self.auditor, key="pbc-awaiting:7@2026-12-28T12:00:00+00:00",
                                           dismissed_at=timezone.now())
        with mock.patch.object(feed, "_pbc_items", return_value=waiting):
            data = self.feed(self.auditor)
        self.assertEqual(len(data["results"]), MAX_ITEMS)
        self.assertNotIn("pbc-awaiting:7", [i["key"] for i in data["results"]], "the later marker holds it")

    def test_a_bare_key_past_the_page_with_an_old_receipt_is_refused(self):
        docs = self.late_docs(self.owner, MAX_ITEMS + 1)
        bare = f"doc-overdue:{docs[0].pk}"
        self.assertIsNone(self.item(self.owner, bare), "the newest overdue document is past the page")
        NotificationReceipt.objects.create(user=self.owner, key=bare, dismissed_at=timezone.now())
        self.assertEqual(self.dismiss(self.owner, bare, field="key").status_code, 404)
        for item in self.feed(self.owner)["results"]:
            self.dismiss(self.owner, item["id"])
        self.assertIsNotNone(self.item(self.owner, bare), "it still applies, and comes up when room is made")
