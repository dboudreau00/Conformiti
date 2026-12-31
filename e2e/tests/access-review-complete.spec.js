import { test, expect, expectBrowserError, open } from "../fixtures.js";

// Phase B of the 27 December review: completing an access review applies the decisions on record, so a decision another
// reviewer changed after this page was drawn (a Keep turned into a Revoke) was applied without being seen. The page now
// sends the decisions it shows, and the server refuses the completion when one has changed. The rows and the answers
// are fed here, so the seeded review stays open for the specs that follow.
const ITEMS = /\/api\/access-review-items\/\?review=\d+/;
const COMPLETE = /\/api\/access-reviews\/(\d+)\/complete\/$/;

test("completing sends the decisions shown, and a decision changed since is refused, named and shown", async ({ page }) => {
  expectBrowserError(page, /status of 409/);
  const ids = {};
  let changed = null;
  await page.route(ITEMS, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const rows = Array.isArray(body) ? body : body.results;
    for (const r of rows) {
      ids[r.username] = r.id;
      r.decision = r.id === changed ? "revoke" : "keep";
    }
    return route.fulfill({ response, json: body });
  });
  const posted = [];
  await page.route(COMPLETE, async (route) => {
    const body = route.request().postDataJSON();
    posted.push(body);
    if (posted.length === 1) {
      // Another reviewer turned Owen's Keep into a Revoke after this page was drawn.
      changed = ids.owen;
      return route.fulfill({
        status: 409,
        json: {
          detail: "1 decision changed since this page was loaded. Reload, check them, then complete the review.",
          code: "decisions_changed",
          changed: [{ id: ids.owen, username: "owen", decision: "revoke" }],
        },
      });
    }
    const review = await (await route.fetch({ url: route.request().url().replace(/complete\/$/, ""), method: "GET" })).json();
    return route.fulfill({
      json: { ...review, status: "completed", completed_at: new Date().toISOString(), applied: { revoked: [], skipped: [] } },
    });
  });

  await open(page, "/user-audit", "User audit");
  const owen = page.getByRole("radiogroup", { name: "Decision for Owen Owner" });
  await expect(owen.getByRole("radio", { name: "Keep" })).toBeChecked();
  const shown = Object.fromEntries(Object.values(ids).map((id) => [String(id), "keep"]));

  await page.getByRole("button", { name: "Complete review" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Complete review" }).click();
  await expect(page.getByText(/^Not completed\. 1 decision changed since this page was loaded: Owen Owner \(now Revoke\)\./))
    .toBeVisible();
  expect(posted).toEqual([{ decisions: shown }]);
  // The rows were read again: Owen's row shows the Revoke now on record, and nothing was completed.
  await expect(owen.getByRole("radio", { name: "Revoke" })).toBeChecked();
  await expect(page.getByRole("combobox", { name: /access review/i })).toContainText(/open/i);

  // Completed with the decisions now shown, which match the record.
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "Complete review" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Owen Owner").first()).toBeVisible();
  await dialog.getByRole("button", { name: "Complete review" }).click();
  await expect(page.getByRole("combobox", { name: /access review/i })).toContainText(/completed/i);
  expect(posted[1]).toEqual({ decisions: { ...shown, [String(ids.owen)]: "revoke" } });
});
