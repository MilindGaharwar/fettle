# Where New Behavior Goes — Decision Table

One row per goal → the exact mechanism to use. If a goal is missing, add it
here and the matching implementation in the same change (drift is enforced
by `tests/test_doc_claims.py::test_behavior_map_covers_public_commands`).

## Gates and checks

| Goal | Mechanism |
|---|---|
| Qualify one fresh full-scope D4 mutation run | `.github/workflows/mutation-d4.yml` admission + isolated `gate` phase/execute pre-gate + one 256-shard `mutation-d4-shard.yml` matrix; `fettle/mutation_test.py::select_bounded_shard_attempts` retains raw attempts and emits a digest-bound selected view before `aggregate_d4_shards` owns sealed-container same-run aggregation across attempt 1 or one compatible attempt-2 supersession; the CLI builds and provider-re-digests `d4-evidence-index.json`; the 257-report bounded-rerun fixture lives in `tests/fixtures/mutation_d4_rerun_gap.json`, with engine evidence in `tests/test_mutation_test.py` and artifact-download plus first-orphan-mirror graph evidence in `tests/test_ci.py` |
| Add a PreToolUse guard (block/advise before a tool runs) | New check module + register in `fettle/dispatcher_registry.py::CHECKS`; wire config under `[gates.<name>]` |
| Prevent secrets entering agent context | Strict runtime secret boundary before Read/Bash/nested execution; replace output only on transports with pre-model interception; report unsupported hosts truthfully |
| Add a PostToolUse quality/finding check | Same as above with `events={"PostToolUse"}`; return findings + recovery steps |
| Add an end-of-session verdict | Check with `events={"Stop"}`; bind evidence via `fettle.trace` / `EvidenceArtifact` |
| Let a fail-closed Stop verdict converge without granting policy acceptance | Keep the first block and per-digest convergence marker in the Stop check's per-session `state_dir`; treat missing or invalid marker state as non-pass, honor the host's repeated-Stop flag, and append every block/advisory with both policy digests through `fettle.trace` |
| Change the shipped agent hook path | Keep the dispatcher as the sole host entry point; normalize host tools and targets in `fettle/agents/`, resolve the project root before policy loading, record edits in `fettle/edit_journal.py`, and prove both plugin and installed-bridge commands in `tests/test_installed_hooks_e2e.py` |
| Add or change a quality rule | Rule implementation + registration, then exercise it through `fettle check`, `fettle rules`, and `fettle verification` |
| Change pull-request mutation evidence | Own orchestration in `.github/workflows/mutation-pr.yml` and evidence semantics in `fettle/mutation_test.py`; treat release metadata as zero scope only when Git reports an ordinary modification to root `pyproject.toml`, alone or with an ordinary modification to `fettle/__init__.py`, parsed `project.version` and any direct literal `__version__` change agree, and all source outside those literal tokens is unchanged; otherwise fail closed to the stable configured full scope; for Q22, select proven changed definition ranges plus exact changed module lines in `_select_changed_mutation_scope`, pack selected ranges per file in `_write_selected_partition_manifests`, dispatch globally indexed jobs in two at-most-256 matrices with `max-parallel: 20` and fail before output above 512, and bind source/diff/policy/topology identities plus ordered unchanged-schema manifest digests in the separate `mutation-pr-scope.json`; project selected ranges from current manifest files and line counts, using the checked-in ledger's worst observed per-line rate for known files and its worst complete historical shard observation once for each unseen file; reject overlapping current ranges within or across manifests; historical shard indexes remain provenance and never select a selected-range estimate, while configured-topology fallback retains index P95; apply `[mutation].advisory_exclude` only in `write_changed_partition_manifests`, retain the applied prefixes in identity, aggregate, and summary evidence, and leave `write_partition_manifests` unchanged; bind exact pull request for failed-run recovery, head/base/merge base, source and line-range manifests, mapped tests, policy, pinned dependencies, explicit tool versions, attempt-scoped shard artifacts, and exactly one compatible operationally successful attempt per shard after explicit attempt-1/attempt-2 selection; successful-run content-bound reuse keeps its existing cross-pull-request and empty-provider-PR compatibility, while a failed overall run may supply independently validated operationally successful shards only from the same pull request; a failed or incomplete shard is never reused; aggregate with `aggregation_mode: "advisory"` and `qualification_eligible: false`; prove the real prepare → reuse → projection → select → aggregate path in `tests/test_ci.py` and `tests/test_mutation_test.py` |
| Contain non-authorising pull-request label events | Keep the aggregate job name conditional in `.github/workflows/mutation-pr.yml`, yielding the exact protected `mutation evidence` context only when the aggregate is meant to run; a skipped label-event aggregate may display the unevaluated expression or its no-op branch, but must never create a check named exactly `mutation evidence`; pin the expression and forbid a static protected name in `tests/test_ci.py` |
| Change the zero-mutation-scope pull-request path | Keep the decision in `.github/workflows/mutation-pr.yml`: validate exact head/base/merge-base identity and `shard_count == 0`, dispatch no shard matrix, retain `not_applicable` evidence, and pass only when `passed` is exactly `true`; malformed identity remains non-pass |
| Change cumulative calibration accounting or sparse recovery admission | Historical full-scope mechanism only: emit and validate the typed `calibration_budget_decision` in `fettle/staged_preflight.py`; bind ordered run/attempt lineage, observer lifecycle, monitor floor, support reservations, and cancellation charge; do not route PR advisory evidence through this seam |
| Preserve terminal calibration accounting when primary artifact publication fails | Retain the primary artifact failure, emit one bounded digest-bound exact-byte envelope to the accounting job log, and recover it only as non-authoritative evidence from authenticated exact-attempt job metadata; see `docs/calibration-accounting-retention.md` |
| Probe live provider retention/readback without granting accounting authority | Dispatch `.github/workflows/calibration-retention-probe.yml` only with a frozen exact SHA and unique synthetic probe ID; require deliberate primary publication failure, exact-attempt log recovery, byte equality, and a retained `passed: false`, non-authoritative diagnostic result |
| Coordinate stage-3 readiness and zero-worker containment | Validate exact-attempt typed readiness in `fettle/staged_preflight.py`; use the pinned current-run artifact handoff and exact-attempt jobs API in `.github/workflows/mutation.yml`; exercise the same producer/consumer through its isolated `readback-probe` mode with no mutation workers and only non-authoritative probe output; prove parsed scripts in `tests/test_ci.py` and observer transitions in `tests/test_staged_preflight.py` |
| Add a policy control or exception | Extend the config schema and policy merge path; expose decisions through `fettle config`, `fettle policy`, `fettle overrides`, or `fettle suppressions` as appropriate |
| Protect Fettle's control plane or apply policy floors | Resolve file and shell write targets in `fettle/config_protect.py`; resolve local config in `fettle/config.py`, then apply organization/team/remote/capsule enforcement floors through `fettle/policy_capsule.py`; preserve ignored weakening attempts in `ResolvedConfig.policy_ignored`; prove both installed launch modes plus Assurance Record policy integrity |
| Change enforcement maturity | Keep the rule advisory until evidence supports `fettle ratchet`; retain the decision in `fettle ledger` |
| Prevent CI type or coverage regression without hiding existing debt | Use `fettle.quality_ratchet` with `.github/quality-ratchet.json`; enforce zero errors in the named critical type scope and independent combined/branch coverage floors from integer coverage.py counts; retain whole-source typing as a visible advisory measurement |

