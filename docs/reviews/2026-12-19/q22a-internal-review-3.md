# Q22a internal review 3 — candidate `1138687`

## Verdict

**RETURN.** The executable Q22a behavior and portable five-PR record passed the
independent checks below. In particular, PR #85 reproduces the retained
`cc55ebba...` scope digest when the required full base identity is supplied.
The candidate nevertheless retains a reviewer-reproduction command table that
supplies abbreviated, scope-bound base identities. Following that table produces
different evidence and directly caused the prior false return. Finding 1 must be
repaired before this exact tree can pass.

This review applies to candidate commit
`1138687c2c2bf141e27615ae145b65035c1b5545`, exact reviewed candidate tree
`1930624f91ae25673f0bd2185358a23150088bdc`, based on `origin/main`
`08f61c1a5f2aa1687188fcc6be5ad272993d1319`, version `1.15.0`. The later commit
containing this review record is not the reviewed candidate and has a different
tree.

## Entry and review scope

- `git merge-base --is-ancestor origin/main HEAD` exited zero.
- `git rev-parse HEAD HEAD^{tree} origin/main` returned the three full identities
  above. Both package version declarations are `1.15.0`.
- `git status --porcelain=v1` was empty at entry.
- The complete base-to-candidate diff has 18 files, 38,809 insertions, and 135
  deletions. No file or test function is deleted. I inspected the production,
  workflow, test, fixture, contract, implementation/evidence, behavior-map, and
  immutable prior-review changes.
- I read the operating model, work queue and TODO, mutation and review
  playbooks, reviewer brief, full UX spec and implementation plan, Q22a evidence
  record, and both 2026-12-19 returned reviews before deciding.

## Independent five-PR replay

I archived candidate code separately from a shared historical checkout, ran
from a third neutral directory, and used fresh output, home, and state
directories. Before replay, the harness asserted:

```text
fettle.mutation_test.__file__ = <scratch>/candidate/fettle/mutation_test.py
```

The asserted path was the candidate archive, not the historical checkout. Every
command used the fixture's full 40-character head and base literals:

```text
python -m fettle.mutation_test --root <history> \
  --base 70c7abaf9a63b08fdad1575af7b737fb87f7d107 \
  --prepare-changed-manifests <fresh>/pr-94 --json
python -m fettle.mutation_test --root <history> \
  --base df5b335dc8c0171ff2fa5cfeb6121724772c106f \
  --prepare-changed-manifests <fresh>/pr-91 --json
python -m fettle.mutation_test --root <history> \
  --base 858c0bc6aeb5aeaa96bf8a87eb4cd8c69a94e869 \
  --prepare-changed-manifests <fresh>/pr-88 --json
python -m fettle.mutation_test --root <history> \
  --base ffdecdfbb67760156a6b6eb83df6ff5e5fff6480 \
  --prepare-changed-manifests <fresh>/pr-86 --json
python -m fettle.mutation_test --root <history> \
  --base f16a99ea9e74717d8af0ec777f06e3380283b903 \
  --prepare-changed-manifests <fresh>/pr-85 --json
```

The corresponding full heads were
`34d920fd86ac854b541b1d62317747ab2e02b70c`,
`0201405e5b509b7943753874d531d1bf6cd266a8`,
`b1c6cd80e4d7b8347cbaf26d7114bdebe26f85a7`,
`aede7f069ee7a5190bb5ce1746296e86f976ea9f`, and
`99583cfcc8ef63508490860f6a2c2fadf4d3980c`.

| PR | Files | Selected lines | Jobs | Scope digest | Portable mutants |
|---:|---:|---:|---:|---|---:|
| 94 | 204 | 47,324 | 256 | `7327c7738bbdf0447e1793305f0058e70d08403a6bdaa3f06411819a076e7378` | 44,597 |
| 91 | 5 | 1,797 | 273 | `1c0cd5e2736cbf3661c4a4c9db3bc0f6dc554c8e36d85a1c816b101b18fade2d` | 1,933 |
| 88 | 0 | 0 | 0 | not applicable | 0 |
| 86 | 202 | 46,680 | 256 | `54ffcff59fb5940121472e7c41b9760d9081a4ac24f49eead3b0d332de708155` | 44,025 |
| 85 | 11 | 5,124 | 90 | `cc55ebba08755c02687cca4884c8ca50af93c5d04d8c08e1798fb130a4e00cad` | 5,336 |

Every topology and scope digest equals the portable fixture. Its SHA-256 is
`0cd9ee2e22352467f153b5506e14d903b9ae765b454b0b49852d6783c4494d80`.
The validator confirms generated equals canonicalized, zero collisions, exact
commit/tree identities, and complete retained fingerprint arrays for #91 and
#85. #94 and #86 use their retained provider-bound full-corpus evidence. I did
not regenerate those provider corpora or spend a held-out full mutation run.

I also reproduced the prior error. Holding history and candidate code constant,
PR #85 with the full base above emitted `cc55...`; the documented abbreviated
`--base f16a99e` emitted
`b328334e5c51abd80633267b3e8bc924c4884077d076e51d7107d542f69ac22f`.
Both resolve to the same merge-base commit, but the retained `base` literal is
part of the scope digest.

## Acceptance behavior and fallible evidence

- Focused selector, B-1, workflow, and replay execution reported `89 passed`.
  It covers definition shapes, changed-test base/head union, shared-support and
  malformed-test fallback, copies, renames, dirty worktrees, replacement
  objects, scope substitution, projection, reuse, aggregate identity, and the
  256/257/512/513 boundaries.
