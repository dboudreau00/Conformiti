import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: an action on a package reloaded what belonged to the package selected when it
// began, so a person who had moved to another package by then saw the first package's rows or grants, with live buttons
// that act on them, under the second one's name, or was pulled back to the first. A second package is fed to the page;
// the shared database holds one package, and the writes are answered here.
const FAKE_ID = 990002;
const LIST = /\/api\/evidence-packages\/(\?.*)?$/;
const GRANTS = /\/api\/package-grants\/\?package=\d+/;

/** Feeds a copy of the seeded package as a second one with no controls and no grants. */
async function feedSecondPackage(page) {
  let realId = null;
  await page.route(LIST, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const real = body.results[0];
    realId = real.id;
    const fake = { ...real, id: FAKE_ID, name: "Fake second package", control_count: 0, evidence_count: 0 };
    return route.fulfill({ response, json: { ...body, count: body.count + 1, results: [...body.results, fake] } });
  });
  await page.route(new RegExp(`/api/(package-controls|package-grants)/\\?package=${FAKE_ID}`), (route) =>
    route.fulfill({ json: { count: 0, next: null, previous: null, results: [] } }));
  // Its seal is checked against the real package's, so the card has an answer of the usual shape.
  await page.route(new RegExp(`/api/evidence-packages/${FAKE_ID}/verify/$`), async (route) => {
    const url = route.request().url().replace(`/${FAKE_ID}/`, `/${realId}/`);
    return route.fulfill({ response: await route.fetch({ url }) });
  });
}

/** The seeded package's grants, as one live grant to a made-up auditor, whatever the database holds. */
async function feedOneGrant(page) {
  await page.route(GRANTS, (route) => {
    if (route.request().url().includes(`package=${FAKE_ID}`)) return route.fallback();
    return route.fulfill({
      json: {
        count: 1, next: null, previous: null,
        results: [{
          id: 990101, username: "fake-auditor", full_name: "Fake auditor grant", is_live: true,
          expires_at: "2099-01-01T00:00:00Z", revoked_at: null, access_count: 0,
        }],
      },
    });
  });
}

function hold() {
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  return { held, release };
}

const issuedPanel = (page) => page.locator("section")
  .filter({ has: page.getByRole("heading", { name: "Issued to", exact: true }) }).last();

/** Opens the Issue form on the seeded package and sends it for the first auditor listed. */
async function issue(page) {
  const panel = issuedPanel(page);
  await panel.getByRole("button", { name: "Issue", exact: true }).first().click();
  const pickAuditor = panel.getByLabel("Auditor to issue to");
  await expect(pickAuditor).toBeEnabled();
  await pickAuditor.selectOption({ index: 1 });
  await panel.getByRole("button", { name: "Issue", exact: true }).click();
}

test("a row action that ends after the person moved to another package leaves that package's rows on screen", async ({ page }) => {
  await feedSecondPackage(page);
  // The real package's first row, with an exception that has not been raised as a risk.
  await page.route(/\/api\/package-controls\/\?package=\d+/, async (route) => {
    if (route.request().url().includes(`package=${FAKE_ID}`)) return route.fallback();
    const response = await route.fetch();
    const body = await response.json();
    const rows = Array.isArray(body) ? body : body.results;
    rows[0] = { ...rows[0], operating_conclusion: "exceptions", risk: null };
    return route.fulfill({ response, json: body });
  });
  const { held, release } = hold();
  await page.route(/\/api\/package-controls\/\d+\/promote\/$/, async (route) => {
    await held;
    return route.fulfill({ json: {} });
  });

  await open(page, "/packages", "Audit packages");
  await page.getByRole("button", { name: /SOC 2 Type II fieldwork/ }).click();
  const raise = page.getByRole("button", { name: "Raise as a risk" });
  await expect(raise).toHaveCount(1);
  await raise.click();
  await page.getByRole("button", { name: /Fake second package/ }).click();
  await expect(page.getByText("No controls yet")).toBeVisible();
  release();
  await expect(page.getByText("Raised in the risk register.")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.getByText("No controls yet")).toBeVisible();
  await expect(page.getByRole("button", { name: "Raise as a risk" })).toHaveCount(0);
});

// The verifier's round: the Issue form reloaded the grants of the package it was opened on, so that package's auditor,
// with a live Revoke button, was listed under the package the person had moved to.
test("an issue that ends after the person moved to another package leaves that package's grants on screen", async ({ page }) => {
  await feedSecondPackage(page);
  await feedOneGrant(page);
  const { held, release } = hold();
  await page.route(/\/api\/package-grants\/$/, async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await held;
    return route.fulfill({ status: 201, json: { id: 990102 } });
  });

  await open(page, "/packages", "Audit packages");
  await page.getByRole("button", { name: /SOC 2 Type II fieldwork/ }).click();
  await expect(issuedPanel(page).getByText("Fake auditor grant")).toBeVisible();
  await issue(page);
  await page.getByRole("button", { name: /Fake second package/ }).click();
  await expect(issuedPanel(page).getByText("Not issued yet")).toBeVisible();
  const listed = page.waitForResponse((r) => LIST.test(r.url()) && r.request().method() === "GET");
  release();
  await listed;
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("button", { name: /Fake second package/ })).toHaveAttribute("aria-current", "true");
  await expect(issuedPanel(page).getByText("Not issued yet")).toBeVisible();
  await expect(issuedPanel(page).getByText("Fake auditor grant")).toHaveCount(0);
  await expect(issuedPanel(page).getByRole("button", { name: "Revoke" })).toHaveCount(0);
});

// A click made while the list is read again after a write is not undone when it arrives.
test("a click made while the list is read again after an issue is not undone", async ({ page }) => {
  await feedSecondPackage(page);
  await feedOneGrant(page);
  await page.route(/\/api\/package-grants\/$/, (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    return route.fulfill({ status: 201, json: { id: 990103 } });
  });
  let issued = false;
  const { held, release } = hold();
  await page.route(LIST, async (route) => {
    if (issued) await held;
    return route.fallback();
  });

  await open(page, "/packages", "Audit packages");
  await page.getByRole("button", { name: /SOC 2 Type II fieldwork/ }).click();
  await expect(issuedPanel(page).getByText("Fake auditor grant")).toBeVisible();
  issued = true;
  const asked = page.waitForRequest((r) => LIST.test(r.url()) && r.method() === "GET");
  await issue(page);
  await asked;
  await page.getByRole("button", { name: /Fake second package/ }).click();
  await expect(issuedPanel(page).getByText("Not issued yet")).toBeVisible();
  const listed = page.waitForResponse((r) => LIST.test(r.url()) && r.request().method() === "GET");
  release();
  await listed;
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("button", { name: /Fake second package/ })).toHaveAttribute("aria-current", "true");
  await expect(issuedPanel(page).getByText("Not issued yet")).toBeVisible();
});
