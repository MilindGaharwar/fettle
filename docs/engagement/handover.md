# Handover

Kept current by the implementing agent in every pull request it opens. It
tells a reviewer or a new session what waits and in what order. No private
paths. The format is fixed by the [operating model](../operating-model.md).

Last updated: 2026-12-28, after OT-F1 merged through PR #110.

## Autonomous self-check

1. Current-main check: `origin/main` is `f990146`; its tree `bfbb287` exactly matches the externally reviewed OT-F1 tree, and project version is `1.15.0`.
2. Current P-item: P2, now that P1 OT-F1 is merged. Its authoritative contract is absent from the repository and must be recovered from the external P1–P7 supervisor queue before implementation starts; similarly named historical P2 items are not substitutes.
3. Merged since the prior check: OT-F1 through PR #110 as squash commit `f990146`; the reviewed head was `5df7dec` and the reviewed and merged tree is `bfbb287`.
4. Blockers: P2 awaits its authoritative supervisor contract. Q12 PR #109 remains an open terminal non-pass after shard 166 and aggregate `mutation evidence` failed; no rerun or red merge is authorised. Q12 behavior still waits for Q5 and Q9. Q10's held-out mutation timeout remains a non-pass and must not be retried.
5. Smallest mergeable change today: this documentation-only post-merge handover update; no P2 behavior is started until its exact contract is recovered.

## Merged recently

- OT-F1 merged through PR #110 at `f990146`; main tree `bfbb287` exactly
  matches the externally reviewed tree. All ordinary CI, all 129 advisory
  mutation shards, and aggregate `mutation evidence` passed on reviewed head
  `5df7dec` before the reviewer squash-merged it.
- Q18 five-pull-request mutation evidence merged through PR #97 at `d8402d4`;
  main tree `71ac56c` exactly matches its reviewed documentation tree. Missing
  changed-function counts and phase timing remain non-pass, so Q22 is blocked.
- Q14's 34 unrun eval scenario specifications merged through docs-only PR #100
  at `f641a9f`; its reviewed and merged tree is `3983f0e`.
- The advisory graph assessment merged through docs-only PR #101 at `01a955a`;
  its reviewed and merged tree is `145f783`. It ends `PREPARATION READY`; the
  graph-direction patch remains held.
- Q19 version-only mutation scope merged through PR #98 at `3862e36`; main tree
  `731cde0` matches the externally reviewed non-document behaviour. Every
  hosted check passed and the advisory matrix dispatched zero changed shards.
- Q1 release-readiness and dated release content are merged on `main` at
  `a93f902`. Exact-commit CI and rehearsal passed; rehearsal preflight measured
  `13m05s`.
- Annotated tag `v1.15.0` (object `45c8fc8`) points to `a93f902`. The authorised
  one-time tag move is consumed.
