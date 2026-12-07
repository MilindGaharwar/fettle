# R1 release preparation implementation plan

Status: implemented for review from owner authorization dated 2026-12-05. This plan does not
authorize a version bump, tag, release, publication, merge, approval, label, a
real host run, or mutation-tooling changes.

HL-21 repair: preserve that boundary while correcting per-check provenance,
replacing manual host observation with one fail-closed script and tested pass
oracle, rejecting private references, documenting exact install/restore steps,
and proving the release evidence job imports from a clean checkout without
site packages. Blast radius is limited to configuration diagnostics, host
observation/import, the release pre-publish command, tests, and owner docs.

## User story

As the release owner, I want fresh host evidence, upgrade diagnostics, truthful
configuration inspection, and a fully classified release checklist before the
publish boundary, so the first trust-remediation release can be reviewed
without claiming actions that only the owner can perform.

## Assumptions

- `origin/main` at start is
  `ffdecdfbb67760156a6b6eb83df6ff5e5fff6480`.
- Codex CLI remains `supported-installed`; Claude Code, Gemini CLI, and
  OpenCode are `contract-tested` and explicitly unverified for R1.
- The existing 90-day capability-policy maximum is authoritative.
- Existing canonical evidence remains unchanged until the owner supplies fresh
  observations; this phase provides the importer and proof but does not invent
  observations.
- `-P` refers to Python isolated mode in installed dispatcher commands.

## Mechanism selection

| Goal | Owning seam | Required evidence |
|---|---|---|
| Import owner host observations | `fettle/host_evidence.py` plus the public command seam in `fettle/cli.py` | CLI contract tests, malformed/stale/future/missing boundaries, atomic-write regression |
| Gate publication on current claims | Existing policy and age semantics in `fettle/installed_artifact_contract.py`; orchestration in `.github/workflows/release.yml` | Unit tests plus parsed workflow ordering/dry-run proof |
| Diagnose upgrade registration | `fettle/doctor.py`, registration parsers, and installed-wheel path | Unit tests and installed-artifact canary/test coverage |
| Correct config validation | `fettle/config.py` defaults and generated schema | Schema and CLI validation regression tests |
| Correct config provenance | `fettle/config.py` / `fettle/policy_layers.py` canonical resolver and renderer | Repository-layer explanation regression test |
| Report host support truthfully | Canonical capability policy and each user-facing projection | Exact inventory assertion naming Gemini as unverified |
| Record checklist dry run | `docs/RELEASE_CHECKLIST.md` plus a dated evidence record | Every checklist line classified pass/fail/owner-needed with retained output |

`docs/behavior-map.md` will gain the missing goal-to-mechanism row for importing
installed-host observations. Existing rows own doctor and configuration work.

## Tradeoffs

1. **Recommended: strict bounded observation JSON, canonical importer.** Easy to
   validate offline, deterministic, safe to test, and does not parse unstable
   host prose. It asks the owner to save a small structured result beside the
   bounded transcript digest.
2. Parse raw terminal transcripts. Lower owner formatting effort, but host text
   is unstable and can contain secrets. Rejected.
3. Ask the owner to edit `installed-host-evidence.json`. Smallest code change,
   but cannot reliably reject stale/incomplete input and is error-prone.
   Rejected by R-2.

## Blast radius

- Public CLI parser and command dispatch.
- Packaged JSON evidence and capability policy consumption.
- Doctor text/JSON checks and installed-wheel conformance.
- Configuration defaults, generated JSON schema, and provenance output.
- Release workflow job dependency ordering before PyPI publication.
- Documentation claims about host verification.

No mutation path, version metadata, changelog release heading, tag, or publish
action is in scope.

## Work packages and checks

1. Add the behavior-map row and strict host-observation parser in
   `fettle/host_evidence.py`; verify focused parser tests.
2. Add `fettle host-evidence import` wiring in `fettle/cli.py`; verify help,
   success, nonzero failures, and atomic output tests.
3. Add `docs/uat/host-observation-runbook.md`; challenge it with the sanitized
   adviser, reproduce every concern locally, then run link and command audits.
4. Add release pre-publication validation to `.github/workflows/release.yml`;
   prove ordering and unverified-Gemini behavior in
   `tests/test_release_workflow.py` and installed-artifact contract tests.
5. Add v1.14.0 change notice and pre-`-P` registration detection in
   `fettle/doctor.py`; prove source and installed paths in doctor/canary tests.
6. Add `gates.verify.report` to the canonical defaults/schema and repair
   repository `dispatcher.disabled_checks` provenance; prove both CLI outputs.
7. Inventory every user-facing host-support projection and make Gemini's
   unverified state explicit; retain the list in the R-7 evidence record.
8. Execute every line of `docs/RELEASE_CHECKLIST.md` without releasing; record
   pass/fail/owner-needed and command output in a dated R1 dry-run document.
9. Run focused tests, full relevant suite, strict completion, Fettle scan,
   Ruff, hooks, and source/install dry runs with fresh state each time.
10. Fetch and contain current `main`, verify no active Mutation PR Advisory,
    push at most three times, open the one authorized draft PR, wait for all
    hosted checks to become terminal, fix real failures within the limit, and
    post the required `REVIEW READY` comment only when both protected contexts
    are green.

## Success criteria

- R-1 through R-7 each have line-addressable repository evidence.
- No live host is run by this phase; the runbook states the resulting limits.
- Incomplete or stale host input cannot alter canonical evidence.
- Host-evidence validation precedes publication and ignores only policy-declared
  unverified hosts.
- Doctor names both the upgrade change and exact `fettle init` recovery.
- Config validation and provenance regressions are covered.
- Strict completion and all hooks pass without bypass.
- The one PR is open with the exact requested title; `CI required` and
  `mutation evidence` are green before the readiness comment.
