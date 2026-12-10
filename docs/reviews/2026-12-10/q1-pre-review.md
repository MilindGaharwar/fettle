# Q1 pre-review record

Date: 2026-12-10

Scope: release-readiness preflight and no-publish rehearsal, compared with
`origin/main` at `70c7abaf9a63b08fdad1575af7b737fb87f7d107`.

This is author-side evidence. It does not replace independent review,
protected CI, or the required exact-merged-commit rehearsal.

## Differential check

A 38-case corpus ran against a `git archive` of the merge base and the Q1
candidate. It covered valid evidence; missing, empty, malformed, tampered,
wrong-kind and wrong-producer evidence; wrong implementation, source, commit,
policy, scope, assessment, repository and nonce bindings; missing and malformed
timestamps; missing verification stamp or evidence; reverse ordering; stale
same-ID replay; and source drift.

| Version | PASS | FAIL | UNKNOWN | Unintended decisions |
|---|---:|---:|---:|---:|
| merge base | 0 | 0 | 38 | 0 |
| candidate | 1 | 1 | 36 | 0 |

The sole new PASS was the valid begin-before-verify case. Policy drift was the
sole FAIL. Every absent, malformed, stale, conflicting, reordered, or tampered
case remained non-authorizing as UNKNOWN. The detailed result is retained in
the local review evidence as `q1-differential-results.json`.

## Evidence check

The focused candidate set passed 50 tests. Copying the same Q1 tests onto the
archived merge base produced 33 failures and 15 passes. The 33 failures prove
the new producer, ordering, script, workflow, and rehearsal contracts; the 15
unchanged compatibility passes are not cited as evidence for Q1.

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
requires a fresh assessment identity and refuses any non-empty assessment
directory or assessment-directory symlink without changing retained bytes.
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
preparation predicted 256 shards. No mutation worker or mutation run was
started. A direct query against the uncommitted tree returned zero and was
discarded because revision comparison cannot observe uncommitted changes.

## Adversarial review

| Reader point | Reproduction | Outcome |
|---|---|---|
| Workflow scripts reference absent `scripts/` paths. | `ls -ld scripts; readlink scripts; test -f scripts/release_preflight.sh` | Not reproduced. Tracked `scripts` is the repository's established symlink to `fettle`; all three paths resolve. |
| A session-directory symlink replacement can race the path checks. | Deterministically replace the new session directory with a symlink immediately before opening it. | Reproduced. Fixed by opening the directory with no-follow semantics and performing emptiness checks, locking, first-write linking, and cleanup relative to that descriptor. The regression verifies no target bytes change. |
| Requiring the current 64-character nonce blocks validation when it is missing or changed. | Remove or change `FETTLE_ASSESSMENT_NONCE` before validation. | Reproduced and retained by design. The nonce is the fresh run-occurrence binding; accepting without it would authorize stale same-ID replay. The preflight always generates it before begin and preserves it for all stages. |
| State-root emptiness can change after the shell check. | Add state after the shell check but before `begin`. | Reproduced as a possible race, but it fails closed: `begin` independently requires its assessment session to be empty and reserves it with an exclusive lock. It cannot convert conflicting state into PASS. |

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

## Final local validation

After the adversarial race repair, the exact candidate passed:

- focused Q1 suite: 51 passed;
- complete suite: 5,642 passed, 23 skipped in 825.84 seconds;
- 38-case base/candidate differential: 38 intended outcomes, zero unintended;
- final built-wheel empty-home checks: console and Python-module modes passed;
- Ruff on changed Python files;
- shell syntax on all three shared scripts;
- `git diff --check`;
- `uv run fettle check --changed`: no issues; and
- `uv run fettle completion validate`: every required milestone complete.

The first full-suite attempt was killed by the harness at 120 seconds near 10%
and is not counted as evidence. The complete rerun used the known 15-minute
budget and reached a terminal pass.
