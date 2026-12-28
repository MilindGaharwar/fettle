# Handover

Kept current by the implementing agent in every pull request it opens. It
tells a reviewer or a new session what waits and in what order. No private
paths. The format is fixed by the [operating model](../operating-model.md).

Last updated: 2026-12-28, after OT-F1 merged through PR #110.

## Autonomous self-check

1. Current-main check: `origin/main` is `f990146`; its tree `bfbb287` exactly
   matches the independently reviewed OT-F1 tree, and project version is
   `1.15.0`.
2. Current P-item: P2, now that P1 OT-F1 is merged. Its authoritative contract
   is absent from the repository, so the supervisor must supply it before work
   starts; older, similarly named P2 items are not substitutes.
3. Merged since the prior check: OT-F1 through PR #110 as squash commit
   `f990146`; the reviewed head was `5df7dec` and the reviewed and merged tree
   is `bfbb287`.
4. Blockers: P2 awaits its authoritative supervisor contract. Q12 PR #109
   remains an open terminal non-pass after shard 166 and aggregate
   `mutation evidence` failed; no rerun or red merge is authorised. Q12
   behavior still waits for Q5 and Q9. Q10's held-out mutation timeout remains
   a non-pass and must not be retried.
5. Smallest mergeable change today: this documentation-only post-merge
   handover update; no P2 behavior starts until its exact contract is recovered.

## Merged recently

- OT-F1 merged through PR #110 at `f990146`; main tree `bfbb287` exactly
  matches the independently reviewed tree. Ordinary CI, all 129 of PR #110's
  advisory mutation shards, and aggregate `mutation evidence` passed on
  reviewed head `5df7dec` before the reviewer squash-merged it.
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

- The change-impact plan patch passed its supplied SHA-256 check and applies to
  current main. Its documentation-only pull request awaits green hosted checks.
- Q21 fail-closed contextual-coverage shadow seams are PRE-REVIEW READY locally
  on unpushed branch `q21/line-coverage-narrowing`, commit `f6ab52e`, tree
  `b1c9a7f`. The mutation-engine suite passed 371 tests and repository suite
  passed 5,686 tests with 23 skipped; built-wheel and final gates pass. No
  active selection, workflow, dependency, topology, threshold, timeout or
  configuration changed. The 500-mutant five-file paired experiment remains
  required before promotion.
- Bounded loop-feeding test doubles — stale after `main` moved; rebase required
  before review. Branch `test/bound-loop-doubles`, commit
  `1a28c8f7782ef158203e2b61e25f1995eef2d1b4`, tree
  `91e32c346c4d4a62bf7ed93471903ac538a04c2f`, 2026-12-08.
- Reporting-only gate mode — stale after `main` moved; rebase required before
  review. Branch `local/hl26-reporting-only-gates`, commit
  `a16780668578f6b17387e3b19e157401f070ab91`, tree
  `07cbfa83f5c14d315fd6c63e0bbc35c13697c697`, 2026-12-09.
- Shell-edit detection E6d — stale after `main` moved; rebase required before
  review. Branch `local/hl26-e6d-shell-edit`, commit
  `382732091ceb51163d3da0c0f4af71a45cc892ed`, tree
  `1f9a11c0a2c3905f8d8e2715e08b699701ed8e1b`, 2026-12-09.
- First-hour contract and `fettle status` — stale after `main` moved; rebase
  required before review. Branch `hl26-fh0-fh1`, commit
  `1c87b79bfc7d29b1569cc0aa49fa699e8aa7f482`, tree
  `c3b02a882473026e1d8d2d92dacf24eae429c077`, 2026-12-09.
- Review-endpoint host check — stale after `main` moved; rebase required before
  review. Branch `hl27-review-endpoint-host-check`, commit
  `6fe2b296cfbe434414de4d634c9fad2f09c7b4d3`, tree
  `b77a51ff5d732d996304a042d801a823a4a82ef5`, 2026-12-09.

## Blocked

- P2 is next under the external P1–P7 queue, but its authoritative contract is
  not present in this repository. Do not infer it from older, unrelated P2
  labels; the supervisor must supply the exact assignment before work starts.
- Q12 PR #109 remains open at `6a84f08` as a terminal CI non-pass: shard 166
  and aggregate `mutation evidence` failed. Do not rerun it or merge it red.
  Q12 behavior remains blocked until Q5 and Q9 merge.
- Q10's held-out mutation run timed out with `tool_error`. It remains a
  non-pass and must not be retried.
- Q22 remains blocked because Q18 lacks changed-function counts and phase
  timing accepted by a reviewer.
- Process defect: the checklist's provisional 30-minute preflight-timeout line
  was not closed before tagging after the `13m05s` hosted measurement. The Q1
  follow-up records this; it does not authorise a timeout change.

## Next three items

Merge this documentation-only post-OT-F1 handover update after its required
checks pass. Obtain the exact P2 contract from the external P1–P7 supervisor
queue, then begin only that item from current `main`; this strict order
supersedes the previous next-item list without marking those items complete.
Keep PR #109 and Q10 as terminal non-passes; do not add Q12 behavior until Q5
and Q9 merge.
