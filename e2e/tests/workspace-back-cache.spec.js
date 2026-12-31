import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: after switching workspace from Settings, Back brought the settings page out of the
// browser's back/forward cache as it was, naming the workspace just left while every request went to the new one.
// Playwright turns that cache off; a person's browser has it on, so it is turned back on here. The suite serves the
// built SPA, which a page can be cached from (a dev server's live connection keeps pages out of it).
// The full Chromium build: the headless shell Playwright uses by default keeps no page in that cache.
test.use({ channel: "chromium", launchOptions: { ignoreDefaultArgs: ["--disable-back-forward-cache"] } });

const NAME = "Back cache check";

/** Makes the second workspace once and leaves it: the suite's later runs reuse it. */
function ensureWorkspace(page) {
  return page.evaluate(async (name) => {
    const headers = { "Content-Type": "application/json" };
    const stored = localStorage.getItem("access");
    if (stored) headers.Authorization = `Bearer ${stored}`;
    const csrf = document.cookie.match(/(?:^|; )(?:__Host-csrftoken|csrftoken)=([^;]*)/);
    if (csrf) headers["X-CSRFToken"] = decodeURIComponent(csrf[1]);
    let url = "/api/workspaces/";
    while (url) {
      const body = await (await fetch(url, { headers, credentials: "include" })).json();
      const rows = Array.isArray(body) ? body : body.results;
      const found = rows.find((w) => w.name === name && w.is_active);
      if (found) return found.slug;
      url = Array.isArray(body) ? null : body.next;
    }
    const made = await fetch("/api/workspaces/", {
      method: "POST", headers, credentials: "include", body: JSON.stringify({ name, with_frameworks: false }),
    });
    return (await made.json()).slug;
  }, NAME);
}

test("Back after a workspace switch shows the page again for the workspace switched to", async ({ page }) => {
  await open(page, "/settings", "Settings");
  const slug = await ensureWorkspace(page);
  expect(slug, "the second workspace exists").toBeTruthy();
  await page.getByRole("navigation", { name: "Settings sections" }).getByRole("button", { name: "Role & access" }).click();
  const row = page.getByTestId("workspaces").getByRole("listitem").filter({ hasText: NAME });
  await expect(row.getByRole("button", { name: "Switch" })).toBeVisible();
  await page.evaluate(() => { window.__beforeSwitch = true; });

  await row.getByRole("button", { name: "Switch" }).click();
  await page.waitForURL((url) => url.pathname === "/");
  await expect(page.getByTestId("workspace-name")).toContainText(NAME);
  await page.waitForLoadState("networkidle");

  // A page brought out of the cache fires no load event: wait for the address only.
  await page.goBack({ waitUntil: "commit" });
  await page.waitForURL((url) => url.pathname === "/settings", { waitUntil: "commit" });
  await page.waitForLoadState("networkidle");
  // The document from before the switch is gone, and the page names the workspace every request now goes to.
  await expect.poll(() => page.evaluate(() => window.__beforeSwitch === true)).toBe(false);
  await expect(page.getByTestId("workspace-name")).toContainText(NAME);
});
