# Friction distillation — 2026-12-09

Documentation only. This review distils recurring entries from the private
cross-phase friction log after release 1.15.0 was pushed. It contains no local
paths, raw host output, credentials, private configuration, or model names.

## Scope and method

- Source window: nine consecutive work phases ending 2026-12-09.
- Entries reviewed: 26.
- Entries marked as having happened before: 7.
- Recurring means at least two entries share a preventable cause or evidence
  failure. Each entry is assigned to at most one group below. The groups account
  for 14 entries, including all 7 entries marked as having happened before.
- The remaining 12 entries stay in the private log as one-off observations.

The counts are sanitized aggregates. The reviewer decides whether each proposed
destination and action should be adopted.

## Recurring friction

| Group | Count | Recurring pattern | Proposed destination | Proposed action |
|---|---:|---|---|---|
| Source provenance | 3 entries; 2 marked prior | A stale, detached, or unintended checkout made a command observe the wrong source. | `docs/review-playbook.md` | Before evidence collection, capture the repository, commit identifier, branch or detached state, and relevant modifications; validate them against the intended target. |
| Runtime prerequisites | 3 entries; 1 marked prior | An isolated environment lacked a required executable, state, or access prerequisite. | Owning setup or workflow documentation | Add a non-secret prerequisite probe before the evidence command and fail closed when a required prerequisite is unavailable. |
| Test selection validity | 3 entries; 2 marked prior | Remembered paths selected no tests, or a broad suite could not falsify the specific claim. | Testing guidance in `docs/review-playbook.md` | Collect the selected tests before execution and record one claim-appropriate discriminator, such as a contrast case, boundary fixture, fault injection, or direct state observation. |
| Command invocation validity | 2 entries; 1 marked prior | An assumed command form was invalid for the installed interface. | Owning command documentation | Record the installed command version and validate parsing with a non-destructive invocation before an expensive or stateful run. |
| Timeout evidence disposition | 3 entries; 1 marked prior | A bounded operation timed out and could not support its intended success claim. | `docs/review-playbook.md` | Record the declared budget, scope, phase, and retained partial artifacts; never infer success. A narrower retry cannot prove a full-scope claim. |

Timeout prevention is not grouped here. The observed operations have different
lifecycles, so their budgets and preventive changes remain with their owning
subsystems until evidence shows a shared cause.

## Entries not promoted

The 12 ungrouped entries remain in the private log. This review proposes no
repository-level action for them because each appears once in this source window
and none is needed to account for the seven explicitly recurring entries.

## Challenge outcome

The initial draft was challenged before publication. The following concerns were
accepted:

- source provenance was separated from runtime prerequisites;
- test selection was separated from command invocation;
- timeout disposition was separated from subsystem timeout prevention;
- every retained group now has a sanitized count and exclusive assignment; and
- evidence actions now name an observable preflight or retained result.

No proposal in this review changes behavior or authorizes implementation.
