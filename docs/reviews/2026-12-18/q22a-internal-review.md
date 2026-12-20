# Q22a independent internal review

Date: 2026-12-18
Candidate: `120b709864cc768afbed6e74ea51129b4631359a`
Merge base: `08f61c1a5f2aa1687188fcc6be5ad272993d1319`
Role: independent internal reviewer; no builder notes or uncommitted state used.

## Verdict

**RETURNED.** Finding 1 violates an explicit Q22 delivery line. Missing historical evidence also prevents acceptance of the five-PR replay. No `INTERNAL PASS` is issued.

## Findings

### 1. Test-only changes can incorrectly produce an empty mutation scope

Q22 requires: “A change to a test file keeps today's scope for the files it is mapped to.” Candidate behavior instead special-cases several test edits as no scope:

- `test_q22_import_only_test_change_does_not_widen_scope` requires `paths == []` after changing an existing test's import from `src.a` to `src.b`.
- `test_q22_purely_added_test_does_not_widen_scope` requires no scope after adding a test mapped by import to `src.b`.
- `test_q22_unparseable_changed_test_does_not_widen_configured_scope` requires no scope when a mapped test becomes unparseable.
- `test_q22_shared_test_support_records_main_run_note_without_widening` defers a changed `conftest.py` to a future main run that Q22a does not provide.

Direct reproduction from the archived candidate, in a fresh repository, changed only `tests/test_owner.py` from `from src.a import value` to `from src.b import value`. Calling `write_changed_partition_manifests` returned:

```text
{'paths': [], 'changed': [], 'scope_exists': False}
```

Main's implementation uses any changed Python source as the applicability signal and then writes today's stable configured partitions. The candidate therefore narrows a class that the acceptance contract explicitly says must retain today's mapped-file scope. This can pass the candidate suite because the new assertions encode the opposite behavior.

### 2. The required real five-PR replay is incomplete and does not establish predicted mutant counts

The five Q18 heads are `34d920f`, `0201405`, `b1c6cd8`, `aede7f0`, and `99583cf`. The independent clone contained four; `b1c6cd8...` was absent. The available-object preparation attempt produced shard/file outputs, not generated-mutant counts:

```text
34d920f: 0 shards, []
0201405: 252 shards, [fettle/__init__.py, fettle/quality_scan.py, fettle/result.py]
aede7f0: 0 shards, []
99583cf: 0 shards, []
b1c6cd8: historical object missing
```

These runs used each commit's first parent because the actual pull-request merge-base refs were not retained locally, so they are diagnostic only and cannot satisfy the acceptance line. No executable candidate test references the five Q18 heads. The required “replaying the five pull requests ... gives the mutant counts predicted there” remains unverified. Missing/partial evidence is non-pass.

## Acceptance lines

| Acceptance requirement | Main | Candidate | Result |
|---|---|---|---|
| Mutants only in changed functions/classes and changed module-level lines | Main uses whole configured scope. | Synthetic archived-candidate tests for replacement, nested/decorated definitions, module lines, deletion fallback, rename fallback, and scope linkage passed. | Candidate behavior exists, but full definition-kind contract is only partially evidenced. |
| Test-file change keeps today's mapped-file scope | Main's changed-Python applicability leads to configured partitions. | Direct existing-test import change returned zero manifests and no scope record. | **Not met; Finding 1.** |
| Five Q18 PR mutant counts match predictions | Not applicable to main behavior. | Four historical objects available, one missing; preparation did not generate mutant counts. | **Not met; Finding 2.** |
| Changed function is never omitted, including nested/decorated definitions and renames | Main has no function narrowing. | Relevant targeted tests passed. Rename widens whole file; nested/decorator ranges passed. No complete executed matrix for every function, method, class body, property, async and moved definition was identified. | Partial; non-pass. |
| Scheduled main catch-up exists and ran once | Q22b-owned, outside this review. | Not reviewed as Q22a acceptance. | Not applicable to Q22a. |
| B-1: empty only when all six outcome counts are zero | Main treated zero-score line shards as completed. | Truly empty, multiline empty, all-timeout, all-suspicious, all-untested, skipped-only, and aggregate empty+timeout tests passed. | Met in targeted execution. |
| B-1: preserve scoreless nonempty status/counts/messages/policy reasons | Main incident behavior differed. | All four undecided-state parameter cases passed and deliberate regression failed all four. | Met. |
| Ledger `line_count` and `source_run_attempt` have reproducible provenance | Main ledger lacks these fields. | Checked-in derivation test passed; altered line count failed. Runtime validator rejects malformed attempt/provenance. | Met for checked-in projection ledger. |

