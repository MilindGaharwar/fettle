# UX Spec: Release Readiness Preflight and Rehearsal

Status: agreed in principle on 2026-12-10; reviewer conditions below are binding

## Jobs to Be Done

When I am preparing an irreversible package release, I want one command and one
no-publish workflow to assess the exact candidate under one frozen policy, so I
can fix named evidence gaps before moving a tag or publishing.

## Personas Affected

- **Release owner:** needs one fail-closed result and actionable evidence reasons.
- **Reviewer:** needs to prove that release and rehearsal execute the same gates.
- **Incident responder:** needs retained exact-commit output without publication
  credentials or ambiguous partial success.

## User Journey Map

| Phase | Operator action | Sees | Expected state | Recovery |
|---|---|---|---|---|
| Entry | Name an exact commit and choose rehearsal | immutable SHA and no-publish mode | confident | invalid or moving refs are rejected |
| Assess | Run the unified preflight | ordered producer status under one policy | informed | first failure names the producer or invalid evidence |
| Build | Continue only after preflight PASS | candidate wheel and installed checks | confident | build/install failure stops rehearsal |
| Exit | Inspect terminal workflow | exact SHA, PASS/non-pass, durations, no publish job | safe to decide | non-pass keeps tag and publication blocked |

## Flow and Time Budget

1. Resolve and verify the immutable candidate SHA.
2. Start one isolated assessment with one strict effective policy.
3. Run the unified preflight once.
4. In rehearsal mode, build and test the installable artifacts and validate host
   evidence.
5. Stop before publication and retain the result.

Interaction budget: one workflow dispatch for rehearsal. No manual evidence
editing. Runtime budget: set only after a complete GitHub-hosted measurement,
with explicit headroom documented in the workflow and checklist.

## States

- **First-time empty:** the canonical state root contains no hook session,
  session-start record, edit journal, trace, producer evidence, or other state;
  only the new empty assessment directory may exist when `assurance begin`
  reserves it and creates its start artifact.
- **Cleared empty:** isolated state was removed; a new assessment must begin.
- **Filtered empty:** not applicable; the command does not filter evidence.
- **Loading brief:** each stage prints its name before execution.
- **Loading long:** GitHub Actions shows the active step and enforced timeout.
- **Populated:** retained JSON identifies the exact source, policy, producer, and
  decision.
- **Error recoverable:** a named producer failure gives the exact rerun action.
- **Error fatal:** malformed/conflicting authority exits nonzero and forbids build
  or publication.
- **Offline:** local preflight may run without provider APIs; exact-commit remote
  CI remains an explicit separate release criterion.
- **Stale:** stale or different-source evidence is a non-pass, never reused.

## Information Architecture

- CLI: `fettle assurance begin` creates a bounded assessment start; existing
  `fettle assurance --policy production` remains the decision command.
- Automation: one repository script owns the preflight sequence. CI, release,
  and rehearsal call it rather than duplicating gates inline.
- Rehearsal: one manually dispatched workflow accepts an immutable SHA and has no
  publish environment, OIDC write, package write, or release write permission.

## Accessibility and Output

- Fully non-interactive and keyboard-operable.
- Human output uses text labels, not color alone.
- JSON output remains available for machine inspection.
- Errors use plain language, identify the failed evidence contract, and name the
  next safe action.

## Progressive Disclosure

The default output shows stage, status, duration, and recovery. Exact digests and
artifact paths remain in JSON or retained logs. Publication controls are absent,
not hidden, in rehearsal mode.

## UAT Scenarios

### Scenario: historical release candidate remains blocked

Given commit `888af8a0a85d12875506be0a7fd6aab395da4108`
When the original production Assurance sequence is reproduced in fresh state
Then behavior is UNKNOWN for `wrong_policy`, policy integrity is UNKNOWN for
missing start evidence, and publication cannot run.

### Scenario: one frozen policy governs every producer

Given a fresh assessment and strict resolved policy
When preflight starts, verifies, reviews security, anchors provenance, and runs
production Assurance
Then every canonical artifact has the same policy digest and production
Assurance passes only when all criteria pass.

### Scenario: missing or invalid assessment start remains non-pass

Given missing, malformed, stale, wrong-root, wrong-source, wrong-policy,
conflicting, or post-hoc start evidence
When production Assurance evaluates policy integrity
Then it returns a visible non-pass and names the invalid binding.

### Scenario: begin requires a truly empty assessment session

