import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: the Vendors screen acting on what it read earlier. Writes are answered here, not by
// the shared database, so the seeded vendors stay as they are for the specs that follow.
const DETAIL = /\/api\/vendors\/\d+\/$/;
const FAKE_ROW = /\/api\/vendor-assessments\/9001\d\d\/$/;

function day(offset) {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toISOString().slice(0, 10);
}

function row(id, kind, title, extra = {}) {
  return {
    id, kind, kind_display: kind, title, result: "pending", result_display: "Pending review", issued_at: null,
    expires_at: null, is_expired: false, period_start: null, period_end: null, document: null, document_hidden: false,
    findings: "", answers: {}, created_at: `${day(-3)}T10:00:00Z`, ...extra,
  };
}

/** Adds `rows` to the vendor the page reads, leaving out the ones the page has removed. With `onlyThese`, the
 * vendor's own questionnaires are left out too, so it has none. */
async function feedRows(page, rows, { onlyThese = false } = {}) {
  const removed = new Set();
  await page.route(DETAIL, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    const response = await route.fetch();
    const vendor = await response.json();
    const own = (vendor.assessments || []).filter((a) => !onlyThese || a.kind !== "questionnaire");
    vendor.assessments = [...own, ...rows.filter((r) => !removed.has(r.id))];
    return route.fulfill({ response, json: vendor });
  });
  await page.route(FAKE_ROW, (route) => {
    if (route.request().method() !== "DELETE") return route.fallback();
    removed.add(Number(route.request().url().match(/(\d+)\/$/)[1]));
    return route.fulfill({ status: 204, body: "" });
  });
}

async function openAssurance(page) {
  await open(page, "/vendors", "Vendors");
  await page.getByRole("button", { name: /Amazon Web Services/ }).click();
  await page.getByRole("tablist", { name: "Vendor sections" }).getByRole("tab", { name: "Assurance", exact: true }).click();
}

const focusedRowText = (page) => page.evaluate(() => document.activeElement?.closest("li")?.textContent || "");

function hold() {
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  return { held, release };
}

test.describe("the Vendors screen after a write", () => {
  test("removing a questionnaire awaiting review moves the focus to the row that takes its place", async ({ page }) => {
    const title = "Questionnaire answered by Amazon Web Services";
    await feedRows(page, [
      row(900111, "questionnaire", title, { created_at: `${day(-2)}T10:00:00Z` }),
      row(900112, "questionnaire", title, { created_at: `${day(-20)}T10:00:00Z` }),
    ]);
    await openAssurance(page);
    const box = page.getByLabel("Questionnaires awaiting review");
    await box.getByRole("button", { name: /^Remove .*, 1 of 2$/ }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await expect(page.getByText("Questionnaire removed.")).toBeVisible();
    await expect(page.locator(":focus")).toHaveAttribute("aria-label", /^Satisfactory: .*, 1 of 1$/);

    // The last one: the panel's heading takes the focus.
    await box.getByRole("button", { name: /^Remove .*, 1 of 1$/ }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await expect(box.getByRole("button", { name: /^Satisfactory: / })).toHaveCount(0);
    await expect(page.locator(":focus")).toHaveText("Questionnaires awaiting review");
  });

  test("removing a report moves the focus to the report that takes its place", async ({ page }) => {
    await feedRows(page, [
      row(900121, "pentest", "Fake test A", { result: "satisfactory", result_display: "Satisfactory" }),
      row(900122, "pentest", "Fake test B", { result: "satisfactory", result_display: "Satisfactory" }),
    ], { onlyThese: true });
    await openAssurance(page);
    const reports = page.locator("section")
      .filter({ has: page.getByRole("heading", { name: "Assurance reports", exact: true }) }).last();
    // A vendor with no questionnaire has no questionnaires panel, before the removal or after it.
    await expect(reports.getByText("Fake test A")).toBeVisible();
    await expect(page.getByLabel("Questionnaires awaiting review")).toHaveCount(0);
    await reports.locator("li", { hasText: "Fake test A" }).getByRole("button", { name: /^Remove / }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await expect(page.getByText("Report removed.")).toBeVisible();
    await expect(reports.getByText("Fake test A")).toHaveCount(0);
    await expect.poll(() => focusedRowText(page)).toContain("Fake test B");
    await expect(page.getByLabel("Questionnaires awaiting review")).toHaveCount(0);
    await expect(page.getByText("Every questionnaire on file has an outcome.")).toHaveCount(0);
  });

  test("a write that ends after the person moved to another vendor leaves that vendor on screen", async ({ page }) => {
    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await page.route(/\/api\/vendors\/\d+\/mark_reviewed\/$/, async (route) => {
      await held;
      return route.fulfill({ json: {} });
    });
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toBeVisible();
    await page.getByRole("button", { name: "Mark reviewed" }).click();
    await page.getByRole("button", { name: /^Okta/ }).click();
    await expect(page.getByRole("heading", { name: "Okta" })).toBeVisible();
    release();
    await expect(page.getByText("Review recorded.")).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("heading", { name: "Okta" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^Okta/ })).toHaveAttribute("aria-current", "true");
  });

  // The verifier's round: the selection was read before the register was fetched again, so a click made while it was
  // on its way was undone when it arrived.
  test("a click made while the register is read again after a write is not undone", async ({ page }) => {
    await page.route(/\/api\/vendors\/\d+\/mark_reviewed\/$/, (route) => route.fulfill({ json: {} }));
    const REGISTER = /\/api\/vendors\/(\?.*)?$/;
    let reviewed = false;
    const { held, release } = hold();
    await page.route(REGISTER, async (route) => {
      if (reviewed && route.request().method() === "GET") await held;
      return route.fallback();
    });
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toBeVisible();
    reviewed = true;
    const asked = page.waitForRequest((r) => REGISTER.test(r.url()) && r.method() === "GET");
    await page.getByRole("button", { name: "Mark reviewed" }).click();
    await asked;
    await page.getByRole("button", { name: /^Okta/ }).click();
    await expect(page.getByRole("heading", { name: "Okta" })).toBeVisible();
    release();
    await expect(page.getByText("Review recorded.")).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("heading", { name: "Okta" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^Okta/ })).toHaveAttribute("aria-current", "true");
  });

  test("an edit sends only the fields changed, never the review date read when the form opened", async ({ page }) => {
    const sent = [];
    await page.route(DETAIL, (route) => {
      if (route.request().method() !== "PATCH") return route.fallback();
      sent.push(route.request().postDataJSON());
      return route.fulfill({ json: { id: 1 } });
    });
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toBeVisible();

    // Nothing changed: nothing is sent.
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("What they do for us").fill("Cloud hosting and storage");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Vendor updated.")).toBeVisible();
    expect(sent).toEqual([{ category: "Cloud hosting and storage" }]);
  });
});
