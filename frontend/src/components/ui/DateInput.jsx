import { useEffect, useId, useRef, useState } from "react";
import { fmtDate } from "../../utils/format.js";
import { isPartialDate } from "./DateField.jsx";

// Compares two such days; a longer year is the later one, which plain string order gets wrong.
const after = (a, b) => (a.length === b.length ? a > b : a.length > b.length);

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

  function show(day) {
    if (input.current) input.current.value = day;
  }

  useEffect(() => {
    savedRef.current = saved;
    show(saved);
    setProblem(null);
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
      setProblem({ text: why, invalid: true });
      return;
    }
    const day = el.value;
    if (day === savedRef.current) {
      // A date fixed back to the saved one needs no reason any more; a note that the last save failed stays.
      setProblem((p) => (p?.invalid ? null : p));
      return;
    }
    setProblem(null);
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
      setProblem({ text: "Not saved. The field shows the date on record.", invalid: false });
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
        onChange={() => setProblem(null)}
        onBlur={(e) => commit(e.currentTarget)}
        onKeyDown={(e) => {
          const el = e.currentTarget;
          if (e.key === "Enter") {
            e.preventDefault();
            // A date that cannot be saved keeps the focus, so the person can finish it where they are.
            const why = reason(el);
            if (why) setProblem({ text: why, invalid: true });
            else el.blur();
          } else if (e.key === "Escape" && (problem || el.validity.badInput || el.value !== savedRef.current)) {
            // Handled here only when there is something to undo, so an Escape meant for the page still reaches it.
            e.preventDefault();
            e.stopPropagation();
            show(savedRef.current);
            setProblem(null);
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
