---
fettle-work-item: v2
id: shell-edit-detection
status: open
scope:
  - docs/backlog/shell-edit-detection.md
  - docs/engagement/TODO.md
  - docs/plan-index.md
  - docs/reviews/2026-12-07/harness-research-review.md
  - docs/reviews/2026-12-07/verification-practices-review.md
spec: trust-remediation-implementation-plan
---

# Detect edits made through a shell command

Recorded 2026-12-07 from the
[review of 2026-12-07](../reviews/2026-12-07/harness-research-review.md).
Proposed; the owner approved its place in the order on 2026-12-07. No
implementation is authorised by this item. It is Phase E item E6d in the
[to-do list](../engagement/TODO.md).

## Why

Measured on `main` at `ffdecdf`: a file changed by `sed -i` or written by
a heredoc, reported as a PostToolUse `Bash` event, reaches no post-edit
check and is not in the edit journal. The same change through the `Write`
tool is checked. With the verify gate off, which is the default, nothing
later in the session notices either.

## What

1. Reproduce through the registered hook command in both launch modes,
   and on each supported host's shell tool payload shape.
2. After a PostToolUse shell event, find the files that changed since the
   last recorded state and send them to the same post-edit checks,
   journalled with the shell tool's name.
3. Measure the cost on this repository and on a large one before choosing
   the mechanism. If it does not fit the PostToolUse budget, compare at
   Stop instead and say so.
4. Respect ignore rules; cap the number and size of files examined, and
   report when a cap was reached.

Done when a frozen list of edit forms (`sed -i`, a heredoc, an
interpreter one-liner, a generated script, `mv`, `cp`) all reach
post-edit checks through the installed path, a command that changes
nothing adds no finding, and the measured hook cost is recorded.

## Out of scope

Blocking a shell command before it runs (TR-6 owns that), rolling back a
turn, and any new blocking behaviour.
