import { test, expect, open } from "../fixtures.js";

// B7 as decided: answers a vendor returned that nobody here has reviewed are awaiting review, not current assurance.
// The vendor's own answers are fed to the page: the shared database cannot stage a vendor holding only that.
const DETAIL = /\/api\/vendors\/\d+\/$/;
const OUTCOME = /\/api\/vendor-assessments\/9000\d\d\/$/;

function day(offset) {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toISOString().slice(0, 10);
}

function waiting(id, title, extra = {}) {
  return {
    id, kind: "questionnaire", kind_display: "Security questionnaire", title, result: "pending",
    result_display: "Pending review", issued_at: null, expires_at: null, is_expired: false, period_start: null,
    period_end: null, document: null, document_hidden: false, findings: "", answers: {},
    created_at: `${day(-3)}T10:00:00Z`, ...extra,
  };
}

test.describe("vendor answers awaiting review", () => {
  test("the overview says awaiting review and counts the answers apart from current assurance", async ({ page }) => {
    await page.route(DETAIL, async (route) => {
      if (route.request().method() !== "GET") return route.fallback();
      const response = await route.fetch();
      const vendor = await response.json();
      vendor.assurance = { ...vendor.assurance, posture: "awaiting_review", current: 0, expired: 0, unsatisfactory: 0, unread: 1 };
      vendor.risk_rating = "high";
      return route.fulfill({ response, json: vendor });
    });
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toBeVisible();
    await expect(page.getByText("Awaiting review", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("0 current · 0 expired · 1 awaiting review")).toBeVisible();
    await expect(page.getByText("No assurance", { exact: true })).toHaveCount(0);
  });

  // Round 3: an older or hand-filed questionnaire has no returned-link notice, so its outcome is recorded from the
  // Assurance tab, through the same call the Questionnaire tab makes.
  test("every questionnaire awaiting review can be given an outcome from the Assurance tab", async ({ page }) => {
    const reviewed = {};
    await page.route(DETAIL, async (route) => {
      if (route.request().method() !== "GET") return route.fallback();
      const response = await route.fetch();
      const vendor = await response.json();
      const extra = [
        waiting(900001, "Answers filed by hand", { expires_at: day(-30), is_expired: true, findings: "Paper copy." }),
        waiting(900002, "Questionnaire answered by Amazon", {
          answers: { [vendor.questionnaire?.[0]?.id || "soc2"]: { answer: "no", note: "Planned for next quarter" } },
        }),
      ].filter((row) => !reviewed[row.id]);
      vendor.assessments = [...(vendor.assessments || []), ...extra];
      return route.fulfill({ response, json: vendor });
    });
    const sent = [];
    await page.route(OUTCOME, async (route) => {
      const id = Number(route.request().url().match(/(\d+)\/$/)[1]);
      sent.push([route.request().method(), id, route.request().postDataJSON()]);
      reviewed[id] = true;
      return route.fulfill({ json: { id, result: "exceptions" } });
    });
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await page.getByRole("tablist", { name: "Vendor sections" }).getByRole("tab", { name: "Assurance", exact: true }).click();

    const box = page.getByLabel("Questionnaires awaiting review");
    await expect(box.getByText("Answers filed by hand")).toBeVisible();
    await expect(box.getByText("Questionnaire answered by Amazon")).toBeVisible();
    // Not assurance, so never lapsed: no "Expired" on either.
    await expect(box.getByText(/Expired/)).toHaveCount(0);
    await box.getByRole("button", { name: "Show the answers" }).click();
    await expect(box.getByText("Planned for next quarter")).toBeVisible();

    await box.getByRole("button", { name: "Exceptions noted: Answers filed by hand" }).click();
    await expect(page.getByText("Outcome recorded: exceptions noted.")).toBeVisible();
    expect(sent).toEqual([["PATCH", 900001, { result: "exceptions" }]]);
    await expect(box.getByText("Answers filed by hand")).toHaveCount(0);
    await expect(box.getByRole("button", { name: /^Satisfactory: / })).toHaveCount(1);
  });

  // Round 4: answers returned by link all carry one title, so each row is named by its date and place as well; the
  // focus follows an outcome recorded from the keyboard; and removing one says it was a questionnaire.
  test("rows that share a title are told apart, and the focus follows a keyboard outcome", async ({ page }) => {
    const done = {};
    const title = "Questionnaire answered by Amazon Web Services";
    await page.route(DETAIL, async (route) => {
      if (route.request().method() !== "GET") return route.fallback();
      const response = await route.fetch();
      const vendor = await response.json();
      const extra = [
        waiting(900011, title, { created_at: `${day(-2)}T10:00:00Z` }),
        waiting(900012, title, { created_at: `${day(-20)}T10:00:00Z` }),
        waiting(900013, title, { created_at: `${day(-40)}T10:00:00Z` }),
      ].filter((row) => !done[row.id]);
      vendor.assessments = [...(vendor.assessments || []), ...extra];
      return route.fulfill({ response, json: vendor });
    });
    await page.route(OUTCOME, async (route) => {
      const id = Number(route.request().url().match(/(\d+)\/$/)[1]);
      done[id] = true;
      return route.request().method() === "DELETE" ? route.fulfill({ status: 204, body: "" }) : route.fulfill({ json: { id } });
    });
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await page.getByRole("tablist", { name: "Vendor sections" }).getByRole("tab", { name: "Assurance", exact: true }).click();
    const box = page.getByLabel("Questionnaires awaiting review");

    const names = await box.getByRole("button", { name: /^Satisfactory: / }).evaluateAll((els) => els.map((e) => e.getAttribute("aria-label")));
    expect(names).toHaveLength(3);
    expect(new Set(names).size).toBe(3);
    expect(names[0]).toMatch(/, filed .+, 1 of 3$/);
    const removes = await box.getByRole("button", { name: /^Remove / }).evaluateAll((els) => els.map((e) => e.getAttribute("aria-label")));
    expect(new Set(removes).size).toBe(3);

    // Enter on the first row's outcome: the focus lands on the row that takes its place.
    await box.getByRole("button", { name: /^Satisfactory: .*, 1 of 3$/ }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText("Outcome recorded: satisfactory.")).toBeVisible();
    await expect(box.getByRole("button", { name: /^Satisfactory: / })).toHaveCount(2);
    await expect(page.locator(":focus")).toHaveAttribute("aria-label", /^Satisfactory: .*, 1 of 2$/);

    // Removing one is a questionnaire removed, not a report.
    await box.getByRole("button", { name: /^Remove .*, 2 of 2$/ }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await expect(page.getByText("Questionnaire removed.")).toBeVisible();
    await expect(box.getByRole("button", { name: /^Satisfactory: / })).toHaveCount(1);

    // The last one: the focus goes to the panel's heading, which stays up to say every questionnaire has an outcome.
    await box.getByRole("button", { name: /^Unsatisfactory: .*, 1 of 1$/ }).focus();
    await page.keyboard.press("Enter");
    await expect(box.getByText("Every questionnaire on file has an outcome.")).toBeVisible();
    await expect(page.locator(":focus")).toHaveText("Questionnaires awaiting review");
  });
});
