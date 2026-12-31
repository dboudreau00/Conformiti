import { test, expect, expectBrowserError, open, topHeading } from "../fixtures.js";

// The shared date field (components/ui/DateInput.jsx) on the two screens that use it: a control's "Last tested" and a
// risk's "Due date". A date typed in part reads as an empty value, exactly like a cleared field, so these drive the
// keyboard the way a person does and count what reaches the API.

// The fixture forgives a read the page cancelled by navigating away under Chromium's name for it (ERR_ABORTED); this
// spec also runs in Firefox, which names it NS_BINDING_ABORTED.
test.beforeEach(({ page }) => {
  expectBrowserError(page, /^GET \S+: NS_BINDING_ABORTED$/);
});

/** Every PATCH body the page sends to a URL matching `pattern`. */
function watchPatches(page, pattern) {
  const sent = [];
  page.on("request", (req) => {
    if (req.method() === "PATCH" && pattern.test(req.url())) sent.push(req.postDataJSON());
  });
  return sent;
}

/** Leaves a date in part: Backspace clears the part that takes the focus first, and an empty field gets one part
 * typed (05 is a valid month and a valid day, whichever the locale puts first). The keys go through page.keyboard:
 * Locator.press focuses the field again before each key. */
async function makePartial(page, field) {
  const empty = (await field.inputValue()) === "";
  await field.focus();
  if (empty) await page.keyboard.type("05");
  else await page.keyboard.press("Backspace");
  expect(await field.evaluate((el) => el.validity.badInput), "the field holds part of a date").toBe(true);
}

/** Clears every part of the date by hand: Backspace, then Tab to the next part. */
async function clearByHand(page, field) {
  await field.focus();
  for (let i = 0; i < 3; i += 1) {
    await page.keyboard.press("Backspace");
    if (i < 2) await page.keyboard.press("Tab");
  }
  expect(await field.evaluate((el) => el.value === "" && !el.validity.badInput), "every part was cleared").toBe(true);
}

/** Proving that nothing was sent has no event to wait for, so a stray request gets a moment to show. */
function settle(page) {
  return page.waitForTimeout(500);
}

const CONTROL_PATCH = /\/api\/controls\/\d+\/$/;

/** Moves the focus out of the field the way a person does. Locator.blur() is not enough: Firefox emptied a part-typed
 * date only when the focus really moved. */
function leave(page) {
  return page.getByLabel("Search controls", { exact: true }).click();
}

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

test.describe("a control's last tested date", () => {
  test("a part removed from a saved date is never sent, by leaving or by Enter, and Escape puts it back", async ({ page }) => {
    const sent = watchPatches(page, CONTROL_PATCH);
    const field = await openControl(page);
    const seed = await field.inputValue();
    // A saved date first: the review's case is one part removed from a saved date, then the focus moved elsewhere.
    const saved = seed === "2026-03-10" ? "2026-03-11" : "2026-03-10";
    await field.fill(saved);
    await field.press("Enter");
    await expect.poll(() => sent.length).toBe(1);
    await expect(field).toBeEnabled();
    await expect(field).toHaveValue(saved);

    await makePartial(page, field);
    await leave(page);
    await expect(page.getByText("Not saved. Enter the whole date, or clear it.")).toBeVisible();
    await expect(field).toHaveAttribute("aria-invalid", "true");
    expect(await field.evaluate((el) => el.validity.badInput), "the partial date stays on screen").toBe(true);

    await field.focus();
    await field.press("Enter");
    await expect(field).toBeFocused();
    await field.press("Escape");
    await expect(field).toHaveValue(saved);
    expect(await field.evaluate((el) => el.validity.badInput), "the partial date is gone").toBe(false);
    await expect(page.getByText("Not saved. Enter the whole date, or clear it.")).toHaveCount(0);
    await settle(page);
    expect(sent).toEqual([{ last_tested_on: saved }]);

    // Back to what the seed had, for the specs that follow.
    if (seed) {
      await field.fill(seed);
      await field.press("Enter");
    } else {
      await clearByHand(page, field);
      await leave(page);
    }
    await expect.poll(() => sent).toEqual([{ last_tested_on: saved }, { last_tested_on: seed || null }]);
    await expect(field).toBeEnabled();
  });

  test("a date after today is never sent and the field says why", async ({ page }) => {
    const sent = watchPatches(page, CONTROL_PATCH);
    const field = await openControl(page);

    await field.fill("2099-01-01");
    await leave(page);
    await expect(page.getByText(/^Not saved\. Choose a date on or before /)).toBeVisible();
    await field.focus();
    await field.press("Enter");
    await expect(field).toBeFocused();
    await expect(field).toHaveValue("2099-01-01");
    await settle(page);
    expect(sent).toEqual([]);
    await field.press("Escape");
  });

  test("a whole date saves once on Enter, and clearing every part saves an explicit clear", async ({ page }) => {
    const sent = watchPatches(page, CONTROL_PATCH);
    const field = await openControl(page);
    const saved = await field.inputValue();
    const day = saved === "2026-01-15" ? "2026-01-16" : "2026-01-15";

    await field.fill(day);
    await field.press("Enter");
    await expect(page.getByText("Test date recorded.")).toBeVisible();
    await expect(field).toHaveValue(day);
    await expect(field).toBeEnabled();
    // Leaving again with nothing changed sends nothing more.
    await field.focus();
    await leave(page);
    await settle(page);
    expect(sent).toEqual([{ last_tested_on: day }]);

    await clearByHand(page, field);
    await leave(page);
    await expect.poll(() => sent).toEqual([{ last_tested_on: day }, { last_tested_on: null }]);
    await expect(field).toBeEnabled();
    await expect(field).toHaveValue("");

    // Leaves the control as the seed had it, for the specs that follow.
    if (saved) {
      await field.fill(saved);
      await field.press("Enter");
      await expect.poll(() => sent.length).toBe(3);
      await expect(field).toBeEnabled();
      await expect(field).toHaveValue(saved);
    }
  });

  test("a save the server refuses shows the saved date again and says it was not saved", async ({ page }) => {
    expectBrowserError(page, /status of 500/);
    const sent = watchPatches(page, CONTROL_PATCH);
    await page.route(CONTROL_PATCH, (route) => {
      if (route.request().method() !== "PATCH") return route.continue();
      return route.fulfill({ status: 500, contentType: "application/json", body: "{}" });
    });
    const field = await openControl(page);
    const saved = await field.inputValue();
    const day = saved === "2026-02-03" ? "2026-02-04" : "2026-02-03";

    await field.fill(day);
    await field.press("Enter");
    await expect(page.getByText("Not saved. The field shows the date on record.")).toBeVisible();
    await expect(field).toHaveValue(saved);
    await expect(page.getByText("Test date recorded.")).toHaveCount(0);
    // Leaving the field again does not send the refused date a second time.
    await field.focus();
    await leave(page);
    await settle(page);
    expect(sent).toEqual([{ last_tested_on: day }]);
  });
});

