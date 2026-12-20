# Q22a internal review 2 — candidate `03501f2`

## Verdict

**RETURN.** The two-row repair removes the changed-test contradiction identified
in the prior returned review and creates no new contradiction in that behavior
table. The complete candidate still cannot pass because one retained five-PR
scope identity is contradicted by independent replay.

This review applies to candidate commit
`03501f28d164fd5609a5834a12c4c34cb29080dc`, exact reviewed candidate tree
`13132e5a04051865634c2d88e02a1949c4fd45de`, based on `origin/main`
`08f61c1a5f2aa1687188fcc6be5ad272993d1319`. The later commit containing this
review record is not the reviewed candidate and has a different tree.

## Entry checks and reviewed scope

- `git merge-base --is-ancestor origin/main HEAD` exited zero.
- `git rev-parse HEAD HEAD^{tree} origin/main` returned the candidate commit,
  candidate tree, and base above.
- `pyproject.toml` and `fettle/__init__.py` both declare `1.15.0`.
- `git status --porcelain=v1` was empty before this record was added.
- The complete base-to-candidate change is 17 files, 38,616 insertions and 135
  deletions. No file or test is deleted. I read the full production, workflow,
  test, contract, evidence, behavior-map, and prior-return diffs, not only the
  final two-row documentation repair.

## Repair-specific conclusion

The repaired normative rows at
`docs/q22-function-scoped-mutation.ux-spec.md:112-113` now require:

- added, modified, or deleted tests to preserve whole-file scope for every
  available base/head mapping, with a purely added test using its head mapping;
  and
- changed shared support, malformed tests, or absent proven mappings to use the
  whole configured pull-request scope without deferral to `main`.

Those statements agree with the Q22 work-queue delivery at
`docs/engagement/work-queue.md:144-148`, the UAT scenarios at UX-spec lines
192-217, the changed-test inventory, and executable tests
`test_q22_purely_added_test_keeps_head_mapped_file_scope`,
`test_q22_shared_test_support_uses_configured_scope`, and the malformed/unmapped
fail-closed cases. I found no new contradiction introduced by the two repaired
rows.

## Independent execution

### Main/candidate archives and focused suites

I made separate `git archive` copies of main and the candidate, initialized each
as a fresh local repository, and used separate empty `HOME` and
`FETTLE_STATE_DIR` directories. With candidate/main modules forced from their
respective archive paths:

- main: `589 passed, 6 skipped`;
- candidate: `685 passed, 7 skipped`.

The source checkout, after the exact historical PR ref was available, reported
`689 passed, 3 skipped` for
`tests/test_mutation_test.py tests/test_ci.py tests/test_real_history_replay.py`.
A direct Q22/B-1/copy/scope-capacity selection reported `16 passed, 494
deselected`. Ruff, Actionlint, YAML parsing, and `git diff --check` passed.

The archive skips are explicit missing-history skips and do not count as pass
evidence. The source-history suite's three skips are unrelated platform/tool
conditions. No timeout was counted as success.

### Five-PR portable replay and bounded prepare replay

The fixture hashes to its documented SHA-256
`0cd9ee2e22352467f153b5506e14d903b9ae765b454b0b49852d6783c4494d80`.
Its count and fingerprint validators pass, and corrupting one retained
fingerprint makes the validator fail.

I then isolated candidate code in one archive and historical Git state in a
different shared clone. For all five exact base/head pairs I ran
`python -m fettle.mutation_test --prepare-changed-manifests` with a fresh output,
home, and state directory. This avoids replacing the candidate module when the
history checkout moves. The topology reproduced as follows:

| PR | Files | Lines | Jobs | Replayed scope digest | Fixture scope digest |
|---:|---:|---:|---:|---|---|
| 94 | 204 | 47,324 | 256 | `7327c7738bbdf0447e1793305f0058e70d08403a6bdaa3f06411819a076e7378` | same |
| 91 | 5 | 1,797 | 273 | `1c0cd5e2736cbf3661c4a4c9db3bc0f6dc554c8e36d85a1c816b101b18fade2d` | same |
| 88 | 0 | 0 | 0 | none | none |
| 86 | 202 | 46,680 | 256 | `54ffcff59fb5940121472e7c41b9760d9081a4ac24f49eead3b0d332de708155` | same |
| 85 | 11 | 5,124 | 90 | `b328334e5c51abd80633267b3e8bc924c4884077d076e51d7107d542f69ac22f` | `cc55ebba08755c02687cca4884c8ca50af93c5d04d8c08e1798fb130a4e00cad` |

PR #85 replay mode is `mapped_test_whole_file` with
`changed_test_mapping`. Replaying it again with candidate `801b785` produced the
same `b328334e...` digest, diff digest, policy digest, ordered manifest digests,
and topology. Thus the mismatch is not caused by the later add/copy repairs.
The portable record stores only the contradictory final scope digest, not the
scope payload needed to explain it. Missing or conflicting identity evidence is
a non-pass.

