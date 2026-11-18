---
fettle-work-item: v2
id: trust-remediation-tr4
status: open
scope:
  - fettle/adapters/python_adapter.py
  - fettle/cli.py
  - fettle/demo.py
  - fettle/doctor.py
  - fettle/explain.py
  - fettle/runtime_secret_guard.py
  - fettle/verify_gate.py
  - tests/test_adapter.py
  - tests/test_demo.py
  - tests/test_doctor.py
  - tests/test_explain.py
  - tests/test_first_run_check.py
  - tests/test_init_interview.py
  - tests/test_installed_hooks_e2e.py
  - tests/test_runtime_secret_guard.py
  - docs/engagement/TODO.md
  - docs/plan-index.md
  - docs/trust-remediation.ux-spec.md
  - docs/uat/trust-remediation-tr4.md
  - docs/backlog/trust-remediation-tr4.md
  - docs/completion/trust-remediation-tr4.json
  - docs/completion/evidence/trust-remediation-tr4/
spec: trust-remediation-implementation-plan
---

# TR-4 first-run correctness

Make first-run CLI and hook behavior truthful: dry-runs do not write, safe
commands do not trigger the secret boundary, failures retain actionable output,
and demo, doctor, explain, and Python lint use their production mechanisms.