## Isolation and environments

Scratch root was created with `mktemp` under the approved temporary root. Candidate and merge base were extracted with `git archive` into separate directories. Tests did not run in the builder worktree. A fresh Python 3.14 virtual environment, empty `HOME`, and isolated `XDG_STATE_HOME` were used. A wheel was built from the archive and installed into the fresh environment.

A depth-1 clone at the candidate was also created. As expected, it did not contain `origin/main`; the candidate's ordinary Q22 tests passed there because they create their own repositories. The real workflow jobs all use `fetch-depth: 0`, so merge-base preparation is not expected to work at depth 1. The depth-1 failure is explicit rather than a silent pass.

Built-wheel launch checks in an empty directory and empty home:

```text
fettle --help             -> 0
python -m fettle --help   -> 0
```

The installed `fettle.mutation_test` resolved from the wheel's site-packages.

## Workflow execution map

Changed code in `fettle/mutation_test.py` is called by all five jobs in `.github/workflows/mutation-pr.yml`:

| Job | Checkout | Install/packages | Permissions and relevant environment |
|---|---|---|---|
| `admission-gate` | exact PR head; `fetch-depth: 0` | setup Python 3.12.13; uv; hash-locked `requirements-mutation.txt`; editable no-deps package | workflow `contents: read`, `actions: read`; `GH_TOKEN`; full suite has `FETTLE_REQUIRE_MUTATION_TOOLS=1`, workspace `PYTHONPATH` |
| `changed-prepare` | exact PR head; depth 0 | Python 3.12.13; uv; editable no-deps package | base/head/PR env; read-only token for action-run/artifact lookup |
| `changed-shard-first` | exact PR head; depth 0 | Python 3.12.13; uv; locked mutation tools; editable no-deps package | head SHA and shard count; artifact read/write through pinned actions; max 20, 360-minute job |
| `changed-shard-second` | exact PR head; depth 0 | same as first wave | waits for first wave; same permissions/env; max 20, 360-minute job |
| `aggregate` | exact PR head; depth 0 | Python 3.12.13; uv; editable no-deps package | base/head/PR/shard/admission env; artifact downloads and final upload |

The two shard waves have equal steps. The second wave depends on completion of the first and uses indexes `>=256`. Aggregate depends on both. Candidate own-PR preparation from a full clone predicted **273 shards: 256 first-wave and 17 second-wave**, files `fettle/__init__.py`, `fettle/config.py`, `fettle/mutation_baseline.py`, `fettle/quality_scan.py`, and `fettle/result.py`; mutation tooling files remain advisory-excluded.

The exact hosted Ubuntu runtime was not available locally. Workflow scripts and targeted code were executed with the fresh environment; pinned requirements installed successfully from the wheel environment. This is not a substitute for a hosted run and is recorded as an evidence gap.

## B-1 incident replay and deliberate breakages

Targeted archived-candidate execution passed 49 Q22/B-1 tests. The exercised cases included truly empty, multiline empty, all timeout, all suspicious, all untested, skipped-only, aggregate empty plus all-timeout, scope/projection ledger validation, definition selection, test-change behavior, and history replay tests whose objects were available.

Four independent scratch-copy breakages were made; no repository files were changed:

1. **Zero-total classification:** changed `outcome_count == 0` to `outcome_count == -1`. `test_zero_mutant_line_shard_is_not_applicable_for_score` failed (`completed` vs `not_applicable`).
2. **Scoreless nonempty classification:** classified every line-range scoreless result as empty. All timeout, suspicious, untested and skipped parameter cases failed (`not_applicable` vs `completed`).
3. **Aggregate empty+timeout:** changed aggregate emptiness to `score is None` alone. `test_advisory_aggregate_keeps_all_timeout_range_distinct_from_empty_range` failed (`not_applicable` vs `completed`).
4. **Projection provenance integrity:** incremented one checked-in module `line_count`. `test_checked_in_projection_ledger_line_counts_match_retained_manifest_ranges` failed (`61 != 60`).