Given the named assessment session already contains any evidence, edit journal,
trace, start record, or other retained state
When the operator runs `fettle assurance begin`
Then it refuses without creating, overwriting, or back-filling any file.

### Scenario: assessment requires a root isolated from hook state

Given the state root contains another session directory, a bare session-start
record, or malformed hook-owned state anywhere outside the named assessment
When the operator runs `fettle assurance begin`
Then it refuses without changing retained bytes even when that hook start has a
different policy digest.

And when production Assurance evaluates an otherwise valid assessment in that
root, policy integrity is `UNKNOWN` with reason `assessment requires an
isolated state root`.

### Scenario: old hook chronology cannot be hidden behind matching assessment endpoints

Given hook-owned state records policy A before a non-hook assessment attempts
to start under policy B, including a later restoration to A
When the assessment path is used to seek policy-integrity PASS
Then root contamination remains a non-pass even when the attempted assessment
start and final verification would carry matching digests. A non-hook assessment
does not claim to observe an otherwise unrecorded temporary byte change; release
producers therefore share one frozen policy capsule for the full process.

### Scenario: second begin cannot replace the first start

Given `fettle assurance begin` already created a start artifact
When the operator runs it again for the same assessment session
Then it returns a non-pass and the original bytes remain unchanged.

### Scenario: hook sessions cannot use the non-hook producer

Given the current session is governed by the installed dispatcher hook path
When `fettle assurance begin` is requested
Then it refuses and directs the operator to the hook-owned session evidence.

### Scenario: Assurance identifies the start producer

Given either a valid hook start or a valid non-hook assessment start
When Assurance evaluates policy integrity
Then its evidence identifies the distinct producer used and never represents a
non-hook start as a hook event.

### Scenario: verification must follow the start

Given canonical verification evidence was observed before the assessment start
When production Assurance evaluates policy integrity
Then the result is a non-pass even if source and policy digests match.

### Scenario: policy cannot change between start and verification

Given an assessment starts under one effective policy
When verification is produced under another policy
Then behavior or policy integrity is a non-pass and production Assurance cannot
authorize release.

### Scenario: stale state cannot authorize a later run

Given valid start or producer evidence remains from an earlier assessment run
When a later run begins or evaluates Assurance
Then begin refuses the non-empty session and Assurance rejects evidence whose
assessment identity, source, policy, or occurrence does not match.

### Scenario: exact-commit rehearsal cannot publish

Given a named immutable commit
When the rehearsal workflow runs
Then it checks out and verifies that commit, runs preflight, build,
installed-wheel checks, and host evidence, and exposes no publication permission
or publication step.

And a parsed workflow test proves it has only `contents: read` and `actions:
read`, no `id-token: write`, package/release write permission, PyPI environment,
publish action, tag write, or release-creation step. `actions: read` is used only
to confirm exact-commit CI for a commit contained in current `main`.

### Scenario: incident-exact release conditions are shared

Given a commit whose changelog top heading is a released version
When CI, release preflight, or rehearsal checks commit readiness
Then one shared check requires authored notes for that version, equal versions
in `pyproject.toml`, `fettle/__init__.py`, and `CITATION.cff`, and a changelog top
heading for that version with a release date.

And commit `888af8a0a85d12875506be0a7fd6aab395da4108` fails because its authored
notes are absent, while `4ee6a798ca4b70b1817c1e2db9564ce524da8338`
passes.

And a changelog whose top heading is `Unreleased` passes this release-only
check trivially in ordinary CI.

### Scenario: rehearsal runs every non-publication preflight gate

Given the release preflight includes commit conditions, the critical type
ratchet, production Assurance, and exact-commit CI status
When rehearsal targets a commit on `main`
Then it runs those same gates in the same fail-fast order, while omitting only
tag-context validation and publication-only attestation, publish, public-canary,
and GitHub-release steps.

### Scenario: release and rehearsal keep checklist parity

Given the release workflow, rehearsal workflow, and release checklist
When their contracts are inspected
Then both workflows call the same unified script, every checklist gate maps to
an executable stage, and no commit-judgeable gate exists only as inline shell.

### Scenario: timeout follows runner measurement

Given a complete successful GitHub-hosted preflight and rehearsal measurement
When the timeout is finalized
Then it exceeds the observed duration by documented operational headroom and no
15-minute assumption remains.

### Scenario: any preflight failure blocks downstream jobs

Given any producer or Assurance criterion is missing, malformed, stale,
conflicting, or non-pass
When release or rehearsal runs
Then build and all later consequential jobs do not run.
