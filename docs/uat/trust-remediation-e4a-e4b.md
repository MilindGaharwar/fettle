# UAT Report: E4a Stop convergence and E4b Windows work items

Date: 2026-12-04

## Job and flow

When an effective policy changes during a governed session, an agent needs the
change to remain fail-visible without being trapped in an endless Stop loop.
The first Stop for each changed digest blocks and names the owner recovery. A
repeated Stop advises and allows termination. The agent cannot accept or repair
the policy. On Windows, work-item consumers must load normally; a write that
cannot obtain a real lock must return a visible non-pass and leave state intact.

## Runtime matrix

| Runtime | Scenarios | Result |
|---|---|---|
| Source unit contract | L-1 through L-10; Windows import/read/write-lock behavior | Pass locally |
| Installed plugin command | L-1 through L-10 | Pass locally |
| Installed bridge command | L-1 through L-10 | Pass locally |
| Native Windows installed bridge | Imports plus edit and Stop dispatch | Pending hosted Windows CI |

## Acceptance scenarios

| Label | Outcome and evidence |
|---|---|
| L-1 | Met by `test_l1_unchanged_enforced_policy_allows_stop` and `test_registered_stop_policy_integrity_meets_l1_through_l10`. |
| L-2 | Met by `test_l2_l3_l4_changed_digest_blocks_once_then_advises` and the installed test. |
| L-3 | Met by `test_l2_l3_l4_changed_digest_blocks_once_then_advises` and the installed test's active Stop. |
| L-4 | Met by `test_l2_l3_l4_changed_digest_blocks_once_then_advises` and the installed repeated Stop. |
| L-5 | Met by `test_l5_each_new_changed_digest_blocks_once` and the installed third-digest sequence. |
| L-6 | Met by `test_l6_restored_policy_allows_without_message` and the installed restore sequence. |
| L-7 | Met by `test_l7_unavailable_start_evidence_blocks_once_without_creating_it` and the installed missing-evidence sequence. |
| L-8 | Met by `test_l8_advisory_mode_advises_on_every_changed_stop` and the installed advisory sequence. |
| L-9 | Met by `test_l9_every_changed_decision_traces_gate_and_both_digests` and installed trace assertions. |
| L-10 | Met by `test_l10_marker_write_failure_blocks_unless_stop_is_already_active`, `test_l10_invalid_existing_marker_remains_a_block`, and the installed invalid-marker sequence. |

## What this does and does not cover

This change makes an enforcing policy-integrity Stop verdict converge once per
changed digest and keeps every changed-policy decision trace-visible. It does
not classify a change as tightening or weakening, let an agent accept or repair
policy, change the default mode, or weaken missing-state handling. It makes
work-item modules importable without POSIX locking and keeps reads available,
but it never writes claims without a lock. It does not change mutation-baseline
behavior; that remains recorded for TR-9. The exact residual secret readers are
recorded under TR-6 and are not implemented here.

## Decision

SHIP candidate after native Windows CI, full regression, strict completion,
and exact-head protected checks pass. Missing hosted Windows evidence is a
non-pass until observed.
