# Q1 pre-review record

Date: 2026-12-10

Scope: returned release-readiness preflight and no-publish rehearsal repair,
compared with `origin/main` at
`70c7abaf9a63b08fdad1575af7b737fb87f7d107`.

Previous candidate `dbfdbf2` was returned. Its root-local assessment check let
a foreign hook session coexist and PASS; it did not replay the missing-notes
incident through one shared commit-condition owner; and rehearsal omitted the
critical type ratchet and exact-main CI check. Evidence below is being rebuilt
for the repaired tree and supersedes the earlier ready claim.

Candidate `ca24e42` was returned because three ordinary tests archived commits
outside `HEAD`; shallow CI and release-build checkouts did not contain those
objects. The B-1 repair uses synthetic release-file trees for ordinary tests and
runs the exact `888af8a`/`4ee6a79` replay separately in full-history preflight.
Required replay mode fails if either object is absent. R-1, R-2, R-3, and the
accepted drift tests are unchanged.

## Work-queue acceptance contract

> Accept when: the script fails on commit `888af8a` and passes on the
> released commit; a test fails if `release.yml` gains a commit-judgeable gate
> outside the script or if the release checklist omits one of its conditions;
> a rehearsal run is green on current `main`.

- **Script fails on `888af8a`: met locally.** The new checker exits 1 and names
  `docs/engagement/v1.15.0-release-notes.md` against an exact git archive.
- **Script passes on released commit: met locally.** The same checker exits 0
  against exact archive `4ee6a798ca4b70b1817c1e2db9564ce524da8338`.
- **Workflow/checklist drift tests: met locally.** Parsed workflow tests permit
  only tag-context validation inline, require shared preflight and exact-CI
  scripts, and assert every checklist condition. Base-negative evidence will be
  rerun on the final committed tree.
- **Rehearsal green on current `main`: not met.** This requires merge and hosted
  dispatch. No push is permitted before independent pre-review.

This is author-side evidence. It does not replace independent review,
protected CI, or the required exact-merged-commit rehearsal.

## Differential check

A 44-case corpus ran against a `git archive` of the merge base and the Q1
candidate. It covered valid evidence; missing, empty, malformed, tampered,
wrong-kind and wrong-producer evidence; wrong implementation, source, commit,
policy, scope, assessment, repository and nonce bindings; missing and malformed
timestamps; missing verification stamp or evidence; reverse ordering; stale
same-ID replay; source drift; and combined old/new-path state with same-policy,
different-policy, malformed, journal-only, bare-root, and directory-only foreign
hook state.

| Version | PASS | FAIL | UNKNOWN | Unintended decisions |
|---|---:|---:|---:|---:|
| merge base | 0 | 0 | 44 | 0 |
| candidate | 1 | 1 | 42 | 0 |

The sole new PASS was the valid begin-before-verify case. Policy drift was the
sole FAIL. Every absent, malformed, stale, conflicting, reordered, or tampered
case remained non-authorizing as UNKNOWN. The detailed result is retained in
the local review evidence as `q1-differential-results.json`.

## Evidence check

The repaired focused candidate set passes 80 tests. Copying the final Q1 tests onto the archived
merge base produced 64 failures and 14 passes. The 64 failures prove the new
producer, ordering, script, workflow, and rehearsal contracts; the 14 unchanged
compatibility passes are not cited as evidence for Q1.

The installed-hook fanout group passed four cases on both the archived base
(22.18 seconds) and candidate (18.47 seconds) when run sequentially. Earlier
concurrent failures traced to `pysemgrep` outliving the dispatcher's five-second
budget. This is a pre-existing, contention-sensitive dispatcher defect, not Q1
evidence. It remains assigned to TR-9; Q1 does not change dispatcher behavior.

## Changed tests

No existing test was deleted.

