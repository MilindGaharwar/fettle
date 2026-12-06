# UX Spec: R1 release preparation

Status: approved scope from the owner on 2026-12-05; implemented for review.

HL-21 returned-review acceptance adds these observable scenarios:

- Given a repository disables one fail-closed and one optional dispatcher
  check, when the owner runs `fettle config --explain`, then the first is named
  as ignored with its reason and the second as disabled by the repository,
  whether configured by list or per-check key.
- Given a supported host registration and the requested unused-import edit,
  when the owner runs `fettle observe-host <host>`, then one bounded run
  prints PASS and writes JSON only if a fresh `adapter_check` Ruff `F401`
  decision exists for that exact file.
- Given no registration, no finding, a stale finding, timeout, or host failure,
  when the observation script evaluates the run, then it prints FAIL and does
  not write passing evidence.
- Given observation JSON with an absolute, home-prefixed, or parent-traversing
  reference, when it is imported, then import fails without replacing canonical
  evidence.

## Jobs to Be Done

When preparing the first trust-remediation release, I want a copyable host
observation procedure and a strict evidence-import command, so I can refresh
release evidence without reading source code or accidentally certifying stale
or incomplete observations.

When upgrading from v1.14.0, I want `fettle doctor` to explain the relevant
changes and identify obsolete host registrations, so I know when to rerun
`fettle init` before relying on governance.

When inspecting configuration, I want validation and provenance to describe
accepted keys and repository overrides accurately, so I can repair policy
without guessing.

## Personas Affected

- **New owner:** follows the runbook literally and needs commands, expected
  output, failure recovery, save locations, and time estimates.
- **Power user:** imports all observations in one deterministic command and
  uses JSON/test output to diagnose a rejection quickly.
- **Accessible user:** consumes linear terminal text and Markdown headings;
  status is always written as words, never conveyed by color or symbols alone.

## User Journey Map

| Phase | User action | Sees | Intended feeling | Pain removed |
|---|---|---|---|---|
| Entry | Opens `docs/uat/host-observation-runbook.md` | Prerequisites and one host at a time | Oriented | No code reading |
| Observe | Runs the listed commands on the owner machine | Explicit pass/fail oracle and save path | In control | No inferred host success |
| Import | Runs `fettle host-evidence import` | Per-host acceptance or one actionable rejection | Confident | No hand-editing canonical JSON |
| Diagnose | Runs `fettle doctor` | Upgrade notice and stale-registration recovery | Informed | No silent pre-`-P` registration |
| Release check | Runs the checklist dry run | Pass, fail, or owner-needed for every line | Ready | No prose-only completion claim |
| Exit | Opens the release PR | Evidence paths and remaining owner action | Certain | No accidental release action |

## Flow and Time Budget

1. Read prerequisites and create the documented evidence directory.
2. Observe Claude Code, Codex, and OpenCode independently; save each bounded
   result at the named path.
3. Run one import command; on success, inspect the generated canonical JSON.
4. Run `fettle doctor`; rerun `fettle init` only if the registration warning
   names the host.
5. Run the release-checklist dry run and resolve every fail.

Interaction budget: one runbook plus one import command after the three host
observations. Expected owner time: stated per host in the runbook; import and
doctor together under two minutes.

## States

- **First-time empty:** the runbook creates the evidence directory and names
  every required file; import reports each missing host.
- **Cleared empty:** deleting observations returns to the same explicit missing
  state; the canonical output is not partially replaced.
- **Filtered empty:** not applicable; there is no filtering surface.
- **Loading under one second:** commands print no synthetic progress.
- **Loading over one second:** host commands themselves remain visible; the
  runbook states expected duration and interruption recovery.
- **Populated:** import lists accepted hosts and writes one complete canonical
  document atomically.
- **Recoverable error:** a rejected file names the host, field, and corrective
  action; existing canonical evidence remains untouched.
- **Fatal error:** unreadable or conflicting input exits nonzero and writes no
  output.
- **Offline:** import, doctor, config checks, and release dry-run proofs require
  no network; real host observations follow each host's normal authentication.
- **Stale:** observations older than the policy maximum are rejected with the
  observed timestamp and maximum age.

## Information Architecture

- Runbook: `docs/uat/host-observation-runbook.md`, beside existing host UAT.
- Command: `fettle host-evidence import`, grouped by the artifact it owns.
- Doctor: existing `fettle doctor` output; no new navigation.
- Release proof: one dated dry-run record linked from the release checklist.
- Back behavior and state persistence: terminal-only; source observations stay
  in the owner-selected directory, while canonical output changes atomically.

## Accessibility and Progressive Disclosure

- Commands are copyable text, with no mouse dependency.
- Headings and ordered steps provide screen-reader landmarks.
- `PASS`, `FAIL`, `UNVERIFIED`, and `OWNER ACTION` are written explicitly.
- The common path is shown first. Schema details and troubleshooting follow the
  command that needs them; no essential action is hidden.

## Security and Privacy

- Saved observations contain no prompts, credentials, environment dumps, or
  unrestricted host transcripts.
- Import accepts only the bounded documented schema and rejects unknown fields,
  duplicate JSON keys, oversized input, paths masquerading as host names, and
  future or stale timestamps.
- The command never launches a host and never turns a failed observation into a
  passing entry.

## UAT Scenarios

### Scenario: complete fresh observations

Given fresh passing observations for Claude Code, Codex, and OpenCode
When the owner imports the observation directory
Then the canonical document is replaced atomically with those three passing
entries and Gemini explicitly unverified.

### Scenario: missing or stale observation

Given one required observation is missing, malformed, failed, future-dated, or
older than the capability-policy maximum
When the owner runs the import command
Then the command exits nonzero, names the rejected host and reason, and leaves
the previous canonical document byte-for-byte unchanged.

### Scenario: pre-isolated-mode registration

Given an installed host registration invokes the dispatcher without `-P`
When the user runs `fettle doctor`
Then doctor reports the registration as stale and says to rerun `fettle init`.

### Scenario: current registration

Given an installed registration invokes the dispatcher through the current
isolated-mode command
When the user runs `fettle doctor`
Then doctor does not emit the stale-registration warning for that host.

### Scenario: truthful configuration inspection

Given repository configuration sets `gates.verify.report` and
`dispatcher.disabled_checks`
When the user runs validation and explanation
Then `report` is accepted and the disabled-check value is attributed to the
repository layer rather than a different policy source.

### Scenario: publication ordering

Given release host evidence is stale or incomplete
When the release workflow reaches its host-evidence gate
Then publication cannot start; an unverified Gemini entry alone does not fail
the gate.
