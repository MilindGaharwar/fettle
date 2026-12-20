# Q22a internal review — candidate `3a8303c`

## Verdict

**RETURN.** I found no executable selector, evidence-binding, B-1, or workflow
defect in the checks below. The candidate nevertheless ships a contradictory
behavior contract for added and shared-support tests. That contract must be
made unambiguous before the candidate is approved.

This review applies to candidate commit
`3a8303c8d937b17ec101b7669703fa70a74bf405`, exact candidate tree
`3c599d8480002d33e50976ae210e0a96b14061ea`, based on `origin/main`
`08f61c1a5f2aa1687188fcc6be5ad272993d1319`. The later commit that adds this
review record is not the reviewed candidate and has a different tree.

## Entry checks

- `git merge-base --is-ancestor origin/main HEAD` exited zero.
- `git log -1 --format='%H %T'` returned the candidate commit and tree above.
- `pyproject.toml` declares version `1.15.0`.
- The working tree was clean before this review record was added.
- The candidate changes 16 files: 38,446 insertions and 135 deletions. No test
  file is deleted. I inspected the complete production and workflow diff and
  the edited/deleted assertion inventory rather than accepting prior reviews
  as evidence.

## Independent evidence

### Isolated suites and differential behavior

I made independent `git archive` copies of main and the candidate, initialized
them as local repositories, and ran with separate empty `HOME` and
`FETTLE_STATE_DIR` directories. With the existing virtual environment placed
explicitly on `PATH`:

- candidate focused suite:
  `pytest tests/test_mutation_test.py tests/test_ci.py tests/test_real_history_replay.py -q`
  — `685 passed, 7 skipped` in the archive copy; the source checkout, which has
  all historical objects, produced `689 passed, 3 skipped`;
- main focused suite under the same archive harness — `589 passed, 6 skipped`;
- Q22 selector/B-1 focus — `94 passed`;
- PR workflow focus — `21 passed, 2 skipped`;
- missing, malformed, stale, and conflicting scope focus — `26 passed`;
- add/copy/rename, changed-test, mapping-configuration, and shared-test focus —
  `10 passed`.

An initial broad run without the virtual environment on `PATH` had 36
`tests/test_ci.py` failures because isolated shell scripts could not resolve
`python`. Repeating with the interpreter directory on `PATH` passed. I do not
count the first run as a candidate failure.

I also compared a corpus of synthetic prepare inputs on main and candidate.
The candidate deliberately changes the observable decisions as follows:

| Input | Main | Candidate | Accounted reason |
|---|---|---|---|
| one function replacement | rejects the tiny fixture because configured shard count exceeds range count | one two-line `changed_definitions` job | Q22 selected-line packing |
| deletion in a surviving function | same main rejection | conservative two-line selected result for the fixture's replacement hunk | paired surviving definition |
| test import changes from `src.a` to `src.b` | zero scope | both files, four lines, `mapped_test_whole_file` | base/head changed-test union |
| `src.b` and its mapped test are added | same main rejection | only `src.b`, two lines, `mapped_test_whole_file` | head-side changed-test mapping |

No unrequested narrowing or unrelated changed output appeared in this corpus.

### Five-PR replay record

I validated the checked-in portable replay independently. The record binds all
ten historical commits to their trees and records these prepare/generation
results:

| PR | Files | Selected lines | Jobs | Generated/canonical | Collisions |
|---:|---:|---:|---:|---:|---:|
| 94 | 204 | 47,324 | 256 | 44,597 / 44,597 | 0 |
| 91 | 5 | 1,797 | 273 | 1,933 / 1,933 | 0 |
| 88 | 0 | 0 | 0 | 0 / 0 | 0 |
| 86 | 202 | 46,680 | 256 | 44,025 / 44,025 | 0 |
| 85 | 11 | 5,124 | 90 | 5,336 / 5,336 | 0 |

`tests/test_real_history_replay.py` passed where the objects were available.
The fixture SHA-256 was
`0cd9ee2e22352467f153b5506e14d903b9ae765b454b0b49852d6783c4494d80`.
For the two bounded fresh generations whose canonical fingerprint lists are
retained, I recomputed the list digests and they matched. The larger retained
corpora are aggregate-bound rather than embedding tens of thousands of
fingerprints.

I used fixture validation, prepare/preflight paths, and narrow replay only. I
did not spend a new full held-out mutation run; the task did not require or
authorize that cost.

### B-1 and fallible tests

