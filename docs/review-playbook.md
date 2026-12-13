# Review playbook

How a change is checked before it is called ready, and why. The short form
is in [`AGENTS.md`](../AGENTS.md); the pull-request template asks for the
result of each step. It applies to people and to agents alike. How review fits into the flow
of work is in the [operating model](operating-model.md).

The steps come from defects found in independent review during trust
remediation (November and December 2026). Each was found late, after a
mutation run had been spent, and each could have been found by its author.

## 1. Differential check

Before relying on a new test, run it in a shallow clone the way CI checks out
the repository. A test that needs merge-base history must declare that boundary
and run in a job whose checkout supplies it; ordinary test jobs must not depend
on commit objects outside `HEAD`.

For release and workflow changes, list every job that reaches the changed test
or script and the checkout depth/ref each job receives. Run new tests with an
empty `HOME`, an isolated state directory, and no network assumption where the
job has none.

> a test suite launched by a gate must be run locally under that gate's exact
> environment before READY

**Do:** build a corpus of inputs for the behaviour you changed: commands,
configuration files, hook payloads. Use at least 30, including every case in
the task. Run the corpus against a `git archive` of the merge base and
against your commit. List every input whose decision or output changed, and
mark each as intended, with the reason, or as a regression to fix.

**Why:** a test written for the new behaviour shows that the new behaviour
works. It does not show what stopped working.

**Example:** a repair to the secret guard removed false blocks on ordinary
commands. It also allowed `ls; env` and `cat creds.txt;`, which the previous
code blocked. Running the same commands through both versions showed it at
once. The repair now carries a fixture of the earlier decisions, and a test
that fails if a blocked command becomes allowed.

## 2. Evidence check

**Do:** for every pass you report, make the same check fail: on the merge
base, with the hook unregistered, or with the fix reverted. Say how you made
it fail. If you cannot, say that the evidence does not count.

**Why:** a check that passes whether or not the behaviour is present is not
evidence.

**Examples:** a host-observation procedure looked for a trace file in a
place where none is written, so it could not have passed. Later, one trace
entry was taken to show that a hook ran once; a second experiment showed the
trace has one entry even when the hook runs twice.

## 3. Changed tests

**Do:** list every existing test you edited or deleted, with the old and new
assertion. A weaker assertion needs a reason tied to the task.

**Why:** an existing test that fails after your change is information about
the change before it is an obstacle.

**Example:** a change made `fettle config --explain` stop reporting that a
repository's attempt to disable a required check was ignored. The test that
asserted the report was rewritten to assert its absence.

## 4. Other-machine check

**Do:** search the diff for absolute paths, home directories, account,
region or model identifiers, tool-specific installers and platform
assumptions. List every file outside the repository that the change reads or
writes on a user's machine. Say what an upgrade does to files written by the
previous release.

**Why:** the author's machine is the one place the change is certain to
work.

**Examples:** a model identifier specific to one account was written into a
shipped command; a procedure used one installer where the machine used
another; a new registration location left the previous release's entry
behind.

## 5. Clean-environment run

**Do:** exercise the change from a built wheel, in an empty directory with
an empty home directory, in both launch modes.

**Why:** a source checkout hides packaging faults, and an existing home
directory hides first-run faults.

## 6. Adversarial review

**Do:** give the adviser the actual sanitised task files, final diff,
acceptance lines, surrounding callers or workflow, and the results of steps 1
to 5. The adviser has no tools and no stake in the change. Ask:

1. Quote each acceptance line. Which is not proved by the evidence shown?
2. How could this pass without the property being true?
3. Which jobs run this, in what environment and checkout, and what differs
   from local?
4. What existing behaviour on `main` does this change or lose?
5. What would an independent reviewer reject here?
6. Which input makes this fail open, or blocks ordinary work?

Reproduce each answer with a command or test before accepting or dismissing
it, and record every point and outcome under `docs/reviews/<date>/`.

**Why:** asking "is this right?" invites agreement. A reader who is asked to
find the fault finds more.

## 7. State what you did not verify

