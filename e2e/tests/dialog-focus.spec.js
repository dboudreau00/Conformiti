import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: a delete or a removal confirmed in a dialog took away the control that opened it,
// and the focus handed back to that control fell to the page. It now goes to the first control of the row that took the
// opener's place, or to the nearest heading once the list is empty. Rows are fed to each page and the writes answered
// here, so the shared database keeps what the seed gave it.

/** What has the focus: its tag, accessible label, and the text of the list item or table row around it. */
function focused(page) {
  return page.evaluate(() => {
    const el = document.activeElement;
    return {
      tag: el?.tagName || "",
      label: el?.getAttribute("aria-label") || "",
      text: (el?.textContent || "").trim(),
      row: el?.closest("li, tr")?.textContent || "",
      ref: el?.closest("li[data-reference]")?.getAttribute("data-reference") || "",
    };
  });
}

/** Adds `extra` to every answer from `pattern` (a list, paged or not), leaving out the ids the page has deleted at
 * `remove`. Returns the set of deleted ids. */
async function feedList(page, pattern, extra, remove) {
  const gone = new Set();
  await page.route(pattern, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    const response = await route.fetch();
    const body = await response.json();
    const rows = Array.isArray(body) ? body : body.results;
    const all = [...extra.filter((r) => !gone.has(r.id)), ...rows.filter((r) => !gone.has(r.id))];
    return route.fulfill({ response, json: Array.isArray(body) ? all : { ...body, count: all.length, results: all } });
  });
  await page.route(remove, (route) => {
    if (route.request().method() !== "DELETE") return route.fallback();
    gone.add(Number(route.request().url().match(/(\d+)\/$/)[1]));
    return route.fulfill({ status: 204, body: "" });
  });
  return gone;
}

test.describe("the focus after a confirmed delete or removal", () => {
  test("deleting minutes moves the focus to the minutes that take their place", async ({ page }) => {
    const fake = (id, date, title) => ({
      id, series: 1, date, title, attendees: "", notes: "", download_url: null, created_by: null, created_by_name: "",
      created_at: `${date}T09:00:00Z`,
    });
    await feedList(page, /\/api\/meeting-minutes\/\?series=1(&.*)?$/,
      [fake(990301, "2099-02-01", "Fake minutes A"), fake(990302, "2099-01-01", "Fake minutes B")],
      /\/api\/meeting-minutes\/9903\d\d\/$/);
    await open(page, "/meetings", "Meetings");
    await page.getByRole("button", { name: /Security Steering Committee/ }).click();
    await page.getByRole("button", { name: /^Delete the minutes of .*, Fake minutes A$/ }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete minutes" }).click();
    await expect(page.getByText("Fake minutes A")).toHaveCount(0);
    await expect.poll(async () => (await focused(page)).label).toMatch(/^Delete the minutes of .*, Fake minutes B$/);
  });

  test("revoking folder access moves the focus to the next grant, then to the list's heading once none is left", async ({ page }) => {
    const grant = (id, name) => ({ id, folder: 1, role: null, role_name: null, user: id, user_name: name, username: name, access_level: "view" });
    await feedList(page, /\/api\/folders\/\d+\/permissions\/$/,
      [grant(990401, "Fake user one"), grant(990402, "Fake user two")], /\/api\/folder-permissions\/9904\d\d\/$/);
    await open(page, "/documents", "Documents");
    await page.getByRole("treeitem").first().click();
    await page.getByRole("button", { name: "Manage access" }).click();
    await page.getByRole("button", { name: "Revoke view access for Fake user one" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Revoke", exact: true }).click();
    await expect(page.getByText("Fake user one")).toHaveCount(0);
    await expect.poll(async () => (await focused(page)).label).toBe("Revoke view access for Fake user two");

    // The real grants of the seed come after the fed ones, so the list is emptied by hand here: every grant goes.
    await page.unroute(/\/api\/folders\/\d+\/permissions\/$/);
    await page.route(/\/api\/folders\/\d+\/permissions\/$/, (route) => route.fulfill({ json: [] }));
    await page.getByRole("button", { name: "Revoke view access for Fake user two" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Revoke", exact: true }).click();
    await expect(page.getByText("No explicit grants.")).toBeVisible();
    // The heading of the access list itself, not the folder's.
    await expect.poll(async () => focused(page)).toMatchObject({ tag: "H3", text: "Folder access" });
  });

  test("removing a document from a request moves the focus to the next document, then into the request", async ({ page }) => {
    const item = (id, name) => ({
      id, request: 3, document: 2, document_name: name, version: 1, size_bytes: 1, content_sha256: "", note: "",
      attached_by_name: "Owen Owner", attached_at: "2026-12-28T00:00:00Z", download_url: `/pbc-items/${id}/file/`,
      preview_url: `/pbc-items/${id}/preview/`,
    });
    const gone = new Set();
    await page.route(/\/api\/pbc-requests\/\?package=\d+/, async (route) => {
      const response = await route.fetch();
      const body = await response.json();
      const rows = Array.isArray(body) ? body : body.results;
      for (const r of rows) {
        if (r.reference !== "PBC-03") continue;
        r.can = { ...(r.can || {}), attach: true };
        r.items = [item(990501, "Fake evidence one"), item(990502, "Fake evidence two")].filter((i) => !gone.has(i.id));
      }
      return route.fulfill({ response, json: body });
    });
    await page.route(/\/api\/pbc-items\/9905\d\d\/$/, (route) => {
      if (route.request().method() !== "DELETE") return route.fallback();
      gone.add(Number(route.request().url().match(/(\d+)\/$/)[1]));
      return route.fulfill({ status: 204, body: "" });
    });
    await open(page, "/packages", "Audit packages");
    const list = page.getByRole("region", { name: "Request list", exact: true });
    await list.getByRole("button", { name: "Remove Fake evidence one from this request" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await expect(list.getByText("Fake evidence one")).toHaveCount(0);
    await expect.poll(async () => (await focused(page)).text).toBe("Fake evidence two");

    await list.getByRole("button", { name: "Remove Fake evidence two from this request" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await expect(list.getByText("Fake evidence two")).toHaveCount(0);
    await expect.poll(async () => (await focused(page)).ref).toBe("PBC-03");
  });

  test("removing a champion moves the focus to the next champion", async ({ page }) => {
    await feedList(page, /\/api\/group-members\/\?group=\d+/, [], /\/api\/group-members\/\d+\/$/);
    await open(page, "/groups", "Champion groups");
    const remove = page.getByRole("button", { name: /^Remove .* from Security Champions$/ });
    await expect(remove).toHaveCount(2);
    const second = (await remove.nth(1).getAttribute("aria-label")).replace(/^Remove (.*) from Security Champions$/, "$1");
    await remove.first().click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove champion" }).click();
    await expect(remove).toHaveCount(1);
    await expect.poll(async () => (await focused(page)).row).toContain(second);
  });
});
