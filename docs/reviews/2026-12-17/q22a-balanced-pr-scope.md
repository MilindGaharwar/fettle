# Q22a balanced pull-request scope evidence

Date: 2026-12-17
Candidate commit and tree: recorded after the final evidence-only update below.

## Acceptance contract

> replaying the five pull requests gives fewer or equal mutants than main on
> every one whose tests were not modified, and the table in C6 is reproduced
> by the reviewer

Q22a prepares one job for every non-empty selected source range, packing ranges
per file up to that file's configured `chunk_lines` or `default_chunk_lines`.
It does not enumerate mutants during prepare. The existing 256-shard topology
remains reserved for rule e and full runs. A zero-mutant worker is operationally
successful and scoreless: `status: not_applicable`, `score: null`, and
`No mutants in range`. That classification requires the sum of `killed`,
`survived`, `timeout`, `suspicious`, `untested`, and `skipped` to be zero. A
scoreless result with any mutant outcome remains `completed` and retains its
counts and policy reasons.

## Applied rules

The C6 labels are deterministic and may be combined within one pull request:

- **a — changed definitions:** complete changed function/class ranges plus
  exact changed module-level lines.
- **b — changed tests:** whole-file scope for the union of production files
  mapped by each changed test's base and head imports or explicit mapping.
- **c — conservative source fallback:** whole-file scope for only an affected
  production file when source correspondence is unsafe or ambiguous.
- **d — uncertain test mapping:** malformed, shared-support, or unmapped test
  evidence fails closed to the whole configured scope; it is never deferred.
- **e — whole configured fallback:** today's configured PR scope and existing
  256-shard writer for a mutation mapping configuration change or another
  scope-wide trigger.

## Superseded C6 replay

> **Returned evidence:** the 2026-12-18 internal review proved that this table
> omitted mapped scope for several kinds of changed test file. Its prepare
> topologies and candidate mutant totals describe the rejected selector and are
> not acceptance evidence for the repaired tree. The replacement replay is
> recorded below after the repair is frozen.

`Main mutants` are the retained aggregate terminal-outcome counts in
[`mutation-run-cost.md`](../2026-12-11/mutation-run-cost.md). Candidate mutant counts were
generated sequentially from the exact selected per-file range unions with
Python 3.12 and `mutmut==2.5.1`; no project tests ran. Prepare was rerun after
the final restack. Times are measurements, not acceptance thresholds.

| PR | Tests modified | Main files | Main range lines | Main jobs | Main mutants | Q22a files | Q22a range lines | Q22a jobs | Q22a mutants | Applied rules | Prepare |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| #94 | No | 5 | 4,975 | 256 | 44,597 | 5 | 2,210 | 39 | 2,708 | a + c | 1.208 s |
| #91 | Yes | 0 | 0 | 0 | 0 | 3 | 646 | 252 | 575 | b | 0.831 s |
| #88 | No | 1 | 22 | 256 | 44,025 | 0 | 0 | 0 | 0 | existing Q19 zero scope | 0.163 s |
| #86 | Yes | 10 | 5,964 | 256 | 44,025 | 21 | 8,568 | 196 | 8,800 | a + b + c | 2.196 s |
| #85 | No | 2 | 440 | 256 | 43,294 | 2 | 383 | 7 | 296 | a + c | 0.504 s |

The required inequality holds for every replay whose tests were unchanged:
#94 `2,708 <= 44,597`, #88 `0 <= 44,025`, and #85 `296 <= 43,294`.
#91 and #86 changed tests, so the inequality is not claimed for them. Their
wider mapped-test scopes remain visible rather than being counted as a saving.
No replay applied rules d or e; their behavior is covered by fixtures rather
than inferred from this corpus.

## Reviewer reproduction

Use a checkout that contains all ten historical base/head objects. Run these
commands from the Q22a candidate checkout so Python imports the candidate
module; pass the historical checkout only through `--root`:

