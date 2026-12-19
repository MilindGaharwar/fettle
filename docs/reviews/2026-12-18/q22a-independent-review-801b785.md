# Q22a independent review of 801b785

Date: 2026-12-18

Candidate commit: `801b785f7f35fdf15b7df68b0d829b7d33d0defe`

Candidate tree: `140d5379a90b7f1816e5d02b2b0c8009c91d4b97`

Merge base: `08f61c1a5f2aa1687188fcc6be5ad272993d1319`

Role: fresh independent reviewer. The candidate tree was not edited.

## Verdict

`INTERNAL RETURN 140d5379a90b7f1816e5d02b2b0c8009c91d4b97`

## Numbered evidence and findings

1. **An added production file widens unrelated configured files, contrary to
   the changed-range contract.** In a fresh repository I committed existing
   `src/a.py`, then added only `src/new.py` containing one module assignment and
   one function. `tests/test_new.py` existed unchanged on both sides and was an
   explicit mapping, so no changed-test fallback applied. Candidate preparation
   returned configured topology with `missing_base_blob` for both files:

   ```text
   paths: 2
   changed: [src/new.py]
   ranges: [src/new.py:1-4, src/a.py:1-2]
   modes: whole_file_fallback for src/new.py and src/a.py
   partition_strategy: configured_topology
   ```

   The unrelated `src/a.py` range is generated solely because
   `write_changed_partition_manifests` promotes an affected-file
   `missing_base_blob` result to `_write_full_mutation_pr_scope`. The UX contract
   explicitly permits narrowing for pure additions and requires added
   definitions/module statements to select their head ranges. Pull-request
   mutation therefore does not generate *only* changed definition/module ranges.
   The merge-base differential also selected both configured files, while the
   candidate changed the evidence shape but did not deliver the required
   optimization for this input. This is a return finding.

2. **The prior changed-test return findings are repaired in this exact tree.**
   Independent focused execution covered import-only, added, deleted, renamed,
   malformed, unmapped, shared-support, mapping-configuration, and mixed
   production/test changes. Base and head mappings are unioned; uncertain cases
   use full configured scope; empty configured fallback raises
   `Cannot fail closed: configured mutation scope is empty`. The focused Q22,
   zero-mutant, workflow, ledger, and replay selection ran as:

   ```text
   69 passed, 602 deselected
   ```

3. **All ten historical objects and all five repaired preparation topologies
   reproduced from exact base/head pairs.** A fresh clone omitted one dangling
   object, so each exact object was fetched explicitly before replay. Candidate
   code was forced through `PYTHONPATH`; history was supplied only through
   `--root`. Results matched the fixture exactly:

   | PR | Files | Lines | Jobs | Scope digest |
   |---|---:|---:|---:|---|
   | 94 | 204 | 47,324 | 256 | `7327c7738bbdf0447e1793305f0058e70d08403a6bdaa3f06411819a076e7378` |
   | 91 | 5 | 1,797 | 273 | `1c0cd5e2736cbf3661c4a4c9db3bc0f6dc554c8e36d85a1c816b101b18fade2d` |
   | 88 | 0 | 0 | 0 | none, exact zero scope |
   | 86 | 202 | 46,680 | 256 | `54ffcff59fb5940121472e7c41b9760d9081a4ac24f49eead3b0d332de708155` |
   | 85 | 11 | 5,124 | 90 | `cc55ebba08755c02687cca4884c8ca50af93c5d04d8c08e1798fb130a4e00cad` |

4. **Independent generation supports the retained #91 count.** With Python
   3.12.13, the exact `requirements-mutation.txt` lock, mutmut 2.5.1, an empty
   native cache, the exact #91 head, and the independently prepared range union,
   per-module canonical generation produced 1,933 mutants, 1,933 canonical
   records, and zero collisions. Its complete sorted fingerprint digest was
   `0d2b28ab152428f0a1e7b71029c46b9e7033deacd19070b622a9b92297f22ddc`,
   byte-for-byte equal to the fixture. The fixture itself hashes to the documented
   `0cd9ee2e22352467f153b5506e14d903b9ae765b454b0b49852d6783c4494d80`,
   and its requirements digest matches the checked-in lock. Provider aggregates
   for #94/#86 and the full #85 generation were inspected and digest-validated,
   but not independently regenerated; this gap cannot cure Finding 1.

5. **Zero-mutant classification and unchanged policy controls passed focused
   review.** The worker marks `not_applicable` only when all six counters total
   zero; timeout, suspicious, untested, and skipped-only completed outcomes keep
   their counters, messages, scoreless state, and policy reasons. Aggregation
   distinguishes all-zero ranges from nonempty scoreless ranges. Workflow and
   structural checks retain the 21,300-second engine budget, 360-minute worker
   timeout, 85% admission boundary, max-parallel 20 in both waves, bounded
   512-job topology, advisory exclusions, and sequential wave dependency.

6. **Isolation, packaging, assertions, and broader-test limits.** The complete
   38,864-line diff, including every edited test, was read. Two old test names
   were replaced for Q22/B-1 behavior and one real-history topology test was
   renamed; eight workflow tests and four other existing mutation tests changed
   assertions. The task-bound changes were inspected, and no machine-specific
   path or account data was added. A wheel built from the archived candidate,
   installed in a fresh environment, and both `fettle --help` and
   `python -m fettle --help` ran from an empty directory/home; the imported
   mutation module resolved from wheel `site-packages`.

   The broad three-file suite in an archive reported `618 passed, 7 skipped, 46
   failed`; most failures were archive/no-`.git` or workflow shell tests whose
   deliberately replaced `PATH` could not find `python`. Two existing mutmut
   mock tests also failed when mutation tools were installed. These failures
   were not treated as candidate passes. Exact hosted Ubuntu scheduling and
   artifact transfer were not run. Missing or environment-incompatible evidence
   remains non-pass, and the author is not this review's verifier.

## Commands retained for reproduction

```text
git diff --find-renames 08f61c1... 801b785...        # complete diff
git archive 08f61c1...; git archive 801b785...       # separate scratch trees
python -m fettle.mutation_test --root <history> --base <exact-base>
  --prepare-changed-manifests <fresh-output> --json          # five pairs
_preflight_shard_modules(<#91 root>, mapping, ranges, 1800)  # fresh generation
pytest -q tests/test_mutation_test.py tests/test_ci.py
  tests/test_real_history_replay.py -k '<focused selectors>'
python -m build --wheel; pip install <wheel>
fettle --help; python -m fettle --help                       # empty home/project
```
