# UAT Report: R1 Release Preparation

Date: 2026-12-05

## Runtime-boundary matrix

| Runtime | Owned capability | Direct evidence | Status |
|---|---|---|---|
| Source CLI | Strict observation import, diagnostics, atomic write | Focused CLI/parser tests and manual source invocation | PASS |
| Installed wheel | Current `-P` registration and doctor bridge | Built wheel, isolated install/init/doctor/help proof, and canary tests | PASS |
| GitHub Actions | Candidate evidence before PyPI publish | Parsed workflow invariant | PASS (static); hosted execution requires a future tag |
| Claude Code | Real host observation | Owner runbook only; execution unauthorized in HL-20 | OWNER ACTION |
| Codex CLI | Real host observation | Owner runbook only; execution unauthorized in HL-20 | OWNER ACTION |
| OpenCode | Real host observation | Owner runbook only; execution unauthorized in HL-20 | OWNER ACTION |
| Gemini CLI | No R1 live claim | Explicitly UNVERIFIED across changed surfaces | UNVERIFIED |

## Scenarios tested

| Scenario | Persona | Result |
|---|---|---|
| Import three fresh passing observations | Release owner | PASS |
| Reject missing, malformed, duplicate, failed, future, stale, and unexpected input without replacing output | Release owner | PASS |
| Identify a legacy non-`-P` registration and provide `fettle init` recovery | Upgrading user | PASS |
| Accept `gates.verify.report` and explain effective repository disables truthfully | Policy owner | PASS |
| Make `publish` depend on current candidate host evidence | Release owner | PASS (static workflow proof) |
| Follow real-host runbook | Release owner | OWNER ACTION; deliberately not run |

## Accessibility

- Terminal and Markdown only; browser/mobile/axe/visual checks are not
  applicable.
- Status uses explicit `PASS`, `FAIL`, `OWNER ACTION`, and `UNVERIFIED` words.
- Commands are keyboard-copyable and headings provide linear navigation.

## Adviser challenge

The consented sanitized adviser review is retained at
`~/.local/share/fettle/phases/hl20/adviser-review.txt`. Reproduced concerns led
to guarded fresh directories, no recursive cleanup, per-host target names,
run-time boundaries, retained exit/timing metadata, evidence digests, output
redaction instructions, and an explicit lack of unpublished-wheel binding.
Claims already contradicted by direct code inspection were not adopted.

## Bugs found

| Severity | Description | Resolution |
|---|---|---|
| P1 | Raw-output retention could expose account data | Added private-directory and redaction protocol |
| P1 | Trace matching lacked an explicit run-start boundary | Added start/end timestamps and unique host target paths |
| P1 | Installed canary still accepted pre-`-P` registration | Updated exact installed command contract and regression test |
| P2 | Repository disabled checks were falsely labeled ignored without a floor | Removed false ignored diagnostic; effective provenance remains visible |

The final repository-wide Fettle scan completed with no tool errors and three
pre-existing warning-only `debug-print-statement` findings in unchanged files:
`fettle/post_edit.py:345`, `fettle/post_edit.py:384`, and
`fettle/quality_gate.py:530`.

## Decision

**FIXED IMPLEMENTATION; OWNER ACTION REMAINS.** Automated and source-CLI UAT
pass. R1 itself is not release-ready until the owner runs the three real-host
observations and imports fresh evidence. This report does not claim those runs.
