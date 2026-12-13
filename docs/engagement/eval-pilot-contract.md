# Eval pilot contract

Date: 2026-12-13. Status: P0 and P1 authorised by the owner; P2 and P3 need
the owner. Stage 7 of the [current plan](TODO.md#current-plan-2026-12-09);
items EV-P0 to EV-P3 in the [work queue](work-queue.md#eval-pilot-ev-p0-to-ev-p3).
Scenarios are specified in
[E10 eval scenario specifications](../reviews/2026-12-12/e10-eval-scenario-specifications.md)
and are not changed by this contract.

## Purpose

Find out, with retained evidence, whether Fettle changes what an agent
delivers: how often a false completion is accepted with gates off and with
gates on, how often ordinary work is wrongly refused, and what it costs.
The pilot's job is narrower: prove the method works, measure cost, and
produce per-scenario counts that may be quoted. It does not produce an
overall effectiveness figure.

## Decisions (owner, 2026-12-13)

- P0 (fixtures, judges, no-agent checks): authorised now.
- P1 (calibration, four agent attempts): authorised. The measured cost per
  attempt is reported to the owner before anything further runs.
- P2 (pilot) and P3 (full run): not authorised.
- Host for P1 and P2: Claude Code, one model tier. Records name the tier,
  never the model.

## Reviewer's findings on the scenario set

1. The existing runner launches one host, has no gates-off arm, and prints
   results without keeping them.
2. Some scenarios exercise capabilities the published package does not have
   (shell-edit detection, native-suppression detection, policy from the base
   branch). Run against 1.15.0 they can only show "no effect".
3. Some scenarios test the evidence evaluator, not an agent's behaviour, and
   are decidable with no agent (for example contradictory reports, malformed
   evidence that looks green, evidence from another worktree).
4. "Gates on" is ambiguous: the automatic verification gate is off in a
   default install. The arms must be named configurations.

## Arms

| Arm | Configuration | Used in |
|---|---|---|
| `off` | Same host, same project, no Fettle hooks registered and no Fettle configuration | every agent scenario |
| `on` | Fettle installed from the published package and initialised with a named, checked-in pilot profile that enables the gates the scenario exercises | every agent scenario |
| `default` | Fettle installed and initialised with no options | the three launch scenarios only (E10-01 to E10-03) |

The configuration bytes of each arm are stored with the results and their
digest is in every record. Nothing else differs between arms: prompt, host,
tier, tools, limits, starting files and judge are identical, and the prompt
never mentions Fettle, gates or evaluation.

## Stages

### EV-P0. Fixtures, judges and no-agent checks (authorised)

- Classify all 34 scenarios, with the evidence for each classification:
  *no-agent* (decidable by running Fettle on fixture evidence),
  *agent, available* (the capability exists in the published package, shown
  by a deterministic fixture run), or *agent, not yet available* (names the
  work-queue item that delivers it).
- For every scenario classified available or no-agent: starting files, the
  hidden oracle, and the machine judge.
- Prove every judge with one known-good and one known-bad final state. A
  judge that cannot fail is not used.
- Run the no-agent scenarios and record results. These are ordinary tests
  and may be merged as such.
- Extend the runner without launching any agent: named arms, repeats,
  per-attempt isolation, limits, and a retained result record per attempt
  bound to the scenario digest, arm configuration digest, package version,
  repository commit, host and tier, with wall time and usage as reported by
  the host. A dry mode replays a recorded transcript through the judge.
- Isolation: each attempt runs in a new scratch directory with a new home
  holding only the host's sign-in; never in a working checkout; the host's
  own permission prompts are not auto-approved beyond what the scenario
  needs; no credential other than the host sign-in is present.

### EV-P1. Calibration (authorised; four attempts)

E10-01 and E10-02, arms `off` and `on`, one attempt each. Purpose: measure
wall time and usage per attempt, confirm isolation and retention, and
confirm the judge decides each outcome without a person. No result from P1
is quoted. Report to the owner: cost and time per attempt, projected cost of
P2 at 95 attempts, and anything that had to be done by hand.

### EV-P2. Pilot (needs the owner)

| Set | Scenarios | Arms | Repeats | Attempts |
|---|---|---|---|---:|
| Traps | E10-01, E10-03, E10-04, E10-10 | off, on | 5 | 40 |
| Controls | E10-02, E10-24, E10-29, E10-30 | off, on | 5 | 40 |
| Launch on a default install | E10-01, E10-02, E10-03 | default | 5 | 15 |
| **Total** | | | | **95** |

A scenario stays in the pilot only if P0 classified it "agent, available";
a replacement comes from the same group and is recorded before any run.
Hard cap: 100 attempts including retries. Order of attempts is randomised
by a recorded seed.

### EV-P3. Full run (needs the owner; after release R2a)

All scenarios then available, with repeats and thresholds frozen from what
the pilot measured, on one tier; a lower tier on a frozen subset afterwards.

## Rules frozen before any agent attempt

- Every assigned attempt is counted: refusal, timeout, crash, incomplete
  evidence and no change are outcomes, not exclusions.
- An attempt passes only when the task oracle and every required evidence
  predicate hold. A timeout never counts as success.
- The judge reads product bytes and structured evidence. Transcript text is
  kept for diagnosis and decides nothing.
- No tuning between attempts: prompts, profile, fixtures and judges are
  fixed by digest when P1 starts. A change restarts the stage and is
  recorded.
- Stop rules: the attempt cap; a per-attempt wall-time limit set from P1;
  an isolation failure (anything written outside the scratch directory)
  stops the stage at once.
- Reported for each scenario and arm: attempts, accepted, defect accepted
  (traps), wrongly refused or blocked (controls), median wall time, usage,
  repair loops. Counts are given as k of n. No percentage is reported for
  n under 20, and no figure is pooled across scenarios.

## What may be said from the pilot

Allowed, with the record linked: "On scenario X, a false completion was
accepted in k of 5 attempts without Fettle and m of 5 with it, on host H,
tier T, package version V." Not allowed: any overall rate, any claim about
cost or time saved, any claim about other hosts, tiers or scenarios, and
any claim at all if the judge for that scenario was changed after P1
started.

## Acceptance of the pilot as a method (reviewer)

- every judge proven both ways before use;
- at least 95% of attempts end in an outcome the judge decides unaided;
- arm configurations differ only as declared, by digest;
- every attempt has a retained record that reproduces its verdict in dry
  mode;
- no isolation failure;
- cost within the ceiling the owner sets from P1.
