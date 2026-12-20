# Q22a independent review of 3d4e26e

Date: 2026-12-18

Candidate commit: `3d4e26e5092f47968b0d30d7fb0ef69b29f75f2c`

Candidate tree: `1a243a8c1f7334f515474e2d0ed139b6b28fc818`

Merge base: `08f61c1a5f2aa1687188fcc6be5ad272993d1319`

Role: fresh independent reviewer. Candidate files were not edited. All execution
used fresh scratch clones, archives, homes, state directories, and virtual
environments.

## Verdict

`INTERNAL RETURN 1a243a8c1f7334f515474e2d0ed139b6b28fc818`

## Numbered evidence and findings

1. **A real copied production destination enters pure-addition narrowing instead
   of remaining conservative.** The repair asks Git for name status with `-M`
   only. For a committed byte-identical copy of `src/original.py` to
   `src/copied.py`, that exact query reports `A src/copied.py`; a copy-aware
   query reports `C100 src/original.py src/copied.py`. The candidate therefore
   treats the missing base blob as a proven pure addition and emits
   `selected_ranges`, `changed_definitions`, and no fallback reason:

   ```text
   git diff --name-status -M <base> HEAD
   A       src/copied.py

   git diff --name-status -C --find-copies-harder <base> HEAD
   C100    src/original.py src/copied.py

   candidate prepare:
   changed: [src/copied.py]
   partition_strategy: selected_ranges
   ranges: src/copied.py:1-1, src/copied.py:3-4
   fallback_reason: null
   ```

   This violates the explicit contract that a copied destination remains
   whole-file conservative and the returned-defect condition that only an exact,
   unambiguous addition may enter pure-addition narrowing. The merge-base
   implementation kept today's configured topology for both production files;
   the candidate narrows the copied destination. A copy regression is absent:
   the new test exercises `git mv`, but no test creates a real retained-source
   copy. This is a return finding.

2. **The earlier mapped-test omission is repaired, and the exact added-file and
   rename cases pass, but they do not cover Finding 1.** Focused execution in an
   empty home/state covered changed-test base/head union, malformed and unmapped
   fail-closed paths, shared support, exact additions, `git mv`, missing-blob
   uncertainty, definition shapes, B-1, projection, topology, and history
   fixture validation. It produced `72 passed, 1 failed` before the one missing
   dangling history object was fetched; after fetching that exact object, all
   three repaired-history fixture tests passed. The failure was explicit rather
   than skipped. A real added file retains only its changed module statement and
   definition and does not widen an unchanged configured sibling. A real
   `git mv` destination uses `missing_base_blob` fallback. These outcomes verify
   the numbered findings in both earlier reviewer-owned returns independently,
   except that their repair claim did not include real copy detection.

3. **Changed-test union and fail-closed behavior, B-1, and orchestration
   invariants pass the reviewed suites.** With all ten historical objects
   present and an explicit Python-bearing `PATH`, the three changed files'
   broader suites reported `673 passed, 3 skipped`. The reviewed assertions
   establish that `not_applicable` requires all six counters—killed, survived,
   timeout, suspicious, untested, and skipped—to total zero. Timeout,
   suspicious, untested, and skipped-only results remain completed with their
   counters and policy reasons. Structural tests retain the 21,300-second engine
   budget, 360-minute worker timeout, exact 85% admission boundary,
   `max-parallel: 20` in each matrix, global 256/257/512 bounds, explicit
   pre-output failure at 513, and sequential second-wave dependency. These
   passing controls do not cure Finding 1.

4. **The retained five-history record validates internally, but my attempted
   candidate topology replay was invalid and does not independently reproduce
   the five rows.** All ten exact base/head objects were fetched into scratch
   state. The portable fixture
   SHA-256 is
   `0cd9ee2e22352467f153b5506e14d903b9ae765b454b0b49852d6783c4494d80`.
   It records, in PR order #94/#91/#88/#86/#85, files
   `204/5/0/202/11`, lines `47324/1797/0/46680/5124`, jobs
   `256/273/0/256/90`, and generated/canonical counts
   `44597/1933/0/44025/5336`, all with zero collisions. The complete #91 and
   #85 fingerprint arrays independently re-hash to their retained digests; a
   one-fingerprint corruption test fails. Exact tree-identity tests pass.

   A delayed replay command used one clone both as the candidate import path and
   as the historical checkout. Each historical `git checkout` therefore replaced
   the candidate module before execution, despite `PYTHONPATH`, and produced
   contradictory rows (`204/0/202/202/200` files and
   `256/0/256/256/256` jobs for #94/#91/#88/#86/#85). Those values do not test
   this candidate and are retained as invalid evidence, not reconciled into a
   pass. I did not rerun the expensive replay after the concrete copied-file
   defect was established. Retained provider-only generations for #94 and #86
   were not independently regenerated. The five candidate topologies and all
   five generations therefore remain incomplete independent evidence, which is
   an additional reason a pass cannot be issued.

5. **Packaging, portability, and changed assertions do not add another return
   finding.** A wheel built from the archived candidate, installed in a new
   virtual environment, and both `fettle --help` and `python -m fettle --help`
   exited zero from an empty directory and empty home. `fettle.mutation_test`
   resolved from wheel `site-packages`. The diff adds no private absolute path,
   account, region, or model identity and reads or writes no new user file. The
   complete 39,141-line diff and edited-test inventory were reviewed. Existing
   assertion changes are task-bound to selected-range packing, changed-test
   union, B-1, scope identity, projection, and two-wave orchestration. The
   added-file repair adds tests rather than weakening another existing
   assertion, but it omits the copy topology that Finding 1 demonstrates.

6. **Evidence limits remain non-pass where incomplete.** Exact hosted Ubuntu
   action scheduling, artifact transfer, and protected checks were not run.
   The first broad run without an explicit virtual-environment `PATH` had 36
   workflow-shell failures because those tests launch `python`; rerunning with
   the workflow-equivalent Python-bearing path passed as reported above. The
   delayed historical replay's import-boundary error is also retained as a
   non-pass rather than treated as candidate evidence. No hosted success or
   fresh provider generation is inferred from local tests.
   Q22b's scheduled catch-up is outside Q22a. Candidate identity was preserved
   separately as commit `3d4e26e5092f47968b0d30d7fb0ef69b29f75f2c`, tree
   `1a243a8c1f7334f515474e2d0ed139b6b28fc818`.
