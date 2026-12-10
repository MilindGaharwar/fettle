# Repository Agent Instructions

Read [`docs/operating-model.md`](docs/operating-model.md) first: it says what may
be worked on, how work moves from draft to merge, and what is never done
without the owner. What to do next, and when an item is done, is in
[`docs/engagement/work-queue.md`](docs/engagement/work-queue.md); the plan it
expands is in [`docs/engagement/TODO.md`](docs/engagement/TODO.md). No further
instruction is needed to take the next item. A reviewer starts from
[`docs/reviewer-brief.md`](docs/reviewer-brief.md).

Before adding behavior, use the goal-to-mechanism table in
[`docs/behavior-map.md`](docs/behavior-map.md) to select the owning extension
seam and its required evidence path.

## Mutation Evidence

- Treat full mutation runs as held-out verification, not an iteration loop.
- Use fixtures, then preflight, then narrow replay, then a full run.
- Trust canonical fingerprints, not run-local mutmut numeric IDs.
- Reuse caches only when their complete compatibility identity validates.
- Run independent authoritative calibrations sequentially and never share their
  terminal outcomes.
- Preserve missing, malformed, partial, stale, or conflicting evidence as a
  non-pass. See `docs/mutation-quality-playbook.md` before changing mutation
  behavior.

## Completion Evidence

- Derive completion from every required criterion; do not infer it from overall
  implementation status or prose checkboxes.
- A timeout may confirm a timeout-handling criterion, but it never confirms a
  required success criterion.
- Treat missing, malformed, stale, skipped, blocked, contradictory, or
  indeterminate completion evidence as non-pass.
- Run `fettle completion validate` before claiming a milestone complete.

## Before You Call Work Ready

Applies to every change to code, tests, workflows or scripts. The pull
request description carries the result of each step; the reasons and worked
examples are in [`docs/review-playbook.md`](docs/review-playbook.md).

- Differential check: run a corpus of inputs for the changed behaviour
  against the merge base and against your commit, and account for every
  decision or output that changed. "Blocked before, allowed now" and
  "reported before, silent now" are regressions unless the task says
  otherwise.
- Evidence check: for every pass you report, show the same check failing.
  Evidence that cannot fail does not count.
- Changed tests: list every existing test you edited or deleted, with the old
  and new assertion. Never edit a test only to make it pass.
- Other-machine check: no absolute or home paths, account, region or model
  identifiers, or tool-specific installers in shipped code or documents. List
  every file outside the repository the change reads or writes, and what an
  upgrade does to files written by the previous release.
- Clean-environment run: exercise the change from a built wheel, in an empty
  directory with an empty home, in both launch modes.
- Adversarial review: have a second reader, with no stake in the change, say
  what a reviewer would reject, which input fails open or blocks ordinary
  work, and which claim rests on evidence that cannot fail. Reproduce each
  point before acting on it.
- State what you did not verify. The author of a change is never its
  independent verifier.