/** Read through the page's own credentials so it works under either transport (the header token or the cookie). */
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

async function openRisk(page) {
  await open(page, "/risks", "Risk register");
  const risk = (await listRisks(page)).find((r) => r.status !== "closed" && r.due_date);
  expect(risk, "the demo data holds a live risk with a due date").toBeTruthy();
  await page.goto(`/risks?risk=${risk.id}`);
  await expect(topHeading(page, "Risk register")).toBeVisible();
  const field = page.getByLabel("Due date", { exact: true });
  await expect(field).toHaveValue(risk.due_date);
  return { risk, field, pattern: new RegExp(`/api/risks/${risk.id}/$`) };
}

test.describe("a risk's due date", () => {
  test("a part removed from the due date is never sent, by leaving or by Enter", async ({ page }) => {
    const { risk, field, pattern } = await openRisk(page);
    const sent = watchPatches(page, pattern);

    await makePartial(page, field);
    // Into the next field, as a person would: Firefox emptied the date there, and the save then cleared it.
    await page.getByLabel("Jira key", { exact: true }).click();
    await expect(page.getByText("Not saved. Enter the whole date, or clear it.")).toBeVisible();
    expect(await field.evaluate((el) => el.validity.badInput), "the partial date stays on screen").toBe(true);
    await field.focus();
    await field.press("Enter");
    await expect(field).toBeFocused();
    await expect(page.getByText("Not saved. Enter the whole date, or clear it.")).toBeVisible();
    await field.press("Escape");
    await expect(field).toHaveValue(risk.due_date);
    await settle(page);
    expect(sent).toEqual([]);
  });

  test("a save the server refuses shows the saved date again and says it was not saved", async ({ page }) => {
    expectBrowserError(page, /status of 500/);
    const { risk, field, pattern } = await openRisk(page);
    const sent = watchPatches(page, pattern);
    await page.route(pattern, (route) => {
      if (route.request().method() !== "PATCH") return route.continue();
      return route.fulfill({ status: 500, contentType: "application/json", body: "{}" });
    });
    const day = risk.due_date === "2027-02-03" ? "2027-02-04" : "2027-02-03";

    await field.fill(day);
    await field.press("Enter");
    await expect(page.getByText("Not saved. The field shows the date on record.")).toBeVisible();
    await expect(field).toHaveValue(risk.due_date);
    await settle(page);
    expect(sent).toEqual([{ due_date: day }]);
  });
});

// A form, not a field that saves on its own: the auditor request list edits a request's due date and saves on submit.
test.describe("a request's due date in the request list", () => {
  test("a partly typed due date in the edit form is never sent, and the field says why", async ({ page }) => {
    const sent = watchPatches(page, /\/api\/pbc-requests\/\d+\/$/);
    await open(page, "/packages", "Audit packages");
    const list = page.getByRole("region", { name: "Request list", exact: true });
    // Any request still open to editing: the PBC specs move the seeded ones on, in whatever order the projects run.
    // Pinned by its reference: the Edit button leaves the row once pressed, so a filter on it would move to the next.
    const editable = page.getByRole("button", { name: "Edit", exact: true });
    const ref = await list.locator("li[data-reference]").filter({ has: editable }).first()
      .getAttribute("data-reference");
    const row = list.locator(`li[data-reference="${ref}"]`);
    await row.getByRole("button", { name: "Edit", exact: true }).click();
    const field = row.getByLabel("Due", { exact: true });
    await makePartial(page, field);
    // Into another field first: Firefox used to empty the whole date there, and the form then sent it as cleared.
    await row.getByLabel("Assign to", { exact: true }).focus();
    await row.getByRole("button", { name: "Save changes" }).click();
    await settle(page);
    expect(sent).toEqual([]);
    expect(await field.evaluate((el) => el.validity.badInput), "the partial date stays on screen").toBe(true);
    expect(await field.evaluate((el) => el.validationMessage)).toBe("Enter the whole date, or clear it.");
    await row.getByRole("button", { name: "Cancel", exact: true }).click();
  });
});
