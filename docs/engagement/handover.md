# Handover

Kept current by the implementing agent in every pull request it opens. It
tells a reviewer or a new session what waits and in what order. No private
paths. The format is fixed by the [operating model](../operating-model.md).

Last updated: 2026-12-11, after the first `v1.15.0` publication attempt.

## Merged recently

- Q1 release-readiness and dated release content are merged on `main` at
  `a93f902`. Exact-commit CI and rehearsal passed; rehearsal preflight measured
  `13m05s`.
- Annotated tag `v1.15.0` (object `45c8fc8`) points to `a93f902`. The authorised
  one-time tag move is consumed.

## Waiting at pre-review

- Q18 five-pull-request measurement is in documentation PR #97, branch
  `q18/five-pr-mutation-cost`, commit `594291c`, tree `71ac56c`. It preserves
  changed-function counts and phase timing as non-pass because retained
  artifacts do not contain them. Q22 remains blocked.
- Q19 version-only mutation scope is PRE-REVIEW READY locally on unpushed
  branch `q19/version-only-scope`, commit `7e8076a`, tree `95cbfbf`. Full suite:
  5,688 passed, 23 skipped; built-wheel empty-home checks and final gates pass.
  It awaits `PRE-REVIEW PASSED` for that exact tree.
- Q20 same-pull-request passing-shard reuse is complete locally on unpushed
  branch `q20/pr-shard-reuse`, commit `639b3af`, tree `8a35a6a`. Engine/workflow
  suite: 535 passed, 3 skipped; built-wheel and local gates pass. A final full
  suite is running before exact-tree pre-review.
- Q21 fail-closed contextual-coverage shadow seams are complete locally on
  unpushed branch `q21/line-coverage-narrowing`, commit `eeff56e`, tree
  `f5b3423`. The mutation-engine suite passed 366 tests. No active selection,
  workflow, dependency, topology, threshold, timeout or configuration changed;
  the 500-mutant five-file paired experiment remains required before promotion.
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

- Release run `48781397733` passed preflight, build, and host evidence, then its
  publish attempts failed during an externally confirmed Sigstore Rekor outage
  with HTTP 500. Nothing is published; PyPI has no `1.15.0`. The reviewer owns
  every rerun. Do not rerun, move or recreate the tag, change `release.yml`, or
  disable attestations.
- Process defect: the checklist's provisional 30-minute preflight-timeout line
  was not closed before tagging after the `13m05s` hosted measurement. The Q1
  follow-up records this; it does not authorise a timeout change.

## Next three items

Obtain exact-tree approval and merge this release-record/queue PR; land Q18 PR
#97 on green; then submit Q19 and Q20 one at a time after exact-tree pre-review.
Build Q21's fail-closed shadow path while those reviews wait. Q22 remains
blocked.