| Existing test file | Old assertion | New assertion | Reason |
|---|---|---|---|
| `tests/test_quality_ratchet_workflows.py` | Read release commands only from inline workflow steps. | Read inline steps plus the shared candidate script. | Release build behavior moved verbatim behind the shared script seam. Policy and coverage assertions remain unchanged. |
| `tests/test_release_workflow.py` | Assert preflight commands and candidate commands were inline in `release.yml`. | Assert release calls the shared scripts, then apply the same command assertions to those scripts. | Prevent duplicated workflow logic while retaining command-level checks. |
| `tests/test_release_workflow.py` | Stable CI gate depended on six jobs and counted six failures. | It also depends on `release-preflight` and counts seven failures. | A non-pass preflight must block the stable required check. |
| `tests/test_release_workflow.py` | No rehearsal contract existed. | Rehearsal is manual, exact-SHA, read-only, action-allowlisted, version-derived, and lacks publish mechanisms. | Proves the requested no-publication authority boundary. |
| `tests/test_assurance_start.py` | Policy drift fixture wrote its capsule inside the assessment state root. | The capsule uses a separate root, matching production preflight. | Root-wide isolation no longer permits policy-capsule state as an exception. |
| `tests/test_assurance_start.py` | Stale-ID fixture retained both old and current assessment directories. | It removes the old source directory before transplanting bytes. | Keeps identity binding distinct from root contamination. |
| `tests/test_release_preflight.py` | Expected four producer stages. | Expects commit conditions and type ratchet before the same four producers. | Parity now includes every non-publication preflight gate. |
| `tests/test_quality_ratchet_workflows.py` | Looked for release type checking only in workflow/candidate text. | Also reads the shared preflight script. | The ratchet moved to the shared owner without weakening its assertion. |
| `tests/test_release_workflow.py` | Inspected exact-CI query text inline in the workflow. | Inspects the shared exact-CI script and executes audit-only rejection plus advanced-main ancestry cases. | Extraction must preserve and exercise exact-main provenance rather than only move matching text. |
| `tests/test_release_workflow.py` | Rehearsal required only `contents: read` and no sensitive environment names. | Allows only `actions: read` plus `contents: read`, and only the bounded `${{ github.token }}` exact-CI lookup. | Exact-CI parity needs read-only Actions API access without publication authority. |
| `tests/test_release_conditions.py` | Accepted `Unreleased` trivially for ordinary CI. | Retains ordinary-CI pass and adds expected-version rejection for release/rehearsal. | The ordinary compatibility path remains allowed while tag-context bypass is closed. |
| `tests/test_release_conditions.py` | Three cases archived fixed historical commits during every suite run. | The ordinary cases use synthetic candidate files; one separate replay archives both commits and fails on absent history in required mode. | Shallow and sdist suites remain portable while full-history preflight retains incident-exact evidence. |
| `tests/test_release_preflight.py` | Expected commit conditions as the first preflight stage and four closed groups before a later failure. | Expects required historical replay first, shifts the commit-condition call to index 1, and expects five closed groups. | The authoritative full-history replay must execute and fail fast before existing preflight stages. |

New tests cover first-write behavior, non-empty state, duplicate begin, symlink
redirection, governed sessions, source/policy/assessment/nonce/repository
binding, temporal order, producer display, preflight order and fail-fast
behavior, shared candidate scripts, and rehearsal authority.

## Other-machine check

The diff was searched for absolute/home paths, account, region and model IDs,
and platform-specific installers. The only shipped absolute path added or
retained by the workflow is `/tmp`, the existing GitHub-hosted Linux scratch
location used by the candidate isolation check. No account, region, model, or
developer-home identifier is introduced.

Outside the repository, Q1 writes only to:

- the explicitly supplied `FETTLE_STATE_DIR` assessment root;
- a unique `RUNNER_TEMP` candidate scratch directory, removed by a shell trap;
- `/tmp` only as the working directory for the installed-artifact isolation
  probe; and
- normal temporary virtual environments and pip caches created by standard
  build/install tools.

Existing user state is neither migrated nor overwritten. `assurance begin`
requires a fresh assessment identity and refuses any state outside the selected
assessment directory, any non-empty assessment directory, or any symlink without
changing retained bytes. Its artifact binds the physical state-root occurrence;
Assurance rechecks isolation before and after reading it.
Previous-release state remains untouched and non-authorizing.

The kgraph impact query returned a stale index with no dependable transitive
result. Direct source and workflow tracing therefore defines the blast radius,
as recorded in the implementation plan.

## Clean-environment run

`uv build --wheel` built `finefettle-1.15.0-py3-none-any.whl`. The wheel was
installed into two fresh virtual environments. Each used an empty `HOME`, an
empty `XDG_DATA_HOME`, and a newly initialized repository outside the source
checkout.

Both installed launch modes completed successfully:

- `fettle assurance begin --session wheel-smoke ...`
- `python -m fettle assurance begin --session wheel-smoke ...`

