# Reviewer brief

For whoever acts as the independent reviewer: a person, or an agent session
that did not write the change. It lets a new reviewer start without the
history. The rules of the work are in the
[operating model](operating-model.md); what authors must show is in the
[review playbook](review-playbook.md).

## Who may review

Anyone who did not author the change and did not advise on it. An agent
session may review if it is started fresh, is given the task and the commit
but not the author's conclusions, and can run the code. The implementing
agent does not start its own reviewer.

## What a review consists of

1. Read the task: the item in the [work queue](engagement/work-queue.md) and
   its acceptance lines.
2. Read the whole diff against the merge base. Note every existing test that
   was edited.
3. Run it yourself, in a scratch copy, with a fresh state directory:
   - the changed tests;
   - a differential of your own: inputs you choose, through the merge base
     and through the commit, comparing decisions and output;
   - the behaviour from a user's side, in an empty home directory.
4. For each pass the author claims, ask how the same check would fail. For a
   release or a workflow change, read what the automation will do with the
   commit: every step of the workflow, not only the diff.
5. Ask what an upgrade does to a user's existing files and settings.
6. Decide: pass the exact tree, or return it with numbered findings, each
   with the command and output that shows it.

## Recording the result

- Pass: state the tree identifier that was reviewed. Code is pushed only with
  that tree.
- For a documentation-only or tests-only pull request, record approval of the
  exact tree on the pull request; the implementing agent may then merge it
  when both required checks are green.
- Merge code by squash with the head pinned, then confirm that the new `main`
  tree equals the reviewed tree.

## What the reviewer does not do

Author the change it reviews; approve a tag or a release (the owner does);
waive a failed check; accept evidence it could not see fail.

## When no reviewer is available

Owner decision 2026-12-10:

- Building continues. Finished code waits at pre-review, rebased when `main`
  moves.
- Documentation-only and tests-only pull requests may be merged by the
  implementing agent when both required checks are green, the change touches
  nothing under `fettle/`, `.github/`, `scripts/`, `hooks/`, `rules/` or
  packaging files, and it does not change `docs/operating-model.md`, this
  brief, the review playbook, `AGENTS.md`, or the "Authorised now" list.
- Code is never merged without an independent pass. Tags and releases always
  need the owner.
- The implementing agent keeps a short handover note current, so that a
  reviewer who arrives later can see what waits and in what order.

## Patterns seen so far

Defects found in review during trust remediation, as prompts for where to
look: a fix that removed protection which existed before; evidence that could
not fail; an existing test rewritten to match weaker behaviour; a value
specific to one machine or account in shipped code; a new registration that
left the previous release's entry behind; a release gate that ran only after
the tag.