I did not run a held-out full mutation run. The bounded work here used fixture
validation, prepare replay, direct worker/aggregate tests, and the retained
canonical-generation checks, as required by the mutation playbook.

### Exact B-1 behavior

The implementation computes
`sum(killed, survived, timeout, suspicious, untested, skipped)` before using the
empty-range path. Direct tests establish:

- exactly six zero counters with selected ranges emits exact
  `No mutants in range`, `status: not_applicable`, `score: null`, and a
  successful terminal worker result;
- timeout-only, suspicious-only, untested-only, and skipped-only results remain
  `completed`, retain count 4 and their reasons, keep `score: null`, and do not
  carry the empty-range message; and
- aggregation rejects `not_applicable` reports that contain any mutant outcome,
  and preserves nonempty scoreless aggregate counts/reasons.

### Deliberate scratch-copy failures

I made three independent breakages outside the repository:

1. Replaced one retained canonical fingerprint: the portable replay digest test
   failed.
2. Changed the B-1 branch to classify every selected scoreless range as empty:
   all four undecided-outcome cases failed (`not_applicable` versus required
   `completed`).
3. Changed first-wave `max-parallel` from 20 to 21: the parsed workflow topology
   test failed with `21 != 20`.

These demonstrate that the cited checks are fallible.

## Recurring defect classes and changed assertions

- **Shallow history:** every changed workflow job checks out the exact PR head
  with `fetch-depth: 0`. Archive tests expose unavailable history as skips; the
  acceptance replay was rerun with all exact objects.
- **Workflow tools and hosted parity:** jobs pin Python `3.12.13`, setup-uv, and
  artifact actions by commit. Local execution covered parsed workflow and shell
  contracts, but not hosted scheduling or artifact service behavior.
- **Inherited environment:** archive and source tests used fresh homes/state.
  The workflow supplies explicit immutable head/base/merge-base inputs; no new
  decision depends on inherited local identity.
- **Version/docs-only triggers:** Q19 zero scope reproduced for PR #88; mapping
  changes retain configured fallback. The final two-row docs repair itself does
  not change executable scope.
- **Deleted tests:** no file or test function is deleted. Existing assertion
  changes are the task-bound groups documented in the evidence record: parsed
  two-wave graph assertions, selected-line job counts, mandatory scope identity,
  B-1 not-applicability, changed-test mapping union, and real-history topology.
  I found no assertion weakened only to obtain a pass.
- **Unsafe import/shared-state narrowing:** changed `conftest.py`, imported
  helpers, malformed tests, and unmapped tests use configured fallback. Added,
  deleted, renamed, and import-changing tests union available base/head mappings.
  Copy, rename, dirty worktree, replacement-object, symlink/path escape, and
  malformed Git evidence have conservative tests.
- **Publish-capable execution:** workflow-level permissions remain only
  `contents: read` and `actions: read`; no environment, secret, OIDC, package
  publish, or write permission is introduced. Both waves are sequentially
  reachable, retain `max-parallel: 20` and 360-minute timeout, and aggregation
  depends on both.
- **Other-machine behavior:** the shipped code/workflow diff adds no private
  absolute path, account, region, model, or installer identity and no new user
  file. It uses repository Git objects/state plus existing installed tools.

## Installed wheel and quality boundaries

A wheel built from the candidate archive and installed without dependencies in
a fresh virtual environment. From an empty directory with an empty home and
state, both `fettle --help` and `python -m fettle --help` exited zero, and
`fettle.mutation_test` resolved from the wheel's `site-packages`.

`fettle completion validate --json` returned exit 2 because ten older completion
records have scope digests that do not match the current work-item scope. This
was retained as a non-pass, not reported as candidate success. `fettle check
--all` also returns inherited repository findings; the apparent
`fettle/mutation_test.py:7411 sql-fstring` classification is an unchanged error
message (`git blame` attributes it to an earlier main commit), not SQL execution.
Ruff and the focused changed paths pass. These repository-wide failures are not
silently converted into evidence for Q22a.

## Not verified

- Hosted Ubuntu matrix scheduling, provider artifact upload/download/readback,
  protected check publication, and actual two-wave worker availability.
- A fresh full held-out mutation generation or complete killed/survived replay.
- Independent regeneration of provider-only #94/#86 corpora or the complete #85
  canonical mutant set; their retained fixture validation does not cure the
  contradictory #85 scope identity.
- Q22b scheduled-main catch-up, which is outside this Q22a candidate.
- Full repository pytest beyond the owning suites.

## Findings

1. **The retained PR #85 scope identity conflicts with deterministic candidate replay.** The candidate and `801b785` both emit `b328334e5c51abd80633267b3e8bc924c4884077d076e51d7107d542f69ac22f`; `tests/fixtures/q22a_repaired_replay_evidence.json` and the acceptance record retain `cc55ebba08755c02687cca4884c8ca50af93c5d04d8c08e1798fb130a4e00cad`. Because scope identity binds the execution and reuse evidence, matching files/lines/jobs/counts cannot override this conflict. Regenerate or explain and retain the exact payload; until then the five-PR acceptance evidence is non-pass.
