---
name: root-cause
description: >-
  Find the cause of a bug before changing any code, for when the cause is unknown or a fix
  has already failed (read the whole error, reproduce it, check what changed, trace the bad
  value to where it first goes wrong, then one hypothesis and one change). Not for a bug whose
  cause is already known. Triggers on: root cause, cause unknown, fix did not work, still failing, keeps breaking
---

# root-cause: find the cause first, then fix once

Use this when something is broken and the cause is not known, or when a fix has already been
tried and the problem is still there. A fix made before the cause is known is a guess; guesses
stack up, hide the real fault and cost more rounds than the investigation would have.

If the cause is already known and the fix is obvious, skip this and make the fix.

## The method

Work down the list. Do not change code before step 6.

1. **Read the whole error.** The message, the full stack trace, the file and line, and any
   warning printed before it. The answer is often already on the screen.
2. **Make it happen on demand.** Write down the exact steps that trigger it. If it will not
   reproduce, collect more evidence (logs, inputs, timing); do not guess from one sighting.
3. **Ask what changed.** The diff, recent commits, a config or dependency change, a different
   machine or profile. Also check whether another session edited the same files.
4. **In a system of several parts, find the broken hand-off before theorising.** Record once
   what goes into and comes out of each part (script to script, hook to tool, API to database).
   The first place where the output is wrong is where to look; everything after it is a symptom.
5. **Trace the bad value back to where it first goes wrong.** The error shows where the fault
   was noticed, not where it was made. Follow the value back through its callers to the first
   wrong step and fix it there. A working example of the same thing in the same codebase is
   the fastest comparison: list every difference, including the ones that "cannot matter".
6. **One hypothesis, one change.** Say it in one sentence: "X is the cause because Y." Make the
   smallest change that would prove or disprove it. One variable at a time, with no clean-ups
   added alongside.
7. **If it did not work, take the change back out.** Form a new hypothesis from what the failed
   attempt showed. Never stack a second fix on top of a failed one.
8. **Two failed fixes is the cap.** Stop. Either change the method (measure somewhere else, cut
   the problem in half, question the design itself) or bring the user the choice in one short
   ask with one recommendation. Count out loud: "failed fix 2 of 2".
9. **Confirm by observation.** Run the steps from step 2 again and watch the fault not happen.
   Say in plain words what was wrong, what changed and how it was confirmed.

## Signs you have left the method

- "It is probably X, I will just change it."
- Several changes made before running anything.
- A fix placed where the error appears instead of where the value went wrong.
- Each fix uncovering a new problem somewhere else: that is the design, not the line. Go to step 8.

## If no cause can be found

Sometimes the fault is outside the code (timing, a network, another program). Say what was
checked and ruled out, add handling that fits (a retry, a timeout, a clear message), and leave
one log line that will catch it next time. Most "no cause" results are an unfinished step 4 or 5,
so re-check those before settling for this.

Lineage: the investigate-before-fixing sequence is adapted from the `systematic-debugging` skill
in obra/superpowers (MIT), with a two-attempt cap and observation-based proof step.
