# M7 independent internal review

Date: 2026-12-20
Initially reviewed commit: `e38522d5ef8d617ff53c26d8b3c407f90c481348`
Initially reviewed tree: `4b8b5f7dec2ebadb847877509dfaf60caba1a7f1`
Final verdict after re-review: **PASS — the returned finding is resolved.**

I did not build or advise on M7. I read `AGENTS.md`, `docs/operating-model.md`,
`docs/reviewer-brief.md`, `docs/review-playbook.md`, `docs/behavior-map.md`,
`docs/mutation-quality-playbook.md`, the complete diff against `origin/main`,
and the complete changed test section before deciding.

## Identity and baseline

```text
$ git merge-base --is-ancestor origin/main HEAD; echo $?
0
$ python3 -c '... read project.version from pyproject.toml ...'
1.15.0
$ git show -s --format='%H %T %s' HEAD
e38522d5ef8d617ff53c26d8b3c407f90c481348 4b8b5f7dec2ebadb847877509dfaf60caba1a7f1 docs: record M7 author evidence
```

## Finding

### 1. Blocking — projection accepts overlapping current manifests

`evaluate_advisory_projection` rejects overlaps among ranges inside one manifest,
but does not reject the same file/range appearing in two selected manifests.
That is overlapping evidence, which `docs/mutation-quality-playbook.md` requires
to remain non-pass. It can also dispatch and charge the same current source
twice. The producer normally partitions source without overlap, but the
projection is the admission validator and must not turn malformed retained
topology into a completed passing decision.

Reproduction used two digest-valid manifests, each selecting
`fettle/config.py:1-1`, with matrix `[0, 1]` and the checked-in ledger:

```text
$ uv run --no-sync python -m fettle.mutation_test --root . \
    --advisory-projection-ledger <tmp>/ledger.json \
    --advisory-projection-manifests <tmp>/manifests \
    --advisory-projection-matrix <tmp>/matrix.json \
    --engine-budget-seconds 21300 --json
status completed
passed true
dispatch_shards [0, 1]
estimated_engine_seconds [61.367538, 61.367538]
exit=0
```

Expected: exit `2` and non-pass because selected manifest ranges overlap across
shards. Actual: completed pass. Add cross-manifest canonical range disjointness
validation and a CLI-path regression test. This is the requested
path/range overlap or duplicate-charge attack.

## Implementation and workflow audit

The changed function is `fettle/mutation_test.py::evaluate_advisory_projection`.
The only workflow caller found is `.github/workflows/mutation-pr.yml`, job
`mutation (prepare advisory scope)`, step `Enforce observed P95 engine budget`.
It runs on `ubuntu-latest`, checks out the exact pull-request head with full
history, installs Python `3.12.13` and uv, installs Fettle editable with
`--no-deps`, reads the generated current manifests, reuse matrix, and checked-in
ledger, and invokes the function with `--engine-budget-seconds 21300`.

The candidate stops selecting an estimate by historical shard index. It instead
validates all historical observations, derives the worst observed per-line rate
for each known file, projects current selected ranges, and charges the worst
complete historical shard once per unseen file. `origin/main` uses each selected
current shard index to select the historical shard observation and its nearest-rank
P95. The intended behavior change is therefore both less conservative for small
current selections and more conservative for large current selections.

Potential false-pass paths examined:

- Missing or malformed observation keys, attempts, revisions, durations,
  module totals, line counts, and canonical paths are rejected.
- Missing source observations in any historical shard are rejected.
- Duplicate source observations and duplicate modules are rejected.
- Overlap inside one manifest is rejected.
- A retained manifest whose content no longer matches its digest is rejected by
  `load_partition_manifest` before projection.
- Overlap across manifests is not rejected: finding 1.

No workflow, timeout, dependency, mutation score target, exclusion, budget, or
admission ratio changed. The budget remains `21,300s`; the ratio remains `0.85`;
the threshold remains `18,105s`; and output remains qualification-ineligible.

## Focused and differential checks

Focused projection suite:

```text
$ uv run --no-sync pytest -q tests/test_mutation_test.py \
    -k 'checked_in_projection_ledger or advisory_projection'
23 passed, 409 deselected in 0.16s
```

Independent 60-case differential varied selected known-file line counts 1–30
and budgets 100/200 against `origin/main` and the candidate, using the schema
each version requires:

```text
DIFFERENTIAL_CASES 60
outcomes {('block','pass'): 7, ('pass','pass'): 14,
          ('block','block'): 23, ('pass','block'): 16}
changed 23
```

