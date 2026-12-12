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

- Status: merged at `a93f902` and published as `v1.15.0`. The exact-commit
  rehearsal passed. Annotated tag object `45c8fc8` points to that commit.
  Workflow run `48781397733` attempt 3 published the wheel and sdist, then its
  public canary failed because the demo installation omitted declared
  dependencies. The skipped installed-governance canary and GitHub release were
  completed manually after all recovery gates passed. Evidence and public URLs
  are in
  [`docs/reviews/2026-12-12/v1.15.0-manual-completion.md`](../reviews/2026-12-12/v1.15.0-manual-completion.md).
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
- Publication verification is complete: the PyPI wheel and sdist, clean `pipx`
  installation in an empty home, console and `python -m` modes, both demos,
  GitHub notes and artifacts, public governance canary, and both PyPI
  attestations passed. Q1 closes when strict completion validation passes on the
  merged record.

### Q1 follow-up. Close the measured preflight-timeout decision

- Status: recorded process defect; follow-up, not authority to change a
  timeout.
- Why: the release checklist required replacing the provisional 30-minute
  preflight timeout with the hosted measurement plus an agreed margin before
  publication. The rehearsal measured `13m05s`, but that checklist line was
  not closed before tagging.
- Accept when: the owner and reviewer agree the margin and the resulting
  timeout is changed consistently in CI, release, and rehearsal through its
  separately authorised exact-tree review path.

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

## Faster mutation runs (Q18 to Q22)

Owner decision 2026-12-10: urgent, second only to release R1, and ahead of
every other item in this file. Measured that week: advisory runs on code pull
requests took 5.7 to 8.4 hours; at most 20 jobs run at once and that will not
change. Each item is its own pull request with pre-review. Each changes
mutation tooling, which the owner has authorised for these items only.

Rules for all five: no threshold, score target, exclusion or timeout is
changed; a result is reused or a test skipped only when its identity proves
the outcome could not differ; when that proof is missing the run falls back
to today's behaviour; every reuse and every narrowing is recorded in the
report.

### Q18. Measurement (documents only; start at once, in parallel with the release)

- For the last five code pull requests: shards and mutants dispatched;
  mutants that lay inside functions the pull request changed; survivors and
  the tests each ran; time per shard split into baseline, killed mutants and
  surviving mutants.
- Deliver `docs/reviews/<date>/mutation-run-cost.md` with the expected saving
  of Q19 to Q22, each as a range with its assumption.

### Q19. A version-only edit does not trigger full scope

- Why: release R1's version bump changed one line of `pyproject.toml` and
  dispatched all 256 shards, 8.4 hours.
- Deliver: `pyproject.toml` stays a full-scope trigger unless the parsed file
  differs from the merge base only in `project.version`.
- Accept when: tests show full scope for a dependency, tool or test-setting
  change and for an unparseable file, and no full scope for a version-only
  edit.

### Q20. Reuse passing shard results within a pull request

- Why: when one shard fails or a pull request is pushed again, shards whose
  inputs are byte-identical are run again.
- Deliver: a completed, passing shard report from an earlier run of the same
  pull request is reused when its source scope, line ranges, mapped tests,
  policy and tool versions have the same digests, whether or not that earlier
  run as a whole succeeded.
- Accept when: a failed, incomplete or timed-out shard is never reused; any
  digest difference forces a fresh run; the aggregate records the source run
  of each reused shard; the existing reuse tests still pass.

### Q21. Run only the tests that execute the mutated line

- Why: a surviving mutant runs every test mapped to its file to the end, and
  about 45% of mutants survive.
- Deliver: per-test line coverage recorded on the unmutated baseline inside
  the shard; each mutant runs the mapped tests whose coverage includes its
  line.
- Fallback to all mapped tests when coverage is missing or partial, and for
  any mutant in code executed at import (module level, decorators, default
  arguments, class bodies).
- Accept when: on at least 500 mutants across at least five files, every
  outcome (killed, survived, timeout) is identical to the full mapped run,
  with no exception; the cost of recording coverage and the time ratio are
  reported.

### Q22. Mutate only the functions a pull request changed

- Deliver: a pull-request run generates mutants only in functions and classes
  whose source differs from the merge base, and in changed module-level
  lines. A change to a test file keeps today's scope for the files it is
  mapped to. A scheduled run on `main` covers, whole-file, every file changed
  since its last run, and reports survivors as debt without gating.
- Accept when: replaying the five pull requests of Q18 gives the mutant counts
  predicted there; a changed function is never left out (a test edits each
  kind of definition, including nested and decorated ones, and renames); the
  scheduled run exists and has run once.
- Needs the reviewer's approval of the Q18 figures before building.

Order: Q18 now; Q19 and Q20 next; then Q21; then Q22. The files these items
change are outside pull-request mutation scope, so their own runs are short.