Each emitted status `completed` and producer `fettle.assurance.begin`.

## Mutation prediction

The dirty candidate was copied to a disposable repository and committed only
there so changed-scope preparation could compare revisions. Manifest
preparation predicts 256 shards. The trigger is a PR `synchronize` event with
mutation-relevant Python changes, principally `fettle/assurance_start.py`; no
mutation workflow changed and no full-scope authorization label or trigger file
was added. No mutation worker or mutation run was started.

## Adversarial review

| Reader point | Reproduction | Outcome |
|---|---|---|
| Workflow scripts reference absent `scripts/` paths. | `ls -ld scripts; readlink scripts; test -f scripts/release_preflight.sh` | Not reproduced. Tracked `scripts` is the repository's established symlink to `fettle`; all three paths resolve. |
| A session-directory symlink replacement can race the path checks. | Deterministically replace the new session directory with a symlink immediately before opening it. | Reproduced. Fixed by opening the directory with no-follow semantics and performing emptiness checks, locking, first-write linking, and cleanup relative to that descriptor. The regression verifies no target bytes change. |
| Requiring the current 64-character nonce blocks validation when it is missing or changed. | Remove or change `FETTLE_ASSESSMENT_NONCE` before validation. | Reproduced and retained by design. The nonce is the fresh run-occurrence binding; accepting without it would authorize stale same-ID replay. The preflight always generates it before begin and preserves it for all stages. |
| State-root emptiness can change after the shell check. | Add state after the shell check but before `begin`. | Reproduced as a possible race, but it fails closed: `begin` independently requires its assessment session to be empty and reserves it with an exclusive lock. It cannot convert conflicting state into PASS. |
| Foreign hook state with another policy digest can coexist with assessment state. | Create sibling hook `session-start.json`, then begin/evaluate assessment. | Reproduced on `dbfdbf2`; repaired by root-wide begin refusal and independent Assurance UNKNOWN. Different and malformed policy records remain contaminating. |
| Tagged release can exploit ordinary-CI `Unreleased` behavior. | Supply matching tag/package version while changelog remains `Unreleased`. | Reproduced during second adviser round; repaired by passing the expected tag version to the shared checker. Ordinary CI alone retains the trivial pass. |
| Exact-CI lookup can accept another branch or skip after `main` advances. | Use a successful audit-branch push or rehearse an ancestor after main advances. | Repaired by requiring ancestry in current `origin/main`, filtering API results to `head_branch == main`, and using the same ancestor rule in rehearsal. |
| Assessment start can be transplanted between state roots. | Copy same-ID/same-nonce start evidence to another isolated root. | Repaired by binding canonical path plus device/inode and testing transplantation as UNKNOWN. |

The reader did not grant approval and was not asked to. Its reproduced
security finding changed the candidate and triggered focused revalidation.
On re-review, the reader confirmed the race repair, nonce boundary, and
fail-closed insertion behavior. Its only unresolved check was whether `scripts`
exists. `git ls-files -s scripts` records mode `120000`, and `readlink scripts`
returns `fettle`; workflow paths therefore resolve. The shell files are invoked
with `bash`, so an executable mode is not required.

## Not yet verified

- GitHub-hosted total and stage timings; these require the merged workflow.
- The final timeout derived from hosted measurement; 30 minutes remains
  provisional.
- Exact merged-`main` rehearsal and protected CI.
- Publication, tag movement, and installed PyPI wheel; these remain owner-gated
  and occur only after merge and rehearsal.
- Full mutation outcomes; Q1 predicts shard count only and does not spend the
  held-out run.
- Independent approval of the final commit/tree.
- Secure assessment-start persistence on Windows. Directory-descriptor-relative
  operations are verified on macOS and used by the Ubuntu release workflows;
  this review did not establish the same OS primitive support on Windows.
- The non-hook path does not claim to detect a temporary policy-byte change that
  leaves no retained record and is restored before verification. Hook chronology
  cannot be hidden because any hook-owned root state disqualifies assessment;
  release producers additionally share one frozen capsule for the full process.
- The first full-suite attempt on the repaired candidate was intentionally
  terminated at 7% after the final adviser pass found a root-isolation race and
  rehearsal-version parity gap. Exit 143 is not validation evidence. Both were
  repaired before restarting held-out validation.

## Timing and reuse

