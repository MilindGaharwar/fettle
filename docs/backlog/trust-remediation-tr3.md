---
fettle-work-item: v2
id: trust-remediation-tr3
status: claimed
scope:
  - fettle/
  - tests/test_trust_remediation_tr3.py
  - tests/test_installed_hooks_e2e.py
  - tests/test_verify_gate.py
  - tests/test_ci_gate.py
  - tests/test_assurance_record.py
  - tests/test_assurance_integrity.py
  - tests/test_brief.py
  - tests/test_baseline.py
  - docs/behavior-map.md
  - docs/evidence-artifact-contract.md
  - docs/fettle.schema.json
  - docs/uat/trust-remediation-tr3.md
  - docs/backlog/trust-remediation-tr3.md
  - docs/completion/trust-remediation-tr3.json
  - docs/completion/evidence/trust-remediation-tr3/
spec: trust-remediation-implementation-plan
---

# TR-3 truthful verification

Implement design D-6 and package TR-3. A passing verification must come from
validated evidence for the current source and must prove that tests executed.
CI and status surfaces must apply the same identity and result rules.

## Acceptance criteria

- Findings V2, V3a, V4, V7, V10, V11, V13, E8, and P13 have retained red and
  green regression evidence.
- Every TR-3 UX scenario has an unskipped test.
- Stamp tampering is covered through both installed hook launch modes.
- Pytest counts are captured in hashed evidence; zero executed tests are red.
- Custom commands without counts are advisory UNKNOWN for the compatibility
  window.
- Verification defaults to full scope; explicit impacted scope stays partial.
- CI and brief reject stale or contradictory evidence.
- No mutation-tooling file changes.

## 2026-12-02 shard 113 incident repair

Run `44210715034` remains a non-pass: shard 113 twice ended without a retained
report, so its gate outcome is unknown. A separately authorized local diagnosis
at `9cfa58d84a8cb8f3187b35df70592908587dbf4f` found that mutmut's
`break`-to-`continue` mutant in `run_ci_status` skips both loop exit and sleep.
The recording `_query_runs` mocks in `tests/test_ci_gate.py` then retained every
poll and exceeded 2 GB. The same original test exhibited the behavior on
`main`; TR-3 added a second instance of the unsafe mock pattern but did not
create the original cause.

The repair is tests-only: every `_query_runs` double is now a finite,
non-recording script with an explicit poll budget. Direct and structural
regressions prevent an unbounded recording `return_value` mock from returning.
The mutant now makes all owner tests terminate with assertion failures in
5.439 seconds at 67.953 MB. Full measurements and adviser outcomes are
retained in
`docs/completion/evidence/trust-remediation-tr3/shard-113-diagnosis.json`.
