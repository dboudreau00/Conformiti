import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: a control's "Last tested" and "Test every" fields were both disabled while either
// one saved, so the field the person moved to from a changed test date lost the click and the focus. Each is now held
// only for its own save, and the saves go one at a time in the order asked. The saves are answered here, so the control
// keeps what the seed gave it.
const CONTROL_PATCH = /\/api\/controls\/(\d+)\/$/;

async function openControl(page) {
  await open(page, "/controls", "Controls");
  await page.getByLabel("Search controls", { exact: true }).fill("A.5.7");
  const row = page.getByRole("main").locator("[aria-expanded]").first();
  await expect(row).toContainText("A.5.7");
  await row.click();
  const field = page.getByLabel("Last tested", { exact: true });
  await expect(field).toBeEnabled();
  return field;
}

test("the field moved to while the test date saves keeps the focus, and both changes are saved in order", async ({ page }) => {
  const sent = [];
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  await page.route(CONTROL_PATCH, async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    const body = route.request().postDataJSON();
    sent.push(body);
    if (sent.length === 1) await held;
    return route.fulfill({ json: { id: Number(route.request().url().match(CONTROL_PATCH)[1]), ...body } });
  });
  const tested = await openControl(page);
  const every = page.getByLabel("Test every (days)", { exact: true });
  const status = page.getByLabel("Status", { exact: true });
  const day = (await tested.inputValue()) === "2026-01-20" ? "2026-01-21" : "2026-01-20";

  await tested.fill(day);
  await every.click();
  await expect.poll(() => sent.length).toBe(1);
  await expect(every).toBeFocused();
  await every.fill("90");
  await every.press("Enter");
  const target = (await status.inputValue()) === "implemented" ? "in_progress" : "implemented";
  await status.selectOption(target);
  // The choice shows while the date's save is still out, and nothing else was sent yet.
  await expect(status).toHaveValue(target);
  expect(sent).toEqual([{ last_tested_on: day }]);

  release();
  await expect.poll(() => sent).toEqual([{ last_tested_on: day }, { test_interval_days: 90 }, { status: target }]);
  await expect(page.getByText("Status updated.")).toBeVisible();
  await expect(tested).toHaveValue(day);
  await expect(every).toHaveValue("90");
  await expect(status).toHaveValue(target);
});
