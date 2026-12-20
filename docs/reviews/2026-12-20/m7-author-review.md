# M7 content-bound projection — author record

Date: 2026-12-20

## Candidate and incident

- Candidate before this record: commit `baeb845d418685e7e4b7416e8278d7fc5033198f`, tree `f0a8051a78a56a2c7facb411b03d42fdacc5ce59`.
- Historical incident: GitHub run `50471061495` on Q22a head `77522dcf91b6689465de37e1c1d628b64eb2d5fc` remains failed.
- The retained projection had 273 current manifests and falsely blocked shards `0` and `14` through `20` by applying a ledger-wide per-line fallback to files absent from historical file observations.
- Owner decision: the 2026-12-17 worst-per-line rule for a file with no history is withdrawn. Known files use content-bound per-line observations; each unseen file uses the worst complete historical shard observation once. The `21,300s` budget and 85% ceiling (`18,105s`) are unchanged.

## Owning seam and behavior

`fettle/mutation_test.py::evaluate_advisory_projection` remains the sole projection implementation. It:

1. validates the current matrix, manifests, ledger identity, source runs, observations, ranges, durations, and line counts;
2. normalizes repository-relative POSIX paths and rejects absolute, empty, traversal, malformed, and conflicting aliases;
3. derives worst observed seconds per line by known file across complete retained observations;
4. projects only the files and selected line counts in each current manifest;
5. charges the worst complete historical shard observation once for each unseen file; and
6. returns non-pass for missing, malformed, partial, overlapping, stale, or conflicting evidence.

The workflow caller is `.github/workflows/mutation-pr.yml`, job `mutation (prepare advisory scope)`, step `Enforce observed P95 engine budget`. It runs on `ubuntu-latest` with Python `3.12.13`, a uv environment, the pinned mutation requirements, and the repository installed editable with `--no-deps`. The workflow itself is unchanged by M7.

## Incident replay

Downloaded artifacts from run `50471061495` were replayed without modifying them. The decisive replay used M7 code with:

- all 273 retained `partition-*.json` manifests;
- the retained 273-entry matrix, indexes `0` through `272`;
- Q22a's original `.github/mutation-observed-ledger.json` extracted from `77522dcf...`;
- `--engine-budget-seconds 21300`.

Result:

```text
status completed passed True threshold 18105.0 dispatch 273 blockers 0
```

The retained hosted decision is the failing control: `passed: false`, no dispatch matrix, and eight blockers at `0`, `14`, `15`, `16`, `17`, `18`, `19`, and `20`. This isolates the changed decision to M7 code rather than M7's checked-in ledger update.

The replay proves the prepare decision only. It does not prove that 273 hosted shard jobs or downstream aggregation will succeed.

## Focused automated evidence

```text
uv run --no-sync pytest -q tests/test_mutation_test.py -k 'checked_in_projection_ledger or advisory_projection'
23 passed, 409 deselected in 0.45s
```

Covered boundaries include current topology distinct from historical topology, known and unseen files, exact and above-threshold estimates, duplicated aliases, Windows separators, absolute paths, traversal, overlapping and malformed ranges, missing observations, malformed durations and line counts, incomplete source runs, and current manifests absent from the ledger.

## Compact derivation evidence

The initial candidate added a 26,862-line, 671,364-byte raw retained-manifest derivation fixture. It was replaced with a 54-line digest record containing:

- all three source run/attempt/revision identities;
- each source artifact ZIP digest and complete manifest-set digest;
- SHA-256 `5641422467fb3861f01eb7602c0ec29e273af206b2459c22462a2bcca03666a0` of the removed full source fixture;
- the canonical digest `c9291372b501d6e15cd04a8d8306da79bcf319ebdb7b8b5daf24f03feb8a01fa` and count `2,196` for every derived `(run_id, shard_index, file, line_count)` row; and
- first, middle, and last representative rows.

The test recomputes the complete row set from the checked-in ledger. The compact record detects ledger drift but does not allow reconstructing every original retained range without the source artifacts; the three manifest-set digests preserve the identity of those full sources.

## Existing assertion changes

Against `origin/main`, one existing assertion line changes:

| Test | Old | New | Reason |
|---|---|---|---|
| `test_advisory_projection_admits_exactly_at_85_percent` | `assert result["projections"][0]["p95_engine_seconds"] == 170.0` | `assert result["projections"][0]["estimated_engine_seconds"] == 170.0` | The result now reports the estimate for current manifest content rather than a historical shard P95. The exact 85% threshold assertion remains immediately below it. |

No existing assertion is deleted without replacement on this M7 branch. The owner-noted three removed assertion lines must be audited again on the merged Q22a tree, where the conflict resolution changes the comparison base.

## Differential and unchanged contracts

- Intended change: historical shard indexes no longer select current estimates; current manifest content does.
- Preserved: budget `21,300s`, ratio `0.85`, ceiling `18,105s`, timeout behavior, qualification ineligibility, current matrix membership, evidence schema, and fail-closed outcomes.
- Preserved: an unseen file is not admitted by a zero or missing estimate; it receives the worst complete historical shard observation once.
- No workflow, dependency, timeout, threshold, score target, exclusion, or release behavior changed.
- No files outside the repository are read or written by shipped code. Investigation artifacts existed only in the approved temporary directory and are not shipped.

## Adviser checkpoint

The adviser was given the actual public-repository function, tests, diff, workflow steps, retained projection JSON, and focused test output, with the required duplicate-charge, permissive-field, main-differential, job-environment, false-pass, and fixture-compaction questions. The request timed out before returning content. No adviser conclusion is claimed. Earlier sanitized advice was used only to sharpen the local-versus-hosted wording and is not accepted as the required real-code checkpoint.

## Evidence that can fail

- The retained hosted projection is the negative control and fails with eight blockers.
- The focused tests include explicit non-pass assertions for malformed, incomplete, overlapping, absolute, traversal, conflicting, and over-budget inputs.
- The compact fixture check fails if the checked-in ledger changes row count, file identity, shard identity, run identity, or line count without an explicit digest update.
- The exact replay exits `2` or reports `passed: false` if any retained input or policy causes a blocker.

## Not verified by the author

- Independent exact-tree review, including three deliberate breakages.
- Hosted execution of this candidate.
- Completion of all 273 changed-shard jobs.
- Successful exact-head aggregation after those jobs.
- The merged Q22a conflict resolution and its required C6, B-1, no-dependency, baseline-load, assertion, and full-suite checks.
- A full repository suite on M7 alone; the owner requires it on the merged tree before push.

This is an author record, not an independent pass.
