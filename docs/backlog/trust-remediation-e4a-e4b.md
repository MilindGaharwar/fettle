---
fettle-work-item: v2
id: trust-remediation-e4a-e4b
status: claimed
scope:
  - fettle/policy_integrity.py
  - fettle/work_items.py
  - tests/test_policy_integrity.py
  - tests/test_work_items.py
  - tests/test_installed_hooks_e2e.py
  - .github/workflows/ci.yml
  - docs/behavior-map.md
  - docs/CONFIG.md
  - docs/engagement/TODO.md
  - docs/uat/trust-remediation-e4a-e4b.md
  - docs/backlog/trust-remediation-e4a-e4b.md
  - docs/completion/trust-remediation-e4a-e4b.json
  - docs/completion/evidence/trust-remediation-e4a-e4b/
  - CHANGELOG.md
spec: trust-remediation-implementation-plan
---

# E4a and E4b: bounded Stop recovery and Windows work items

Deliver the owner-approved E4a Stop lock-out correction and E4b Windows import
correction as one independently reviewable package. Policy changes remain
fail-closed once per changed digest, every decision remains trace-visible, and
the agent gains no ability to accept or repair policy. Work-item reads remain
available where POSIX locking is absent, while writes fail visibly rather than
proceeding unlocked.

## Acceptance criteria

- A1 and L-1 through L-10 have retained red and green evidence.
- Stop behavior is exercised by unit tests and both installed launch modes.
- Windows CI exercises imports plus the installed bridge edit and Stop paths.
- The behavior map, configuration guide, changelog, UAT report, and completion
  manifest describe the shipped boundary and recovery.
- Mutation engine, staging, scripts, and workflows remain unchanged.