**Do:** end with a list of what you could not check.

**Why:** a stated gap can be covered by the reviewer. A hidden one is found
by a user.

## 8. Acceptance lines

**Do:** quote every `Accept when` line from the owning work-queue item word
for word in the ready report. Put the evidence or `not met` beside each line.
A plan or a reviewer's condition list never replaces the queue acceptance
contract.

**Why:** implementation plans can narrow around the chosen mechanism and make
the original outcome disappear. The queue records why the item exists.

## 9. Incident replay

**Do:** when a change responds to a failure, add a test that recreates the
failure as it happened: the exact commit, missing file, retained state, or
other decisive condition. Show that the new check catches it. Ask the adviser:
"here is the incident; would this change have stopped it, exactly as it
occurred?"

**Why:** a nearby synthetic failure can prove the implementation while missing
the incident that justified it.

## 10. Bypass question

**Do:** for every new path to a pass, approval, or allowed action, list all
existing checks that guard the same outcome and prove each still decides when
the new path is used. Add combinations of old-path state and new-path state to
the differential corpus. Ask the adviser: "which existing protection can be
avoided by using this new path instead?"

**Why:** a correct new path can still become an escape hatch from older,
stronger chronology or policy checks.

## 11. Blind attack cases

**Do:** before writing tests or showing implementation, give the adviser only
the goal, incident, and acceptance lines. Have it write attack cases. Compare
them with the planned tests, run them against the completed code, then give it
the implementation and ask for a second attack round.

**Why:** seeing the mechanism first anchors the attack to what the author chose
to build instead of what an adversary would try.

## 12. Surrounding paths

**Do:** give the adviser the callers of every changed seam and every other path
to the same decision, not only the diff.

**Why:** bypasses usually cross a boundary outside the edited function.

Sections 8–12 were added by owner decision on 2026-12-10 and apply to all
subsequent ready reports, including returned Q1 work.

## Before `PRE-REVIEW READY`

A ready report must also show:

- each acceptance line quoted verbatim, with evidence or `not met`;
- incident replay failing on the old commit or decisive old condition and
  passing on the candidate;
- tests run as CI runs them: a depth-1 clone, empty `HOME`, and isolated state;
- every gate-launched suite run locally under that gate's exact environment;
- for workflow changes, every job that reaches the commit and its checkout;
- no existing assertion weakened or deleted; for each changed assertion, its
  old form, new form, and task-bound reason;
- missing, stale, partial, or contradictory evidence retained as non-pass;
  and
- `fettle completion validate` passing before any completion claim.

The behaviour table has one executed row for every acceptance line and every
behaviour claimed unchanged, on both `main` and the candidate. Any difference
not required by an acceptance line is a defect. For a workflow change, the
table also names every job that runs the changed command, with its checkout,
container, permissions, and environment. A hosted timeout may prove timeout
handling; it never proves the required successful outcome.

Every new or changed function called by a workflow is executed at least once
in an environment built exactly as that job builds it. If several jobs call
the function with different installs, each environment is required. A unit
test in the author's development environment does not replace this evidence.

Code stays local until `PRE-REVIEW PASSED <tree>` names its exact tree. Any
tree change invalidates that pass. Documentation-only and tests-only pull
requests may be pushed and merged on green required checks only within the
limits in the reviewer brief. The reviewer merges code.

When a check fails, classify the cause before editing. List every workflow,
job, script, and caller to which that cause applies; repair the whole class in
the same change; and add executable evidence that the class cannot recur
silently. A prose restriction alone is not a repair.

## What this does not replace

The author of a change is never its independent verifier. These steps
reduce what reaches review; they do not remove the review. Protected CI and
an independent re-run remain the authority, as the
[trust remediation plan](trust-remediation-implementation-plan.md) states.

## Which steps are enforced

Today, none is enforced by a check; the template makes an empty section
visible. Phase E item E15 in the [to-do list](engagement/TODO.md) proposes
two checks in CI: one that fails when the template's sections are missing,
and one that reports every existing test whose assertions were edited or
removed.
