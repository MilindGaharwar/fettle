# Handover

Kept current by the implementing agent in every pull request it opens. It
tells a reviewer or a new session what waits and in what order. No private
paths. The format is fixed by the [operating model](../operating-model.md).

Last updated: 2026-12-10, by the implementing agent for Q1.

## Merged recently

- Release R1 content (version 1.15.0) on `main` at `888af8a`. Not yet
  published: the release workflow needs a release-notes file; recovery is in
  progress.

## Waiting at pre-review

- Release-readiness preflight and no-publish rehearsal (Q1) was returned again
  after local commit `ca24e42`; no push occurred. The B-1 repair makes ordinary
  release-condition tests independent of repository history and reserves exact
  incident replay for full-history release preflight, where missing objects are
  a failure rather than a skip. The complete depth-1 suite passed 5,655 tests
  with 44 skipped on immutable implementation commit `775619c`; the final
  evidence-only commit still needs the same exact-tree rerun and independent
  pre-review. It must not be pushed until that exact tree receives
  `PRE-REVIEW PASSED`.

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

- Q1 hosted timing, exact-merged-`main` rehearsal, and release publication wait
  for Q1 pre-review, push, and merge. The authorized one-time `v1.15.0` tag
  move must not occur before those gates pass.

## Next three items

Finish Q1 pre-review and merge; rehearse exact merged `main` and publish R1;
then resume Q18 mutation-timing evidence in the authorized queue order.
