import { test, expect, open, expectBrowserError, appearanceButton, DEMO, signIn, signOut, forgetSession } from "../fixtures.js";

const SECTIONS = ["Profile", "Appearance", "Security", "Notifications", "Role & access", "About"];

function section(page, name) {
  return page.getByRole("navigation", { name: "Settings sections" })
    .getByRole("button", { name, exact: true });
}

/** The open section's own <h2>: the nav and the role card inside <main> would match any looser text search. */
function heading(page, name) {
  return page.getByRole("main").getByRole("heading", { name, exact: true, level: 2 });
}

test.describe("account settings", () => {
  test.beforeEach(async ({ page }) => {
    await open(page, "/settings", "Settings");
  });

  test("every settings section is reachable", async ({ page }) => {
    for (const name of SECTIONS) {
      await section(page, name).click();
      await expect(section(page, name)).toHaveAttribute("aria-current", "true");
      await expect(heading(page, name)).toBeVisible();
    }
  });

  test("the profile form saves a change and it survives a reload", async ({ page }) => {
    await section(page, "Profile").click();
    const jobTitle = page.locator("#acct-title");
    const value = "Head of Compliance (e2e)";
    await jobTitle.fill(value);
    await page.getByRole("button", { name: /save changes/i }).click();
    // networkidle resolves at once on a page that has already settled, so the reload could beat the save: wait for the
    // form's own confirmation instead.
    await expect(page.getByRole("main").getByText("Profile saved.", { exact: true })).toBeVisible();

    await page.reload();
    await page.waitForLoadState("networkidle");
    await section(page, "Profile").click();
    await expect(page.locator("#acct-title")).toHaveValue(value);
  });

  test("the About row says it is the core's licence", async ({ page }) => {
    await section(page, "About").click();
    await expect(heading(page, "About")).toBeVisible();
    const row = page.getByRole("main").locator("dl > div").filter({ hasText: "Core licence" });
    await expect(row.getByRole("term")).toHaveText("Core licence");
    await expect(row.getByRole("definition")).toHaveText("AGPL-3.0");
    await expect(page.getByRole("main").getByText("Licence", { exact: true })).toHaveCount(0);
  });

  test("About offers the source, and credits the author in small print at the foot", async ({ page }) => {
    await section(page, "About").click();
    const panel = page.getByRole("main").locator("section")
      .filter({ has: page.getByRole("heading", { name: "About", exact: true, level: 2 }) });
    await expect(panel.getByRole("link", { name: /Documentation & source/ }))
      .toHaveAttribute("href", /github\.com\/dboudreau00\/Conformiti$/);
    const credit = panel.getByRole("link", { name: "dboudreau00.github.io", exact: true });
    await expect(credit).toHaveAttribute("href", "https://dboudreau00.github.io");
    await expect(credit).toHaveAttribute("target", "_blank");
    await expect(credit).toHaveAttribute("rel", /noreferrer/);
    expect(await credit.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeLessThanOrEqual(12);
    const last = await panel.evaluate((el) => [...el.querySelectorAll("a")].pop().textContent.trim());
    expect(last).toBe("dboudreau00.github.io");
  });

  test("About names the edition, Core without Pro installed", async ({ page }) => {
    await section(page, "About").click();
    const row = page.getByRole("main").locator("dl > div").filter({ hasText: "Edition" });
    await expect(row.getByRole("term")).toHaveText("Edition");
    await expect(row.getByRole("definition")).toHaveText("Core");
  });

  test("Upgrade to Pro is a plain new-tab link in the section list and in About, and About links the site", async ({ page }) => {
    const listLink = page.getByRole("main").locator("aside").getByRole("link", { name: "Upgrade to Pro", exact: true });
    for (const name of SECTIONS) {
      await section(page, name).click();
      await expect(listLink).toHaveCount(1);
      await expect(listLink).toHaveAttribute("href", "https://conformiti.app/pricing");
      await expect(listLink).toHaveAttribute("target", "_blank");
      await expect(listLink).toHaveAttribute("rel", "noopener noreferrer");
    }
    const panel = page.getByRole("main").locator("section")
      .filter({ has: page.getByRole("heading", { name: "About", exact: true, level: 2 }) });
    const inAbout = panel.getByRole("link", { name: "Upgrade to Pro", exact: true });
    await expect(inAbout).toHaveAttribute("href", "https://conformiti.app/pricing");
    await expect(inAbout).toHaveAttribute("target", "_blank");
    await expect(inAbout).toHaveAttribute("rel", "noopener noreferrer");
    const site = panel.getByRole("link", { name: "conformiti.app", exact: true });
    await expect(site).toHaveAttribute("href", "https://conformiti.app");
    await expect(site).toHaveAttribute("target", "_blank");
    await expect(site).toHaveAttribute("rel", /noreferrer/);
  });

  test("the role section reports the signed-in user's capabilities", async ({ page }) => {
    await section(page, "Role & access").click();
    // The section's own panel: the card above the nav names the role whichever section is open.
    const panel = page.getByRole("main").locator("section")
      .filter({ has: page.getByRole("heading", { name: "Role & access", exact: true, level: 2 }) });
    await expect(panel).toContainText("Administrator");
  });

  test("the digest preference saves and survives a reload", async ({ page }) => {
    await section(page, "Notifications").click();
    const cadence = page.locator("#digest-cadence");
    await expect(cadence).toBeVisible();
    await cadence.selectOption("daily");
    await expect(page.getByText(/daily digest of your tray/)).toBeVisible();
    await expect(page.getByText(/Slack not configured/)).toBeVisible();
    await page.reload();
    await page.waitForLoadState("networkidle");
    await section(page, "Notifications").click();
    await expect(page.locator("#digest-cadence")).toHaveValue("daily");
    await page.locator("#digest-cadence").selectOption("off");
    await expect(page.getByText("Digest emails are off.")).toBeVisible();
  });
});

test.describe("About for an external auditor", () => {
  test("leaves the framework library out rather than saying none is loaded", async ({ page }) => {
    await forgetSession(page);
    await signIn(page, DEMO.auditor);
    await expect(page.getByRole("heading", { name: "Audit packages" })).toBeVisible();
    await open(page, "/settings", "Settings");
    await section(page, "About").click();
    await expect(heading(page, "About")).toBeVisible();
    const main = page.getByRole("main");
    await expect(main.getByText("No frameworks loaded")).toHaveCount(0);
    await expect(main.getByText("Frameworks", { exact: true })).toHaveCount(0);
    await expect(main.locator("dl > div").filter({ hasText: "Core licence" })).toHaveCount(1);
    await expect(main.getByRole("link", { name: /Documentation & source/ })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await signOut(page);
  });
});

test.describe("appearance", () => {
  test.beforeEach(async ({ page }) => {
    await open(page, "/settings", "Settings");
    await section(page, "Appearance").click();
  });

  test("every theme pack applies, resolves its tokens and persists", async ({ page }) => {
    const packs = page.getByRole("group", { name: "Theme pack" });
    for (const name of ["Audit Ledger", "Nimbus", "Ledger Dark", "Obsidian"]) {
      const button = packs.getByRole("button", { name: new RegExp(`^${name}`) });
      // Required, not skipped when missing: a pack that has gone from the list is what this test is here to catch.
      await expect(button.first()).toBeVisible();
      await button.first().click();
      await page.waitForTimeout(150);
      await expect(button.first()).toHaveAttribute("aria-pressed", "true");
      const bg = await page.evaluate(() =>
        getComputedStyle(document.documentElement).getPropertyValue("--bg").trim()
      );
      expect(bg, `theme ${name} left --bg unresolved`).toMatch(/^\d+ \d+ \d+$/);
    }

    const chosen = await page.evaluate(() => document.documentElement.dataset.theme);
    await page.reload();
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.dataset.theme)).toBe(chosen);
  });

  test("each accent pack applies and persists", async ({ page }) => {
    const accents = page.getByRole("group", { name: "Accent pack" });
    for (const accent of ["Pine", "Azure", "Violet", "Ember"]) {
      await accents.getByRole("button", { name: new RegExp(`^${accent}`) }).first().click();
      await page.waitForTimeout(150);
      expect(await page.evaluate(() => document.documentElement.dataset.accent))
        .toBe(accent.toLowerCase());
      const token = await page.evaluate(() =>
        getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()
      );
      expect(token, `accent ${accent} left --accent unresolved`).toMatch(/^\d+ \d+ \d+$/);
    }

    await page.reload();
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.dataset.accent)).toBe("ember");
  });

  test("the shield, the wordmark and the tab icon follow the accent, packs and a custom colour alike", async ({ page }) => {
    const painted = () => page.evaluate(() => {
      const probe = (value) => {
        const el = document.createElement("i");
        el.style.color = value;
        document.body.appendChild(el);
        const out = getComputedStyle(el).color;
        el.remove();
        return out;
      };
      const nav = document.querySelector('header nav[aria-label="Primary"]');
      const [right, left] = [...nav.querySelectorAll("svg path")].slice(0, 2).map((p) => getComputedStyle(p).fill);
      const word = [...nav.querySelectorAll("span")].find((s) => s.textContent === "iti");
      const icon = decodeURIComponent(document.querySelector('link[rel~="icon"]').getAttribute("href"));
      return {
        right, left, word: getComputedStyle(word).color, icon,
        accent: probe("rgb(var(--accent))"), deep: probe("rgb(var(--accent-deep))"),
        text: probe("rgb(var(--accent-text, var(--accent)))"),
      };
    });
    const hex = (rgb) => `#${rgb.match(/\d+/g).slice(0, 3).map((n) => Number(n).toString(16).padStart(2, "0")).join("")}`;

    const accents = page.getByRole("group", { name: "Accent pack" });
    const faces = new Set();
    for (const accent of ["Pine", "Azure", "Violet", "Ember"]) {
      await accents.getByRole("button", { name: new RegExp(`^${accent}`) }).first().click();
      await page.waitForTimeout(150);
      const now = await painted();
      expect(now.right, `${accent}: the shield's face`).toBe(now.accent);
      expect(now.left, `${accent}: the shield's darker half`).toBe(now.deep);
      expect(now.word, `${accent}: the wordmark`).toBe(now.text);
      expect(now.left, `${accent}: the two halves differ`).not.toBe(now.right);
      expect(now.icon, `${accent}: the tab icon`).toContain(`fill="${hex(now.accent)}"`);
      faces.add(now.right);
    }
    expect(faces.size, "four accents give four different shields").toBe(4);

    await page.getByRole("group", { name: "Theme pack" }).getByRole("button", { name: /^Obsidian/ }).first().click();
    await page.waitForTimeout(150);
    const dark = await painted();
    expect(dark.right).toBe(dark.accent);
    expect(dark.left).toBe(dark.deep);

    const barColour = () => page.evaluate(() => {
      const el = document.createElement("i");
      el.style.color = "rgb(var(--bg))";
      document.body.appendChild(el);
      const bg = getComputedStyle(el).color;
      el.remove();
      return { bg, bar: document.querySelector('meta[name="theme-color"]').getAttribute("content") };
    });
    const obsidian = await barColour();
    expect(obsidian.bar).toBe(hex(obsidian.bg));
    await page.getByRole("group", { name: "Theme pack" }).getByRole("button", { name: /^Nimbus/ }).first().click();
    await page.waitForTimeout(150);
    const nimbus = await barColour();
    expect(nimbus.bar).toBe(hex(nimbus.bg));
    expect(nimbus.bar, "a light pack and a dark pack give different bars").not.toBe(obsidian.bar);

    await page.locator("#acct-accent-custom").fill("#e91e63");
    await page.getByRole("button", { name: "Use custom colour" }).click();
    await page.waitForTimeout(150);
    const custom = await painted();
    expect(custom.right).toBe("rgb(233, 30, 99)");
    expect(custom.left).toBe(custom.deep);
    expect(custom.left).not.toBe(custom.right);
    expect(custom.word).toBe(custom.text);
    expect(custom.icon).toContain('fill="#e91e63"');

    await page.reload();
    await page.waitForLoadState("networkidle");
    const again = await painted();
    expect(again.right).toBe("rgb(233, 30, 99)");
    expect(again.icon).toContain('fill="#e91e63"');
  });

  test("accent text and a button's label hold 4.5:1 in every pack and a custom colour", async ({ page }) => {
    const readable = () => page.evaluate(() => {
      const parse = (s) => { const n = s.match(/[\d.]+/g).map(Number); return { c: n.slice(0, 3), a: n.length > 3 ? n[3] : 1 }; };
      const over = ({ c, a }, base) => base.map((v, i) => v * (1 - a) + c[i] * a);
      const lum = (c) => {
        const [r, g, b] = c.map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
      const card = document.createElement("div");
      card.className = "bg-surface";
      const row = document.createElement("div");
      row.className = "bg-accent/10";
      const badge = document.createElement("span");
      badge.className = "bg-accent/10 text-accent";
      badge.textContent = "badge";
      row.appendChild(badge);
      card.appendChild(row);
      document.body.appendChild(card);
      const base = parse(getComputedStyle(card).backgroundColor).c;
      const wash = parse(getComputedStyle(badge).backgroundColor);
      const text = parse(getComputedStyle(badge).color).c;
      const worst = Math.min(
        ratio(text, base),
        ratio(text, over(wash, base)),
        ratio(text, over(wash, over(parse(getComputedStyle(row).backgroundColor), base)))
      );
      const button = document.createElement("span");
      button.className = "bg-accent text-accent-ink";
      button.textContent = "button";
      document.body.appendChild(button);
      const label = ratio(parse(getComputedStyle(button).color).c, parse(getComputedStyle(button).backgroundColor).c);
      button.remove();
      card.remove();
      return { worst, label, token: getComputedStyle(document.documentElement).getPropertyValue("--accent-text").trim() };
    });
    const fails = [];
    for (const theme of ["conformiti", "conformiti-light", "ledger", "nimbus", "ledger-dark", "obsidian"]) {
      for (const accent of ["pine", "azure", "violet", "ember", "#e91e63", "#ffd60a", "#1e3a8a"]) {
        await page.evaluate(([t, a]) => { localStorage.setItem("theme", t); localStorage.setItem("accent", a); }, [theme, accent]);
        await page.reload();
        await page.waitForLoadState("networkidle");
        const now = await readable();
        if (now.worst < 4.5) fails.push(`${theme}/${accent}: text ${now.worst.toFixed(2)}`);
        if (now.label < 4.5) fails.push(`${theme}/${accent}: button label ${now.label.toFixed(2)}`);
        // The default pack is left alone, so a brand colour an add-on paints over it is the text colour too.
        if (accent === "azure") expect(now.token, `${theme}/azure needs no text shade`).toBe("");
      }
    }
    expect(fails, "accent text below 4.5:1").toEqual([]);
  });

  test("the top bar theme menu offers the same packs", async ({ page }) => {
    await appearanceButton(page).click();
    await expect(page.getByRole("menuitemradio", { name: /Obsidian/ })).toBeVisible();
    await page.getByRole("menuitemradio", { name: /Nimbus/ }).click();
    await page.waitForTimeout(150);
    expect(await page.evaluate(() => document.documentElement.dataset.theme)).toBe("nimbus");
  });

  test("the saved effects choice is applied before the app loads, so the page never paints the other way first", async ({ page }) => {
    // The app's own scripts are held back: what the page shows meanwhile is what theme-init.js alone set.
    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await page.route(/\/(assets\/[^/]+\.js|src\/main\.jsx)(\?.*)?$/, async (route) => {
      await held;
      await route.continue();
    });
    const neon = () => page.evaluate(() => document.documentElement.dataset.neon);
    await page.evaluate(() => { localStorage.setItem("theme", "conformiti"); localStorage.setItem("neon", "off"); });
    await page.reload({ waitUntil: "commit" });
    await expect.poll(neon).toBe("off");
    await page.evaluate(() => localStorage.removeItem("neon"));
    await page.reload({ waitUntil: "commit" });
    await expect.poll(neon).toBe("on");
    release();
    await page.waitForLoadState("networkidle");
    await page.unroute(/\/(assets\/[^/]+\.js|src\/main\.jsx)(\?.*)?$/);
  });

  test("neon effects start on, switch off from the top bar menu, stay off after a reload, and only the Conformiti packs offer them", async ({ page }) => {
    const effects = () => page.evaluate(() => ({
      neon: document.documentElement.dataset.neon,
      fx: getComputedStyle(document.documentElement).getPropertyValue("--fx").trim(),
    }));
    const reload = async () => {
      await page.reload();
      await page.waitForLoadState("networkidle");
    };
    await page.evaluate(() => { localStorage.setItem("theme", "conformiti"); localStorage.removeItem("neon"); });
    await reload();
    expect(await effects(), "a browser that never chose starts with the effects on").toEqual({ neon: "on", fx: "1" });

    await appearanceButton(page).click();
    const neon = page.getByRole("menuitemcheckbox", { name: "Neon effects" });
    await expect(neon).toHaveAttribute("aria-checked", "true");
    await neon.click();
    await expect.poll(effects).toEqual({ neon: "off", fx: "0" });

    await reload();
    expect(await effects()).toEqual({ neon: "off", fx: "0" });
    await appearanceButton(page).click();
    await expect(neon).toHaveAttribute("aria-checked", "false");
    await page.keyboard.press("Escape");

    await page.evaluate(() => localStorage.setItem("theme", "nimbus"));
    await reload();
    await appearanceButton(page).click();
    await expect(page.getByRole("menuitemradio", { name: /Nimbus/ })).toBeVisible();
    await expect(neon).toHaveCount(0);
  });
});

