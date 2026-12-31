"""R9 and R10 of the 27 December 2026 release review: each readiness delta carries the two months it compares, the
score and the share implemented are told apart, and months without a snapshot are skipped, never filled in (nor is a
month with no applicable controls compared as a share of 0). The same fixtures drive the Node check of the wording
(e2e/tests/trend-wording.spec.js), the browser check (e2e/tests/readiness-change.spec.js) and Pro's portfolio tests."""
import datetime
from unittest import mock

from django.utils import timezone

from analytics.models import ReadinessSnapshot
from analytics.snapshots import trend
from testutils import APITestBase


def snap(day, implemented, score, applicable=10):
    return ReadinessSnapshot.objects.create(date=day, total_controls=applicable, applicable=applicable,
                                            implemented=implemented, score=score)


def on(day):
    """trend() as it reads on ``day``."""
    with mock.patch("analytics.snapshots.timezone.localdate", return_value=day):
        return trend()


DEC_15 = datetime.date(2026, 12, 15)


class TrendComparisonTests(APITestBase):
    def test_opposing_directions_keep_their_own_deltas(self):
        # Implementation 70% -> 80% while the score falls 75 -> 68: the score fell seven, whatever the share did.
        snap(datetime.date(2026, 11, 28), implemented=7, score=75)
        snap(datetime.date(2026, 12, 10), implemented=8, score=68)
        t = on(DEC_15)
        self.assertEqual(t["current_month"], "2026-12")
        self.assertEqual((t["delta_pts"], t["delta_from"], t["delta_to"]), (10, "2026-11", "2026-12"))
        self.assertEqual((t["score_delta_pts"], t["score_delta_from"], t["score_delta_to"]), (-7, "2026-11", "2026-12"))

    def test_a_missing_prior_score_suppresses_the_score_comparison(self):
        snap(datetime.date(2026, 11, 28), implemented=7, score=None)
        snap(datetime.date(2026, 12, 10), implemented=8, score=68)
        t = on(DEC_15)
        self.assertIsNone(t["score_delta_pts"])
        self.assertIsNone(t["score_delta_from"])
        self.assertIsNone(t["score_delta_to"])
        self.assertEqual((t["delta_pts"], t["delta_from"], t["delta_to"]), (10, "2026-11", "2026-12"))

    def test_a_missing_latest_score_suppresses_it_too(self):
        snap(datetime.date(2026, 11, 28), implemented=7, score=75)
        snap(datetime.date(2026, 12, 10), implemented=8, score=None)
        t = on(DEC_15)
        self.assertIsNone(t["score_delta_pts"])
        self.assertIsNone(t["score_delta_from"])

    def test_a_zero_delta_is_zero_not_missing(self):
        snap(datetime.date(2026, 11, 28), implemented=7, score=70)
        snap(datetime.date(2026, 12, 10), implemented=7, score=70)
        t = on(DEC_15)
        self.assertEqual((t["score_delta_pts"], t["score_delta_from"], t["score_delta_to"]), (0, "2026-11", "2026-12"))
        self.assertEqual(t["delta_pts"], 0)

    def test_a_missing_november_compares_october_with_december(self):
        snap(datetime.date(2026, 10, 30), implemented=5, score=60)
        snap(datetime.date(2026, 12, 10), implemented=6, score=64)
        t = on(DEC_15)
        # No November point is invented, at zero or otherwise.
        self.assertEqual([p["month"] for p in t["points"]], ["2026-10", "2026-12"])
        self.assertEqual((t["delta_pts"], t["delta_from"], t["delta_to"]), (10, "2026-10", "2026-12"))
        self.assertEqual((t["score_delta_pts"], t["score_delta_from"], t["score_delta_to"]), (4, "2026-10", "2026-12"))

    def test_an_unscored_month_between_is_skipped_by_the_score_only(self):
        snap(datetime.date(2026, 10, 30), implemented=5, score=60)
        snap(datetime.date(2026, 11, 30), implemented=6, score=None)
        snap(datetime.date(2026, 12, 10), implemented=8, score=66)
        t = on(DEC_15)
        self.assertEqual([p["score"] for p in t["points"]], [60, None, 66])
        self.assertEqual((t["score_delta_pts"], t["score_delta_from"], t["score_delta_to"]), (6, "2026-10", "2026-12"))
        self.assertEqual((t["delta_pts"], t["delta_from"], t["delta_to"]), (20, "2026-11", "2026-12"))

    def test_a_single_snapshot_has_nothing_to_compare(self):
        snap(datetime.date(2026, 12, 10), implemented=8, score=68)
        t = on(DEC_15)
        self.assertEqual(len(t["points"]), 1)
        for key in ("delta_pts", "delta_from", "delta_to", "score_delta_pts", "score_delta_from", "score_delta_to"):
            self.assertIsNone(t[key], key)
        self.assertEqual(t["current_month"], "2026-12")

    def test_no_snapshot_at_all(self):
        t = on(DEC_15)
        self.assertEqual(t["points"], [])
        self.assertIsNone(t["delta_pts"])
        self.assertIsNone(t["score_delta_pts"])

    def test_december_to_january_is_one_month_across_the_year(self):
        snap(datetime.date(2026, 12, 31), implemented=6, score=62)
        snap(datetime.date(2027, 1, 4), implemented=7, score=65)
        t = on(datetime.date(2027, 1, 9))
        self.assertEqual(t["current_month"], "2027-01")
        self.assertEqual([p["month"] for p in t["points"]], ["2026-12", "2027-01"])
        self.assertEqual((t["score_delta_pts"], t["score_delta_from"], t["score_delta_to"]), (3, "2026-12", "2027-01"))

    def test_an_empty_prior_month_measured_no_share(self):
        # November had no applicable controls (stored pct 0, no score); 3 of 10 implemented now is no 30-point rise.
        snap(datetime.date(2026, 11, 28), implemented=0, score=None, applicable=0)
        snap(datetime.date(2026, 12, 10), implemented=3, score=40)
        t = on(DEC_15)
        self.assertEqual([p["pct"] for p in t["points"]], [0, 30])
        for key in ("delta_pts", "delta_from", "delta_to", "score_delta_pts"):
            self.assertIsNone(t[key], key)

    def test_an_empty_month_between_is_skipped_by_the_share(self):
        snap(datetime.date(2026, 10, 30), implemented=2, score=50)
        snap(datetime.date(2026, 11, 28), implemented=0, score=None, applicable=0)
        snap(datetime.date(2026, 12, 10), implemented=3, score=55)
        t = on(DEC_15)
        self.assertEqual((t["delta_pts"], t["delta_from"], t["delta_to"]), (10, "2026-10", "2026-12"))
        self.assertEqual((t["score_delta_pts"], t["score_delta_from"]), (5, "2026-10"))

    def test_an_empty_latest_month_has_no_share_change(self):
        snap(datetime.date(2026, 11, 28), implemented=3, score=40)
        snap(datetime.date(2026, 12, 10), implemented=0, score=None, applicable=0)
        t = on(DEC_15)
        self.assertIsNone(t["delta_pts"])
        self.assertIsNone(t["score_delta_pts"])

    def test_history_that_stops_before_this_month_says_which_months(self):
        # Nothing recorded since October: the comparison is September to October, and the screen is told it is now
        # December rather than being left to call it this month's change.
        snap(datetime.date(2026, 9, 30), implemented=5, score=60)
        snap(datetime.date(2026, 10, 30), implemented=6, score=63)
        t = on(DEC_15)
        self.assertEqual((t["score_delta_from"], t["score_delta_to"], t["current_month"]),
                         ("2026-09", "2026-10", "2026-12"))


class SummaryCarriesTheMonthsTests(APITestBase):
    def test_the_summary_sends_each_delta_with_its_months(self):
        today = timezone.localdate()
        last_month = today.replace(day=1) - datetime.timedelta(days=1)
        snap(last_month, implemented=7, score=75)
        # Today's row exists, so the summary's own record_today leaves it as it is.
        snap(today, implemented=8, score=68)
        readiness = self.client_for(self.manager).get("/api/analytics/summary/").data["readiness"]
        this, before = f"{today:%Y-%m}", f"{last_month:%Y-%m}"
        self.assertEqual(readiness["current_month"], this)
        self.assertEqual((readiness["score_delta_pts"], readiness["score_delta_from"], readiness["score_delta_to"]),
                         (-7, before, this))
        self.assertEqual((readiness["delta_pts"], readiness["delta_from"], readiness["delta_to"]), (10, before, this))