These checks can fail and therefore count as evidence for B-1 and ledger integrity. They do not cure Finding 1 or the missing five-PR replay.

## Assertion inventory

No test function was deleted outright, but three existing tests were renamed and their assertions changed:

| Old test/assertion | New test/assertion | Task-bound assessment |
|---|---|---|
| `test_zero_mutant_line_shard_is_completed_for_aggregate_coverage`: status `completed`, score `None`, passed true | `test_zero_mutant_line_shard_is_not_applicable_for_score`: status `not_applicable`, message `No mutants in range`, score `None`, passed true | Task-bound to returned B-1. Deliberate breakage proves it can fail. |
| `test_synthetic_code_change_shard_count_is_unchanged_by_version_classifier`: `len(paths) == 3` | `test_synthetic_code_change_job_count_uses_selected_line_budget`: `len(paths) == 255` plus per-manifest line budget | Task-bound topology change, but not a mutant-count assertion. |
| `test_real_code_change_shard_count_is_unchanged_by_version_classifier`: `len(paths) == 3` | `test_real_code_change_job_count_uses_selected_line_budget`: still `len(paths) == 3`, plus line-budget bound | Strengthened and task-bound. |

Explicit workflow assertion changes:

- Old single-matrix checks (`matrix`, one `changed-shard`, aggregate dependency) became exact two-wave assertions for `matrix_first`, `matrix_second`, both job dependencies, equal steps, second-wave `always()` guard, and aggregate dependency on both. These are task-bound and stronger structurally.
- Artifact path occurrence assertion changed from 3 to 6 because both waves repeat the three upload attempts. Task-bound.
- Both shard-count tests are listed above. The synthetic expected count changed materially from 3 to 255; the real-history count remained 3 while adding the selected-line limit.

No removed assertion was accepted as proof of the five-PR mutant-count requirement. New test-only no-scope assertions are task-conflicting, as Finding 1 explains.

## Eight recurring defect classes

| Class | Applicability and executed evidence |
|---|---|
| Shallow history | Applicable. Depth-1 clone lacked merge-base history; Q22 synthetic tests passed because self-contained. Real workflow uses depth 0 in every job. Preparation against missing `origin/main` failed explicitly. |
| Locally installed but absent workflow tools | Applicable. Every shard/admission job installs locked mutation requirements; prepare/aggregate install only the package. Fresh wheel environment installed declared dependencies. Exact Ubuntu jobs were not available, so hosted parity remains unverified. |
| Gate-inherited environment | Applicable. Admission full suite uses `FETTLE_REQUIRE_MUTATION_TOOLS=1` and workspace `PYTHONPATH`; shard jobs do not inherit it and install tools directly. Targeted tests passed under empty home/state. No hidden home state was required. |
| Rehearsal parity | Applicable. Workflow map and exact commands were inspected; the fresh archive and wheel were exercised. Hosted action/artifact/API behavior was not reproduced, so no parity claim is made. |
| Version/docs-only full mutation trigger | Applicable unchanged behavior. Q19/version history tests were included in the archived suite; candidate own PR selected production files and excluded mutation tooling. No docs-only hosted dispatch was run. |
| Deleted-test claim | Applicable. AST inventory found no outright deleted test functions; three renames are inventoried above. Finding 1 concerns changed/added tests being incorrectly ignored, not a deleted-test claim. |
| Narrowing unsafe for import/shared state | Applicable and failed. Existing import-only and shared `conftest.py` changes intentionally produce zero scope. This is the concrete acceptance violation in Finding 1. |
| Publish-capable job executing package/third-party code | Not applicable to this workflow's permissions. It has only `contents: read` and `actions: read`; no package publish, release, OIDC, or contents-write permission. It does execute locked third-party tools and pinned actions, but cannot publish a package. |

## Commands and outputs

Commands are shown in normalized form; `$S` is the scratch directory and `$V` its fresh virtual environment.

