// The readiness change words (frontend/src/utils/tone.js) run in Node: no browser and no server. The payloads are the
// ones backend/analytics/tests_review_095om_trend.py builds, so the API and the words are checked on the same history.
// R9 and R10 of the 27 December 2026 release review: the score and the share implemented keep their own changes, and
// only last month to this month is called "this month".
import { test, expect } from "@playwright/test";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const TONE = pathToFileURL(path.resolve(HERE, "..", "..", "frontend", "src", "utils", "tone.js")).href;
const { changeSpan, readinessChange, trendChange } = await import(TONE);

const readiness = (score, share, current = "2026-12") => ({
  current_month: current,
  score_delta_pts: score?.[0] ?? null, score_delta_from: score?.[1] ?? null, score_delta_to: score?.[2] ?? null,
  delta_pts: share?.[0] ?? null, delta_from: share?.[1] ?? null, delta_to: share?.[2] ?? null,
});

test.describe("readiness change words", () => {
  test("the score and the share keep their own direction", () => {
    // Implementation 70% -> 80% while the score falls 75 -> 68.
    const r = readiness([-7, "2026-11", "2026-12"], [10, "2026-11", "2026-12"]);
    expect(readinessChange(r, "score")).toEqual({ tone: "danger", text: "-7 pts this month" });
    expect(readinessChange(r, "share")).toEqual({ tone: "success", text: "+10 pts this month" });
  });

  test("a missing prior score shows no score change", () => {
    const r = readiness(null, [10, "2026-11", "2026-12"]);
    expect(readinessChange(r, "score")).toBeNull();
    expect(readinessChange(r, "share")?.text).toBe("+10 pts this month");
  });

  test("zero says unchanged", () => {
    expect(readinessChange(readiness([0, "2026-11", "2026-12"]), "score")).toEqual({ tone: "muted", text: "Unchanged this month" });
    expect(trendChange(0, "2026-10", "2026-12", "2026-12")?.text).toBe("Unchanged since October");
  });

  test("a missing November names October", () => {
    const r = readiness([4, "2026-10", "2026-12"], [10, "2026-10", "2026-12"]);
    expect(readinessChange(r, "score")?.text).toBe("+4 pts since October");
    expect(readinessChange(r, "share")?.text).toBe("+10 pts since October");
  });

  test("an unscored month between is skipped by the score only", () => {
    const r = readiness([6, "2026-10", "2026-12"], [20, "2026-11", "2026-12"]);
    expect(readinessChange(r, "score")?.text).toBe("+6 pts since October");
    expect(readinessChange(r, "share")?.text).toBe("+20 pts this month");
  });

  test("a single snapshot shows nothing", () => {
    expect(readinessChange(readiness(null, null), "score")).toBeNull();
    expect(readinessChange(readiness(null, null), "share")).toBeNull();
    expect(readinessChange(null, "score")).toBeNull();
    expect(readinessChange({}, "share")).toBeNull();
  });

  test("December to January is this month", () => {
    expect(readinessChange(readiness([3, "2026-12", "2027-01"], null, "2027-01"), "score")?.text).toBe("+3 pts this month");
    expect(changeSpan("2026-11", "2027-01", "2027-01")).toBe("since November 2026");
  });

  test("history that stops before this month names both months", () => {
    expect(changeSpan("2026-09", "2026-10", "2026-12")).toBe("from September to October");
    expect(changeSpan("2026-12", "2027-01", "2027-03")).toBe("from December 2026 to January");
  });

  test("months that cannot be named claim nothing", () => {
    expect(trendChange(5, null, "2026-12", "2026-12")).toBeNull();
    expect(trendChange(5, "2026-12", "2026-12", "2026-12")).toBeNull();
    expect(trendChange(5, "2026-11", "2026-10", "2026-12")).toBeNull();
    expect(trendChange(5, "2026-11", "2027-01", "2026-12")).toBeNull();
    expect(trendChange(5, "2026-13", "2026-12", "2026-12")).toBeNull();
    expect(trendChange(null, "2026-11", "2026-12", "2026-12")).toBeNull();
    expect(readinessChange(readiness([5, "2026-11", "2026-12"]), "neither")).toBeNull();
  });
});
