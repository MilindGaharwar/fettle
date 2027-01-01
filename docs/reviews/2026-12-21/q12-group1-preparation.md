# Q12 group 1 preparation

Status: preparation only. This record, fixture, and static replay test add no
guard behavior and authorize none. Q12 remains blocked on Q5 reporting-only
mode and the Q9 message standard.

## Scope

The first Q12 group in `docs/engagement/work-queue.md` owns:

1. the five shell-analysis bypasses listed in `docs/engagement/TODO.md`; and
2. the secret-read forms retained for TR-6 in the same item.

Later Q12 groups—destructive guard, spawn and MCP gates, role separation, and
the output guard—are excluded. Forms that the TODO says TR-4 already repaired
are excluded except where a direct form is an unchanged-control observation.
No shell string in the corpus is executed. The static test passes each string
as data to the current owning check function.

## User story and flow

As the future Q12 implementer, I want one current-main corpus containing the
known gaps, already-recognized commands, and ordinary commands, so that I can
show exactly which decisions change without weakening an existing decision or
blocking ordinary work.

The future flow remains the existing PreToolUse flow: a host supplies a Bash
request, the registered guard decides, and Q5/Q9 provide reporting-only output.
This preparation does not alter that flow.

## Assumptions and tradeoffs

- `origin/main` at `38dc370bb624ccb4b3be5b35a4cf6f4d3c966f45` is the baseline.
- The corpus records observed decisions, not desired future decisions. A
  retained form that current main already blocks stays recorded as `block`.
- Synthetic credential content exercises the secret boundary without reading a
  user file or credential.
- Direct function replay is safe and deterministic, but it is not installed-hook
  evidence. Both installed launch modes remain required after behavior exists.
- A fixed baseline makes drift visible. Updating it requires a fresh observation
  and an explained per-case differential; it must not be refreshed mechanically.

## Corpus contract

`tests/fixtures/q12_group1_main_38dc370.json` contains 50 unique inventory
observations plus ten ordinary near-neighbors:

| Class | Purpose | Count |
|---|---|---:|
| `retained_gap` | The five TR-2 review shell bypasses | 5 |
| `retained_read` | Exact retained TR-6 read forms | 30 |
| `existing_guard_decision` | Decisions that a later change must not weaken | 6 |
| `ordinary_control` | Ordinary commands that must remain allowed | 9 |

The replay tests verify the baseline commit, bounded seams and classes, unique
IDs and command strings, exact group and baseline-decision counts,
class-to-reason mappings, every recorded owning-seam decision, and every
effective composed decision. It rejects row deletion, duplicate commands or
IDs, class/reason relabeling, an ordinary block, and premature population of
the future oracle. It also rejects moving an inventory row to the other owning
seam while leaving the two-seam set unchanged.

The exact baseline is pinned by commit `38dc370`, tree `f0f15b9`, and capture
digest `3a4f829`. The history-required capture utility archives that commit,
runs its dispatcher with an empty synthetic home and state root, proves the
subprocess imported Fettle from the extracted archive, and compares all 60
decisions to the fixture. Ordinary CI tests use the current source tree because
a depth-1 checkout need not contain the pinned historical commit.

## Current-main observation

The initial probe used `python3` because this environment has no `python`
alias. The failed alias invocation imported no project code and is not evidence.
The unchanged `python3` probe showed:

- all five retained control-plane bypasses allowed;
- direct control-plane writes remained advisory;
- 26 of 30 retained secret-read forms allowed and four blocked; and
- every ordinary control allowed.

The committed static replay is the reproducible evidence. These results are
baseline observations only. In particular, `allow` does not yet mean a Q12
acceptance failure, and `block` does not prove the future reporting-only path.
An altered-copy contrast inverted one recorded decision and the replay rejected
it, showing that the passing replay can fail.

The Fable return identified structural weakening paths in the first candidate.
The revised contract closes those paths and records a reason for each decision.
A benign-content ablation showed that seven blocks depend on resolving a
secret-bearing synthetic file; the remaining retained forms stay allowed
because current main does not resolve their read path. Ten near-neighbors remain
allowed through the composed dispatcher.

## Future acceptance evidence

Once Q5 and Q9 merge, implementation must quote and prove the queue contract:

> for each group, a corpus recorded from `main` shows no command that was
> blocked becomes allowed, each newly recognised command is reported as
> would-block and not blocked, and a list of ordinary commands stays allowed.

Required evidence then includes a before/after decision table for all corpus
rows, failing-before/passing-after tests for newly recognized forms, exact
reporting-only output and exit status, both installed launch modes, a depth-1
clean-environment run, Fettle gates, and independent exact-tree review.
The fixture records this future oracle as pending on Q5 and Q9 and deliberately
contains no expected post-change value.

## Not verified

- No Q12 behavior, future message, future exit status, or built package was
  tested. The source-tree dispatcher was exercised only to capture baseline
  effective decisions.
- No shell command from the corpus was executed.
- No claim is made that the retained inventory is sufficient for later groups.
- Q5 and Q9 integration is unavailable because neither dependency is merged.
- The ambient kgraph index was stale, so its impact output is retained as a
  non-pass rather than evidence of affected callers.
- Boundary mode reported 13 inherited findings outside this diff; those results
  are non-pass and are not attributed to this candidate.
- Strict completion validation is non-pass because ten existing completion
  records report stale work-item scope digests. This candidate does not alter
  those records or claim completion.
- The author is not an independent verifier.
- The requested second Fable review is unavailable: the first request timed out
  without text and one bounded retry returned no visible review text. Neither
  result is review evidence, and no third request was made.
