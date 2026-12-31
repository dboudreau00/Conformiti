import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: a series edit that finished after the person had moved to another series pulled
// the screen back to the series it edited, carrying the minutes typed for the other one into its form. The save is
// answered here, not by the shared database.
test("a series edit that ends after the person moved on leaves the series they moved to on screen", async ({ page }) => {
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  await page.route(/\/api\/meeting-series\/\d+\/$/, async (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    const id = Number(route.request().url().match(/(\d+)\/$/)[1]);
    await held;
    return route.fulfill({ json: { id, ...route.request().postDataJSON() } });
  });
  await open(page, "/meetings", "Meetings");
  const list = page.getByRole("list").filter({ has: page.getByRole("button", { name: /Risk Review/ }) });
  await list.getByRole("button", { name: /Security Steering Committee/ }).click();
  await expect(page.getByRole("heading", { name: "Security Steering Committee", level: 2 })).toBeVisible();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await page.getByRole("button", { name: "Save changes" }).click();

  await list.getByRole("button", { name: /Risk Review/ }).click();
  await expect(page.getByRole("heading", { name: "Risk Review", level: 2 })).toBeVisible();
  await page.getByLabel("Title", { exact: true }).fill("Risk review, March");
  // The save ends by reading the series again and then one series' minutes: wait for both before looking.
  const listed = page.waitForResponse((r) => /\/api\/meeting-series\/(\?.*)?$/.test(r.url()) && r.request().method() === "GET");
  release();
  await listed;
  await page.waitForResponse((r) => /\/api\/meeting-minutes\/\?/.test(r.url()));

  await expect(list.getByRole("button", { name: /Risk Review/ })).toHaveAttribute("aria-current", "true");
  await expect(page.getByRole("heading", { name: "Risk Review", level: 2 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Security Steering Committee", level: 2 })).toHaveCount(0);
  await expect(page.getByLabel("Title", { exact: true })).toHaveValue("Risk review, March");
});

// The verifier's round: the series to show was read before the list was fetched again, so a click made while it was on
// its way was undone when it arrived, and the minutes typed for the series moved to were emptied.
test("a click made while the series are read again after an edit is not undone, nor the minutes typed", async ({ page }) => {
  await page.route(/\/api\/meeting-series\/\d+\/$/, (route) => {
    if (route.request().method() !== "PATCH") return route.fallback();
    const id = Number(route.request().url().match(/(\d+)\/$/)[1]);
    return route.fulfill({ json: { id, ...route.request().postDataJSON() } });
  });
  const LIST = /\/api\/meeting-series\/(\?.*)?$/;
  let saved = false;
  let release;
  const held = new Promise((resolve) => { release = resolve; });
  await page.route(LIST, async (route) => {
    if (saved && route.request().method() === "GET") await held;
    return route.fallback();
  });
  await open(page, "/meetings", "Meetings");
  const list = page.getByRole("list").filter({ has: page.getByRole("button", { name: /Risk Review/ }) });
  await list.getByRole("button", { name: /Security Steering Committee/ }).click();
  await expect(page.getByRole("heading", { name: "Security Steering Committee", level: 2 })).toBeVisible();
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  saved = true;
  const asked = page.waitForRequest((r) => LIST.test(r.url()) && r.method() === "GET");
  await page.getByRole("button", { name: "Save changes" }).click();
  await asked;

  await list.getByRole("button", { name: /Risk Review/ }).click();
  await expect(page.getByRole("heading", { name: "Risk Review", level: 2 })).toBeVisible();
  await page.getByLabel("Title", { exact: true }).fill("Risk review, March");
  const listed = page.waitForResponse((r) => LIST.test(r.url()) && r.request().method() === "GET");
  release();
  await listed;
  await page.waitForResponse((r) => /\/api\/meeting-minutes\/\?/.test(r.url()));

  await expect(list.getByRole("button", { name: /Risk Review/ })).toHaveAttribute("aria-current", "true");
  await expect(page.getByRole("heading", { name: "Security Steering Committee", level: 2 })).toHaveCount(0);
  await expect(page.getByLabel("Title", { exact: true })).toHaveValue("Risk review, March");
});