- Focused repaired Q1 suite before the final adviser fixes: 19.56 seconds
  locally (75 tests); final exact-tree focused suite: 80 passed in 19.22 seconds.
- Standalone commit-condition stage: 0.08 seconds locally.
- Complete new CI preflight job: hosted duration not yet measurable without the
  forbidden pre-review push.
- It cannot reuse another CI job's test run. Canonical verification must be
  produced inside the same fresh state root under the same assessment ID, nonce,
  source, and frozen policy capsule; imported success would not satisfy that
  occurrence contract.

## Final local validation

Final-tree results are recorded here only after the last documentation and test
edits. Earlier full-suite attempts were terminated at 7%, 10%, and 17% when the
candidate changed or the short tool timeout expired. A fourth run was stopped at
9% after the 44-case differential required this report update. A fifth run was
stopped at 8% to add executable exact-CI branch/ancestry regressions. Exit 143 is
not evidence.

The frozen implementation, workflow, test, and acceptance-document tree then
passed:

- focused Q1 suite: 80 passed in 19.22 seconds;
- complete suite: 5,673 passed, 23 skipped in 757.26 seconds;
- 44-case base/candidate differential: 44 intended outcomes, zero unintended;
- copied final Q1 tests on merge base: 64 failed and 14 compatibility passes;
- exact archived incident check: `888af8a` exited 1 and named the missing notes;
- exact repaired release check: `4ee6a79` exited 0;
- built-wheel empty-home checks: console and Python-module modes completed;
- Ruff on changed Python files, shell syntax on shared scripts, workflow YAML
  parsing, and `git diff --check`;
- `uv run fettle check --changed`: no issues; and
- `uv run fettle completion validate`: every reported milestone complete.

The only edits after the terminal full suite record its outcome and move Q1 and
the handover from returned to local pre-review. Document-sensitive focused tests
and all final static/Fettle gates are rerun after those evidence-only edits.

## Returned B-1 repair

The ordinary incident, repaired, and symlink tests no longer read repository
history. Their candidate files are created entirely in the test temporary
directory, so the same tests run from a shallow checkout and an extracted
sdist. Exact historical replay remains a separate test. The shared release
preflight invokes it with `FETTLE_REQUIRE_RELEASE_HISTORY=1` before commit
conditions, so either missing commit object is a hard failure and cannot become
a skip.

Execution-path audit:

| Job | Checkout | Effect |
|---|---|---|
| CI `test` and `coverage` | default shallow checkout of the event commit | Full suite runs synthetic cases; historical replay may report a visible skip. |
| CI `release-preflight` | event commit with `fetch-depth: 0` | Required exact-history replay runs and missing objects fail. |
| Release and rehearsal `preflight` | tag/requested commit with `fetch-depth: 0` | Required replay runs before Assurance. |
| Release and rehearsal `build` | default shallow tag/requested commit | `release_candidate.sh` full suite runs synthetic cases without older objects. |

The whole `tests/` history-dependency search found only the separated Q1 replay
requiring repository commits outside `HEAD`. Other Git matches either create
their own temporary history, inspect workflow text, or use refs only in mocked
unit contracts. An extracted sdist passed the three B-1 ordinary-condition
tests. The sdist does not package the repository-only `scripts` symlink, so the
separate preflight-script contract test is not claimed as an sdist test. Adviser
attacks also led to an exact sole-diagnostic assertion for the incident and
controlled optional-skip/required-fail behavior when `git` itself is absent.
The first depth-1 attempt was invalid: a global `FETTLE_STATE_DIR` overrode
test-local state roots, a non-canonical macOS temporary path broke path identity
assertions, and empty `HOME` hid the local Rust toolchain that CI installs. It
is not counted as evidence. The corrected run used a canonical temporary path,
an empty `HOME`, no global Fettle state override, no host session variables,
one commit at `HEAD`, and an explicitly available Cargo/Rustup toolchain. On
immutable implementation commit `775619c`, the complete depth-1 suite passed
5,655 tests with 44 skipped in 743.14 seconds. The final evidence-only commit is
rerun under the same depth-1 contract before the next ready claim.

The search matches outside the Q1 replay were reviewed: `HEAD~1` is inert hook
input, source-snapshot and changeset cases create their own multi-commit
repositories, release-workflow exact-CI cases create their own refs, and
mutation `origin/main` cases mock subprocess calls. None reads a commit outside
the checkout's `HEAD` history.
