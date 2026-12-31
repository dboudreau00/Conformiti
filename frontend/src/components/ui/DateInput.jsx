import { useEffect, useId, useRef, useState } from "react";
import { fmtDate } from "../../utils/format.js";
import { isPartialDate } from "./DateField.jsx";

// Compares two such days; a longer year is the later one, which plain string order gets wrong.
const after = (a, b) => (a.length === b.length ? a > b : a.length > b.length);

// A pointer press, from pointerdown until the click it ends in, or a moment after the release when no click follows (a
// drag, a scroll on a touch screen). The press that takes the focus out of the field is still down when the field
// says why it cannot save: a line drawn then moves what is below the field between the press and the release, and the
// click lands elsewhere or nowhere. So the line is drawn, or taken away, once the press is over. The safety timer
// keeps a release the page never heard (outside the window) from holding the line back for good.
const press = { down: false, timer: 0, safety: 0, waiting: [] };

function endPress() {
  clearTimeout(press.timer);
  clearTimeout(press.safety);
  press.down = false;
  const run = press.waiting;
  press.waiting = [];
  for (const fn of run) fn();
}

function endPressIn(ms) {
  if (!press.down) return;
  clearTimeout(press.timer);
  press.timer = setTimeout(endPress, ms);
}

let watching = false;
function watchPresses() {
  if (watching) return;
  watching = true;
  document.addEventListener("pointerdown", () => {
    clearTimeout(press.timer);
    clearTimeout(press.safety);
    press.down = true;
    press.safety = setTimeout(endPress, 5000);
  }, true);
  // From the capture phase, a zero delay runs once the click's own handlers have run.
  document.addEventListener("click", () => endPressIn(0), true);
  // A touch screen sends its click after the release, so the wait outlasts the gap.
  document.addEventListener("pointerup", () => endPressIn(500), true);
  document.addEventListener("pointercancel", () => endPressIn(500), true);
  window.addEventListener("blur", () => endPressIn(0));
}

/** Runs `fn` now, or when the press under way has ended. */
function afterPress(fn) {
  if (press.down) press.waiting.push(fn);
  else fn();
}

/** A date field that reports its value when the person leaves it or presses Enter, never on each change. A date typed
 * by hand fires a change for every keystroke that completes a date, so the year 2026 passes through the year 2: saved
 * on change, that year is what reaches the server and the audit trail.
 *
 * Only a whole date inside `min` and `max`, or a field cleared on purpose, is committed. A partly typed date reads as
 * an empty value just as a cleared field does, so the browser's validity tells them apart: the partial date stays on
 * screen with the reason and is never sent, and Escape puts the saved date back. `onCommit` returns false (or a promise
 * of false), or throws, when the save failed: the field then shows the saved date again and says the change was not
 * saved, instead of keeping a date the server refused on screen as if it were stored.
 *
 * React does not drive what the field shows, for the reason DateField gives: Firefox empties a half-edited date once
 * React writes "" into it, and that empty field then read as a deliberate clear. */
export function DateInput({ value, onCommit, min, max, ...rest }) {
  const saved = value || "";
  const first = useRef(saved);
  // { text, invalid }: why the field's date is not the saved one; invalid marks a date the person still has to fix.
  const [problem, setProblem] = useState(null);
  const input = useRef(null);
  const savedRef = useRef(saved);
  const pending = useRef(false);
  const problemId = useId();
  // Every change to the line under the field goes through say(); only the latest one lands.
  const said = useRef(0);

  function say(next) {
    const mine = ++said.current;
    afterPress(() => { if (said.current === mine) setProblem(next); });
  }

  function show(day) {
    if (input.current) input.current.value = day;
  }

  useEffect(() => { watchPresses(); }, []);

  useEffect(() => {
    savedRef.current = saved;
    show(saved);
    say(null);
  }, [saved]);

  // Why the field's current date cannot be saved, or "" when it can.
  function reason(el) {
    const day = el.value;
    if (isPartialDate(el)) return "Not saved. Enter the whole date, or clear it.";
    if (el.validity.rangeOverflow || (day && max && after(day, max))) {
      return `Not saved. Choose a date on or before ${fmtDate(max)}.`;
    }
    if (el.validity.rangeUnderflow || (day && min && after(min, day))) {
      return `Not saved. Choose a date on or after ${fmtDate(min)}.`;
    }
    return "";
  }

  async function commit(el) {
    if (pending.current) return;
    const why = reason(el);
    if (why) {
      say({ text: why, invalid: true });
      return;
    }
    const day = el.value;
    if (day === savedRef.current) {
      // A date fixed back to the saved one needs no reason any more; a note that the last save failed stays.
      say((p) => (p?.invalid ? null : p));
      return;
    }
    say(null);
    pending.current = true;
    let ok;
    try {
      ok = await onCommit(day || null);
    } catch {
      ok = false;
    } finally {
      pending.current = false;
    }
    if (ok === false) {
      show(savedRef.current);
      say({ text: "Not saved. The field shows the date on record.", invalid: false });
    }
  }

  return (
    <>
      <input
        type="date"
        {...rest}
        ref={input}
        min={min}
        max={max}
        defaultValue={first.current}
        aria-invalid={problem?.invalid ? true : undefined}
        aria-describedby={[rest["aria-describedby"], problem && problemId].filter(Boolean).join(" ") || undefined}
        onChange={() => say(null)}
        onBlur={(e) => commit(e.currentTarget)}
        onKeyDown={(e) => {
          const el = e.currentTarget;
          if (e.key === "Enter") {
            e.preventDefault();
            // A date that cannot be saved keeps the focus, so the person can finish it where they are.
            const why = reason(el);
            if (why) say({ text: why, invalid: true });
            else el.blur();
          } else if (e.key === "Escape" && (problem || el.validity.badInput || el.value !== savedRef.current)) {
            // Handled here only when there is something to undo, so an Escape meant for the page still reaches it.
            e.preventDefault();
            e.stopPropagation();
            show(savedRef.current);
            say(null);
          }
        }}
      />
      {problem ? (
        <p id={problemId} className="mt-1 text-2xs text-danger" role="alert">
          {problem.text}
        </p>
      ) : null}
    </>
  );
}
