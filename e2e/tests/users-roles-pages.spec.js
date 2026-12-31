import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: the Users screen read only the first page of roles (the API pages lists at 50),
// so a role past it was missing from every role picker and from the roles table. A second page is fed to the page.
test("the Users screen offers the roles on every page of the list", async ({ page }) => {
  const extra = {
    id: 990051, name: "Second page role", description: "", can_manage_users: false, can_manage_frameworks: false,
    can_manage_documents: false, can_manage_folders: false, can_view_all: false, is_auditor: false, is_system: false,
  };
  await page.route(/\/api\/roles\/(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get("page") === "2") {
      return route.fulfill({ json: { count: 0, next: null, previous: null, results: [extra] } });
    }
    const response = await route.fetch();
    const body = await response.json();
    url.searchParams.set("page", "2");
    return route.fulfill({ response, json: { ...body, count: body.count + 1, next: url.toString() } });
  });
  await open(page, "/users", "Users");
  await expect(page.getByRole("region", { name: "Roles and permissions" }).getByText("Second page role")).toBeVisible();
  const picker = page.getByRole("combobox", { name: /^Role for / }).first();
  await expect(picker.locator("option", { hasText: "Second page role" })).toHaveCount(1);
});
