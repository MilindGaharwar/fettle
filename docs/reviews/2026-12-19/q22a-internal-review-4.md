# Q22a internal review 4 — candidate `7c07a36`

## Verdict

**INTERNAL PASS.** Candidate commit
`7c07a364953d92eaf3ee121796605ab4080316db`, exact reviewed candidate tree
`63943bfc4cc810b3a70d1c0d7e03780625e3a364`, repairs the two prior actionable
review findings and passes the independent Q22a checks below. The later commit
that contains this review record is not the reviewed candidate and necessarily
has a different tree.

The base is `08f61c1a5f2aa1687188fcc6be5ad272993d1319`; it is an ancestor of the
candidate. The checkout was clean at entry, and both package declarations retain
version `1.15.0`. I did not push, merge, or spend a held-out full mutation run.

## Prior findings and repair isolation

- Review 1's real changed-test contract contradiction is repaired. The normative
  behavior table, UAT scenarios, work queue, implementation, and tests now agree:
  added tests retain head-mapped whole-file scope, base/head mappings are united
  when both exist, and uncertain shared or malformed test evidence falls back to
  whole configured scope rather than deferring to Q22b.
- Review 3's real reproduction defect is repaired. The #88 and #85 bases in
  `docs/reviews/2026-12-17/q22a-balanced-pr-scope.md` are now their complete
  retained 40-character literals, and the instructions explicitly prohibit Git
  abbreviations because the supplied literal is part of scope identity.
- Review 2's reported #85 digest conflict was not an executable candidate defect.
  It followed the formerly abbreviated documentation. The full base literal
  reproduces `cc55...`; the abbreviated literal reproduces `b328...` because the
  literal itself is digest-bound.
- The diff from returned candidate `1138687c2c2bf141e27615ae145b65035c1b5545`
  to this candidate changes only that reproduction guidance and adds immutable
  review 3. No production, workflow, fixture, or test behavior changed during
  this repair, and all earlier reviews remain unchanged.

## Independent five-PR replay

I extracted the exact candidate with `git archive`, cloned history separately,
and ran from a third neutral directory with fresh output, home, and state
directories. Before replay, the harness asserted that
`fettle.mutation_test.__file__` was the archived candidate module, not the
historical checkout or current worktree. Every supplied head and base was the
retained full 40-character literal.

| PR | Files | Selected lines | Jobs | Scope digest |
|---:|---:|---:|---:|---|
| 94 | 204 | 47,324 | 256 | `7327c7738bbdf0447e1793305f0058e70d08403a6bdaa3f06411819a076e7378` |
| 91 | 5 | 1,797 | 273 | `1c0cd5e2736cbf3661c4a4c9db3bc0f6dc554c8e36d85a1c816b101b18fade2d` |
| 88 | 0 | 0 | 0 | not applicable |
| 86 | 202 | 46,680 | 256 | `54ffcff59fb5940121472e7c41b9760d9081a4ac24f49eead3b0d332de708155` |
| 85 | 11 | 5,124 | 90 | `cc55ebba08755c02687cca4884c8ca50af93c5d04d8c08e1798fb130a4e00cad` |

These identities, topology counts, modes, and fallback evidence equal
`tests/fixtures/q22a_repaired_replay_evidence.json`, whose independently checked
SHA-256 is
`0cd9ee2e22352467f153b5506e14d903b9ae765b454b0b49852d6783c4494d80`.
The fixture binds all five commit/tree pairs and generated evidence. #91 and #85
retain complete canonical fingerprint arrays with zero collisions; #94 and #86
retain provider-bound full-configured-corpus evidence. PR #88 independently
reproduces exact zero scope. PR #85 independently reproduces the required exact
digest with base `f16a99ea9e74717d8af0ec777f06e3380283b903`.

The queue acceptance line is therefore met for Q22a's split contract: the
reviewer reproduced the five-PR table, and only #88 has unchanged tests under the
repaired classification, with `0 <= 44,025` mutants. Exact identity and portable
generation evidence are retained. Q22b separately owns the scheduled-main run.

## Acceptance behavior and differential review

- The owning suites reported `689 passed, 3 skipped`. A focused independent
  acceptance selection reported `86 passed, 606 deselected`. It exercises
  definition shapes, changed-test base/head union, added and deleted tests,
  malformed and shared-support fallback, pure additions, copies, renames, dirty
  worktrees, replacement objects, scope substitution, projection, reuse,
  aggregation, B-1, workflow topology, and portable historical evidence.