## Q15. Smarter ordinary CI

- Status: ready after Q1. Authorised 2026-12-10. Placed here, ahead of Q4,
  because it shortens every later pull request.
- Why: ordinary CI takes 16 to 22 minutes and runs in full on every push,
  including documentation-only changes and pushes that a later push
  supersedes.
- Deliver, in `ci.yml` only:
  1. A superseded run on the same pull request is cancelled when a new push
     arrives. Runs on `main` are never cancelled.
  2. A light path for a pull request that changes documentation only: lint,
     the document and work-item tests, and strict completion validation. The
     required check `CI required` still reports, and reports success only
     when every job that ran succeeded.
- Constraints: the name and meaning of the required checks do not change; a
  change that touches anything outside documentation takes the full path; the
  classification is made from the diff against the merge base and fails to
  the full path when it cannot be determined; nothing in the mutation
  workflows changes.
- Accept when: tests show the full path for a code change, a mixed change and
  an undeterminable diff, and the light path for a documentation-only change;
  a documentation-only pull request is shown finishing on the light path; and
  a pull request that fails a document test still fails `CI required`.
- Not in this item, recorded as proposed: one Python version on pull requests
  with the full matrix on `main`; skipping the post-merge run when the merged
  tree was already tested.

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

- Status: eval scenario specifications at pre-review; lane 1. All 34 scenarios
  are explicitly not run; stage-7 execution remains proposed.
- Eval scenario specifications (at least 26, not run); the function-scoped
  mutation design proposal with measured shard counts; the weekly friction
  distillation; the false-block corpus for release R2a.

## Public launch (L0 to L7)

Owner decision 2026-12-12: not the top priority; prepared inside the order of
work and launched once, after release R2a. Design, evidence and reasons are
in the [public launch plan](public-launch-plan.md). Order: L0 now; L1 with Q7
and Q9; L2 to L5 once Q19 to Q22 are merged; L6 and L7 when the owner says go.

### L0. Baseline and housekeeping

- Status: ready; documents only; do now (the traffic baseline rolls off after
  14 days).
- Accept when: `adoption-baseline-2026-12.md` records every measure in the
  plan with its date and source; a reply to issue #45 is drafted for the
  owner; stale R1 statuses in the roadmap and this directory match the
  published release.

### L1. First-run path works in a new project

- Status: ready to reproduce now; build with Q7 and Q9.
- Accept when: each first-run defect in the plan is first reproduced as a
  scripted case from a clean install with an empty home, with the result
  recorded even when it does not reproduce; then, in a new project with one
  module and one test and no configuration beyond what the tool tells the
  user to add: a skipped-only suite is red; a passing test is green on the
  first run and on a second run; a code change without a rerun shows
  behaviour as unknown with the command to run; a missing or malformed
  release policy prints a minimal valid example. No existing refusal is
  weakened: a real source change during verification is still red.

### L2. Reproducible demonstration

- Status: ready after L1.
- Accept when: `examples/verified-completion/` and a built-in offline demo
  both run the three steps; a required CI job runs the example against the
  built wheel, installed with its declared dependencies in a fresh container
  with an empty home, and asserts the three outcomes exactly; the same script
  runs in the release rehearsal and against the public package; the job fails
  when any of the three outcomes changes.

### L3. First screen and public discovery path

- Status: ready after L2; documents, plus one test.
- Accept when: the README first screen states the proposition, what is
  checked, supported hosts, install and demo, and the three-step result; a
  test fails on a relative link in the package description; the examples tell
  one story; the plugin version is reconciled or explained; the pull request
  carries a table mapping every first-screen sentence to the test or demo
  step that proves it on a default install; the proposed repository
  description is handed to the owner.

### L4. Terminal recording

- Status: ready after L2.
- Accept when: a 30 to 45 second captioned recording of a real run of the L2
  script on the published package is in the repository with the script that
  regenerates it, and the owner has approved it.

### L5. Contributor readiness

- Status: ready after L3.
- Accept when: three starter issues are open with acceptance lines;
  `CONTRIBUTING.md` states the response expectation and how superseded work
  is credited; no agent has taken a starter issue.

### L6. Launch materials

- Status: waits for the owner. Agents prepare the fact sheet, the hard
  questions and the channel list with current rules; the owner writes and
  posts every public text.

### L7. Launch fortnight

- Status: waits for the owner's go and date, after release R2a is published
  and L1 to L5 are merged.
- Accept when: the daily log exists for every day; each checkpoint decision
  is recorded; the closing note states results against the targets in the
  plan, including what did not work.

## After this queue

Release R2a is cut when Q5 to Q13 are merged and the owner approves. The
public launch (L7) follows that release. Stage 5
and later are not authorised; their acceptance contracts are written by a
reviewer first.