```bash
candidate="$PWD"
history=/path/to/history-checkout
out=/path/to/empty-output

git -C "$history" checkout --detach 34d920fd86ac854b541b1d62317747ab2e02b70c
uv run --no-sync python -m fettle.mutation_test \
  --root "$history" --base 70c7abaf9a63b08fdad1575af7b737fb87f7d107 \
  --prepare-changed-manifests "$out/pr-94" --json
```

Repeat with:

Use each retained 40-character head and base literal exactly as shown. Git
abbreviations are not interchangeable here because the supplied base literal is
bound into the canonical scope identity.

| PR | Head | Base |
|---|---|---|
| #91 | `0201405e5b509b7943753874d531d1bf6cd266a8` | `df5b335dc8c0171ff2fa5cfeb6121724772c106f` |
| #88 | `b1c6cd80e4d7b8347cbaf26d7114bdebe26f85a7` | `858c0bc6aeb5aeaa96bf8a87eb4cd8c69a94e869` |
| #86 | `aede7f069ee7a5190bb5ce1746296e86f976ea9f` | `ffdecdfbb67760156a6b6eb83df6ff5e5fff6480` |
| #85 | `99583cfcc8ef63508490860f6a2c2fadf4d3980c` | `f16a99ea9e74717d8af0ec777f06e3380283b903` |

For each output directory, reproduce files, selected lines, jobs, modes, and
fallbacks from `partition-*.json` and `mutation-pr-scope.json`:

```bash
uv run --no-sync python - "$out/pr-94" <<'PY'
import json, sys
from pathlib import Path

root = Path(sys.argv[1])
manifests = [json.loads(path.read_text()) for path in sorted(root.glob("partition-*.json"))]
scope_path = root / "mutation-pr-scope.json"
scope = json.loads(scope_path.read_text()) if scope_path.exists() else {"files": []}
print({
    "files": sorted({file for manifest in manifests for file in manifest["files"]}),
    "range_lines": sum(
        item["end"] - item["start"] + 1
        for manifest in manifests for item in manifest["ranges"]
    ),
    "jobs": len(manifests),
    "modes": sorted({item["mode"] for item in scope["files"]}),
    "fallback_reasons": sorted({
        item["fallback_reason"] for item in scope["files"]
        if item["fallback_reason"]
    }),
})
PY
```

The generation replay must use a fresh mutmut state for each per-file selected
range union, retain the canonical mutant list, and remain bounded by the frozen
1,800-second enumeration deadline. The canonical result is the union of those
per-file lists; do not add per-job counts because a mutant can span split job
boundaries. The superseded generation totals were #94 `2,708`, #91 `575`, #88
`0`, #86 `8,800`, and #85 `296`. They must not be used for repaired-tree
acceptance.

## Repaired C6 replay

The repaired selector was replayed against the same exact base/head pairs.
The complete portable record is
[`q22a_repaired_replay_evidence.json`](../../../tests/fixtures/q22a_repaired_replay_evidence.json)
(SHA-256 `0cd9ee2e22352467f153b5506e14d903b9ae765b454b0b49852d6783c4494d80`).
It retains exact commit and tree identities, scope digests, topology, runtime
lock, canonical fingerprint sets for fresh generations, and provider provenance
where repaired scope is the full configured corpus.

| PR | Tests modified | Repaired files | Range lines | Jobs | Canonical mutants | Evidence path |
|---|---|---:|---:|---:|---:|---|
| #94 | Yes, including shared support | 204 | 47,324 | 256 | 44,597 | `changed_test_mapping_uncertain`; retained full configured corpus from run `48684504448`, attempt 1 |
| #91 | Yes | 5 | 1,797 | 273 | 1,933 | fresh Python 3.12.13 / mutmut 2.5.1 canonical generation, 223.146 s |
| #88 | No | 0 | 0 | 0 | 0 | exact successful zero scope |
| #86 | Yes, including shared support | 202 | 46,680 | 256 | 44,025 | `changed_test_mapping_uncertain`; retained full configured corpus from run `47984436362`, attempt 2 |
| #85 | Yes | 11 | 5,124 | 90 | 5,336 | fresh complete Python 3.12.13 / mutmut 2.5.1 canonical generation, 1,447.401 s |