- B-1 uses all six terminal counters: `killed`, `survived`, `timeout`,
  `suspicious`, `untested`, and `skipped`. Six zeros alone produce successful
  `not_applicable`, exact `No mutants in range`, and `score: null`. Timeout-only,
  suspicious-only, untested-only, and skipped-only selected results remain
  `completed`, preserve their counts and policy reasons, and remain scoreless;
  skipped-only remains a non-pass.
- Parsed workflow tests prove 256/257/512 dispatch across two globally indexed
  sequential waves, `max-parallel: 20` and 360-minute timeout in both, identical
  worker steps, an `always()`-reachable second wave, aggregation over both, and
  explicit pre-fanout rejection at 513 jobs. Whole-configured fallback retains
  the existing 256-shard topology.
- Scope records bind immutable head/base/merge-base, source and diff digests,
  policy, normalized ranges, and ordered manifest digests. Execution, reuse,
  projection, and aggregation reject missing, stale, malformed, partial,
  overlapping, out-of-bounds, or substituted scope evidence.
- The full base-to-candidate diff deletes no test file or test function. Existing
  assertion changes are task-bound: one-wave text checks became parsed two-wave
  graph checks; full-shard counts became selected-line job counts; aggregation
  now requires scope identity; six-zero workers became explicitly not
  applicable; and changed-test expectations now preserve the base/head mapping
  union. No assertion was weakened merely to obtain a pass.
- Main lacks the Q22 selector seam, so candidate acceptance tests cannot simply
  be imported against main. The retained behavior corpus instead identifies all
  intended changes, preserves prior Q19/Q20/Q21 fail-closed contracts, and pairs
  candidate passes with deliberate negative mutations. I found no unexplained
  allow/block, report/silence, narrowing/widening, or dispatch difference.

Three scratch-only breakages demonstrated that the evidence is fallible:

1. Raising first-wave `max-parallel` from 20 to 21 failed the parsed workflow
   assertion with `21 != 20`.
2. Treating every scoreless selected result as empty failed all four
   scoreless-nonempty B-1 cases because `completed` became `not_applicable`.
3. Replacing one retained #91 canonical fingerprint with zeros failed the
   independently recomputed fingerprint-list digest assertion.

## Workflow safety, portability, and completion

- Every changed PR job checks out the exact pull-request head with
  `fetch-depth: 0`. Python is pinned to `3.12.13`; actions are commit-pinned;
  workflow permissions remain `contents: read` and `actions: read`. No secret,
  environment, OIDC, package publication, or write permission was introduced.
- The eight recurring defect classes were checked: shallow history, missing
  workflow tools, inherited environment, rehearsal/host parity,
  version/docs-only triggering, deleted-test claims, unsafe import/shared-state
  narrowing, and publish-capable execution. Local evidence covers all except
  hosted runner and artifact-service behavior stated below.
- A wheel built from the exact candidate archive and installed with `--no-deps`
  in a fresh Python 3.12 environment. From an empty directory and empty home,
  `fettle --help` and `python -m fettle --help` both exited zero. The imported
  `fettle.mutation_test` path resolved from the wheel environment's
  `site-packages`.
- The shipped diff introduces no private absolute/home path, account, region,
  model, service, or installer identity. It adds no new user-file read/write or
  migration contract beyond existing repository Git/state and installed-tool
  behavior.
- Actionlint, Ruff on changed Python, `git diff --check`, and strict
  `fettle completion validate --json` passed; completion returned `valid: true`
  and `complete: true`. `fettle check --all` exited zero with three inherited
  warnings in unchanged `fettle/post_edit.py` and `fettle/quality_gate.py`.
  `kgraph impact` declared its index stale and exited 2, so it provides no proof.

## Not verified

- Hosted Ubuntu matrix scheduling, actual 20-worker availability, artifact
  upload/download/readback, and protected-check publication.
- A fresh held-out full mutation campaign, complete terminal killed/survived
  replay, or independent regeneration of provider-only #94/#86 corpora.
- Q22b's scheduled-main catch-up, which is expressly outside Q22a.
- A second no-stake subreview in this review session; the harness rejected the
  request at its subagent-depth limit. The retained prior adversarial reviews,
  independently rerun negatives, and this exact-tree review do not turn that
  unavailable check into pass evidence.

## Findings

INTERNAL PASS 63943bfc4cc810b3a70d1c0d7e03780625e3a364
