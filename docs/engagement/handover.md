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

- Q18 measurement is in progress on branch `hl30/q18-mutation-timing` at
  `4ee6a79`; it has no Q18-specific commit yet. Inherited historical evidence
  records 299.1 engine-hours/55,040 mutants before the 2026-11 advisory-scope
  exclusion and 89.6 engine-hours/5h23 elapsed after it, but does not cover the
  new contract's last five code pull requests and lacks retained post-change
  mutant counts/revision binding. These are context, not accepted Q18 figures.
- Q19 version-only mutation scope is starting from `a93f902` on unpushed branch
  `q19/version-only-scope`; no item commit or tree exists yet.
- Q20 pull-request shard reuse is starting from `a93f902` on unpushed branch
  `q20/pr-shard-reuse`; no item commit or tree exists yet.
- Q21 per-mutant covering-test selection is starting from `a93f902` on unpushed
  branch `q21/line-coverage-narrowing`; no item commit or tree exists yet.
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

Close this release-record and queue-pipeline pull request; print Q18's frozen
mutation figures for acceptance; then build Q19 to Q21. Q22 waits for
acceptance of Q18's figures.
