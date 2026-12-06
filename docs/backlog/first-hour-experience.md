---
fettle-work-item: v2
id: first-hour-experience
status: open
scope:
  - docs/backlog/first-hour-experience.md
  - docs/first-hour-experience-implementation-plan.md
  - docs/engagement/TODO.md
  - docs/plan-index.md
spec: first-hour-experience-implementation-plan
---

# First-hour experience

Recorded 2026-12-06. Proposed; planning only. The owner approved where
this work sits in the Phase E order on 2026-12-06; no implementation is
authorised by this item. It is Phase E items E6b, E6c and E13a in the
[to-do list](../engagement/TODO.md).

## Why

A new user has no tutorial, no single view of what Fettle is enforcing,
and no way to change a setting except by editing `.fettle.toml` against a
517-line reference. Messages from checks follow no shared rule.

## What

The [implementation plan](../first-hour-experience-implementation-plan.md)
defines seven packages:

- FH-0: acceptance contract and baseline.
- FH-1: `fettle status`, with the guards package and release R2a.
- FH-2: a message standard, with the guards package and release R2a.
- FH-3: a tutorial executed in CI, with release R2b.
- FH-4: guided setup, with enablement and release R4.
- FH-5: settings by command, with enablement and release R4.
- FH-6: measurement, and the gate for any graphical panel.

## Out of scope

A graphical interface, telemetry, and any change to what a gate decides.