Only #88 has no changed tests under the repaired classification, and its
required inequality is `0 <= 44,025`. The other four rows keep or conservatively
widen changed-test scope and therefore make no savings claim. #91 generated and
canonicalized 1,933 mutants with no collision. #85 freshly generated and
canonicalized 5,336 mutants across all eleven selected modules with no
collision. Each module started from an empty native cache; the complete replay
finished within the frozen 1,800-second head deadline. Earlier timed-out and
partial #85 attempts remain non-passes and contribute no count or fingerprint
to the portable acceptance record.

The fixture validator recalculates each fingerprint-list digest and rejects a
single corrupted fingerprint. The requirements lock SHA-256 for both fresh
generations is
`c00bd24f7b87c160202ad3b3b2f14f7521ea4e88582d032a7805a584f69e9d46`.

## Repair verification

- Focused mutation, workflow, documentation, and history suites after the
  copy-safe added-file repair: `696 passed, 3 skipped`.
- Full repository suite with required historical objects: `5,850 passed, 23
  skipped`. The same result was reproduced with an empty `HOME`, isolated state,
  and explicit existing `RUSTUP_HOME`/`CARGO_HOME`; without those explicit Rust
  toolchain locations, two unrelated Rust hook tests fail because the rustup
  shim has no configured toolchain.
- Ruff, actionlint, `git diff --check`, and `fettle check --changed` passed.
- Strict completion validation passed. A Python 3.12 wheel built and installed
  in a fresh virtual environment; `fettle --help` and `python -m fettle --help`
  both exited zero from an empty directory and empty home, and
  `fettle.mutation_test` resolved from wheel `site-packages`.
- The change reads no new file outside the repository at runtime, writes no new
  user file, and adds no absolute path, account, region, model, or installer
  identity. Historical generation scratch files remain local evidence only;
  the bounded, secret-free fixture is the portable record.
- Not verified locally: hosted Ubuntu scheduling, artifact transfer, and the
  protected pull-request checks. They remain required after exact-tree review
  and push. The author does not claim independent verification.

## Evidence boundaries

- Q22a does not run the scheduled catch-up; Q22b owns that separate proof.
- The replay proves prepare selection and generation counts, not terminal
  killed/survived outcomes or hosted worker duration.
- The author is not the independent verifier. Exact-tree pre-review and the
  reviewer's reproduction of this table remain required before push.

## Repair adversarial review

An independent second reader inspected the complete working diff and reproduced
the five prepare topologies as `39`, `252`, `0`, `196`, and `7` jobs with the
same file and selected-line counts shown above. Its first pass found that
malformed projection-ledger variants could still authorize dispatch. The
repaired validator now rejects unknown fields, empty module evidence, non-string
run and revision identities, conflicting source-run attempts, malformed or zero
line denominators, and observation totals that differ from their module totals
by more than the measured rounding allowance of 0.1 seconds. Within that
allowance, configured-topology admission uses the larger value, so rounding can
never lower projected cost. A final read-only replay found no remaining defect
in those cases.

The same reader found no defect in the two globally indexed waves, sequential
20-worker cap, wave-two eligibility after wave-one failure or skip, 513-job
pre-output rejection, exact 85% threshold, configured-topology index P95, scope
identity checks, or the frozen 21,300-second engine budget. Hosted scheduling,
the retained generation totals, and the final exact committed tree remain for
the independent pre-reviewer; adviser review is not that approval.

After the returned changed-test repair, a no-stake adversarial read rejected an
initial #85 detail-only continuation because that recovery path is not defined
for Q22 replay evidence. The objection was reproduced and accepted. A later
fresh run started every selected module from an empty native cache, generated
and canonicalized all 5,336 mutants without collisions, and completed in
1,447.401 seconds under the frozen 1,800-second head deadline. The earlier
timeout, partial 2,917-module count, and continuation contribute no acceptance
evidence. The reader's other replay-availability concern was stale: all ten
exact base/head commits are present, and the portable fixture test now verifies
their tree identities. This adversarial read is not independent approval.