test.describe("multi-factor authentication", () => {
  test("enrolment shows a secret and refuses a wrong code", async ({ page }) => {
    await open(page, "/settings", "Settings");
    await section(page, "Security").click();
    await page.waitForLoadState("networkidle");

    // The block renders a loading placeholder first: wait for it, or the Turn on button is not there yet.
    await expect(page.getByText("Authenticator app").first()).toBeVisible();
    const enable = page.getByRole("button", { name: "Turn on", exact: true });
    await expect(enable).toBeVisible();

    // Enrolling a factor takes the same proof removing one does: a session someone else holds must not be
    // able to make their authenticator the one this account needs.
    await expect(page.locator("#mfa-enable-password")).toBeVisible();
    await page.locator("#mfa-enable-password").fill(DEMO.admin.password);
    await enable.click();
    await page.waitForLoadState("networkidle");

    await expect(page.locator("#mfa-uri")).toHaveValue(/^otpauth:\/\/totp\//);

    expectBrowserError(page, /status of 400/);
    await page.locator("#mfa-code").fill("000000");
    await page.getByRole("button", { name: /verify & turn on/i }).click();
    await page.waitForLoadState("networkidle");
    await expect(page.getByText(/code isn.t valid/i).first()).toBeVisible();

    // A refused code must leave the device disabled, not half-enrolled.
    await page.reload();
    await page.waitForLoadState("networkidle");
    await section(page, "Security").click();
    await expect(page.getByRole("button", { name: "Turn on", exact: true })).toBeVisible();
  });

  test("an account that holds a passkey is still asked for its proof before adding an authenticator", async ({ page }) => {
    // A passkey makes second_factor true while the authenticator stays off: the proof field must not go with it.
    await page.route(/\/api\/auth\/mfa\/status\/$/, (route) => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ enabled: false, pending: false, second_factor: true, passkeys: 1, backup_codes_remaining: 8 }),
    }));
    await open(page, "/settings", "Settings");
    await section(page, "Security").click();
    await expect(page.getByText("Authenticator app").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Turn on", exact: true })).toBeVisible();
    await expect(page.locator("#mfa-enable-password")).toBeVisible();
  });

  test("enrolment without the password is refused", async ({ page }) => {
    await open(page, "/settings", "Settings");
    await section(page, "Security").click();
    await expect(page.getByText("Authenticator app").first()).toBeVisible();

    expectBrowserError(page, /status of 403/);
    await page.getByRole("button", { name: "Turn on", exact: true }).click();
    await page.waitForLoadState("networkidle");

    await expect(page.locator("#mfa-uri")).toHaveCount(0);
    await expect(page.getByText(/confirm your password/i).first()).toBeVisible();
  });
});