The seven old-block/new-pass cases are selected lines 1–7 at budget 100: the
old whole-shard P95 is 120 while the new content estimates are 12–84. The 16
old-pass/new-block cases are selected lines 15–30 at budget 200: the old P95 is
120 while content estimates are 180–360. These changes match the stated
content-bound contract. The incident replay below is the decisive real corpus.

## Deliberate breakages

All breakages used temporary copies or in-memory values. No implementation,
test, or fixture file in the worktree was modified.

1. **Missing ledger field:** removed `line_count` from one module observation.

   ```text
   BREAK1_FAIL_CLOSED ValueError shard 0 target-runner module observation is malformed
   ```

2. **Cross-manifest overlap:** two digest-valid manifests selected the same
   canonical line. It unexpectedly passed as shown in finding 1.

3. **Tampered retained manifest:** changed a retained range and left a forged
   digest. The real CLI/load path failed closed.

   ```text
   status unknown
   passed false
   message Cannot evaluate advisory projection: mutation partition manifest digest does not match content
   exit=2
   ```

4. **Tampered compact derivation digest:** changed
   `derived_line_count_rows_sha256` to zeroes in a temporary fixture copy and
   recomputed all rows.

   ```text
   BREAK3_COMPACT_FIXTURE_CHECK FAIL as intended
   actual c9291372b501d6e15cd04a8d8306da79bcf319ebdb7b8b5daf24f03feb8a01fa
   retained 0000000000000000000000000000000000000000000000000000000000000000
   expected_nonzero_exit=1
   ```

## Retained public incident replay

I reused the locally cached public artifacts from GitHub run `50471061495`,
confirmed the run through `gh run view`, copied the inputs to a fresh temporary
directory, and independently invoked the candidate CLI. GitHub reports attempt
1, head `77522dcf91b6689465de37e1c1d628b64eb2d5fc`, conclusion `failure`; the
`mutation (prepare advisory scope)` job failed at `Enforce observed P95 engine
budget` and the changed-shard matrix was skipped.

Replay inputs were exactly 273 retained `partition-*.json` manifests (indexes
0–272), the retained matrix with 273 entries (0–272), and the original Q22a
ledger read with:

```text
$ git show 77522dcf91b6689465de37e1c1d628b64eb2d5fc:.github/mutation-observed-ledger.json
SHA-256 f916a1b022350935932d34c2fe982cb2dd6a2dc1da20119e77eb6dafb2dd56e6
```

Candidate replay:

```text
$ uv run --no-sync python -m fettle.mutation_test --root . \
    --advisory-projection-ledger <tmp>/ledger.json \
    --advisory-projection-manifests <tmp>/manifests \
    --advisory-projection-matrix <tmp>/matrix.json \
    --engine-budget-seconds 21300 --json
status completed passed True threshold 18105.0 dispatch 273 blockers 0 range (0, 272)
exit=0
```

The retained hosted `mutation-projection.json` is the negative control and is
unchanged historical failure:

```text
status completed
passed False
threshold 18105.0
dispatch 273
blockers [0, 14, 15, 16, 17, 18, 19, 20]
```

This proves the candidate changes the prepare decision on the retained incident.
It does not prove that the 273 hosted shard jobs or aggregation would succeed.

## Compact derivation fixture audit

The 54-line compact fixture has three provenance records:

```text
39946934259 attempt 1 4a8ebaad8806f8cf8efc755b657d530a6edc414e
40050518426 attempt 1 e1b15462683644675d121dbb412b6a00ca93b2ee
40146257143 attempt 2 9791109626b7c2009f5d333cb23c33234f3ffb54
```

It retains three artifact ZIP digests and manifest-set digests
`ab9af7…`, `d01291…`, and `d01291…`. I recovered the prior raw fixture from
commit `af3ffb2`: 671,364 bytes, 26,862 lines, SHA-256
`5641422467fb3861f01eb7602c0ec29e273af206b2459c22462a2bcca03666a0`,
matching the compact record.

Independent reconstruction from the checked-in ledger produced exactly 2,196
canonical rows and digest
`c9291372b501d6e15cd04a8d8306da79bcf319ebdb7b8b5daf24f03feb8a01fa`.
The first/middle/last representatives matched:

```text
39946934259 / shard 0   / fettle/config.py      / 60
40050518426 / shard 126 / fettle/quality_scan.py / 2
40146257143 / shard 255 / fettle/uat/session.py  / 2
```

The compact fixture loses direct reconstruction of every source manifest range;
that was an explicit compaction tradeoff. It retains the raw-fixture digest,
complete manifest-set identities, every derived ledger row via count/digest,
and representative samples. I found no lost claim material to the checked-in
ledger derivation, although source artifact availability is still required to
re-audit every original range.

## Existing test assertion audit

