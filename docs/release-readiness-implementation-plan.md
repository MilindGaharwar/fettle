# Release Readiness Implementation Plan

Status: agreed in principle on 2026-12-10; reviewer conditions are binding

UX contract: [release-readiness.ux-spec.md](release-readiness.ux-spec.md)

Research record:
[release-readiness-hypothesis-tree.md](release-readiness-hypothesis-tree.md)

## User Story

As a release owner, I want one fail-closed preflight and a no-publish rehearsal
for an exact commit, so irreversible tag and package publication happen only
after the same evidence contract passes in GitHub-hosted execution.

## Assumptions

- Production Assurance criteria remain unchanged.
- `UNKNOWN` and `NOT_APPLICABLE` do not satisfy required production criteria.
- The release workflow continues to publish only from a tag after rehearsal.
- Rehearsal is manually dispatched for one immutable commit and cannot publish.
- One strict fully resolved policy can be placed in a capsule without changing
  its digest; this was measured on `4ee6a798`.
- PR #93 and Q15 are independent and remain sequenced behind release readiness.

## Diagnosis and Ownership

The executable boundary replay found `c919605` as the first bad commit for both
observed dimensions:

| Dimension | `c919605^` | `c919605` | Owner |
|---|---|---|---|
| behavior | PASS | UNKNOWN `wrong_policy` | workflow changes capsule context; Assurance correctly rejects it |
| policy integrity | PASS | UNKNOWN `no session-start policy evidence` | product integration lacks a trusted non-hook start producer; workflow must call it |

No evaluator weakening is proposed. A semantically empty capsule-normalization
question is deferred because release safety does not require it.

## Design Decision

Use two owning seams:

1. **Canonical non-hook assessment start:** add `fettle assurance begin`, backed
   by a canonical `EvidenceArtifact`. It binds repository root identity, working
   source snapshot, exact revision, effective policy digest, assessment identity,
   producer identity, and occurrence time. Persistence is atomic and first-write;
   conflicting overwrite fails. Before writing, it requires the canonical state
   root to contain nothing except the newly reserved empty assessment directory:
   any sibling session, root-level start record, edit journal, trace, producer
   artifact, malformed entry, or other state makes begin refuse without changing
   bytes. Assurance independently rechecks root-wide isolation before accepting
   the assessment producer, so state added later yields UNKNOWN rather than PASS.
   It refuses when invoked inside a governed hook session. Its producer identity
   is distinct from the dispatcher producer. Assurance accepts either valid
   dispatcher start evidence or valid non-hook assessment-start evidence with
   equivalent source/policy requirements and reports which producer it consumed.
   A valid start must precede canonical verification evidence, carry the same
   policy digest, and belong to the same assessment identity. Reverse ordering,
   a second begin, policy drift, and stale state are non-passes.
2. **Unified repository preflight script:** one checked-in script creates isolated
   state, resolves strict policy once, writes a full-policy capsule, exports it
   unchanged, begins the assessment, and runs verify, security, ledger anchor,
   and production Assurance. A shared commit-condition stage checks release notes,
   version agreement, and the dated changelog heading. CI, release, and rehearsal
   invoke the same stages; CI treats an `Unreleased` top heading as not applicable.

3. **Rehearsal parity:** move the critical type ratchet and exact-commit CI wait
   behind shared scripts. Rehearsal runs both; the CI wait applies when the named
   immutable commit is contained in current `main`. Tag-to-version validation remains release
   only because rehearsal has no tag context. Attestation, publishing, public
   canary, and GitHub release creation remain absent because they require publish
   authority or published artifacts.

The script does not judge remote exact-commit CI itself. That provider-dependent
gate remains a distinct workflow step, while its shell implementation should be
shared if release and rehearsal both need it.

### Why the capsule was unset, and what replaces it

