import { test, expect, expectBrowserError, open, topHeading } from "../fixtures.js";

// Phase B of the 27 December review: the line a date field shows under itself when it cannot save ("Not saved. ...")
// was drawn while the pointer that took the focus away was still pressed. Everything below moved down a line between
// the press and the release, so the first click on the control below the field was lost.

// See date-input.spec.js: Firefox names a read the page cancelled by navigating away NS_BINDING_ABORTED.
test.beforeEach(({ page }) => {
  expectBrowserError(page, /^GET \S+: NS_BINDING_ABORTED$/);
});

function watchPatches(page, pattern) {
  const sent = [];
  page.on("request", (req) => {
    if (req.method() === "PATCH" && pattern.test(req.url())) sent.push(req.postDataJSON());
  });
  return sent;
}

/** Leaves the field's date in part, as date-input.spec.js does. */
async function makePartial(page, field) {
  const empty = (await field.inputValue()) === "";
  await field.focus();
  if (empty) await page.keyboard.type("05");
  else await page.keyboard.press("Backspace");
  expect(await field.evaluate((el) => el.validity.badInput), "the field holds part of a date").toBe(true);
}

function listRisks(page) {
  return page.evaluate(async () => {
    const headers = {};
    const stored = localStorage.getItem("access");
    if (stored) headers.Authorization = `Bearer ${stored}`;
    const res = await fetch("/api/risks/", { headers, credentials: "include" });
    const body = await res.json();
    return Array.isArray(body) ? body : body.results;
  });
}

test("a click on the button below a date that cannot be saved is not lost", async ({ page }) => {
  await open(page, "/risks", "Risk register");
  const risk = (await listRisks(page)).find((r) => r.status !== "closed" && r.due_date);
  expect(risk, "the demo data holds a live risk with a due date").toBeTruthy();
  const pattern = new RegExp(`/api/risks/${risk.id}/$`);
  // The plan is saved to the page only: the risk keeps what the seed gave it for the specs that follow.
  await page.route(pattern, async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    const body = route.request().postDataJSON();
    return route.fulfill({ json: { ...risk, ...body } });
  });
  const sent = watchPatches(page, pattern);
  await page.goto(`/risks?risk=${risk.id}`);
  await expect(topHeading(page, "Risk register")).toBeVisible();
  const field = page.getByLabel("Due date", { exact: true });
  await expect(field).toHaveValue(risk.due_date);

  // A changed plan puts its Save button under the row that holds the due date.
  await page.getByLabel("Mitigation plan", { exact: true }).fill(`${risk.mitigation_plan || ""} Reviewed again.`);
  const save = page.getByRole("button", { name: "Save changes", exact: true });
  await expect(save).toBeVisible();

  await makePartial(page, field);
  // One ordinary click, straight from the half-typed date: it must save the plan.
  await save.click();
  await expect.poll(() => sent).toEqual([{ mitigation_plan: `${risk.mitigation_plan || ""} Reviewed again.` }]);
  // The reason the date was not saved still shows, once the click is over.
  await expect(page.getByText("Not saved. Enter the whole date, or clear it.")).toBeVisible();
  expect(await field.evaluate((el) => el.validity.badInput), "the partial date stays on screen").toBe(true);
});

// The verifier's round: a whole date changed and left by the click on the plan's Save button started the date's save,
// which disabled that button between the press and the release, so the plan was never sent. Both saves go, in order.
test("a click on the plan's Save straight from a changed due date saves both", async ({ page }) => {
  await open(page, "/risks", "Risk register");
  const risk = (await listRisks(page)).find((r) => r.status !== "closed" && r.due_date);
  expect(risk, "the demo data holds a live risk with a due date").toBeTruthy();
  const pattern = new RegExp(`/api/risks/${risk.id}/$`);
  // Answered here, each save on top of the last, so the risk keeps what the seed gave it.
  let current = { ...risk };
  await page.route(pattern, async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    current = { ...current, ...route.request().postDataJSON() };
    return route.fulfill({ json: current });
  });
  const sent = watchPatches(page, pattern);
  await page.goto(`/risks?risk=${risk.id}`);
  await expect(topHeading(page, "Risk register")).toBeVisible();
  const field = page.getByLabel("Due date", { exact: true });
  await expect(field).toHaveValue(risk.due_date);

  const plan = `${risk.mitigation_plan || ""} Checked again.`;
  await page.getByLabel("Mitigation plan", { exact: true }).fill(plan);
  const day = risk.due_date === "2027-03-04" ? "2027-03-05" : "2027-03-04";
  await field.fill(day);
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect.poll(() => sent).toEqual([{ due_date: day }, { mitigation_plan: plan }]);
  await expect(page.getByText("Changes saved.")).toBeVisible();
  await expect(field).toHaveValue(day);
  await expect(page.getByRole("button", { name: "Save changes", exact: true })).toHaveCount(0);
});