- `v1.15.0` is published on
  [PyPI](https://pypi.org/project/finefettle/1.15.0/) and as a
  [GitHub release](https://github.com/MilindGaharwar/fettle/releases/tag/v1.15.0).
  Workflow run `48781397733` attempt 3 published the distributions. Its public
  canary failed because it installed the wheel with `--no-deps`; the skipped
  public governance canary and GitHub release were completed manually after the
  public artifacts, attestations, clean installation, both launch modes, and
  demo passed. The retained evidence is in
  [`docs/reviews/2026-12-12/v1.15.0-manual-completion.md`](../reviews/2026-12-12/v1.15.0-manual-completion.md).
- Q14's 34 unrun eval scenarios merged through PR #100 at `f641a9f`.
- The advisory graph assessment merged through PR #101 at `01a955a`; the held
  graph-direction patch is superseded and must not be applied.

## Active

- The change-impact and eval-pilot contracts are on the documentation-only
  branch `docs/change-impact-plan-2026-12-13`, commit `daa9c75`, tree
  `01485f4`. Their two immutable patches applied in order and their five
  patch-owned blobs remain exact. The branch predicts zero mutation shards.
- Release/rehearsal parity remains local at commit `e828238`, tree `696a3a5`.
  It must be restacked on merged Q19 and pass renewed exact-tree external
  review before push. No release or rehearsal workflow has been dispatched.
- Q20 same-pull-request passing-shard reuse remains local on branch
  `q20/pr-shard-reuse`, commit `43a90f278e41354e49a03d7a6c74ec3aca292dae`,
  tree `28aeedaeee0a680cfde68bc3c87275cbd444513a`, stacked on the
  earlier Q19 head. An internal sub-agent review passed that exact tree; this is
  not the owner's required external pass. Q20 must be restacked after Q19,
  receive fresh exact-tree evidence, and wait for an external pass before push.
- G0's read-only measurement is local at commit `b1cbf09`, tree `7982593`;
  direct-caller recall was `0/67` because terminal names were not linked to
  qualified definitions. G1's sealed contract and corpora are local at
  `ba2737b`, tree `6cc93cf`; independent adjudication found 213 real caller
  sites across 48 functions. Its answer key stays withheld from the future G4
  builder. The owner-approved threshold and source-spot-check rules still need
  to be recorded without altering or redrawing the sealed sample.
- EV-P0 remains local at fixture commit `83076b2` and runner commit `dd8ed46`.
  It launched no agent. It is not ready: no-agent cases do not yet execute the
  published Fettle mechanisms, and the runner detects but does not prevent
  arbitrary writes outside its scratch directory.

## Waiting at pre-review

- Q12 group-one preparation is AUTHOR PREPARATION READY locally and unpushed on
  branch `docs/q12-group1-preparation-current-main`, commit `6a84f08`, tree
  `61a210b`. It hardens the earlier Fable-returned inventory by pinning all 50
  rows, exact class/decision/reason distributions, unique IDs and command
  strings, owning seams, and ten ordinary near-neighbors. Twelve focused tests
  cover eight weakening mutations, exact synthetic materialization, owning-seam
  replay, and composed replay. A history-required capture archives exact
  baseline `38dc370`, proves the subprocess imports that archive, and reproduces
  all 60 decisions with digest `3a4f829`; Ruff, JSON validation, diff hygiene,
  commit hooks, and changed-file Fettle pass. No corpus shell string was
  executed and no guard behavior changed. The future output oracle remains
  explicitly pending Q5/Q9. A requested second Fable review is unavailable: one
  request timed out and one bounded retry returned no visible text, so no Fable
  approval is claimed. Strict completion remains non-passing on the same ten
  inherited stale scope digests; the ambient kgraph index is stale and boundary
  mode reports 13 inherited findings. Independent exact-tree review remains
  required before calling the preparation approved. Behavior remains blocked
  until Q5 and Q9 merge.
- Q13 installed-command assertion is PRE-REVIEW READY locally on unpushed
  branch `fix/q13-installed-command-assertion`, commit `993875d`, tree
  `1600dae`. It was merged forward without rewriting its six concern-separated
  commits. The exact candidate passed 82 workflow tests and the full repository
  suite with 5,896 passed and 23 skipped; strict completion, Ruff, changed-file
  Fettle, a failing exact-`origin/main` contrast, and a newly built-wheel
  `fettle doctor --json` receipt passed. The first post-merge full run omitted
  the venv from `PATH` and remains a harness non-pass; the corrected run passed.
  Push waits for independent exact-tree review and because PR #105 owns the
  advisory-matrix lane.
- L0 baseline and housekeeping is locally current on unpushed branch
  `docs/l0-baseline-current-main`, commit `7683920`, tree `bebdeef`. The dated
  baseline, issue #45 owner draft, and R1 status corrections pass seven document
  tests, strict completion, and Fettle. A 2026-12-21 API reading is appended
  rather than replacing history; forks had decreased from one to zero. The
  worktree also contains pre-existing untracked Q11 review bundles, which were
  not modified or committed.
- G0 external-caller remeasurement is current on unpushed branch
  `docs/g0-external-callers`, commit `4e1e8a0`, tree `110467f`. Its pinned,
  disposable-index measurement remains historical: 51,450 call edges, zero
  resolved, and zero caller recall on the frozen sample. The merge-forward
  candidate passed 104 document/completion/work-item/plan tests, strict
  completion, and changed-document Fettle. The ambient kgraph index remains
  stale and is not claimed as evidence.
- G1 contract, interface, sealed corpora, and frozen thresholds are current on
  unpushed branch `docs/g1-impact-contract-public`, commit `5725c13`, tree
  `b182c9f`. The held-out caller and pull-request corpus digests reproduce as
  `73f8e59` and `3563771`; four schema examples validate and a false `none`
  outcome with one unknown is rejected. The stale “proposed” status wording was
  aligned with the owner's 2026-12-13 freeze. Independent adjudication remains
  required before later G4 promotion.
- The R2a false-block corpus is current on unpushed branch
  `docs/r2a-false-block-corpus`, commit `7981be1`, tree `b657974`. Merge-forward
  preserved every externally sealed corpus byte and aggregate digest
  `c0642a6`; all five static tests, strict completion, and changed-file Fettle
  pass. The external seal applies to the corpus bytes, not as independent
  exact-tree approval of the merged branch.
- The weekly friction distillation is current on unpushed branch
  `docs/friction-distillation-2026-12-09`, commit `c39c3f0`, tree `ea4c70a`.
  Its chronology now distinguishes December 9 release-candidate work from the
  December 11 v1.15.0 publication. It passed 104 document gates, strict
  completion, and changed-document Fettle without adding private log details.
- Q11 control-plane core is PRE-REVIEW READY locally on unpushed branch
  `fix/q11-control-plane-current-main`, commit `89f8dac`, tree `038c9b6`.
  Its four required behavior commits pin the session root, pin the installed
  interpreter, protect enabled gate floors, and report active-session writes to
  external policy/hook files; later review commits preserve compatibility and
  harden session-ID and symlink attribution. The full exact-tree suite passed
  5,869 tests with 23 skips and two Rust failures reproduced identically on
  exact `origin/main`; strict completion, changed-file Fettle/Ruff, portability,
  a rebuilt-wheel four-host install, and manifest-only preparation passed, with
  256 advisory shards predicted. A no-stake review of the exact candidate found
  no concrete defect; it is not independent verification. Live hosted-agent
  execution, indirect writes absent from hook events, and concurrent first-event
  recording remain reviewer/runtime evidence. Push waits for independent
  exact-tree review and because open PR #105 owns the advisory-matrix lane.
- Q9 FH-2 message standard is PRE-REVIEW READY locally on unpushed branch
  `fix/q9-message-standard-current-main`, commit `4068be2`, tree `05e98f4`.
  The merge-forward implementation passed 5,874 tests with 23 skips, the
  retained 54-message differential preserves decisions and states while
  reducing 11,541 old bytes to 9,165 candidate bytes, and the source-tree and
  built-wheel installed boundaries passed in both launch modes. Exact-head
  preparation predicts 256 advisory shards. Strict completion remains
  non-passing on the same ten inherited stale scope digests reproduced on
  exact `origin/main`. Push waits for independent exact-tree review and because
  open PR #105 owns the advisory-matrix lane.
- Q8 review-endpoint host authorization is PRE-REVIEW READY locally on unpushed
  branch `fix/q8-review-endpoint-current-main`, commit `bc975c6`, tree
  `ea1b245`. The exact merge-forward implementation passed 5,868 tests with 23
  skips, a reproducible 30-execution differential with ten intended no-send
  changes and five unchanged pairs, and built-wheel repository-only/trusted-host
  UAT. Exact-head preparation predicts 19 advisory shards. Push waits for
  independent exact-tree review and because open PR #105 owns the
  advisory-matrix lane.
- Q7 first-hour contract and `fettle status` is PRE-REVIEW READY locally on
  unpushed branch `hl26-fh0-fh1`, commit `5d0db68`, tree `d6a924e`. The exact
  implementation candidate passed 5,869 tests with 23 skips, the built-wheel
  empty/configured/malformed UAT, a 12-execution merge-base differential, and a
  30-run 86.71 ms p95 latency check; exact-head preparation predicts 112
  advisory shards. JSON lists every open config and installed-host registration
  obligation until owning evidence closes it. Push waits for independent review
  and because open PR #105 owns the advisory-matrix lane.
- Q6 shell-edit detection is PRE-REVIEW READY locally on unpushed branch
  `fix/q6-shell-edit-current-main`, commit `3cab257`, tree `6a9d314`.
  The exact candidate passed 5,887 tests with 23 skips, passed a reproducible
  30-execution merge-base differential, remained under the 400 ms p95 budget
  here and in a 5,000-file repository, and predicts 51 advisory shards. Push
  waits for independent review and because open PR #105 owns the matrix lane.
- Q5 reporting-only gate mode is PRE-REVIEW READY locally on unpushed branch
  `fix/q5-reporting-only-current-main`, commit `716adad`, tree `e9336ac`.
  The exact candidate passed 5,875 tests with 23 skips, reproduced the
  36-execution installed-dispatcher differential, and predicts 119 advisory
  shards. Push waits for independent review and because open PR #105 owns the
  advisory-matrix lane.
- Q4 review-practice checks are PRE-REVIEW READY locally on unpushed branch
  `ci/q4-review-practice`, commit `9701382`, tree `c6bffa4`. The final
  repository suite passed 5,867 tests with 23 skips; exact workflow
  preparation predicts 256 advisory shards. The internal adversarial review is
  recorded in `docs/reviews/2026-12-20/q4-internal-review.md`. Push waits for
  independent review and because open PR #105 owns the advisory-matrix lane.
- The change-impact plan patch passed its supplied SHA-256 check and applies to
  current main. Its documentation-only pull request awaits green hosted checks.
- Q21 fail-closed contextual-coverage shadow seams are PRE-REVIEW READY locally
  on unpushed branch `q21/line-coverage-narrowing`, commit `f6ab52e`, tree
  `b1c9a7f`. The mutation-engine suite passed 371 tests and repository suite
  passed 5,686 tests with 23 skipped; built-wheel and final gates pass. No
  active selection, workflow, dependency, topology, threshold, timeout or
  configuration changed. The 500-mutant five-file paired experiment remains
  required before promotion.
- Smarter ordinary CI is current and locally ready on branch
  `ci/q15-smarter-ordinary-ci`, commit `cdac44d`, tree `69f87ee`. The two
  changed test modules passed 228 tests with 3 skips; exact workflow
  preparation predicts 256 advisory shards. Push waits because open PR #105
  still owns the single advisory-matrix pull-request lane.
- Bounded loop-feeding test doubles are current and locally ready on branch
  `test/bound-loop-doubles-current-main`, commit `159e33a`, tree `cb8b2e3`.
  The changed module passed 174 tests with 3 skips; exact workflow preparation
  predicts 252 advisory shards. Push waits because open PR #105 still owns the
  single advisory-matrix pull-request lane.
- Reporting-only gate mode — stale after `main` moved; rebase required before
  review. Branch `local/hl26-reporting-only-gates`, commit
  `a16780668578f6b17387e3b19e157401f070ab91`, tree
  `07cbfa83f5c14d315fd6c63e0bbc35c13697c697`, 2026-12-09.
- Shell-edit detection E6d — stale after `main` moved; rebase required before
  review. Branch `local/hl26-e6d-shell-edit`, commit
  `382732091ceb51163d3da0c0f4af71a45cc892ed`, tree
  `1f9a11c0a2c3905f8d8e2715e08b699701ed8e1b`, 2026-12-09.

## Blocked

- P2 is next under the external P1–P7 queue, but its authoritative contract is
  not present in this repository or retained session evidence. Do not infer it
  from older, unrelated P2 labels; recover the exact supervisor assignment
  before starting work.
- Q12 PR #109 remains open at `6a84f08` as a terminal CI non-pass: shard 166
  and aggregate `mutation evidence` failed. Do not rerun it or merge it red.
- Q12 guards is authorised but not yet unblocked: its queue entry depends on Q5
  reporting-only mode and Q9 message standard, both still local at pre-review.
  Do not build Q12 against unmerged dependency behavior as if it were current
  `main`. Group-one scenario/corpus preparation is recorded locally at
  `d45e3bd` and returned for preparation rework in
  `docs/reviews/2026-12-21/q12-group1-fable-supervisory-report.md`; it does not
  unblock behavior.
- Q10 base-authoritative reusable CI policy is locally committed and unpushed
  at `96d4ff67c9130617d6e01a4b8c8cdfa9b7af2590`, tree
  `d1cf28c32a4c13b719fc2ccc923ee8f81d76b8e0`. Exact-commit focused evidence
  passed 422 tests with 3 skips; a built wheel passed both init launch modes and
  the installed action boundary; manifest-only preparation predicts 256
  advisory shards. An accidental held-out `fettle mutation run --changed`
  timed out after 600 seconds with `tool_error` and initially left one mutant;
  the source was restored from the run-created backup and all post-restoration
  focused, Ruff, Fettle, wheel, actionlint, residue, and exact-commit checks
  passed. The held-out timeout remains non-pass and was not retried. Strict
  completion also remains non-passing on the same ten inherited stale scope
  digests. Q10 must not be called PRE-REVIEW READY or pushed; PR #105 also owns
  the advisory-matrix lane.
- Q22 remains blocked because Q18 lacks changed-function counts and phase
  timing accepted by a reviewer.
- Process defect: the checklist's provisional 30-minute preflight-timeout line
  was not closed before tagging after the `13m05s` hosted measurement. The Q1
  follow-up records this; it does not authorise a timeout change.

## Next three items

Merge this documentation-only post-OT-F1 handover update after its required
checks pass. Recover the exact P2 contract from the external P1–P7 supervisor
queue, then begin only that item from current `main`. Keep PR #109 and Q10 as
terminal non-passes; do not add Q12 behavior or populate its future oracle
until Q5 and Q9 merge.
