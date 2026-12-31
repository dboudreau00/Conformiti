import { test, expect, expectBrowserError, open } from "../fixtures.js";

// Phase B of the 27 December review: a folder deletion the server refused closed the confirmation as if the folder had
// gone, the one confirmation on the Documents screen that did. The folder is made here and deleted again at the end.
const NAME = "Phase B delete check";

test("a refused folder deletion keeps the confirmation open and says why", async ({ page }) => {
  expectBrowserError(page, /status of 409/);
  await open(page, "/documents", "Documents");
  await page.getByRole("treeitem").first().click();
  await page.getByLabel("New subfolder name").fill(NAME);
  await page.getByRole("button", { name: "Create subfolder" }).click();
  await expect(page.getByText("Folder created.")).toBeVisible();
  await page.getByRole("treeitem", { name: NAME }).click();

  const refusal = "Move or delete what is inside the folder first.";
  await page.route(/\/api\/folders\/\d+\/$/, (route) => {
    if (route.request().method() !== "DELETE") return route.fallback();
    return route.fulfill({ status: 409, json: { detail: refusal } });
  });
  await page.getByRole("button", { name: "Delete folder" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Delete folder" }).click();
  await expect(dialog.getByText(refusal)).toBeVisible();
  await expect(page.getByText("Folder deleted.")).toHaveCount(0);

  // Allowed this time: the dialog closes and the folder is gone.
  await page.unroute(/\/api\/folders\/\d+\/$/);
  await dialog.getByRole("button", { name: "Delete folder" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("Folder deleted.")).toBeVisible();
  await expect(page.getByRole("treeitem", { name: NAME })).toHaveCount(0);
});
