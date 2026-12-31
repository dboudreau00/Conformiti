import { test, expect, open } from "../fixtures.js";

// Phase B of the 27 December review: the tray cut a notice's detail to one line, so a vendor alert's second sentence
// ("Questionnaire answers on file are waiting for review.") was read only in the email digest. The feed is fed to the
// page, as in notification-bell.spec.js.
const FEED = /\/api\/notifications\/(\?.*)?$/;
const MARK_READ = /\/api\/notifications\/mark-read\/$/;

const DETAIL = "Critical vendor with no reviewed assessment on file. Questionnaire answers on file are waiting for review.";

test("the tray shows a notice's whole detail", async ({ page }) => {
  const alert = {
    id: "vendor-assurance:4@none", key: "vendor-assurance:4", category: "vendor", severity: "high",
    title: "No current assurance over Amazon Web Services", detail: DETAIL, to: "/vendors", as_of: null, read: false,
  };
  await page.route(FEED, (route) => route.fulfill({ json: { results: [alert], unread: 1 } }));
  await page.route(MARK_READ, (route) => route.fulfill({ json: { unread: 0 } }));
  await open(page, "/", "Dashboard");
  await page.getByRole("button", { name: /^Notifications/ }).click();
  const tray = page.getByRole("group", { name: "Notifications" });
  const detail = tray.getByText(DETAIL, { exact: true });
  await expect(detail).toBeVisible();
  // Nothing of it is cut off: the line wraps inside the tray instead of running past its edge under an ellipsis.
  const box = await detail.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }));
  expect(box.scroll, "the detail fits the tray's width").toBeLessThanOrEqual(box.client);
  const width = await tray.evaluate((el) => el.getBoundingClientRect().width);
  expect(width, "the tray keeps its width").toBeLessThan(400);
});
