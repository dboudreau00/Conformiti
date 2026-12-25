import { test, expect, expectBrowserError, open, signIn, DEMO } from "../fixtures.js";

const tab = (page, name) => page.getByRole("tab", { name, exact: true });

test.describe("vendor register", () => {
  test("the register lists the seeded vendors with tier and risk rating", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    for (const name of [/Amazon Web Services/, /Okta/, /Stripe/, /Brightline Security/]) {
      await expect(page.getByRole("button", { name })).toBeVisible();
    }
    await expect(page.getByText("Critical", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("No matrix", { exact: true })).toHaveCount(1);
  });

  test.describe("the portfolio view link", () => {
    // An add-on sends the features it has switched on with the signed-in user: answer /api/users/me/ with them added.
    async function withFeatures(page, features) {
      await page.route("**/api/users/me/", async (route) => {
        if (route.request().method() !== "GET") return route.fallback();
        const response = await route.fetch();
        const body = await response.json();
        await route.fulfill({ response, json: { ...body, pro: { installed: true, features } } });
      });
    }
    const portfolio = (page) => page.getByRole("link", { name: "Portfolio view", exact: true });

    test("a core-only install does not draw it", async ({ page }) => {
      await open(page, "/vendors", "Vendors");
      await expect(page.getByRole("heading", { name: "Vendor register" })).toBeVisible();
      await expect(portfolio(page)).toHaveCount(0);
    });

    test("an add-on that scores the register gets a link to its portfolio view", async ({ page }) => {
      await withFeatures(page, ["packs.hipaa", "tprm.advanced"]);
      await open(page, "/vendors", "Vendors");
      await expect(portfolio(page)).toHaveAttribute("href", "/pro/tprm");
    });

    test("an add-on without that feature switched on does not", async ({ page }) => {
      await withFeatures(page, ["packs.hipaa"]);
      await open(page, "/vendors", "Vendors");
      await expect(page.getByRole("heading", { name: "Vendor register" })).toBeVisible();
      await expect(portfolio(page)).toHaveCount(0);
    });
  });

  test("a vendor's overview shows assurance posture, review clock and register entry", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toBeVisible();
    await expect(page.getByText("Risk rating", { exact: true })).toBeVisible();
    await expect(page.getByText(/\d+ current · \d+ expired/)).toBeVisible();
    await expect(page.getByText("Next review", { exact: true })).toBeVisible();
    await expect(page.getByText("Controls stated", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "aws.amazon.com" })).toBeVisible();
  });

  // Runs before the walkthrough below: that test states Brightline's first
  // control, after which the "new vendor" alert stops firing.
  test("the onboarding alert reaches the vendor's owner and deep-links to the matrix", async ({ page }) => {
    await page.goto("/login");
    await page.evaluate(() => localStorage.clear());
    await signIn(page, DEMO.manager);
    await open(page, "/", "Dashboard");
    await page.getByRole("button", { name: /Notifications/ }).click();
    const item = page.getByRole("button", { name: /New vendor: state responsibilities for Brightline/ }).first();
    await expect(item).toBeVisible();
    await item.click();
    await expect(page).toHaveURL(/\/vendors\?vendor=\d+&tab=matrix/);
    await expect(page.getByRole("heading", { name: "Brightline Security Ltd" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Shared responsibility matrix" })).toBeVisible();
  });

  test("the assurance tab lists what is on file and marks an expired report", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Stripe/ }).click();
    await tab(page, "Assurance").click();
    await expect(page.getByText(/PCI DSS Attestation of Compliance/).first()).toBeVisible();
    await expect(page.getByText("Expired", { exact: true }).first()).toBeVisible();
  });

  test("the shared responsibility matrix is an editable grid over the controls", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await tab(page, "Responsibility matrix").click();
    await expect(page.getByText("Controls in scope", { exact: true })).toBeVisible();
    await expect(page.getByText("Stated", { exact: true })).toBeVisible();
    await page.locator("#matrix-framework").selectOption("pci_dss_v4");
    await expect(page.getByLabel("Amazon Web Services does for 1.3", { exact: true })).toHaveValue(/Edge network controls/);
    await page.getByLabel("We do for 12.1", { exact: true }).fill("Our policy, our review cycle.");
    await expect(page.getByText("Unsaved", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: /Save 1 change/ }).click();
    await expect(page.getByText("1 control saved.")).toBeVisible();
    // With nothing left to save the button is gone, not a disabled "Nothing to save".
    await expect(page.getByRole("button", { name: /Save \d+ change/ })).toHaveCount(0);
  });

  test("importing the vendor's own CSV recognises columns and values, then confirms", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await tab(page, "Responsibility matrix").click();
    await page.getByRole("button", { name: /Import CSV\/XLSX/ }).click();
    await page.getByLabel("Framework in the file").selectOption("pci_dss_v4");
    await page.getByLabel("Matrix file").setInputFiles({
      name: "aws-matrix.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("Requirement,AWS,Customer\n1.3,X,X\n12.1,,X\nZZ9,X,\n"),
    });
    await expect(page.getByText(/AWS: provider mark/)).toBeVisible();
    await expect(page.getByText(/Customer: customer mark/)).toBeVisible();
    await expect(page.getByText("2 matched a control")).toBeVisible();
    await expect(page.getByText("1 unmatched")).toBeVisible();
    await page.getByRole("button", { name: /Import 2 row/ }).click();
    // 1.3 already has AWS's statement from the seed, so importing over it asks first.
    const replace = page.getByRole("dialog", { name: /Replace \d+ stated responsibilit/ });
    await expect(replace).toContainText("take the imported one instead");
    await replace.getByRole("button", { name: "Import", exact: true }).click();
    await expect(page.getByText(/2 rows imported/)).toBeVisible();
    await expect(page.getByText("Imported", { exact: true }).first()).toBeVisible();
  });

  test("the matrix exports as CSV", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await tab(page, "Responsibility matrix").click();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export CSV", exact: true }).click();
    expect((await download).suggestedFilename()).toMatch(/^responsibility-matrix-.*\.csv$/);
  });

  test("a newly onboarded vendor is prompted through its controls", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Brightline Security/ }).click();
    await expect(page.getByText(/no responsibilities stated yet/)).toBeVisible();
    await page.getByRole("button", { name: "Fill in responsibilities", exact: true }).click();
    const prompt = page.getByRole("region", { name: "Responsibility prompt" });
    await expect(prompt.getByText(/Control 1 of \d+ without a statement/)).toBeVisible();
    const first = await prompt.locator("h3").textContent();
    await prompt.getByRole("button", { name: "Provider", exact: true }).click();
    await prompt.getByLabel(/What Brightline Security Ltd does/).fill("Runs the annual external test.");
    await prompt.getByRole("button", { name: "Save and next" }).click();
    await expect(prompt.getByText(/Control 1 of \d+ without a statement/)).toBeVisible();
    await expect(prompt.locator("h3")).not.toHaveText(first);
    await expect(page.getByText(/no responsibilities stated yet/)).toHaveCount(0);
  });

  test("a viewer can read the register but not change it", async ({ page }) => {
    await page.goto("/login");
    await page.evaluate(() => localStorage.clear());
    await signIn(page, DEMO.viewer);
    await open(page, "/vendors", "Vendors");
    await page.getByRole("button", { name: /Amazon Web Services/ }).click();
    await expect(page.getByRole("heading", { name: "Amazon Web Services" })).toBeVisible();
    await expect(page.getByRole("button", { name: "New vendor" })).toHaveCount(0);
    await tab(page, "Responsibility matrix").click();
    await expect(page.getByText("Controls in scope", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: /Import CSV/ })).toHaveCount(0);
  });
});

