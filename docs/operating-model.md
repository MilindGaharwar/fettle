# Operating model

How work on Fettle is carried out. It applies to people and to agents, in
every session, without further instruction. The order of work is the
[current plan](engagement/TODO.md#current-plan-2026-12-09); the checks an
author completes are in the [review playbook](review-playbook.md).

Recorded by owner decision on 2026-12-09. It consolidates the working rules
agreed between 2026-11-14 and 2026-12-09.

## Roles

| Role | Does | Never does |
|---|---|---|
| Owner | Sets direction; authorises items; approves tags and releases | |
| Reviewer | Writes or approves acceptance contracts; re-runs and reviews every change independently; merges | Authors the change it reviews |
| Implementing agent | Writes scenarios, code, tests and documents; runs local gates | Verifies its own work as independent; merges code; tags or releases |
| Adviser | A second reader with no tools and no stake, consulted by the implementing agent | Overrides a rule or an authorisation |

The author of a change is never its independent verifier.

## What may be worked on

Only items listed under
[Authorised now](engagement/TODO.md#authorised-now), to the extent stated
there. A place in the plan is not an authorisation. An item marked proposed
or parked is not started.

## Three lanes

**Lane 1, free.** Scenario and contract drafts, reproductions, measurements,
plan documents and tests-only repairs. The implementing agent decides with
the adviser, commits locally and moves on.

**Lane 2, build ahead.** Code for an item authorised as "build ahead":

1. Write the acceptance scenarios first and commit them alone: exact output,
   exit status, and what must stay allowed.
2. Have the adviser attack the scenarios; correct them.
3. Build against them, with tests that fail before and pass after, and proof
   through the installed hook path in both launch modes for anything a hook
   prints.
4. Complete the [review playbook](review-playbook.md).
5. Announce the commit and its tree as ready for pre-review, and start the
   next item. Do not push.

Keep each item to one concern and one branch from current `main`. The
reviewer may change a contract after code was built to it; that rework is
accepted as the price of not waiting.

**Lane 3, gate.**

- Code is pushed only after the reviewer passes the exact tree. Anything
  changed afterwards needs a new pre-review.
- Only one pull request that triggers advisory mutation shards is open at a
  time.
- After a push, the author stays with the pull request until its checks are
  terminal.
- The reviewer merges, by squash, with the head pinned, and confirms that the
  new `main` tree equals the reviewed tree.
- One exception: the implementing agent may merge a pull request that
  changes only documentation or only tests when the reviewer has recorded
  approval of its exact tree on the pull request and both required checks are
  green. It never applies to code, workflows, scripts or packaging.

## Never without the owner

- Tag, release or publish.
- Delete data that cannot be restored.
- Weaken or bypass a check, hook, test or threshold; add a skip, an expected
  failure, an exclusion or a mutation pragma to obtain a pass.
- Change mutation tooling, the release workflow or a default mode.
- Start an item that is not authorised.
- Send secrets or raw host output anywhere.

## Obstacles

Diagnose, consult the adviser, fix and continue. A change to the local
machine is allowed when it can be undone (a rename, or a backup and
replace) and is recorded. One blocked item never stops the others. Stop an
item only after three diagnosed attempts at the same obstacle, with a short
report: what blocks, what was tried, what is recommended.

New behaviour that would block ships reporting only for one release: it
records and shows what it would have blocked.

## Evidence

Missing, partial, stale, skipped or contradictory evidence is a non-pass. A
timeout never confirms success. Every fettle and test command runs with a
fresh state directory. Repository files carry no private paths.

## Naming

Supported agent hosts may be named as products. No AI model or vendor is
named as author, reviewer or adviser anywhere in the repository.

## Learning

1. The implementing agent keeps one friction log across all work: what
   failed, the cause, the workaround, a category (environment, tooling,
   instruction, product defect, process), and whether it has happened before.
   The log is private; it may contain local paths.
2. After each release, and at least weekly, the entries seen more than once
   are distilled. Each gets one destination, in this order of preference: a
   design change that removes the mistake; a check or test that catches it; a
   line in this document, `AGENTS.md` or the review playbook; a to-do item
   for a product defect; or no action, with the reason.
3. The distillation is a documentation pull request under
   `docs/reviews/<date>/`, free of private paths and host output. The
   reviewer decides what is adopted.

The product form of this routine is incident learning (P0-IL) and its
session-end friction summary, which remain parked until TR-5 and TR-6 have
merged.

## What is enforced

Protected `main`, the two required checks and the hooks are enforced. The
rest of this document is not yet enforced by a check; Phase E item E15 and
stage 3 of the current plan begin to change that. Until then it holds
because the reviewer checks it.