test.describe("workspace chat channels", () => {
  /** Click Save and wait for the PATCH itself: networkidle is not enough, the page is already idle at the click,
   *  so it can resolve before the request is sent and the reload that follows would cancel it. */
  async function save(page) {
    const patched = page.waitForResponse((r) =>
      r.request().method() === "PATCH" && r.url().includes("/api/workspaces/"));
    await page.getByRole("button", { name: "Save changes", exact: true }).click();
    return patched;
  }

  /** The webhook URL is a credential the API never returns, so the box is always empty on load: saving it empty is
   *  ambiguous, and getting it wrong deletes a working channel (REVIEWS.md (0.9.5 review), S-1). */
  test("a saved webhook is shown as configured, never echoed, and survives an unrelated save",
    async ({ page }) => {
      await open(page, "/settings", "Settings");
      await section(page, "Role & access").click();

      const slack = page.locator("#workspace-slack");
      await expect(slack).toBeVisible();
      await slack.fill("https://hooks.slack.com/services/T000/B000/e2esecret");
      expect((await save(page)).status()).toBe(200);

      await page.reload();
      await page.waitForLoadState("networkidle");
      await section(page, "Role & access").click();
      await expect(page.getByText(/Configured\. Type a new URL to replace it\./).first())
        .toBeVisible();
      await expect(slack).toHaveValue("");
      expect(await page.content()).not.toContain("e2esecret");

      await page.locator("#workspace-inbox").fill("grc@e2e.example");
      expect((await save(page)).status()).toBe(200);
      await page.reload();
      await page.waitForLoadState("networkidle");
      await section(page, "Role & access").click();
      await expect(page.getByText(/Configured\. Type a new URL to replace it\./).first())
        .toBeVisible();

      // Removing the channel asks first, and cancelling leaves it configured.
      await page.getByRole("button", { name: "Remove Slack channel" }).click();
      const confirm = page.getByRole("dialog", { name: "Remove the Slack channel?" });
      await expect(confirm).toContainText("stop going to Slack");
      await confirm.getByRole("button", { name: "Cancel" }).click();
      await expect(confirm).toHaveCount(0);
      await expect(page.getByText(/Configured\. Type a new URL to replace it\./).first())
        .toBeVisible();

      const removed = page.waitForResponse((r) =>
        r.request().method() === "PATCH" && r.url().includes("/api/workspaces/"));
      await page.getByRole("button", { name: "Remove Slack channel" }).click();
      await confirm.getByRole("button", { name: "Remove channel" }).click();
      expect((await removed).status()).toBe(200);
      await expect(page.getByText(/Configured\. Type a new URL to replace it\./))
        .toHaveCount(0);
    });

  test("a webhook typed before the workspace has loaded is kept, and Save waits for the answer",
    async ({ page }) => {
      await open(page, "/settings", "Settings");
      const hold = async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 2500));
        await route.continue();
      };
      await page.route("**/api/workspaces/current/", hold);
      await section(page, "Role & access").click();

      const slack = page.locator("#workspace-slack");
      await expect(slack).toBeVisible();
      await slack.fill("https://hooks.slack.com/services/T000/B000/e2eslow");
      const saveButton = page.getByRole("button", { name: "Save changes", exact: true });
      await expect(saveButton).toBeDisabled();

      await expect(saveButton).toBeEnabled({ timeout: 10_000 });
      await page.unroute("**/api/workspaces/current/", hold);
      await expect(slack).toHaveValue("https://hooks.slack.com/services/T000/B000/e2eslow");
      expect((await save(page)).status()).toBe(200);

      await page.reload();
      await page.waitForLoadState("networkidle");
      await section(page, "Role & access").click();
      await expect(page.getByText(/Configured\. Type a new URL to replace it\./).first())
        .toBeVisible();

      const removed = page.waitForResponse((r) =>
        r.request().method() === "PATCH" && r.url().includes("/api/workspaces/"));
      await page.getByRole("button", { name: "Remove Slack channel" }).click();
      await page.getByRole("dialog", { name: "Remove the Slack channel?" })
        .getByRole("button", { name: "Remove channel" }).click();
      expect((await removed).status()).toBe(200);
    });

  test("a webhook on someone else's host is refused", async ({ page }) => {
    await open(page, "/settings", "Settings");
    await section(page, "Role & access").click();
    expectBrowserError(page, /status of 400/);
    await page.locator("#workspace-slack").fill("https://hooks.slack.com.attacker.example/x");
    expect((await save(page)).status()).toBe(400);
    await expect(page.getByText(/Expected one of/i).first()).toBeVisible();
  });
});
