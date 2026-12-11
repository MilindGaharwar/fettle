# Handover

Kept current by the implementing agent in every pull request it opens. It
tells a reviewer or a new session what waits and in what order. No private
paths. The format is fixed by the [operating model](../operating-model.md).

Last updated: 2026-12-12, after Q19 exact-head CI diagnosed shallow history.

## Merged recently

- Q18 five-pull-request mutation evidence merged through PR #97 at `d8402d4`;
  main tree `71ac56c` exactly matches its reviewed documentation tree. Missing
  changed-function counts and phase timing remain non-pass, so Q22 is blocked.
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

## Active

- Q19 version-only mutation scope is open as PR #98. Independent review passed
  commit `d46a219`, tree `782dcf8`, but exact-head CI run `48928236508` exposed
  that the real `888af8a` and `ea9cac7` replay tests cannot run from the default
  shallow checkout. A local correction gives only the `test` and `coverage`
  jobs full history and adds a workflow contract. Its first frozen tree passed
  5,708 tests with 23 skipped plus wheel and completion gates; it must pass the
  final evidence-complete exact-tree run and independent pre-review before
  another push.
- Q20 same-pull-request passing-shard reuse remains local on branch
  `q20/pr-shard-reuse`, commit `747fe60`, tree `4a45c60`, stacked on Q19's
  additive reviewed commit `aee5294`. Its final-stacked workflow/mutation module
  suite passed 575 tests with 3 skipped. Its first frozen final-stack run passed
  5,727 tests with 23 skipped plus wheel and completion gates, but independent
  review returned it because failed-run raw fallback accepted copied successful
  `reuse_provenance`. The local correction rejects pre-chained reports from
  failed candidates. Its first corrected frozen tree passed 576 module tests
  with 3 skipped and 5,728 repository tests with 23 skipped plus wheel and final
  gates, but re-review found that explicit null provenance was treated as
  absent. The second correction rejects the field by presence and needs fresh
  exact-tree gates and independent pre-review. Its first frozen run passed 579
  module tests with 3 skipped and 5,731 repository tests with 23 skipped plus
  wheel and final gates; the evidence-complete rerun remains.

## Waiting at pre-review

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

- Q22 remains blocked because Q18 lacks changed-function counts and phase
  timing accepted by a reviewer.
- Process defect: the checklist's provisional 30-minute preflight-timeout line
  was not closed before tagging after the `13m05s` hosted measurement. The Q1
  follow-up records this; it does not authorise a timeout change.

## Next three items

Finish Q19's shallow-history correction and obtain a new exact-tree pre-review;
update PR #98 only after it passes. Then restack and verify Q20, keeping it local
until its own exact-tree pre-review passes. Keep Q21 local and unreviewed; keep
Q22 blocked.
