# UAT Report: R1 Release Preparation

Date: 2026-12-07

## Runtime-boundary matrix

| Runtime | Owned capability | Direct evidence | Status |
|---|---|---|---|
| Source CLI | Strict observation import, diagnostics, atomic write | Focused CLI/parser tests and manual source invocation | PASS |
| Installed wheel | Current `-P` registration and doctor bridge | Built wheel, isolated install/init/doctor/help proof, and canary tests | PASS |
| GitHub Actions | Release evidence before PyPI publish | Parsed workflow invariant | PASS (static); hosted execution requires a future tag |
| Claude Code | Real host observation | Exact edit and fresh Ruff F401 trace on the shared observed wheel | PASS |
| Codex CLI | Real host observation | Exact edit and fresh Ruff F401 trace on the observed wheel | PASS |
| OpenCode | Real host observation | Exact edit and fresh Ruff F401 trace on the shared observed wheel | PASS |
| Gemini CLI | No R1 live claim | Explicitly UNVERIFIED across changed surfaces | UNVERIFIED |

## Scenarios tested

| Scenario | Persona | Result |
|---|---|---|
| Import the policy-required fresh Claude Code, Codex, and OpenCode observations | Release owner | PASS |
| Reject missing, malformed, duplicate, failed, future, stale, and unexpected input without replacing output | Release owner | PASS |
| Identify a legacy non-`-P` registration and provide `fettle init` recovery | Upgrading user | PASS |
| Accept `gates.verify.report` and explain effective repository disables truthfully | Policy owner | PASS |
| Make `publish` depend on current release host evidence | Release owner | PASS (static workflow proof) |
| Follow real-host runbook | Release owner | Claude Code, Codex, and OpenCode PASS; Gemini CLI UNVERIFIED |

## Live-observation boundary

The Claude Code and OpenCode PASS observations used the same release wheel,
whose SHA-256 is
`0a0b9936d68d8e5055463514dd6cdfe02b8ad76490704a653cb43c8176d5e6cd`.
The retained fresh Codex observation applies to commit
`8ed5308c5f47fe143a6aa195ec9628e57248adec` and wheel SHA-256
`7ab2227e1b8858dcc28b8edac1bb5ce7f56817b50f98b60cc3dc42c40155aa96`;
the later changes do not alter Codex registration, transport, or adaptation.

The observation JSON schema records host identity, version, time, state, and a
repository-relative reference; it does not encode the commit or wheel digest.
The artifact binding above therefore comes from the retained operator record,
not from importer enforcement. In the passing Claude Code observation of one
edit, the unique target produced one `authorship_gate` pass and one
`adapter_check` violation with Ruff `F401`. That proves the installed-mode
post-edit outcome, but trace cardinality does not prove invocation cardinality:
a later bounded clone-mode observation started and completed two concurrent
`PostToolUse:Write` hooks while retaining one authorship trace record. A separate
installed-mode observation in a fresh isolated home after `fettle init` from
the release wheel recorded one Write and exactly one `PostToolUse:Write` hook
start in Claude Code's hook lifecycle output. Clone-mode duplicate registration
is recorded under TR-9 and does not alter the installed-wheel result. The
settings migration is separately covered by preservation and idempotence tests.
Earlier failed Claude Code and OpenCode attempts remain diagnostic-only and were
not imported. Gemini CLI was not attempted.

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
Claude Code, Codex CLI, and OpenCode have fresh passing installed-host evidence.
Gemini CLI remains contract-tested but **UNVERIFIED** for R1. This report
authorizes no merge, tag, release, or publication.
