# Fettle Roadmap

This document tracks future direction. Shipped release history belongs in the
[changelog](../CHANGELOG.md); executed design plans remain in `docs/archive/`
and `docs/engagement/` as provenance.

## Current Baseline

The current source version is v1.15.0. It includes the R1 evidence contract, the
graduated R2 canonical workspace/adapter substrate, scanner and CI result
integrity, deterministic change-integrity contracts, accepted application audit
hardening, retained mutation calibration evidence, and wheel-native
versioned agent transports. The default installer includes every Python runtime
Fettle invokes, and assurance validates producer-bound canonical evidence before
persisting its own portable record. Runtime secret access is blocked pre-tool on
all four hosts; pre-model output protection is limited to Claude Code and Gemini.
Explicit contextual impact analysis is implemented but remains advisory after its
frozen promotion evaluation failed. Changed-scope
mutation policy and narrow formal verification remain advisory or partial and
subject to the graduation triggers below. See the
[README](../README.md) for current capabilities and operational boundaries.

Direction: reduce workslop across AI work by making readiness claims
accountable to evidence. Code remains the first domain and the first proof;
wider effectiveness is not yet established. The
[sequencing decision of 2026-11-14](engagement/TODO.md#sequencing-decision-2026-11-14)
puts trust remediation first, delivers work-item lifecycle integrity inside
its trust-root package, then updates the disciplines and offers them as an
opt-in pack. The
[sequencing decision of 2026-12-03](engagement/TODO.md#sequencing-decision-2026-12-03)
cuts the first release after TR-4, keeps the focus on code, and holds the first
non-code milestone. Later release milestones (R2a to R4) are proposed there and
not yet authorised. Owner decision 2026-12-13 makes
[change impact](engagement/change-impact-plan.md) the next priority after the
faster mutation pipeline and release R2a, ahead of the evals. The held
graph-direction patch of 2026-12-10 is superseded.

v1.15.0 is the current release containing TR-0 to TR-4, the E4a/E4b defect
fixes, and the R1 host-evidence work.
Later milestones are R2a and R2b; unreleased milestones have no version number
because numbers are decided at release time.

## Priorities

| Status | Outcome | Graduation trigger |
|---|---|---|
| Graduated | Scanner and CI result integrity (P33) | Required scanner failures are canonical non-pass outcomes and cannot become clean CI results |
| Graduated | Canonical workspace and adapter substrate | Python, JS/TS, Go, and Rust pass dispatcher parity in mixed repositories |
| Graduated | Change-integrity contracts and adversarial corpus (P44) | Immutable source, graph, provider, traversal, freshness, closure, and obligation records have deterministic identities and executable adversarial fixtures |
| D4 closed on existing evidence; qualification `CLOSED_NON_PASS` | Mutation evidence integrity and quality ratchet (P34/P62-P65) | Run 1 passed; run 2 is a formal non-pass because its aggregate rejected a rescued shard, a defect fixed by the bounded selector. No third run was made. On 2026-11-14 the owner amended the criterion from three consecutive passing runs to the two executions measured here. No baseline or ratchet is proposed. Open mutation programme questions are deferred to TR-8 of the trust remediation plan. |
| In progress; TR-0 to TR-4 and E4a/E4b merged, unreleased | Trust remediation (TR-0 to TR-9) | Gates fire on the installed hook path, the agent cannot disable them unnoticed, verification records executed-test counts, and an independent verifier signs the Assurance Record under policy read from the base ref; see the [implementation plan](trust-remediation-implementation-plan.md) |
| In progress | Narrow formal verification (P43) | Policy Capsule and Work Item Claims are model-checked; Verify Gate, Dispatcher, and TDD Gate models plus implementation refinement evidence remain |
| Graduated | Authorship separation (P52) | Role-based edit enforcement, TLA+ role invariants, adversarial path coverage, topology guidance, and an evidenced two-role flow are verified |
| Proposed, priority | First-class portable evidence (P66-P71) | Consequential results bind producer, source, policy, scope, completeness, freshness, and occurrence; producers graduate independently with measured cost per verified change |
| Proposed after change impact; Phase E item E10 | Seeded-defect controls, independent red/green evidence, expanded evals, and traceability | Evidence is reconstructed in CI, benchmark variance is measured, and PR critical path remains at or below 12 minutes. The evals gain a gates-off arm and at least 20 scenarios, and report catch-rate gain, false-block rate and time per task for each gate; no gate is enabled by default without a result |
| Execution kernel complete; later surfaces gated | State consistency contracts (P53-P61) | P53-P56 contract authoring, bounded execution, and evaluation are complete; web/UAT, stateful sequences, evidence binding, and graduation remain independently gated without treating tool failure or intentional snapshots as defects |
| Next after the faster mutation pipeline and release R2a; reporting only | Runtime change-integrity snapshots, ephemeral graph, impact, shadow, and contextual ranking (P45-P48) | Follow the stage 4b change impact plan. Contextual ranking remains explicit after 78.05% held-out required recall, 7/20 eligible cases, and inconclusive paired gain. The file-level graph is repaired first (default impact currently returns the same closure for every file in the main connected component); function-level evidence is then tested in shadow and promoted only on its frozen held-out evidence. |
| Implemented; installed verification remains local | Runtime secret boundary | Pre-tool blocking is contract-tested on all four hosts; Claude Code/Gemini output protection is supported, while Codex/OpenCode output filtering remains explicitly unsupported |
| Evidence-gated | Graph-bound CI, strict claim footprints, and optional persistence | P33/P35/P41 prerequisites pass; exact merge-candidate evidence and claim concurrency are proven; persistence is added only after measured recomputation cost justifies it |
| Report-only; parity evidence pending | Agentic UAT strengthening (P72-P77) | Artifact-bound scenarios, exploration, web capture, stateful restart probes, and independent judgment are implemented; the canonical ten-seed harness exists, but real human evidence and an agreed discovery threshold remain required before any enforcement or parity claim |
| Research proposed; blocked | Evidence-guided handoff pilot | After Assurance Integrity CS-6 and separate approval, 20 accepted matched pairs show candidate-bound handoffs and preservation obligations improve verified completion or regression detection within frozen integrity and cost thresholds |
| Proposed; after trust remediation TR-4 | Disciplines as an opt-in pack | A trimmed discipline set is installed by `fettle init` only on request, on every supported host, and a test proves that every command and gate a skill names exists; see the [inventory](discipline-inventory-2026-11-14.md) |
| Proposed; held (owner decision 2026-12-03); proposed to wait for the code evals | [First non-code milestone: source tables to one XLSX](engagement/TODO.md#m-nc1-first-non-code-milestone-deferred) | A bounded workflow with frozen scope, authority and budget shows, on independently graded held-out tasks, whether advisory verification reduces false-ready outcomes; a null result completes the experiment |
| Later | Native web, enterprise adapters, advisory framework packs, semantic delta, MCP, and broader LSP | Each surface meets measured demand, latency, precision, and canonical-finding parity |
| Later; parked | Symbol and call graphs for Java, Rust and .NET | Function-level evidence has passed its shadow evaluation for Python, a workspace adapter exists for the language, and demand is measured. Indexes are read through one common format, bound to the snapshot digest, and a missing toolchain is reported as unknown, never as no impact |

The authoritative activity sequence, dependencies, estimates, and demand gates
are maintained in the
[Fettle evolution implementation plan](fettle-evolution-implementation-plan.md).
The hypergraph program and its remaining evidence gates are detailed in the
[change integrity architecture](change-integrity-architecture.md),
[UX specification](change-integrity.ux-spec.md), and
[implementation plan](change-integrity-implementation-plan.md). Contextual output
is explicit and advisory; no default rollout, enforcement, or Assurance authority
is authorized.

External code intelligence and memory remain advisory inputs. The completed
[`codebase-memory-mcp` evaluation](advisory-code-intelligence-evaluation.md)
found useful local retrieval but insufficient source/configuration identity and
completeness for provider or evidence authority. No agent integration is planned.

The state-divergence program is defined in the
[state consistency UX specification](state-consistency.ux-spec.md) and
[implementation plan](state-consistency-implementation-plan.md). It begins with
explicit contracts rather than inferred field-name relationships. P53-P56 are
complete; P57-P61 stay package- or evidence-gated. Scheduling does not itself
authorize implementation.

## Formal Verification (TLA+)

Two of five planned critical protocol subsystems are model-checked via TLA+ (see
[`specs/tla/`](../specs/tla/README.md) and the
[full specification document](tla-plus-formal-verification.md)):

| Spec | Verified properties | States |
|------|-------------------|--------|
| PolicyCapsule | Monotonic strictness, depth bound, tamper detection, fail-closed, plumbing isolation, no spurious block | 1.2K |
| WorkItemClaims | No duplicate active claim, unknown-scope conservative, claim-before-work, lock mutual exclusion | 1.36M |

Specs are CI-gated on changes to verified source files
(`.github/workflows/tla-verify.yml`), and the `tla_sync` hook advises developers
when modeled source changes. Verify Gate, Dispatcher, and TDD Gate models,
property/state-machine tests, and implementation refinement maps remain before
P43 can graduate.

## Deliberate Non-Goals

- No automatic promotion of machine-drafted rules. Humans approve policy
  changes.
- No persistent semantic database until repository-based, on-demand analysis
  proves too slow and the change-integrity persistence admission gate passes.
- No whole-system rewrite in Go or Rust without measured Python startup cost
  exceeding hook budgets. Optimize the hot path first.

## Decision Rules

- Trust before reach: correctness and visible failure precede new distribution.
- Evidence before enforcement: a gate graduates only after noise is measured.
- Repository artifacts remain portable and inspectable.
- Authority comes from explicit policy and independently valid evidence, never
  model confidence, inferred memory, or an unbound graph result.
- Optimize cost per verified software change, not token reduction in isolation.
- Hooks improve the session; CI remains an independent assurance boundary.
- Fettle may validate cross-role handoffs, but supported hosts remain responsible
  for scheduling and executing agents.

## November 16 integration review

See the [integration review](main-merge-review-20261116.md). The November 14
sequencing decision and trust-remediation ownership remain authoritative.