```text
git status --short --branch; git rev-parse HEAD; git rev-parse main
# candidate clean at 120b709; configured local main was stale, so authoritative files were read from merge base/origin lineage

git show 08f61c1...:<required review file>   # all required files, in requested order
git diff --stat/--name-status/--full 08f61c1... 120b709...

git archive 120b709... | tar -x -C $S/candidate
git archive 08f61c1... | tar -x -C $S/base
python3 -m venv $V
$V/bin/pip install build pytest pytest-xdist
$V/bin/python -m build --wheel $S/candidate --outdir $S/dist
$V/bin/pip install $S/dist/*.whl
# wheel build/install succeeded

HOME=$S/home XDG_STATE_HOME=$S/state PYTHONPATH=$S/candidate \
  $V/bin/pytest -q tests/test_mutation_test.py tests/test_ci.py tests/test_real_history_replay.py
# 618 passed, 6 skipped, 38 failed. Two archive-without-.git failures and the remainder were unrelated CI shell tests whose helper overwrote PATH and could not find `python` on macOS. These failures are not counted as candidate regressions or passes.

PATH=$V/bin:/usr/bin:/bin:/usr/sbin:/sbin HOME=$S/home XDG_STATE_HOME=$S/state \
PYTHONPATH=$S/shallow $V/bin/pytest <targeted Q22/B-1/history selectors>
# 49 passed, 613 deselected

# Direct test-only mapped import reproduction
write_changed_partition_manifests(...)
# {'paths': [], 'changed': [], 'scope_exists': False}

# Four scratch-copy breakage pytest commands
# zero-total: 1 failed; scoreless nonempty: 4 failed;
# aggregate empty+timeout: 1 failed; ledger line_count: 1 failed

$V/bin/fettle --help
$V/bin/python -m fettle --help
# both exit 0 from an empty project/home

git clone --no-local <candidate> $S/full
git -C $S/full checkout --detach 120b709...
$V/bin/python -m fettle.mutation_test --root $S/full --base 08f61c1... \
  --prepare-changed-manifests $S/own-pr --json
# completed; 273 shards; first wave 256, second wave 17

git cat-file -e <each Q18 head>^{commit}
# four available; b1c6cd8... missing

# Available-history diagnostic preparations at each head
# outputs recorded in Finding 2; no generated-mutant count was produced
```

## How checks could pass without the property

- The candidate suite can pass while violating the mapped-test acceptance line because its new tests assert empty scope for import-only, added, malformed, and shared-support test changes.
- Definition-range unit tests can pass while a real PR is omitted if the changed-test classifier prevents manifest creation before definition analysis.
- Preparation shard counts can pass without proving mutant counts; selected lines and generated mutants are not equivalent.
- A ledger derivation fixture can pass while source artifacts are unavailable externally; the deliberate edit proves internal consistency detection, not independent retrieval of every historical artifact.
- Two-wave YAML assertions can pass while hosted artifact or API behavior fails; no hosted run was performed in this review.
- Console and `python -m` smoke tests prove packaging/entry points, not mutation workflow correctness.

## Evidence gaps and things not verified

- The fifth Q18 historical commit and actual merge-base refs were unavailable; the real five-PR mutant-count replay was not completed.
- No full mutation run was spent; held-out full mutation verification is intentionally not an iteration tool and acceptance already failed earlier.
- Exact GitHub-hosted Ubuntu action, artifact, token, and API behavior was not executed locally.
- A scheduled Q22b catch-up run was out of Q22a scope.
- The reviewer did not independently retrieve the checked-in ledger's external run artifacts; checked-in provenance consistency and tamper detection were executed.
- The author is not the independent verifier; this record reports only this review's execution.

## Final record validation

```text
git diff --cached --check
# passed after removing three Markdown trailing-space line breaks

FETTLE_STATE_DIR=<fresh> fettle scan docs/reviews/2026-12-18/q22a-internal-review.md
# exit 2: this installed Fettle version has no `scan` subcommand

git commit -m "docs(review): return Q22a internal review"
# repository hooks: scrub audit passed; fettle check passed; consistency passed; completion evidence passed
```
