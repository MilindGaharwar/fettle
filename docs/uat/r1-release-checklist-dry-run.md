# R1 Release Checklist Dry Run

Date: 2026-12-05

Status: implementation-time classification. Final command results and PR
checks are filled only after they run. A dry run grants no tag, publish, merge,
approval, or live-host authority.

## Checklist classification

| Release checklist item | Dry-run state | Evidence or owner action |
|---|---|---|
| Finalize and rename `Unreleased` | OWNER ACTION | Explicitly unauthorized in HL-20; keep `CHANGELOG.md` as `Unreleased` |
| Upgrade notes cover defaults and policy resolution | PASS | `CHANGELOG.md` upgrade notes; R1 doctor notice; config regressions |
| Release is a milestone or patch | PASS | `docs/trust-remediation-implementation-plan.md` R1 milestone |
| New blockers shadow first | PASS | Checklist records R1 defect-correction exception for TR-1–TR-4/E4a |
| No version assigned before release | PASS | `pyproject.toml` remains 1.14.0; no R1 version chosen |
| Full test suite | PASS | Final run: 5,579 passed; 23 pre-existing platform/runtime skips; retained as `full-tests-final.txt`; changed-seam replay: 351 passed |
| Ruff | PASS | `ruff-final.txt` reports all checks passed |
| `fettle check --changed` | PASS | `fettle-check-final.txt` reports no issues |
| Completion validate | PASS | `completion-validate-final-precommit.txt`; rerun strictly before every push |
| Current host evidence | OWNER ACTION | Follow `docs/uat/host-observation-runbook.md`; no real host run is authorized in HL-20 |
| PR opened and exact head checked | PENDING | One authorized PR; verify `headRefOid` after final push |
| Resolve blocked/dirty mergeability | PENDING | Agent may inspect and repair ordinary branch conflicts; no merge authority |
| Squash merge and verify `main` | OWNER ACTION | Merge is explicitly unauthorized in HL-20 |
| Create and push release tag | OWNER ACTION | Tag and tag push are explicitly unauthorized in HL-20 |
| Watch release workflow and confirm publish | OWNER ACTION | No release or publication is performed in this dry run |
| Confirm version on PyPI | OWNER ACTION | No publication is performed in this dry run |
| Refresh GitHub About if positioning changed | OWNER ACTION | Post-release; not applicable until a real release succeeds |
| Recheck `docs/plan-index.md` next actions | OWNER ACTION | Post-release; not applicable until a real release succeeds |
| Draft announcement | OWNER ACTION | Post-release; not applicable until a real release succeeds |

## Gemini status and changed user-facing surfaces

Gemini CLI is **UNVERIFIED** for R1. It is contract-tested and does not block
the policy-defined installed-support claim for Claude Code, Codex CLI, and
OpenCode.

The R1 preparation changes these host-support surfaces:

1. `README.md` capability table.
2. `docs/README.md` documentation capability table.
3. `docs/CAPABILITIES.md` detailed capability matrix.
4. `docs/installed-governance-bridge.md` reviewed claim authority.
5. `docs/RELEASE_CHECKLIST.md` pre-publish host-evidence criterion.
6. `docs/uat/host-observation-runbook.md` owner workflow and explicit limits.
7. `docs/engagement/TODO.md` E4c/R1 status.
8. `fettle host-evidence import` terminal result and canonical blocked entry.

Historical UAT reports remain historical records and are not rewritten.
