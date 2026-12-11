# Release record and autonomous-operation review

Scope: documentation only. This record closes stale handover and queue state,
lands the owner-supplied pipeline authorization patch with SHA-256
`a2704b262b72496c7fe3d7891aa666ba5388d63b7d740657bfa8ac8ef5363e94`,
and records the operating rules supplied on 2026-12-11.

## Release evidence

- `main`: `a93f9020a9df57d9e91e89d30e94511a96c3a1d4`.
- Annotated `v1.15.0` tag object: `45c8fc82c3ff9a894da2cabb70d78636475e9cbc`;
  peeled commit equals `main`.
- Exact-commit rehearsal `48773321317`: all three jobs passed; preflight ran
  for `13m05s`.
- Release run `48781397733`, attempts 1 and 2: preflight, build, and host
  evidence passed; publication failed during the external Sigstore Rekor HTTP
  500 outage. Attempt 3 later published the wheel and sdist before its public
  canary failed because the demo installation omitted declared dependencies.
- On 2026-12-12, the skipped public governance canary passed against the public
  wheel in `python:3.11-slim`; clean installation, both launch modes, both demos,
  artifact identity, and attestations also passed. The GitHub release was then
  completed manually without rerunning the workflow or moving the tag. See the
  [manual-completion evidence](../2026-12-12/v1.15.0-manual-completion.md).
- The tag, release workflow, attestations, thresholds, timeouts, mutation
  configuration, and `.fettle.toml` were unchanged by the recovery.

## Process defect

The release checklist required the provisional 30-minute preflight timeout to
be replaced by the hosted measurement plus an agreed margin before
publication. The `13m05s` measurement was recorded, but that line was not
closed before tagging. The queue now carries a follow-up. This change does not
choose a margin or authorize a timeout change.

## Differential and evidence checks

- The changed files are documentation only. No runtime decision or output
  changes.
- Before this change, the handover said Q1 was still at pre-review and the old
  failed release commit awaited recovery. After it, the exact current tag,
  release attempts, ownership boundary, and publication state are recorded.
- Before this change, Q15 and Q18 to Q22 were absent from repository
  authorization. The supplied patch adds their exact scope and fail-closed
  constraints; its digest was checked before application.
- No existing test or assertion is edited or deleted.
- No repository document gains a private path, account, region, or model
  identifier.

## Adviser findings

The adviser was given the actual operating model, review playbook, work queue,
handover, requirements, and then the final diff. Two final-review requests
returned no visible findings, so they provide no affirmative evidence and do
not replace independent review. The author directly checked the named
contradiction boundaries against the reviewer brief, run-attempt API, remote
tag, PyPI endpoint, supplied patch digest, and queue text.

## Not yet verified

- Publication is complete; release/rehearsal parity repair remains open.
- Q18 figures are not accepted yet. Historical evidence records 299.1
  engine-hours and 55,040 mutants before the advisory-scope exclusion, and
  89.6 engine-hours/5h23 elapsed after it, but it does not cover the last five
  code pull requests or retain the post-change mutant count and exact revision.
  Q22 remains blocked.
- This author is not the independent verifier of the documentation change.