- B-1 uses the exact sum of `killed`, `survived`, `timeout`, `suspicious`,
  `untested`, and `skipped`. Six zeros produce `not_applicable`, exact
  `No mutants in range`, `score: null`, and a successful terminal worker.
  Timeout-only, suspicious-only, untested-only, and skipped-only results remain
  `completed`, retain count four and policy reasons, and remain scoreless;
  skipped-only remains a non-pass.
- Workflow parsing proves two globally indexed waves, 256 jobs per matrix,
  `max-parallel: 20` and 360-minute timeout in both, `always()`-guarded second
  wave, aggregate dependency on both, and pre-output failure at job 513.
- Changed tests retain whole-file scope for the union of available base/head
  mappings. Added tests use head mappings; deleted tests use base mappings;
  uncertain shared support or malformed/unmapped tests use whole configured
  scope. Copy-aware source classification preserves conservative fallback.
- Existing assertion edits are task-bound: one-wave strings became parsed
  two-wave graph assertions; full-scope shard counts became selected-line job
  counts; advisory aggregation now requires scope identity; six-zero selected
  ranges became explicitly not applicable; changed-test expectations became
  base/head mapping unions. I found no assertion weakened only to obtain a pass.

Three deliberate scratch-copy breakages demonstrated non-vacuity:

1. Changing first-wave `max-parallel` from 20 to 21 failed the parsed workflow
   test with `21 != 20`.
2. Reclassifying every scoreless selected result as empty failed all four
   scoreless-nonempty B-1 cases (`completed` became `not_applicable`).
3. Corrupting one retained #91 canonical fingerprint failed the independently
   recomputed fingerprint-list digest.

Main does not export the Q22 selector seam; loading candidate acceptance tests
against archived main fails at collection on the missing `_git_path_is_added`
symbol. This is an explicit differential, not acceptance evidence. Candidate
focused behavior passes, while the deliberate regressions above fail. No
unrequested allow/block or report/silence change was found in the reviewed
Q22 corpus.

## Workflow, portability, completion, and defect classes

- All five changed workflow jobs check out the exact PR head with
  `fetch-depth: 0`. Python is pinned to `3.12.13`; actions are commit-pinned;
  permissions remain `contents: read` and `actions: read`. No environment,
  secret, OIDC, package publication, or write permission was introduced.
- Actionlint, YAML/JSON parsing, Ruff on changed Python, `git diff --check`, and
  focused workflow graph tests passed.
- Broad archived owning suites reported candidate `683 passed, 7 skipped, 2
  failed` and main `587 passed, 6 skipped, 2 failed`. The same two tests fail in
  each archive because they derive their repository root from the extracted test
  location and then require `git rev-parse HEAD`; an archive has no `.git`.
  These explicit, base-identical harness failures are neither candidate passes
  nor candidate regressions.
- A Python 3.12 wheel built from the candidate archive and installed with
  `--no-deps` into a fresh environment. From an empty directory and empty home,
  both `fettle --help` and `python -m fettle --help` exited zero. The imported
  mutation module resolved from wheel `site-packages`.
- Strict `fettle completion validate --json` returned `valid: true`,
  `complete: true`, exit zero. `fettle check --all` exited zero with three
  inherited warnings in unchanged `post_edit.py` and `quality_gate.py`. The
  advisory `kgraph impact` result was stale and exited 2, so it supplies no
  impact proof.
- The complete shipped diff adds no private absolute path, home, account,
  region, model, service, or installer identity. Runtime behavior adds no new
  read or write outside repository Git/state and existing installed-tool paths;
  no user-file migration is introduced.
- The eight recurring classes were checked: shallow history, absent workflow
  tools, inherited environment, rehearsal/host parity, version/docs-only
  triggering, deleted-test claims, unsafe import/shared-state narrowing, and
  publish-capable execution. The local evidence covers all except hosted action
  and artifact-service behavior, which remains explicitly unverified.

## Not verified

- Hosted Ubuntu matrix scheduling, actual 20-worker availability, provider
  artifact upload/download/readback, and protected-check publication.
- A fresh held-out full mutation run, complete terminal killed/survived replay,
  or independent regeneration of provider-only #94/#86 generation corpora.
- Q22b scheduled-main catch-up, which the contract assigns outside Q22a.
- A fresh full repository pytest run; the owning suites and focused acceptance
  corpus were run independently.

## Findings

1. **The candidate's reviewer-reproduction table supplies abbreviated identities for scope-bound evidence.** `docs/reviews/2026-12-17/q22a-balanced-pr-scope.md:89,91` tells the reviewer to replay #88 with base `858c0bc` and #85 with base `f16a99e`, while the UX success criterion requires exact base identity and the portable fixture retains full 40-character values. Candidate replay proves the practical consequence: `--base f16a99e` emits `b328334e...`, while `--base f16a99ea9e74717d8af0ec777f06e3380283b903` emits the required `cc55ebba...`. The incorrect command is therefore not cosmetic; it deterministically manufactures contradictory evidence and caused the prior false return. Replace both abbreviated bases with `858c0bc6aeb5aeaa96bf8a87eb4cd8c69a94e869` and `f16a99ea9e74717d8af0ec777f06e3380283b903`, and state that every replay identity must be the retained full literal.