Direct B-1 execution passed five cases. A selected range with all six terminal
counters zero returns exact `No mutants in range`, `not_applicable`, and
`score: null`. Ranges containing only `timeout`, `suspicious`, `untested`, or
`skipped` remain `completed`, retain count 4, have no empty-range message, keep
`score: null`, and retain their policy reasons. The skipped-only case remains a
non-pass.

I made three deliberate changes only in scratch copies and proved that the
evidence can fail:

1. Corrupting one retained canonical fingerprint failed the replay digest test.
2. Treating every selected scoreless range as empty failed the undecided-mutant
   regression (`not_applicable` versus required `completed`).
3. Raising first-wave `max-parallel` from 20 to 21 failed the parsed workflow
   topology test.

### Workflow, portability, and quality

- `actionlint .github/workflows/mutation-pr.yml`, Ruff on all changed Python
  files, `git diff --check`, JSON/YAML parsing, and strict
  `fettle completion validate` passed.
- Every changed PR job checks out full history (`fetch-depth: 0`) and pins
  Python `3.12.13`. Both waves retain `max-parallel: 20` and
  `timeout-minutes: 360`; wave two is sequentially reachable through
  `always()`, and aggregation depends on both waves.
- Workflow permissions remain only `contents: read` and `actions: read`.
  Actions are commit-pinned. No environment, secret, write permission, or
  publish-capable job was introduced.
- Scope records are digest-bound to immutable revisions, source/diff/policy,
  ordered manifests, and normalized ranges. Execution, reuse, projection, and
  aggregation reject missing, malformed, stale, incomplete, overlapping,
  out-of-bounds, or mismatched Q22 evidence.
- Add classification uses a whole-tree, copy-aware raw Git diff. Exact and
  edited copies, cross-directory copies, renames, malformed records, dirty
  worktrees, replacement objects, command failures, and non-regular modes are
  covered by conservative regressions.
- A Python 3.12 wheel built from the candidate archive and installed without
  dependencies in a fresh virtual environment. From an empty directory and
  empty home, both `fettle --help` and `python -m fettle --help` exited zero;
  `fettle.mutation_test` resolved from wheel `site-packages`.
- Changed shipped code and workflow contain no account, region, home path,
  private service, or tool-specific installer identity. The change adds no
  runtime read or write outside the repository beyond existing home/state and
  installed-tool behavior. Upgrade handling for user files is therefore not
  applicable.
- `fettle check --all` reports three pre-existing debug-print warnings in
  unchanged `fettle/post_edit.py` and `fettle/quality_gate.py`. The boundary
  scan reports 13 pre-existing synthetic secret/path fixtures. Targeted quality
  checks of changed `fettle/mutation_test.py` and the workflow pass. There is no
  baseline file, so `--baseline` cannot classify those repository-wide
  findings automatically.
- `kgraph impact fettle/mutation_test.py` returned only the changed file, but
  the index declared itself stale; I did not treat that output as proof.

## Changed assertions and deletions

No test file or test function was deleted. The existing assertions that were
removed or changed fall into the task-bound groups documented by the author:
one-wave workflow strings became parsed two-wave graph assertions; fixed full
shard counts became selected-line job counts; advisory aggregation now requires
scope identity; zero-outcome line shards changed from generic completion to
explicit not-applicability; and the retained real-history assertion changed
from narrow production-only scope to the required changed-test mapping union.
New regressions cover the inverse and failure paths. I found no assertion
weakened merely to obtain a pass.

## Not verified

- Hosted Ubuntu scheduling, GitHub artifact transfer/readback, protected check
  publication, and actual two-wave runner availability.
- A new full held-out mutation generation or terminal killed/survived replay.
- Q22b scheduled-main catch-up, which is outside this Q22a candidate.
- Independent second-reader execution: the review harness rejected a requested
  preliminary subreview because this session was already at its subagent depth
  limit. This author review is therefore not an independent verifier of itself.

## Findings

1. **The normative UX behavior table contradicts both the delivery contract and executable behavior for changed tests.** `docs/q22-function-scoped-mutation.ux-spec.md:112-113` says “Purely added tests never widen” and says changed shared test support causes “No PR widening” with deferral to the run on `main`. The work queue at `docs/engagement/work-queue.md:144-148`, UAT scenarios in the same UX spec at lines 198-217, implementation, and passing regressions instead require head-mapped whole-file scope for added tests and whole configured PR scope for uncertain shared support. This is not harmless historical commentary: it is in the candidate's normative behavior table and gives future implementers and reviewers opposite acceptance rules. Reconcile those two rows with the work queue and UAT before approval.