## Commands and surfaces

| Goal | Mechanism |
|---|---|
| Produce the canonical Assurance Record for this change | `fettle assurance` (`fettle/assurance.py` aggregating verify stamps, mutation reports, UAT reports, governance ledger, CI binding, spec coverage) |
| Begin an isolated non-hook Assurance assessment | `fettle assurance begin --session ID` creates one first-write `EvidenceArtifact` only in a truly empty canonical state root; `fettle/assurance_start.py` rechecks that the root contains only the selected assessment at consumption, binds source, commit, policy, assessment identity, digest-bound occurrence, repository identity, and the distinct `fettle.assurance.begin` producer; Assurance requires the start to precede valid canonical verification with its own digest-bound occurrence under the same assessment and policy |
| Judge release conditions available from one commit | `python -m fettle.release_conditions --root .` parses candidate files as data and owns authored notes, three-source version agreement, and dated top changelog checks; `scripts/release_preflight.sh` is the sole workflow entry from CI, rehearsal, and release, while `Unreleased` is not applicable |
| Verify release and rehearsal wheel behavior | The read-only `candidate-canary` job in both workflows uses `python:3.11-slim`, installs Git, and invokes the copied `artifact-contract/verify_release_wheel.sh` and `artifact-contract/verify_installed_governance.sh`; public PyPI download and digest verification are publication-only, while every public step that executes package code has a candidate-canary twin using the same transferred script and container; the OIDC-enabled publish job owns only artifact download and SHA-256 verification, never package installation or execution |
| Demonstrate the complete control loop without setup or network | `fettle demo` (`fettle/demo.py` over the bundled fixture and independent behavioral verifier) |
| Inspect the composed gate/check pipeline with provenance | `fettle pipeline` (`fettle/pipeline_dump.py` over `dispatcher_registry.CHECKS` + policy layers) |
| Add a user-facing CLI command | `cmd_*` function + subparser + entry in `cli.py::commands` dispatch dict + tests (`tests/test_cli.py`) |
| Classify retained pull-request mutation-advisory failures | `fettle ci classify-mutation-advisory --input <corpus.json>` loads source fetch outcomes and retained evidence through `fettle/ci_ingest.py`; classification is step-scoped, cites the matched file and line, and preserves unknown or incomplete evidence as non-pass; fixture evidence in `tests/test_ci_ingest.py` and CLI evidence in `tests/test_cli.py` |
| Add an agent host transport | `fettle/agents/<host>.py` translator + conformance fixtures + `fettle init` registration |
| Add a workspace language adapter | `fettle/adapters/` + workspace marker detection in `fettle/workspace.py` |
| Add a UAT surface driver | Capability probe in `fettle/uat/doctor.py`, driver gating in `fettle/uat/session.py`, and a `fettle uat manual` fallback walkthrough |
| Add an external analysis adapter | Implement the adapter contract under `fettle/integrations/`; register it for `fettle integrations` and document credentials and failure semantics |
| Add environment or installation diagnostics | Extend the owning probe used by `fettle doctor`; keep setup changes in `fettle init` and guided material in `fettle workflows` |

