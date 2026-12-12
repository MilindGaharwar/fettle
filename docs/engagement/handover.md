# Handover

Kept current by the implementing agent in every pull request it opens. It
tells a reviewer or a new session what waits and in what order. No private
paths. The format is fixed by the [operating model](../operating-model.md).

Last updated: 2026-12-12, during Q19 shallow-history and process-check repair.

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
  its earlier tree, but exact-head CI run `48928236508` exposed
  that the real `888af8a` and `ea9cac7` replay tests cannot run from the default
  shallow checkout. The owner returned that correction: default tests must use
  synthetic repositories, and exactly one named required CI job must own real
  history. The local replacement removes full-history fetches from ordinary
  test, coverage, and release-preflight jobs; adds a required isolated depth-one
  full-suite job; and gives one named required job the real replays. It also
  makes a literal `pyproject.toml`-only version edit zero scope while preserving
  full scope for module-only or mixed edits. Affected modules pass 610 tests
  with 3 skipped. Two clean-clone attempts were non-passes and exposed that the
  new shallow job also needed the ordinary job's editable candidate install;
  its regression contract now passes. The third attempt completed in 13m51s
  with 5,702 passes, 34 skips, and one false topology-test failure; that test now
  parses the coverage job structurally. The three-attempt limit is reached, so
  the author will not run a fourth held-out suite. An independent exact-tree
  shallow/full pass, wheel evidence, and external pre-review remain pending; no
  push is permitted before the owner relays an exact external pass.
- Q20 same-pull-request passing-shard reuse remains local on branch
  `q20/pr-shard-reuse`, commit `43a90f278e41354e49a03d7a6c74ec3aca292dae`,
  tree `28aeedaeee0a680cfde68bc3c87275cbd444513a`, stacked on the
  earlier Q19 head. An internal sub-agent review passed that exact tree; this is
  not the owner's required external pass. Q20 must be restacked after Q19,
  receive fresh exact-tree evidence, and wait for an external pass before push.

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

Finish Q19's shallow-history/process-check correction and announce it as
PRE-REVIEW READY; update PR #98 only after the owner relays an external exact-tree
pass. Build the authorised release/rehearsal parity repair while Q19 waits. Then
restack Q20 and Q21 in order; keep Q22 blocked pending accepted Q18 figures.