The capsule creation and `env -u FETTLE_POLICY_CAPSULE fettle verify --full`
were introduced together in `cae57da` when production Assurance became a release
gate. The commit and retained documentation record no explicit rationale for
unsetting it. The observable effect was to produce verification under repository
policy while evaluating authorization and Assurance under a delegation capsule.
That split became invalid when TR-2 bound canonical evidence to effective policy.

Q1 removes the split rather than inventing an exception. The preflight resolves
strict effective policy once, writes that complete policy into the release
capsule, exports it before `assurance begin`, and keeps it unchanged for begin,
verification, security review, ledger anchoring, and Assurance. The stable
full-policy capsule round trip was measured on `4ee6a798`; tests still require
every producer and consumer to compare the exact digest.

## Alternatives Rejected

- **Call `record_session_start` from workflow Python:** internal hook API, no
  stable producer identity, and weak temporal authority.
- **Emit a synthetic hook event:** claims an event that never happened.
- **Write JSON directly in shell:** self-asserted and easy to create post-hoc.
- **Keep the capsule only for verify:** fixes one dimension only.
- **Normalize empty policy members:** changes product identity semantics and is
  unnecessary for release repair.
- **Allow UNKNOWN/NOT_APPLICABLE:** weakens production Assurance.

## Blast Radius

Expected source and automation surfaces:

- `fettle/assurance.py`: validate and consume non-hook assessment-start evidence.
- one focused producer module under `fettle/`: create and atomically persist the
  canonical assessment start.
- `fettle/cli.py`: `assurance begin` parser and rendering.
- one script under `scripts/`: unified preflight sequence.
- `.github/workflows/ci.yml`: invoke the preflight gate on candidate changes.
- `.github/workflows/release.yml`: replace duplicated inline sequence.
- one new no-publish rehearsal workflow.
- `tests/test_assurance_record.py`, `tests/test_assurance_integrity.py`,
  `tests/test_cli.py`, `tests/test_release_workflow.py`, and focused script tests.
- `docs/behavior-map.md` and `docs/RELEASE_CHECKLIST.md`.

The stale kgraph index returned no dependable transitive result. Direct tracing
therefore defines this blast radius. No tag, package version, publication job,
host claim, or production criterion changes.

## Work Packages

### WP1 — Scenarios and regression evidence

Add executable tests for the scenarios in the UX contract before implementation.
Preserve the `888af8a` failure as a regression fixture or bounded reproduction.
Include explicit failures for non-empty session state, reverse start/verify
ordering, policy change, second begin, stale earlier-run state, governed-hook
invocation, root-wide hook contamination under a different policy, malformed and
bare root state, restored endpoint digests, incident commits `888af8a`/`4ee6a79`,
and rehearsal publication authority and parity.

Exit: tests fail for the intended missing producer/sequence behavior, not setup.

### WP2 — Canonical assessment-start producer

Implement strict creation, atomic persistence, and validation. Reject missing,
malformed, unsupported, tampered, stale/post-hoc, wrong-root, wrong-source,
wrong-policy, duplicate, and conflicting evidence. Preserve existing dispatcher
session behavior. Refuse any non-empty assessment session before writing; never
overwrite or back-fill. Bind exact commit, policy digest, assessment identity,
occurrence, and a producer identity distinct from the hook path. Expose the
accepted producer in the Assurance dimension.

Exit: only a valid pre-producer assessment start can satisfy policy integrity.
The valid start precedes canonical verification evidence under the same policy.

Root isolation is checked both before first write and at Assurance consumption.
Environment variables are only an early diagnostic: OpenCode sets
`OPENCODE_SESSION_ID` in its agent shell in the current harness; Claude Code
supplies session identity in hook payloads and is not assumed to export
`CLAUDE_SESSION_ID` to arbitrary child shells; `FETTLE_SESSION_ID` is Fettle-owned,
not a universal host guarantee. Product isolation therefore comes from retained
root state, not environment-variable presence.

### WP3 — Unified preflight

