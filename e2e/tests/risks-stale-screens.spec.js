import { test, expect, open, topHeading } from "../fixtures.js";

// Phase B of the 27 December review, the verifier's round: a progress note was listed under whichever risk was open
// when it came back, so a note written on one risk showed under another until the page was loaded again. The note is
// answered here, not by the shared database.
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

test("a note that comes back after another risk was opened is not listed under that risk", async ({ page }) => {
  await open(page, "/risks", "Risk register");
  const live = (await listRisks(page)).filter((r) => r.status !== "closed");
  const [first, second] = live.filter((r, i, all) => all.findIndex((x) => x.title === r.title) === i);
  expect(second, "the demo data holds two live risks with different titles").toBeTruthy();
  const TEXT = "Phase B note written on the first risk";
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  await page.route(/\/api\/risk-notes\/$/, async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await held;
    return route.fulfill({
      status: 201,
      json: { id: 990201, risk: first.id, text: TEXT, author_name: "Ada Admin", created_at: new Date().toISOString() },
    });
  });

  await page.goto(`/risks?risk=${first.id}`);
  await expect(topHeading(page, "Risk register")).toBeVisible();
  await expect(page.getByRole("heading", { name: first.title, level: 3 })).toBeVisible();
  await page.getByLabel("Add a progress note", { exact: true }).fill(TEXT);
  await page.getByRole("button", { name: "Add note" }).click();
  await page.getByRole("button", { name: second.title, exact: true }).click();
  // The note still in the box counts as unsaved: the page asks first. The second risk's notes are in before the first
  // one's note comes back, so nothing loaded later can hide where it went.
  const notesIn = page.waitForResponse((r) => r.url().includes(`/api/risk-notes/?risk=${second.id}`));
  await page.getByRole("dialog").getByRole("button", { name: "Discard changes" }).click();
  await expect(page.getByRole("heading", { name: second.title, level: 3 })).toBeVisible();
  await notesIn;
  const posted = page.waitForResponse((r) => /\/api\/risk-notes\/$/.test(r.url()) && r.request().method() === "POST");
  release();
  await posted;
  await expect(page.getByRole("button", { name: "Add note" })).toBeVisible();
  await expect(page.getByText(TEXT)).toHaveCount(0);
});

/** Opens a live risk with a due date whose saves are answered here, each on top of the last. The first save the
 * page sends is held until `release` is called. */
async function openHeldRisk(page) {
  await open(page, "/risks", "Risk register");
  const risk = (await listRisks(page)).find((r) => r.status !== "closed" && r.status !== "mitigating" && r.due_date);
  expect(risk, "the demo data holds a live, unmitigated risk with a due date").toBeTruthy();
  const pattern = new RegExp(`/api/risks/${risk.id}/$`);
  let current = { ...risk };
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  let first = true;
  const sent = [];
  await page.route(pattern, async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    const body = route.request().postDataJSON();
    sent.push(body);
    if (first) {
      first = false;
      await held;
    }
    current = { ...current, ...body };
    return route.fulfill({ json: current });
  });
  await page.goto(`/risks?risk=${risk.id}`);
  await expect(topHeading(page, "Risk register")).toBeVisible();
  await expect(page.getByLabel("Due date", { exact: true })).toHaveValue(risk.due_date);
  return { risk, sent, release };
}

// The verifier's rounds: every field of the risk form was disabled while any one of them saved, so the field the person
// moved to from a changed due date lost the click and the focus. Each field is now held only for its own save; the saves
// go one at a time in the order asked.
test("the field moved to while another field saves keeps the focus, and every change is saved in order", async ({ page }) => {
  const { risk, sent, release } = await openHeldRisk(page);
  const day = risk.due_date === "2027-04-05" ? "2027-04-06" : "2027-04-05";
  const due = page.getByLabel("Due date", { exact: true });
  const jira = page.getByLabel("Jira key", { exact: true });
  const status = page.getByLabel("Status", { exact: true });

  await due.fill(day);
  await jira.click();
  await expect.poll(() => sent.length).toBe(1);
  await expect(jira).toBeFocused();
  await jira.fill("SEC-77");
  await jira.press("Enter");
  await status.selectOption("mitigating");
  // The choice shows while the date's save is still out, and nothing else was sent yet.
  await expect(status).toHaveValue("mitigating");
  expect(sent).toEqual([{ due_date: day }]);

  release();
  await expect.poll(() => sent).toEqual([{ due_date: day }, { jira_key: "SEC-77" }, { status: "mitigating" }]);
  await expect(page.getByText("Changes saved.")).toBeVisible();
  await expect(due).toHaveValue(day);
  await expect(status).toHaveValue("mitigating");
  await expect(jira).toHaveValue("SEC-77");
});

test("a Jira key typed on while its save is out is not replaced by the reply", async ({ page }) => {
  const { sent, release } = await openHeldRisk(page);
  const jira = page.getByLabel("Jira key", { exact: true });
  await jira.fill("SEC-1");
  await jira.press("Enter");
  await expect.poll(() => sent).toEqual([{ jira_key: "SEC-1" }]);
  await jira.press("End");
  await page.keyboard.type("0");
  release();
  await expect(page.getByText("Changes saved.")).toBeVisible();
  await expect(jira).toHaveValue("SEC-10");
  await jira.press("Enter");
  await expect.poll(() => sent).toEqual([{ jira_key: "SEC-1" }, { jira_key: "SEC-10" }]);
  await expect(jira).toHaveValue("SEC-10");
});
