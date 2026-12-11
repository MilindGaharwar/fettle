# Work queue

The ordered list of what to do next, written so that work can continue
without further instruction. It expands stages 2 to 4 of the
[current plan](TODO.md#current-plan-2026-12-09) into items with acceptance
criteria. How to carry an item out is in the
[operating model](../operating-model.md).

Rules for using this file:

- Take the first item whose dependencies are met and that is not waiting on
  the reviewer or the owner. Several may be built at once.
- An item may start only if it is listed under
  [Authorised now](TODO.md#authorised-now). When this file and that list
  disagree, the list governs.
- Update an item's status line in the same pull request that delivers it.
  Add newly discovered work as a new item marked "proposed"; do not start it.
- When every authorised item is waiting, deepen what is built (adversarial
  cases, measurements, false-block corpora), then stop and report.

Status words: **ready** (may start), **building**, **at pre-review**,
**returned** (the reviewer asked for changes), **merged**, **proposed** (not
authorised), **needs design** (waits for the reviewer's acceptance contract).

## Q1. Release readiness as a check

- Status: at pre-review 2026-12-10 after repair. Core assessment order, replay
  protection, duplicate-begin refusal, nonce binding, root-wide isolation,
  incident-exact commit conditions, and rehearsal parity are implemented in the
  local candidate. No push is permitted before an independent pass of its exact
  tree.
- Why: release R1 failed after its tag was pushed because a required
  release-notes file was missing; no earlier check looked for it.
- Deliver: one script holding every release condition that can be judged from
  a commit; `release.yml` preflight and `ci.yml` both call it; a rehearsal
  mode of `release.yml` that runs everything before publication on a named
  commit, with no publish permission.
- Accept when: the script fails on commit `888af8a` and passes on the
  released commit; a test fails if `release.yml` gains a commit-judgeable gate
  outside the script or if the release checklist omits one of its conditions;
  a rehearsal run is green on current `main`.

## Q2. Bounded loop-feeding test doubles

- Status: at pre-review; stale after `main` moved and requires rebase. Content
  passed on 2026-12-08. Tests only.
- Accept when: rebased on current `main` with an unchanged diff, and both
  required checks green.

## Q3. No advisory mutation run on a draft pull request

- Status: needs design. Agreed by the owner 2026-12-07.
- Why: interim pushes consume a run of several hours and block every other
  pull request.
- Constraints for the design: a draft cannot merge; the final head must pass
  a full advisory run; the required check name is unchanged; marking a pull
  request ready starts the run.
- The implementing agent may prepare, as documents only: the trigger change
  it would make, and how each existing test of the admission gate is
  affected.

## Q4. Review-practice checks (E15)

- Status: ready after Q1.
- Deliver: a CI step that fails when a pull request changing code has empty
  or missing template sections; a CI step that reports every existing test
  whose assertions were edited or removed, without blocking.
- Accept when: both are shown on a fixture pull-request description and a
  fixture diff, and neither triggers on a documentation-only change.

## Q5. Reporting-only mode for gates

- Status: at pre-review; stale after `main` moved and requires rebase. Stage 4;
  everything in Q9 to Q11 depends on it.
- Deliver: a way for a gate to record and show what it would have blocked
  without blocking.
- Accept when: for a gate in this mode the decision returned to the host is
  never a block; each would-block event is in the trace with gate, target and
  reason; switching the mode changes no other gate's decision (differential
  over the installed-hook corpus).

## Q6. Shell-edit detection (E6d)

- Status: at pre-review; stale after `main` moved and requires rebase.
- Accept when: `sed -i`, a heredoc, an interpreter one-liner, a generated
  script, `mv` and `cp` each reach post-edit checks through the installed
  path in both launch modes; a command that changes nothing adds no finding;
  the measured hook cost on this repository and on a large one is recorded
  and within the PostToolUse budget, or the comparison runs at Stop and the
  record says so.

## Q7. First-hour contract and `fettle status` (FH-0, FH-1)

- Status: at pre-review; stale after `main` moved and requires rebase.
- Accept when: status is read-only and offline, completes in under two
  seconds here, agrees with `fettle config --explain` and `fettle doctor` on
  every shared fact (a test compares them), shows unknown as unknown, and its
  `--json` form lists each open obligation until evidence closes it.

## Q8. Review-endpoint host check

- Status: at pre-review; stale after `main` moved and requires rebase.
- Accept when: `fettle review` refuses an endpoint set by repository-level
  configuration unless its host is allowed by a layer the repository cannot
  write, and says which layer to change.

## Q9. Message standard (FH-2)

- Status: returned 2026-12-09.
- Requirements from the return: no rewriting of a check's text at the
  aggregator; each check supplies what happened, why, one recovery action and
  who can act; at most one added line per message; total bytes over the
  message inventory rise by no more than 15%; messages that explain how to
  disable a gate are corrected in the check that writes them; advisories keep
  carrying no explain pointer.
- Accept when: a differential over the full message inventory shows every
  message old and new, and a registry test fails for a check that lacks the
  fields.

## Q10. CI policy from the base branch (E5a)

- Status: returned 2026-12-09.
- Requirements from the return: existing callers that pass `config:` keep
  working; every input that can lower the result is taken from the base,
  reported as a criterion change, or recorded as a known limit; a base policy
  read from a temporary path behaves as in place; the CODEOWNERS suggestion
  does not stop `fettle init` reporting success; an upgrade note.
- Accept when: a pull request that weakens its own policy, ignore file or
  baseline is judged by the base version and the change is reported.

## Q11. Control-plane core (E6a)

- Status: returned.
- Deliver, each as its own commit, reporting only: the project root pinned at
  session start, with creation of a nested `.git` treated as a policy write;
  the interpreter pinned at install; protection of `gates.<name>.enabled`;
  files outside the repository that hold policy or hooks.
- Accept when: each reproduction in the preparation documents is turned into
  a failing test that the change makes pass, and an owner's edit outside a
  session is never reported.

## Q12. Guards (E6, TR-6)

- Status: ready after Q5 and Q9. One item per group, in this order: the five
  shell bypasses found in the TR-2 review and the reads left allowed after
  TR-4; the destructive guard; the spawn and MCP gates; role separation and
  the output guard.
- Accept when: for each group, a corpus recorded from `main` shows no command
  that was blocked becomes allowed, each newly recognised command is reported
  as would-block and not blocked, and a list of ordinary commands stays
  allowed.

## Q13. Installed-command assertion (E6e)

- Status: ready.
- Accept when: the existing wheel job runs one public command on a fixture
  from the installed wheel and asserts its documented exit status and JSON
  shape, and fails when either is changed.

## Q14. Documents

- Status: ready; lane 1.
- Eval scenario specifications (at least 26, not run); the function-scoped
  mutation design proposal with measured shard counts; the weekly friction
  distillation; the false-block corpus for release R2a.

## After this queue

Release R2a is cut when Q5 to Q13 are merged and the owner approves. Stage 5
and later are not authorised; their acceptance contracts are written by a
reviewer first.
