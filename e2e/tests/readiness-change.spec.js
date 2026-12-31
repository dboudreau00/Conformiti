import { test, expect, open } from "../fixtures.js";

// R9 and R10 of the 27 December 2026 review, in the browser: each card words the change in the measure it shows, named
// by the months it compares. The summary's readiness block is replaced with the opposing-direction history (the share
// implemented up 70 to 80 while the score falls 75 to 68), so a card that asked for the other measure would show the
// other number. Everything else in the summary is the server's own. The same history drives
// backend/analytics/tests_review_095om_trend.py and trend-wording.spec.js.
const SUMMARY = /\/api\/analytics\/summary\/$/;

function readiness(over = {}) {
  return {
    score: 68,
    pct: 80,
    implemented: 8,
    applicable: 10,
    bands: { ready: 2, nearly: 3, at_risk: 3, not_started: 2 },
    current_month: "2026-12",
    score_delta_pts: -7, score_delta_from: "2026-11", score_delta_to: "2026-12",
    delta_pts: 10, delta_from: "2026-11", delta_to: "2026-12",
    trend: [
      { label: "Nov", month: "2026-11", date: "2026-11-28", pct: 70, score: 75, implemented: 7, applicable: 10 },
      { label: "Dec", month: "2026-12", date: "2026-12-10", pct: 80, score: 68, implemented: 8, applicable: 10 },
    ],
    ...over,
  };
}

async function serveReadiness(page, block) {
  await page.route(SUMMARY, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    await route.fulfill({ response, json: { ...json, readiness: block } });
  });
}

// The innermost panel holding `label`: panels are <section>s, and an ancestor comes before its descendants.
const card = (page, label) => page.locator("section").filter({ has: page.getByText(label, { exact: true }) }).last();

test.describe("readiness change on the dashboard and analytics", () => {
  test("the score card shows the score's change and the share card the share's", async ({ page }) => {
    await serveReadiness(page, readiness());

    await open(page, "/", "Dashboard");
    const score = card(page, "Readiness score");
    await expect(score.getByText("-7 pts this month", { exact: true })).toBeVisible();
    await expect(score.getByText(/\+10 pts/)).toHaveCount(0);

    await open(page, "/analytics", "Analytics");
    const share = card(page, "Share implemented");
    await expect(share.getByText("+10 pts this month", { exact: true })).toBeVisible();
    await expect(share.getByText(/-7 pts/)).toHaveCount(0);
  });

  test("a month without a snapshot is named, not called this month", async ({ page }) => {
    await serveReadiness(page, readiness({
      score_delta_from: "2026-10", delta_from: "2026-10",
      trend: [
        { label: "Oct", month: "2026-10", date: "2026-10-30", pct: 70, score: 75, implemented: 7, applicable: 10 },
        { label: "Dec", month: "2026-12", date: "2026-12-10", pct: 80, score: 68, implemented: 8, applicable: 10 },
      ],
    }));

    await open(page, "/", "Dashboard");
    const score = card(page, "Readiness score");
    await expect(score.getByText("-7 pts since October", { exact: true })).toBeVisible();
    await expect(score.getByText(/this month/)).toHaveCount(0);

    await open(page, "/analytics", "Analytics");
    await expect(card(page, "Share implemented").getByText("+10 pts since October", { exact: true })).toBeVisible();
  });

  test("no earlier score means no score change, and zero says unchanged", async ({ page }) => {
    await serveReadiness(page, readiness({
      score_delta_pts: null, score_delta_from: null, score_delta_to: null,
      delta_pts: 0,
    }));

    await open(page, "/", "Dashboard");
    const score = card(page, "Readiness score");
    await expect(score.locator(".hero-score")).toHaveText("68");
    await expect(score.getByText(/pts|Unchanged/)).toHaveCount(0);

    await open(page, "/analytics", "Analytics");
    await expect(card(page, "Share implemented").getByText("Unchanged this month", { exact: true })).toBeVisible();
  });
});
