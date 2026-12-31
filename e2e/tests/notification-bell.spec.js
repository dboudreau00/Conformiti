import { test, expect, expectBrowserError, open } from "../fixtures.js";

// R7 and R8 of the 27 December review. The feed is fed to the page: the shared database cannot stage a due date that
// moves between drawing the tray and clicking on it.
const FEED = /\/api\/notifications\/(\?.*)?$/;
const MARK_READ = /\/api\/notifications\/mark-read\/$/;
const DISMISS = /\/api\/notifications\/dismiss\/$/;

function notice(id, title, read = false) {
  return {
    id, key: id.split("@")[0], category: "doc_review", severity: "high", title,
    detail: "Was due 2026-12-17", to: "/documents", as_of: "2026-12-17", read,
  };
}

test.describe("notification tray occurrences", () => {
  test("opening the tray marks read the occurrences it shows, by id", async ({ page }) => {
    const shown = [notice("doc-overdue:7@2026-12-17", "Review overdue: Report"), notice("event-overdue:3", "Event overdue: Walkthrough")];
    await page.route(FEED, (route) => route.fulfill({ json: { results: shown, unread: 2 } }));
    let marked = null;
    await page.route(MARK_READ, (route) => {
      marked = route.request().postDataJSON();
      return route.fulfill({ json: { unread: 0 } });
    });
    await open(page, "/", "Dashboard");
    const bell = page.getByRole("button", { name: /^Notifications/ });
    await expect(bell).toHaveAccessibleName("Notifications, 2 unread");
    await bell.click();
    await expect(bell).toHaveAccessibleName("Notifications, 0 unread");
    await expect.poll(() => marked).toEqual({ ids: shown.map((i) => i.id) });
  });

  test("a dismissal from a tray drawn before the due date moved is refused, and the newer occurrence comes back unread", async ({ page }) => {
    const old = notice("doc-overdue:7@2026-12-17", "Review overdue: Report");
    const moved = { ...notice("doc-overdue:7@2026-12-25", "Review overdue: Report"), detail: "Was due 2026-12-25" };
    let feed = { results: [old], unread: 1 };
    await page.route(FEED, (route) => route.fulfill({ json: feed }));
    await page.route(MARK_READ, (route) => route.fulfill({ json: { unread: 0 } }));
    const sent = [];
    await page.route(DISMISS, (route) => {
      sent.push(route.request().postDataJSON());
      // The server has moved on to the new occurrence and refuses the one the tray still shows.
      feed = { results: [moved], unread: 1 };
      return route.fulfill({ status: 404, json: { detail: "That notification is not in your feed." } });
    });
    expectBrowserError(page, /status of 404/);

    await open(page, "/", "Dashboard");
    const bell = page.getByRole("button", { name: /^Notifications/ });
    await bell.click();
    const tray = page.getByRole("group", { name: "Notifications" });
    await tray.getByRole("button", { name: "Dismiss: Review overdue: Report" }).click();

    await expect(tray.getByText("Was due 2026-12-25")).toBeVisible();
    await expect(bell).toHaveAccessibleName("Notifications, 1 unread");
    expect(sent).toEqual([{ id: old.id }]);
  });

  test("a dismissal reloads the tray, so the notice past the limit takes the freed place", async ({ page }) => {
    const first = notice("doc-overdue:1@2026-11-01", "Review overdue: First");
    const second = notice("doc-overdue:2@2026-11-02", "Review overdue: Second");
    const next = notice("doc-overdue:3@2026-11-03", "Review overdue: Third");
    let feed = { results: [first, second], unread: 2 };
    await page.route(FEED, (route) => route.fulfill({ json: feed }));
    await page.route(MARK_READ, (route) => {
      feed = { results: [{ ...first, read: true }, { ...second, read: true }], unread: 0 };
      return route.fulfill({ json: { unread: 0 } });
    });
    await page.route(DISMISS, (route) => {
      feed = { results: [{ ...second, read: true }, next], unread: 1 };
      return route.fulfill({ json: { dismissed: first.id } });
    });

    await open(page, "/", "Dashboard");
    const bell = page.getByRole("button", { name: /^Notifications/ });
    await bell.click();
    const tray = page.getByRole("group", { name: "Notifications" });
    await tray.getByRole("button", { name: "Dismiss: Review overdue: First" }).click();

    await expect(tray.getByText("Review overdue: Third")).toBeVisible();
    await expect(tray.getByText("Review overdue: First")).toHaveCount(0);
    await expect(bell).toHaveAccessibleName("Notifications, 1 unread");
  });
});