The exact-tree review of candidate `801b785` returned one additional defect:
a newly added production file had no base blob, so preparation mistook the
proven addition for uncertain history and widened every configured file. The
repair now requires Git's exact `A` status for that path before entering the
existing pure-addition selector, retaining only the new file's changed
definitions and module statements. A rename, copy, other status, failed Git
query, timeout, unreadable blob, or invalid revision still keeps the
`missing_base_blob` whole-file fallback. Selector and prepare-level regressions
prove that adding `src/new.py` no longer adds an unchanged `src/app.py` to the
scope, while a renamed destination cannot masquerade as an addition. The
returned review remains reviewer-owned and unchanged.

## Projection-ledger derivation

The checked-in ledger has 256 shards and three observations per shard. Its
authoritative denominator source is
`tests/fixtures/mutation_observed_ledger_derivation.json`, extracted from each
retained run's exact
`mutation-pr-source/mutation-changed-manifests/partition-*.json` files. Each
source record binds the provider run ID and attempt, revision, retained ZIP
SHA-256, manifest-set SHA-256, and all ordered shard ranges:

| Run | Attempt | Revision | Retained ZIP SHA-256 | Manifest-set SHA-256 |
|---|---:|---|---|---|
| `39946934259` | 1 | `4a8ebaad8806f8cf8efc755b657d530a6edc414e` | `1041adc192a89b8327a934eefda16e5c8a28b1768039d272b5e69ba478b4a712` | `ab9af7a2708c29cf728a4779cd6a3372c423487186ad8f7f5ccb1879ff368f19` |
| `40050518426` | 1 | `e1b15462683644675d121dbb412b6a00ca93b2ee` | `de0052f107b6cad75810cc86402674482c4b33ef7dbfbe866405faa5c7f056a7` | `d01291ba47eab24064c94b1990f926816d69e77db617fe9b47ee0718cd69b51a` |
| `40146257143` | 2 | `9791109626b7c2009f5d333cb23c33234f3ffb54` | `6aeab6013dd38bfe611726bcedd37c347edf72d7487894c19bd6080780bf7314` | `d01291ba47eab24064c94b1990f926816d69e77db617fe9b47ee0718cd69b51a` |

Every observation's `source_run_attempt` is the provider workflow attempt in
that source record, not a derived retry counter. Every module `line_count` is
the cardinality of that module's unique selected physical source lines in the
matching shard manifest: inclusive range lengths after proving the ranges do
not overlap. It is not file LOC, mutant count, or a configured chunk size.
`test_checked_in_projection_ledger_line_counts_match_retained_manifest_ranges`
recomputes all 2,196 module values and binds every observation's attempt and
revision to the same source record.

## Changed-test inventory

No existing test was deleted. These existing assertions changed against main:

| Test or assertion group | Old assertion | New assertion | Task-bound reason |
|---|---|---|---|
| Two-wave workflow assertions in `tests/test_ci.py` | One `changed-shard` matrix, one dependency edge, one empty matrix, and three upload-path occurrences | Separate first/second matrices, wave two depends on wave one and uses `always()`, both keep `max-parallel: 20`, aggregate depends on both, and six upload-path occurrences | Q22a permits 512 selected-range jobs as two sequential global waves without increasing concurrency. Parsing YAML proves the actual graph rather than matching one text occurrence. |
| `test_synthetic_code_change_shard_count_is_unchanged_by_version_classifier` | `len(paths) == 3` | Renamed for selected-line budgeting; `len(paths) == 255` and every job contains one selected line | Selected Q22a scope uses per-file line-budget packing, not the configured full-run shard count. |
| `test_synthetic_module_only_literal_version_change_keeps_full_scope` | `len(paths) == 256` | `len(paths) == 1` | The file still has whole-file scope, but selected-range packing emits one one-line job; only rule-e fallback retains 256 shards. |
| Advisory aggregate CLI diagnostic | Message contains `--aggregate-scope` | Message requires `--aggregate-scope and --aggregate-scope-record` | Scope identity is now mandatory evidence for advisory aggregation. |
| `test_zero_mutant_line_shard_is_completed_for_aggregate_coverage` | `status == "completed"` | Renamed; `status == "not_applicable"` and exact `No mutants in range` message, only for six zero counters | Empty selected ranges are successful but have no score denominator. B-1 adds the inverse cases so timeout, suspicious, untested, and skipped evidence cannot use this path. |
| Projection fixture rate | `seconds_per_mutant == 12.0` | `12.1` | Module duration now includes the shard index and reconciles exactly with the observation total. |
| Projection blocker | `p95_engine_seconds == 190.0` | `280.0` | The added slow module's 90 seconds must also be present in the authoritative observation total; the old fixture was internally contradictory. |
| Wrong-scope reuse | Reused shard 1 and retained its supplied scope digest | No reused shards and no reports | Q22a reuse requires exact current scope identity; a mismatched digest must force execution. |
| `test_q22_import_only_test_change_does_not_widen_scope` | No manifests, no mapped files, and no scope record | Renamed; old and new imported production files both receive mapped whole-file scope | The delivery line requires a changed test to keep today's scope for every file it maps to. |
| `test_q22_purely_added_test_does_not_widen_scope` | No manifests and no mapped files | Renamed; the head-side mapped production file receives whole-file scope | Added tests have only a head-side mapping but still own production scope. |
| `test_q22_unparseable_changed_test_does_not_widen_configured_scope` | No manifests, no mapped files, and no scope record | Renamed; mapping uncertainty uses the configured topology | Malformed mapping evidence must fail closed rather than silently produce zero scope. |
| `test_q22_shared_test_support_records_main_run_note_without_widening` | No manifests plus a deferred-main note | Renamed; shared test support uses the configured topology and emits no deferral note | Q22a cannot defer the changed-test scope contract to Q22b's scheduled run. |
| `test_q22_production_and_import_only_test_change_stays_narrow` | Only the changed production definition was selected | Renamed; mapped old/new files are whole-file scope and the unrelated production edit remains definition-scoped | A simultaneous production edit cannot suppress changed-test ownership. |
| `test_real_code_change_job_count_uses_selected_line_budget` | Three selected-definition jobs and only `fettle/mutation_test.py` | Renamed; 131 jobs cover 7,703 whole-file lines across four mapped files, with every job capped at 60 lines | The retained real commit changes both source and its mapped test; the old assertion encoded the returned omission. |

The added-file return repair adds three regression cases without editing an
existing assertion: exact pure-addition ranges, prepare-level exclusion of an
unchanged configured sibling, a renamed destination, and fail-closed handling
when exact addition status is false or cannot be proved.

The next exact-tree review found that `-M` alone reported a retained-source copy
as `A`. Under the owner's additional-attempt authorization, the classifier now
uses whole-tree `diff-tree --raw -z -C50% --find-copies-harder -l0` with no
pathspec. It strictly validates the complete byte stream, modes, object IDs,
status arity, scores, and unique destinations; only a regular-file
`000000 -> 100644/100755` `A` record with zero old object ID can authorize
pure-addition narrowing. Exact and edited copies, cross-directory copies,
renames, non-regular modes, malformed or duplicate records, Git diagnostics,
timeouts, and errors remain conservative.

Fable's advisory attack identified a separate tree/worktree boundary. The
selector now resolves immutable base and HEAD commits, ignores replacement
objects consistently, compares every worktree source with the exact HEAD blob,
and promotes any mismatch to configured full scope. A real replacement-ref
regression proves that checkout may otherwise materialize substituted blob
content while copy classification inspects the original tree. The advice was
treated as a hypothesis: real Git probes and regressions, not the adviser
response, provide the evidence. Fable is not an independent reviewer. Git copy
similarity remains heuristic below the explicit 50% threshold; such provenance
cannot be proven from endpoint trees, and this repair does not claim otherwise.

The first workflow group includes the two shard-count protections requested by
review: configured fallback still exercises one 256-shard topology, while
selected source uses its own bounded first/second matrices. New tests cover
256, 257, 512, and pre-output rejection at 513 selected jobs.