## Evidence and programs

| Goal | Mechanism |
|---|---|
| Bind a decision into durable evidence | `fettle.trace.build_evidence` / `fettle.evidence_ledger.append_record` |
| Add an evidence consumer | Parse with `fettle.evidence.parse_artifact`, validate applicability with `validate_artifact`, and preserve every invalid or incomplete state as non-pass |
| Import installed-host observations | `fettle host-evidence import` parses one bounded JSON observation for each claim-required host in `fettle/host_evidence.py`, reuses `host-capabilities.json` freshness limits, preserves invalid/incomplete input as non-pass, and atomically replaces `installed-host-evidence.json` only after every required observation passes |
| Observe one installed agent host | Owner runs `fettle observe-host <host>` (packaged `scripts/observe_host.sh <host>` workflow); `fettle.host_observation` bounds the one-shot host process, requires the exact requested edit plus a fresh registered-dispatcher `adapter_check` Ruff `F401` decision, and writes repository-relative observation JSON only on pass |
| Add a graph provider (structure intelligence) | `fettle/providers/` adapter returning NodeDraft/EdgeDraft; register in `default_providers()` and expose diagnostics through `fettle graph` |
| Add a state-consistency contract type | Extend frozen schema in `fettle/state_consistency.py` via SC1 review — never ad-hoc keys |
| Author or lint a state-consistency contract | `fettle consistency init|lint|list` (`fettle/state_consistency.py` frozen schema + lint) |
| Add mutation methodology automation | For pull requests, extend `.github/workflows/mutation-pr.yml` plus the advisory prepare/shard/aggregate contracts in `fettle/mutation_test.py`; for local or held-out full evidence, follow preflight → narrow execution → fresh full execution → policy without importing advisory terminal outcomes |
| Validate mutation capacity without creating qualification evidence | Reuse canonical enumeration, runner accounting, and `execute_pending_mutations`; isolate dispatch under the registered `.github/workflows/mutation.yml` `capacity-validation` mode; admit 14 fixed 16-worker preparation batches followed by four fixed 8-worker tail batches only after fresh conservative aggregate reservations; propagate source-bound terminal admission decisions into bounded preparation containment; freeze numerical decision and timer-specific censoring rules before enumeration; emit only strict `capacity_validation_*` artifacts that calibration, continuation, aggregation, and qualification consumers reject |
| Recover a complete failed capacity-preparation corpus without enumeration | Use the `capacity-validation/recover` controller with explicit failed source run/attempt/gate/grant, provider artifact digests, source candidate/corpus/manifests, conservative historical floors, separate recovery grant/controller SHA, and a clean frozen-source execution checkout; retain diagnostic-only schemas and reject any lineage, membership, environment, or budget conflict before measurement |
| Continue a partial staged preflight | Admit the source through `fettle.staged_preflight.validate_source_handoff`, revalidate compatible reports, and dispatch only the proven missing wave |
| Bound staged-preflight usage during transient GitHub job metadata | `fettle.staged_preflight.account_runner_minutes` with an explicit observation timestamp and workflow job timeout; charge dispatch-to-observation exposure without trusting revision-prone start metadata to reduce it, retain each raw snapshot and accounting result, and keep malformed or unbounded states non-pass |
| Observe bounded calibration worker waves and recover interrupted partial producers | Derive the finite lifecycle with `fettle.staged_preflight.calibration_observer_contract`; retain anomalous provider records in `account_runner_minutes`; validate cancelled producers separately and admit failed/timed-out checkpoint-only recovery only with exact producer/upload step outcomes plus source-run artifact provenance in `plan_calibration_continuation`; publish reports atomically and consolidate only an explicit validated representation inventory |
| Add a mutation target | Add the source path under `[mutation].paths`; add exact `[mutation.test_mappings]` entries when import discovery cannot select its tests; validate with `fettle mutation preflight --all` before `fettle mutation run` |
| Add or change a specification | Author the scenario under `specs/`, then use `fettle spec lint`, `fettle spec coverage`, and `fettle links` to close its evidence chain |
| Add an assurance input or release criterion | Produce a canonical `EvidenceArtifact`, aggregate it in `fettle assurance`, and compare evaluator changes with `fettle assurance-baseline` |
| Add operational reporting | Derive retained evidence through `fettle report`, `fettle insights`, or `fettle brief`; measure noise separately with `fettle bench` |
| Add anonymous operational metrics | Define bounded counters and aggregation in `fettle telemetry`; keep collection off unless organization policy enables it |
| Add CI or verification behavior | Keep local selection and counted test execution in `fettle verify`; resolve commands through effective policy; partial convention mappings fall back to the owning project/workspace's full suite; impacted stamps must cover every current implementation edit; and canonical evidence binds source, policy, scope, portable argv, test counts, and result state while pre/post drift is a tool error. Put remote gate orchestration in `fettle ci`, consume verify/CI state through the same canonical validators in gates, assurance, and brief, and put quality-finding baseline management in `fettle baseline` |

## Delegation and coordination

| Goal | Mechanism |
|---|---|
| Spawn a constrained child agent | `fettle spawn --role …` with capsule lineage (tighten-only) |
| Coordinate parallel items | Work items + claims (`fettle work claim`); use `fettle topology` for conflict advice and outcomes |
| Record or execute an implementation plan | Use `fettle plan`; feed recurring failures to `fettle learn` rather than silently changing policy |

## Public utility commands

| Goal | Mechanism |
|---|---|
| Explain a gate decision | Extend the trace vocabulary and renderer used by `fettle explain`; include a recovery action |
| Demonstrate the control loop | Keep `fettle demo` offline, deterministic, and independently verified |

## Infrastructure commands

`fettle completion`, `fettle lsp`, and `fettle worktree` are deliberately
excluded from the extension drift predicate. Their lifecycle and protocol
contracts are enforced by dedicated subsystem tests. The test contains the
same explicit frozen whitelist; there is no catch-all exemption.
