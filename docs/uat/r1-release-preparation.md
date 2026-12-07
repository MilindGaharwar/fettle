# UAT Report: R1 Release Preparation

Date: 2026-12-07

## Runtime-boundary matrix

| Runtime | Owned capability | Direct evidence | Status |
|---|---|---|---|
| Source CLI | Strict observation import, diagnostics, atomic write | Focused CLI/parser tests and manual source invocation | PASS |
| Installed wheel | Current `-P` registration and doctor bridge | Built wheel, isolated install/init/doctor/help proof, and canary tests | PASS |
| GitHub Actions | Candidate evidence before PyPI publish | Parsed workflow invariant | PASS (static); hosted execution requires a future tag |
| Claude Code | Three authorized real-host attempts | Final attempt exited before target or trace after the selected model was retired | UNVERIFIED |
| Codex CLI | Real host observation | Exact edit and fresh Ruff F401 trace on the observed wheel | PASS |
| OpenCode | Three authorized real-host attempts | Final attempt made the exact edit but produced no Fettle trace | UNVERIFIED |
| Gemini CLI | No R1 live claim | Explicitly UNVERIFIED across changed surfaces | UNVERIFIED |

## Scenarios tested

| Scenario | Persona | Result |
|---|---|---|
| Import the policy-required fresh Codex observation | Release owner | PASS |
| Reject missing, malformed, duplicate, failed, future, stale, and unexpected input without replacing output | Release owner | PASS |
| Identify a legacy non-`-P` registration and provide `fettle init` recovery | Upgrading user | PASS |
| Accept `gates.verify.report` and explain effective repository disables truthfully | Policy owner | PASS |
| Make `publish` depend on current candidate host evidence | Release owner | PASS (static workflow proof) |
| Follow real-host runbook | Release owner | Codex PASS; Claude Code and OpenCode UNVERIFIED after three attempts |

## Live-observation boundary

The Codex PASS applies to commit
`8ed5308c5f47fe143a6aa195ec9628e57248adec` and the wheel whose SHA-256 is
`7ab2227e1b8858dcc28b8edac1bb5ce7f56817b50f98b60cc3dc42c40155aa96`.
Changes after that artifact comprise the unit-tested optional Claude model
selection and the evidence-import fallback policy, documentation, and tests.
They do not change Codex host execution, registration, transport, hook, or
adapter behavior. They have no live-host observation of their own.

The observation JSON schema records host identity, version, time, state, and a
repository-relative reference; it does not encode the commit or wheel digest.
The artifact binding above therefore comes from the retained operator record,
not from importer enforcement. Claude Code failed before reaching the target
because the selected model had been retired. Gemini CLI was not attempted.
OpenCode completed the exact edit but emitted no Fettle trace, with cause
undetermined. The policy reduction to `contract-tested` reflects those distinct
outcomes and does not imply the optional Claude model would have fixed its run.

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

**PASS WITH EXPLICIT HOST BOUNDARIES.** Automated and source-CLI UAT pass.
Codex CLI has fresh passing evidence. Claude Code, Gemini CLI, and OpenCode are
contract-tested but **UNVERIFIED** for R1. This report authorizes no merge, tag,
release, or publication.
