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
`No mutants in range`.

## Applied rules

The C6 labels are deterministic and may be combined within one pull request:

- **a — changed definitions:** complete changed function/class ranges plus
  exact changed module-level lines.
- **b — changed existing tests:** whole-file scope for source files mapped by
  modified or deleted existing test behavior.
- **c — conservative source fallback:** whole-file scope for only an affected
  production file when source correspondence is unsafe or ambiguous.
- **d — shared-support deferral:** no PR widening for shared test support; the
  retained note assigns catch-up to the run on `main`.
- **e — whole configured fallback:** today's configured PR scope and existing
  256-shard writer for a mutation mapping configuration change or another
  scope-wide trigger.

## C6 replay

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

| PR | Head | Base |
|---|---|---|
| #91 | `0201405e5b509b7943753874d531d1bf6cd266a8` | `df5b335dc8c0171ff2fa5cfeb6121724772c106f` |
| #88 | `b1c6cd80e4d7b8347cbaf26d7114bdebe26f85a7` | `858c0bc` |
| #86 | `aede7f069ee7a5190bb5ce1746296e86f976ea9f` | `ffdecdfbb67760156a6b6eb83df6ff5e5fff6480` |
| #85 | `99583cfcc8ef63508490860f6a2c2fadf4d3980c` | `f16a99e` |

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
boundaries. The retained generation totals are #94 `2,708`, #91 `575`, #88
`0`, #86 `8,800`, and #85 `296`.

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
