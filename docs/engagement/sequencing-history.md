# Sequencing history

The dated sequencing decisions for Phase E, moved here unchanged from the
[to-do list](TODO.md) on 2026-12-09. They are the record of what was decided
and when. The order of work now in force is the
[current plan](TODO.md#current-plan-2026-12-09); where it differs from a block
below, the current plan governs.

## Sequencing decision (2026-11-14)

Recorded by the owner on 2026-11-14, after the full audit of `main` at
`1ffff5c`. This block governs wherever an item below says to wait for
audit-hardening acceptance, AH07, or the D4 run sequence: audit hardening was
accepted on 2026-10-26 (P0-1), and D4 closes with the D4 close-out pull
request on the evidence already retained. The items below are otherwise kept
as written; each still needs its own authorisation before it starts.

Order of work:

1. **D4 close-out.**
2. **Trust remediation TR-0 to TR-4** (Phase E): the P0 defects on the shipped
   hook path, the control plane, verification and first run.
3. **Trust remediation TR-5, the trust root.** The work-item lifecycle
   integrity packages (P0-2 to P0-7) are delivered inside TR-5 and do not run
   as a separate program: WP-WLI-0 and WP-WLI-1 supply the frozen schema and
   the red corpus, and WP-WLI-2 to WP-WLI-4 are implemented with TR-5's
   completion-validation changes, using the lifecycle plan as their
   specification.
4. **Disciplines** (P0-2a, P1-DS, P3-ED). Direction decided 2026-11-14; the
   inventory is in
   [discipline-inventory-2026-11-14.md](../discipline-inventory-2026-11-14.md).
   - After TR-3 merges: a narrow update in the disciplines repository, about
     seven changes, each with a replay case from the November sessions.
   - After TR-4 merges: bring the trimmed set into Fettle as an opt-in pack,
     installed by `fettle init` on request and never by default, with a test
     that every command and gate a skill names exists. This is WP-ED-4 without
     the pilot.
   - The sealed evaluation, held-out sets and advisory pilot of the DS and ED
     plans are deferred. They run only if the narrow update proves
     insufficient.
5. **Trust remediation TR-6 to TR-9.**
6. **M-NC1** (P1-NC1), the first non-code milestone, after TR-5 merges.
   (Superseded 2026-12-03: M-NC1 is held by owner decision.)
7. **P0-XE, P0-IL, P2-FM and P3** remain proposed. None starts before TR-5
   merges. The P0-XE mechanisms are reviewed together with the mutation
   decisions D1 to D5 in TR-8.

## Sequencing decision (2026-12-03)

Recorded on 2026-12-03, after an independent review of `main` at `0297bf9` and
of an external advisory plan dated 2026-11-26. The review record is
[independent-review.md](../reviews/2026-12-03/independent-review.md). A second
reviewer, in a separate session, checked that record and these plan changes on
pull request #84; its corrections are applied here.

Owner decisions (three):

1. The first release is cut after TR-4, not before.
2. M-NC1 is held and the focus stays on code for now.
3. The plan and documents are updated accordingly, including release
   milestones.

The owner also accepted a recommendation to repair the file-level graph before
adding function-level detail in shadow.

Everything else in this block is proposed by the review author and is not
authorised: the milestones after the first, the split of the second release,
the order below, and the condition that M-NC1 waits for E10. Where this block
differs from the 2026-11-14 decision, only the three owner decisions above
govern. Packages already authorised under P0-TR stay authorised. Every new
item needs its own authorisation before it starts.

Proposed order of work:

1. **TR-4** (pull request #83, merged as `f16a99e`), followed separately by
   E4a and E4b, merged together in pull request #85 as `a40ea9f`.
2. **Release preparation**: bring host evidence up to date (E4c) and write
   the upgrade notes for TR-1 to TR-4 (E4d).
3. **R1**, the first release. This position is the owner's decision.
4. **Control-plane core (E6a) and TR-6**, with CI policy from the base branch
   (E5a) pulled forward out of TR-5.
5. **R2a**, the narrow core in shadow, then **R2b**, the narrow core
   enforced, only when the conditions listed under R2b are met.
6. **TR-5**, the trust root, with work-item lifecycle integrity inside it as
   decided on 2026-11-14. It may proceed while R2a's evidence accumulates.
7. **R3.**
8. **Evals with a gates-off arm (E10).** Scenario writing may start at any time
   in parallel, because it touches no shipped code.
9. **Graph repair (E11), then function-level evidence in shadow (E12).**
10. **Enablement (E13), then R4.**
11. **TR-7, TR-8 and TR-9**, each followed by a release so that merged fixes
    reach users.
12. **M-NC1**, held by owner decision; proposed to wait until E10 reports.

Disciplines keep the position and conditions decided on 2026-11-14. TR-3
merged on 2026-12-03, so the sequencing precondition for the narrow
disciplines update is met; it still needs its own authorisation.

Proposed release rules:

- One pull request per package, merged only after the independent re-run, as
  now. Releases are cut at the milestones above, except defect and security
  patch releases, which may be cut at any time.
- Every change to a default, or to how policy layers resolve, has a changelog
  entry that says what changed and how to keep the old behaviour.
- At the tag, every host the release calls verified has an observation under
  90 days old. A host without one is listed as unverified and does not block.
  Gemini is unverified for R1 by owner decision; re-observing Claude Code,
  Codex and OpenCode is an owner action.
- From R2a onward, behaviour that newly blocks and any default-mode change ship
  advisory or in shadow for one release before enforcing. TR-1 to TR-4 and E4a
  repair existing gates and ship in R1 as defect corrections with upgrade notes.
- Unreleased milestones are R1, R2a and R2b. Version numbers are decided at
  release time.

## Sequencing addition (2026-12-06)

Owner decision 2026-12-06: work on the first-hour experience (a status
view, a message standard, a tutorial, guided setup and settings by command)
is placed in the order above as follows. The
[implementation plan](../first-hour-experience-implementation-plan.md)
defines packages FH-0 to FH-6. The placement is decided; each package still
needs its own authorisation before implementation starts.

- With step 4 (control-plane core and TR-6) and R2a: the acceptance
  contract (FH-0), `fettle status` (FH-1) and the message standard (FH-2).
  Item E6b.
- With R2b: the tutorial, executed in CI (FH-3). Item E6c.
- With step 10 (enablement, E13) and R4: guided setup (FH-4) and settings
  by command (FH-5), then the measurement (FH-6). Item E13a.
- Nothing is added to R1. No graphical interface is planned; one is
  reconsidered only after FH-6.

## Sequencing addition (2026-12-07)

Owner decision 2026-12-07, after a
[review](../reviews/2026-12-07/harness-research-review.md) of an external
brief on a minimal agent harness. The review record holds the reasons and
the evidence. The placements below are decided; each item still needs its
own authorisation before implementation starts.

- Adopted: detection of edits made through a shell command (item E6d),
  with TR-6 and R2a. Measured on `main`: such edits reach no post-edit
  check today.
- Amended: E10 gains two scenario families and a staged design.
- Folded into the first-hour experience: a compact obligation list is the
  `--json` output of `fettle status` (FH-1); descriptive agent-facing text
  is part of the message standard (FH-2).
- Recorded under E13: a classification of gates as outcome or method. No
  mode changes before E10 reports.
- Parked: evidence applicability in handoffs, until TR-5; a verification
  meter and detached verification, until E10 reports.
- Not adopted: any change to R1, to the order of the guards, or to a
  default on the strength of the paper alone.

Second part, same date, after a
[review](../reviews/2026-12-07/verification-practices-review.md) of a
companion brief on verification practices:

- Amended: E10 gains four more scenario families in which tests pass and
  the change is not ready.
- Adopted, small: an installed-CLI contract assertion in the existing
  wheel job (item E6e), and a check for tool-native suppressions on newly
  added lines (item E6f).
- Notes added to items that already own the idea: E5a (a change cannot be
  judged by a criterion it alters), P0-IL (design first, then a check,
  then judgement), TR-6 (a declared list of irreversible command classes
  as design input).
- Unchanged: the vacuous-test rule pack (P4-VT) stays deferred until its
  E10 fixture reports.
- Parked until E10 reports: a behaviour-receipt format for governed
  projects, and outcome tracking after merge.

Priority order of everything added on 2026-12-06 and 2026-12-07, within
the order already decided:

1. R1. Nothing is added to it.
2. With TR-6 and the control-plane core, for R2a, in this order: the
   first-hour contract (FH-0); shell-edit detection (E6d); `fettle status`
   and the message standard (E6b); the installed-CLI assertion (E6e).
3. With R2b: the tutorial (E6c); then native-suppression detection (E6f).
4. E10, whenever scenario writing has a free slot: the six added scenario
   families.
5. After E10 reports: the gate classification, P4-VT, and the parked
   items, each on its own authorisation.