test.describe("responsibility matrix (RACI)", () => {
  test("every control has a row and the gaps are counted", async ({ page }) => {
    await open(page, "/responsibilities", "Responsibility matrix");
    await expect(page.getByText("No Accountable", { exact: true })).toBeVisible();
    await expect(page.getByText("No Responsible", { exact: true })).toBeVisible();
    await expect(page.getByText("Shared with a vendor", { exact: true })).toBeVisible();
    await page.locator("#raci-framework").selectOption("soc2");
    await page.getByLabel("Search controls", { exact: true }).fill("CC6.1");
    await expect(page.getByText("Mia Manager", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("Okta", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("shared with vendor", { exact: true }).first()).toBeVisible();
  });

  test("a second Accountable party is refused", async ({ page }) => {
    expectBrowserError(page, /status of 400/);
    await open(page, "/responsibilities", "Responsibility matrix");
    await page.locator("#raci-control").fill("CC6.1");
    await page.getByRole("button", { name: /^CC6\.1/ }).click();
    await page.getByLabel("Person", { exact: true }).selectOption({ label: "Owen Owner" });
    await page.getByLabel("Role", { exact: true }).selectOption("accountable");
    await page.getByRole("button", { name: "Assign", exact: true }).click();
    await expect(page.getByRole("alert")).toContainText(/already has an Accountable party/);
  });

  test("the matrix exports as CSV", async ({ page }) => {
    await open(page, "/responsibilities", "Responsibility matrix");
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export CSV", exact: true }).click();
    expect((await download).suggestedFilename()).toBe("responsibility-matrix.csv");
  });
});

test.describe("the vendor edit form", () => {
  test("opening another vendor closes the form, so one vendor's details are never saved onto another", async ({ page }) => {
    await open(page, "/vendors", "Vendors");
    const main = page.getByRole("main");
    const detailOf = () => page.waitForResponse((r) => /\/api\/vendors\/\d+\/$/.test(new URL(r.url()).pathname));
    let loaded = detailOf();
    await page.getByRole("button", { name: /Okta/ }).click();
    await loaded;
    await main.getByRole("button", { name: "Edit", exact: true }).click();
    const save = main.getByRole("button", { name: "Save changes", exact: true });
    await expect(save).toBeVisible();
    loaded = detailOf();
    await page.getByRole("button", { name: /Stripe/ }).click();
    await loaded;
    await expect(main.getByRole("button", { name: "Edit", exact: true })).toBeVisible();
    await expect(save).toHaveCount(0);
  });
});