No existing test was deleted. Three existing tests were edited/renamed:

1. `test_advisory_projection_admits_only_selected_shards_with_target_runner_p95`
   became `test_advisory_projection_admits_only_selected_manifest_content`.
   The old projection assertion expected historical `module`,
   `p95_engine_seconds`, `seconds_per_mutant`, `source_run_id`, and
   `observation_count`. The new assertion expects the current shard's
   content-bound estimate and file/rate details. Pass, dispatch, threshold, and
   qualification assertions remain. Reason: the task deliberately changes the
   result mechanism and schema from shard-P95 to current content.
2. `test_advisory_projection_blocks_above_85_percent_and_names_bottleneck`
   became `test_advisory_projection_blocks_known_file_content_above_85_percent`.
   The old blocker assertion expected historical bottleneck/P95 fields. The new
   assertion expects a 60-line known-file estimate of 180 seconds and its rate
   source. The non-pass assertion remains. Reason: same deliberate projection
   schema change.
3. `test_advisory_projection_admits_exactly_at_85_percent` changed
   `p95_engine_seconds == 170.0` to
   `estimated_engine_seconds == 170.0`, and sets a 30-line range so the content
   estimate reaches the boundary. The exact threshold and pass assertions
   remain. Reason: preserve the unchanged inclusive 85% boundary under the new
   mechanism.

The helper fixture also adds source attempts and line counts and reconciles
module totals. I found no threshold, timeout, budget, exclusion, or workflow
relaxation and no assertion weakened merely to obtain a pass.

## Static and repository checks

```text
$ git diff --check origin/main...HEAD
(no output; exit 0)
$ uv run --no-sync ruff check fettle/mutation_test.py tests/test_mutation_test.py
All checks passed!
$ uv run --no-sync semgrep --config auto fettle/mutation_test.py tests/test_mutation_test.py
1 pre-existing blocking finding at tests/test_mutation_test.py:126 (globals());
not in this diff
$ uv run --no-sync python -m fettle.quality_scan --root . --json
status violation; errors 0, warnings 3, info 0; three pre-existing debug-print warnings
```

`kgraph impact fettle/mutation_test.py` returned only the changed file and warned
that its index was stale, so it was not relied upon. After review, the only
worktree change is this requested review record.

## Not verified

- Hosted execution of this candidate tree.
- Completion of 273 hosted changed-shard jobs and exact-head aggregation.
- A full repository test suite, clean-home wheel run, or both launch modes; M7's
  changed surface is an internal workflow CLI path, and the focused suite plus
  exact retained replay were run instead.
- Independent retrieval and byte verification of all three old provenance ZIPs;
  the raw derivation fixture preserved in branch history and its recorded
  digests were audited.
- `fettle completion validate`; no milestone-completion claim is made, and the
  candidate is returned on finding 1.

## Re-review — 2026-12-20

Re-reviewed commit: `0978d18328ef460a3b2f099b372dde53fe677dc6`
Re-reviewed tree: `04a78ab1cabf3db8ba1891b6dfb5f9c2b65ca821`

I remained independent and did not author the repair. The original returned
finding above is preserved as the record of the first review.

### Exact identity and clean starting state

```text
$ git rev-parse HEAD HEAD^{tree}
0978d18328ef460a3b2f099b372dde53fe677dc6
04a78ab1cabf3db8ba1891b6dfb5f9c2b65ca821
$ git status --short
(no output)
$ git merge-base --is-ancestor e38522d5ef8d617ff53c26d8b3c407f90c481348 HEAD; echo $?
0
```

The implementation tree was clean before review. The final uncommitted change
is only this requested review update.

### Repair diff and interval reasoning

```text
$ git diff --name-status e38522d5ef8d617ff53c26d8b3c407f90c481348..HEAD
A docs/reviews/2026-12-20/m7-internal-review.md
M fettle/mutation_test.py
M tests/test_mutation_test.py
```

The implementation adds one global map from canonical file path to every
inclusive `(start, end)` interval in all current manifests. It sorts each
file's intervals and rejects when `current.start <= previous.end`. This is the
correct inclusive-overlap predicate: equal boundaries and containment reject,
while `current.start == previous.end + 1` remains valid. Canonical path
validation still occurs before intervals enter the global map, so aliases
cannot split one physical path into separate keys.

Validation intentionally covers the complete current manifest topology, not
only dispatched indexes. That matches the existing requirement that current
manifests be complete and ordered and prevents malformed retained topology from
becoming a passing admission decision.

No workflow, configuration, dependency, timeout, budget, threshold, exclusion,
or score file changed between the returned and repaired commits. The function's
budget calculation and result semantics are untouched.

### Returned overlap reproduction through the CLI