Implement one script with isolated state and one frozen policy capsule. Run in
this order: begin, full verify, canonical security review, ledger anchor, then
production Assurance. Emit stage timing and stop on first failure.

Exit: fresh local execution has no `wrong_policy` or missing-start result; any
producer failure exits nonzero.

Add one shared commit-condition command before Assurance. It exits successfully
without release assertions when the changelog top heading is `Unreleased` and
otherwise enforces authored notes, three-way version equality, and a dated top
heading. Replay it against exact archived incident commits.

### WP4 — Workflow integration

Make CI and release call the unified script. Add a manually dispatched rehearsal
that verifies an immutable requested SHA, runs preflight, build, installed-wheel
checks, and host evidence, and has only `contents: read` plus `actions: read` for
the exact-main CI lookup, with no publish permissions or steps. Avoid copied
inline commit-judgeable gates.

Exit: parsed workflow and execution tests prove dependency ordering, exact SHA,
shared scripts, and absence of publication authority, including OIDC, package,
release, environment, action, tag, and release-creation paths.

Release preflight, rehearsal, and CI also share the critical type ratchet. A
shared exact-commit CI check runs in release and when rehearsal targets current
`main`; it is not recursively invoked by CI itself.

### WP5 — Runner measurement and timeout

Run the complete preflight/rehearsal on a GitHub-hosted runner, retain stage and
total durations, then set timeout from the measurement with documented headroom.
Do not select a timeout from local timing alone.

Exit: workflow and checklist cite the measured run and rationale.

### WP6 — Completion and review evidence

Run focused tests, full relevant tests, lint, Fettle scan, completion validation,
and manual operator walkthrough. Prepare the adviser response, bisect evidence,
workflow risk table, and exact tree for `PRE-REVIEW READY`.

Exit: exact local tree is reviewable; no push, dispatch, retag, or publication has
occurred.

## Success Criteria

1. `c919605` remains documented as first bad for both UNKNOWN dimensions.
2. Every assessed artifact uses one effective policy digest.
3. Fresh non-hook CI produces valid start evidence before assessed producers.
4. Invalid or post-hoc start evidence cannot pass policy integrity.
5. CI, release, and rehearsal use one unified preflight script.
6. Rehearsal verifies one immutable SHA and cannot publish.
7. Any non-pass blocks all downstream consequential jobs.
8. Timeout is justified by a complete GitHub-hosted measurement.
9. Checklist and executable workflow contracts match.
10. Fettle quality and completion validation pass on the exact review tree.
11. `begin` refuses every non-empty or hook-governed session without byte changes.
12. Assurance reports the start producer and enforces start-before-verification
    with one policy digest and assessment identity.
13. Reverse order, policy drift, second begin, and stale earlier-run state are
    retained regression non-passes.
14. Any state outside the selected assessment directory makes begin refuse and
    assessment policy integrity UNKNOWN, independent of environment variables or
    the conflicting state's policy digest.
15. The same commit-condition check fails on `888af8a`, passes on `4ee6a79`, and
    is the only owner of commit-judgeable release assertions used by all paths.
16. Rehearsal runs every release preflight gate that does not require tag context
    or publication authority, including the type ratchet and applicable exact-SHA
    CI check.

## Phase Gate Status

- Phase -1 research: complete for diagnosis; pending hypotheses are implementation
  verification targets.
- Phase 0 UX: complete in `docs/release-readiness.ux-spec.md`.
- Phase 0.5 UI: not applicable; no visual interface changes.
- Phase 1 plan: complete in this document, pending user agreement.
- Phase 3.5 UAT scenarios: defined before implementation in the UX contract.
- Feature manifest: `docs/behavior-map.md` update is included in WP4.

## Task-Decomposition Contract

Work proceeds WP1 through WP6. Each package must satisfy its exit condition
before the next package can claim completion. A timeout, skipped job, prose
checkbox, local-only pass, or overall workflow color cannot substitute for any
required criterion. Full release rehearsal is held-out verification, not an
iteration loop.
