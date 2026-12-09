# R1 Release Checklist Dry Run

Date: 2026-12-08

Status: implementation-time classification. Final command results and PR
checks are filled only after they run. A dry run grants no tag, publish, merge,
approval, or live-host authority.

## Checklist classification

| Release checklist item | Dry-run state | Evidence or owner action |
|---|---|---|
| Finalize and rename `Unreleased` | PARTIAL | Owner selected v1.15.0; changelog records the 2026-12-08 candidate cut, but the release date remains pending publication |
| Upgrade notes cover defaults and policy resolution | PASS | `CHANGELOG.md` upgrade notes; R1 doctor notice; config regressions |
| Release is a milestone or patch | PASS | `docs/trust-remediation-implementation-plan.md` R1 milestone |
| New blockers shadow first | PASS | Checklist records R1 defect-correction exception for TR-1–TR-4/E4a |
| No version assigned before release | PASS | Owner assigned v1.15.0 on 2026-12-08; no tag exists |
| Full test suite | PASS | Passed from the final clean candidate tree with a fresh HL-25 state root; retained evidence is keyed externally to the exact commit and tree, and earlier HL-24 evidence is corroboration only |
| Ruff | PASS | `uv run ruff check fettle tests` passed with a fresh HL-25 state root |
| `fettle check --changed` | PASS | Changed-file scan passed from the final v1.15.0 candidate with a fresh HL-25 state root |
| Completion validate | PASS | Completion-criterion validation passed from the final candidate tree with a fresh HL-25 state root; this is separate from the full test suite |
| Current host evidence | PARTIAL | Claude Code, Codex CLI, and OpenCode have fresh passing live evidence; Gemini CLI has a candidate-canary pass but remains live-unverified |
| Exact installed wheel | PASS | Built from the final clean candidate tree; isolated pipx canary passed bridge and all four host registration/transport probes. The exact commit, tree, wheel bytes, and SHA-256 are retained externally; any tracked change invalidates this proof |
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