I re-used the prior two-manifest reproduction with valid manifest digests. Both
manifests selected `fettle/config.py:1-1`; the matrix selected both.

```text
$ uv run --no-sync python -m fettle.mutation_test --root . \
    --advisory-projection-ledger <tmp>/ledger.json \
    --advisory-projection-manifests <tmp>/manifests \
    --advisory-projection-matrix <tmp>/matrix.json \
    --engine-budget-seconds 21300 --json
{
  "status": "unknown",
  "message": "Cannot evaluate advisory projection: advisory projection ranges overlap across manifests",
  "score": null,
  "passed": false
}
exit=2
```

Finding 1 is resolved through the actual CLI/load path. The new regression test
also invokes `main()`, asserts exit 2, asserts `passed` is false, and checks the
cross-manifest-overlap message.

### Adjacent disjoint boundary

I independently built two digest-valid manifests for the same canonical file,
with inclusive ranges `[1,1]` and `[2,2]`, and selected both through the CLI.

```text
$ uv run --no-sync python -m fettle.mutation_test --root . \
    --advisory-projection-ledger <tmp>/ledger.json \
    --advisory-projection-manifests <tmp>/manifests \
    --advisory-projection-matrix <tmp>/matrix.json \
    --engine-budget-seconds 21300 --json
ADJACENT status completed passed True dispatch [0, 1]
threshold 18105.0 estimates [61.367538, 61.367538]
exit=0
```

The validator therefore rejects overlap without rejecting adjacent disjoint
ranges.

### Exact retained 273-manifest replay

I copied the retained public run `50471061495` inputs into a fresh temporary
directory and again used all 273 manifests, the exact retained 273-entry matrix,
the original ledger from Q22a commit
`77522dcf91b6689465de37e1c1d628b64eb2d5fc`, and budget 21,300.

```text
$ uv run --no-sync python -m fettle.mutation_test --root . \
    --advisory-projection-ledger <tmp>/ledger.json \
    --advisory-projection-manifests <tmp>/manifests \
    --advisory-projection-matrix <tmp>/matrix.json \
    --engine-budget-seconds 21300 --json
status completed
passed True
budget 21300
ratio 0.85
threshold 18105.0
dispatch 273
blockers 0
range (0, 272)
exit=0
```

This confirms that legitimate distinct current topology remains accepted. The
retained hosted control remains the historical failure recorded above; the
repair does not reinterpret it.

### Focused suite

```text
$ uv run --no-sync pytest -q tests/test_mutation_test.py \
    -k 'checked_in_projection_ledger or advisory_projection'
24 passed, 409 deselected in 0.17s
$ uv run --no-sync ruff check fettle/mutation_test.py tests/test_mutation_test.py
All checks passed!
```

### Existing positive fixture edits

Two existing positive tests changed only their input topology; their assertions
were not changed.

1. `test_advisory_projection_follows_manifest_content_not_stale_shard_index`
   - Old: after manifest 0 was changed to `fettle/b.py:1-10`, manifest 1 still
     selected `fettle/b.py:1-1`, creating an accidental cross-manifest overlap.
   - New: manifest 1 selects `fettle/b.py:11-11`.
   - Reason: preserve the test's intended stale-index/content projection while
     making its complete manifest topology valid. The candidate still must
     project manifest 0 as 10 selected lines and 40.333333 seconds.
2. `test_advisory_projection_accepts_current_topology_distinct_from_ledger`
   - Old: three current manifests cloned the same `fettle/a.py:1-1` range,
     creating three-way overlap.
   - New: shard indexes 0, 1, and 2 select one line each at 1, 2, and 3.
   - Reason: preserve the positive contract—current topology may differ from
     the historical ledger—without relying on malformed overlapping current
     topology. Assertions remain `passed is True` and dispatch `[2]`.

These edits strengthen fixture validity and do not weaken an assertion to make
the repair pass.

### Semantics and final checks

The repair changes only cross-manifest interval rejection. It leaves the fixed
21,300-second budget, 0.85 ratio, inclusive 18,105-second threshold, timeout
behavior, workflow caller/environment, qualification ineligibility, and unseen
file fallback unchanged.

`git diff --check e38522d..HEAD` initially reported three trailing-space lines
in this review document inherited from the first review record. I removed only
those Markdown hard-break spaces while making this required review update. The
final check is clean:

```text
$ git diff --check
(no output; exit 0)
```

No blocker remains. The prior finding is closed by executable CLI evidence,
the adjacency boundary remains allowed, and the retained incident topology
remains a pass with unchanged budget semantics.

INTERNAL PASS 04a78ab1cabf3db8ba1891b6dfb5f9c2b65ca821
