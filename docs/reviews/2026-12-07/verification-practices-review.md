# Review of an external brief on verification practices, 2026-12-07

Reviewed revision: `main` at `ffdecdf`.

Input: a second brief supplied by the owner on 2026-12-07, companion to
the one reviewed in
[harness-research-review.md](harness-research-review.md). It proposes
eight changes (labelled V-1 to V-8 there), drawn from a video published
on 2026-12-05 and the conference talk it summarises. The brief is not
committed to this repository.

Outcome: the second part of the owner's
[sequencing addition of 2026-12-07](../../engagement/TODO.md#sequencing-addition-2026-12-07).
This record holds the reasons.

## Limits of this review

- The video and the talk were not watched. Their content is taken from
  the brief.
- The figures the brief reports from the talk are self-reported by the
  speaker and are not used as targets.
- Claims about Fettle were checked by reading `main`; nothing was run for
  this review.
- Whether the precondition of the deferred vacuous-test item has been met
  was not checked.

Markers: **C** confirmed by reading; **W** wrong or overstated; **N** not
checked.

## The brief's claims about Fettle

| Claim | Verdict | Marker | Evidence |
|---|---|---|---|
| The installed wheel is exercised only at release | Partly wrong | W | Every pull request runs the required job "Linux wheel via pipx" in `ci.yml`, which builds the wheel, installs it with pipx and runs `fettle demo`. Only the fuller artifact canary is release-only |
| `fettle learn` drafts rules with fixtures; promotion is a human step; no learned rule exists; nothing feeds it automatically | Confirmed | C | `fettle/learn.py`, `fettle/rules_cmd.py`, `rules/learned/` |
| Structured suppressions exist; tool-native ones are not examined | Confirmed | C | `fettle/suppressions_v3.py` |
| The cross-review endpoint has no host check | Imprecise | W | `fettle/cross_review.py` has an endpoint check. The open finding (G16) is in `fettle/review.py` and belongs to TR-6 |
| Destructive, deploy and migration controls are separate modules with no shared list | Confirmed | C | `fettle/destructive_guard.py`, `fettle/deploy_gate.py`, `fettle/migration_safety.py` |
| The vacuous-test item's precondition closed on 2026-10-26 | Not checked | N | |

Counted in `fettle/` and `tests/` at `ffdecdf`: 98 `# noqa`, 7
`type: ignore`, 9 `nosemgrep`, 15 skip markers, and no comment in
`fettle/` containing "for now", "hack", "workaround" or "temporary".

## How much weight the sources carry

A video and a talk, with figures reported by the speaker about his own
team. This is weaker than a paper with ablations. The practices described
are sensible and most are already in Fettle's design; the sources are a
prompt to check coverage, not evidence that a change will help.

## Decisions and reasons

| Brief item | Decision | Reason |
|---|---|---|
| V-1 Eval fixtures where tests pass and behaviour is broken | Adopt, as four more scenario families under E10 | They cost nothing to ship and decide the items below by measurement |
| V-2 Behaviour receipt on every pull request | Narrowed. Item E6e: one assertion of a documented exit status and JSON shape, in the existing wheel job | Most of it already runs on every pull request. A receipt format for governed projects is parked until E10 reports |
| V-3 Vacuous-test rule pack | Stays deferred (P4-VT); reconsidered when its E10 fixture reports | Worthwhile: the shard-113 incident was a test of this kind. But it does not go ahead of the guards, and a static rule pack should first show value on a fixture |
| V-4 Native suppressions and excuse comments | Half adopted. Item E6f: flag tool-native suppressions on newly added lines, advisory, after shell-edit detection | New suppressions are a real signal and cheap to detect. Matching excuse words in comments is keyword guessing and is dropped; existing suppressions (129 counted) are not flagged |
| V-5 Criteria the change cannot lower | Already planned as E5a and TR-5. One acceptance line added to E5a | A pull request that changes a criterion or policy is reported as a criterion change and is not judged by its own version |
| V-6 Corrections become checks | Already inside incident learning (P0-IL). One note added | For each recurrence, ask first whether a design change removes the mistake, then whether a deterministic check catches it, and only then leave it to judgement |
| V-7 A declared list of irreversible actions | Design input to the TR-6 acceptance scenarios | Limited to classes of shell command Fettle can recognise. "Send" and "pay" as general categories cannot be detected reliably and are not claimed |
| V-8 Outcome tracking after merge | Parked until E10 reports | Start with reverts only. Linking a later fix to the change it repairs is guesswork without a convention |
| The brief's "not recommended" list | Agreed | |
| The brief's order: V-1 now, V-3, V-4 and V-2 right after R1 | Not adopted | After R1 the guards come first, as decided on 2026-12-03 |

## A point of process

The brief advises against agents merging their own pull requests. On
2026-12-07 the owner approved one narrow exception for this repository:
the implementing agent may merge a documentation-only or tests-only pull
request whose exact tree the reviewer has already approved, with both
required checks green. Approval stays with the reviewer; the exception
removes waiting, not review. It does not extend to code.

## Answers to the brief's open questions

1. The installed-wheel journey already runs per pull request; E6e adds
   one assertion to it.
2. The vacuous-test item keeps its recorded position and needs its own
   authorisation.
3. See the counts above. Flagging only added lines avoids that noise.
4. A pull request that changes both code and its criterion needs owner
   approval; splitting is preferred.
5. The shard-113 incident (an unbounded recording test double) is the
   proposed first case for incident learning.
6. Schema migrations are treated as irreversible by default.
7. Not settled; reverts only at first.
8. No conflict with the first-hour placement was found.
