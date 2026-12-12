# Public launch plan

Date: 2026-12-12. Status: planned; position in the order of work is stage 4a
of the [current plan](TODO.md#current-plan-2026-12-09). Items are L0 to L7 in
the [work queue](work-queue.md#public-launch-l0-to-l7).

## Why

Fettle's capability has grown for three months without its audience growing.
Measured on 2026-12-12 through the repository's own traffic data:

| Measure | 2026-08-15 | 2026-12-12 |
|---|---|---|
| Stars | 2 | 4 |
| Forks | 0 | 1 |
| Unique visitors, 14 days | 26 | 12 |
| Page views, 14 days | 818 | 244 (118 of them the Actions page) |
| Unique cloners, 14 days | 203 | 204 (4,600 clones; mostly automation) |
| Open issues without a reply | n/a | 1 (#45, opened 2026-10-05) |

An external assessment on 2026-12-12 proposed leading with one question a
developer already has: **"The agent says it is done. What evidence should I
accept?"** The reviewer checked that assessment against the repository and
the published 1.15.0 package and agrees with the positioning, with the
corrections recorded under "Known first-run defects".

## Decision (owner, 2026-12-12)

The launch is not the top priority now. It is prepared inside the existing
order of work and happens once, when it can be done well.

## When

The launch is gated on conditions, not on a date:

1. **Faster mutation runs are merged (Q19 to Q22).** Launch feedback produces
   code fixes; each must reach `main` in hours, not in a 6 to 8 hour run.
2. **Release R2a is published.** R2a carries the first-hour contract,
   `fettle status` and the message standard (Q7, Q9). These are the first-run
   experience a new visitor meets. The launch presents that release.
3. **L1 to L5 below are merged and the clean-machine proof in L2 is green on
   the published package.**
4. **The owner says go and names the date.**

Reasons for this position: a launch is a single opportunity per audience; the
first-run path on 1.15.0 has defects a newcomer would hit in the first five
minutes; and the two weeks around the year end are a weak window for a cold
start. Earliest realistic date: the first full working week after R2a is
published.

What does not wait: L0 (baseline and housekeeping) is documents only and is
done now, because the traffic baseline rolls off after 14 days.

## The proposition

> Your AI coding agent says it's done. Verify it.

Fettle checks whether tests actually ran, whether their results still apply
to the current code, and what remains unverified.

Order in which the public story is told; each step is introduced only after
the previous one is demonstrated:

1. Did the tests actually run? (counted execution; skipped tests)
2. Do the results still apply? (source or policy changed after the run)
3. Did the agent deliver what was asked? (specifications, acceptance)
4. Can someone else trust the result? (assurance record; later, attestations)
5. Does this apply beyond code? (only when evidence exists)

Claims that must not be made until the evals of stage 7 have run: any measured
reduction in agent error rates, cost or time. Individual detections may be
demonstrated; aggregate improvement may not be claimed.

## The demonstration

Three steps in one small project, run with the published package and no
agent, no API key and no hook installation:

| Step | Situation | Plain test runner | Fettle |
|---|---|---|---|
| A | Every test is skipped | exits 0 | `verify: RED`, "no tests executed (collected 1, skipped 1)" |
| B | The test genuinely passes | exits 0 | `verify: green`; behaviour PASS |
| C | The code changes; the test is not rerun | no signal | behaviour UNKNOWN, evidence is `wrong_source`; a release policy requiring behaviour fails |

## Known first-run defects (reviewer, 2026-12-12, published 1.15.0)

Observed in a new directory with `git init`, one module, one test, a fresh
virtual environment and an empty home. Each must be reproduced by the
implementing agent before it is fixed; the reviewer's environment is a
restricted sandbox and may differ.

1. `fettle verify` in a project that has only a `tests/` directory reports
   "no test command discovered". The user must know to write
   `[profile] test_command`.
2. Step A reproduces as described once the command is configured.
3. Step B did **not** reproduce: a passing test gave `verify: RED` with
   "source tree changed during verification", first naming
   `tests/__pycache__/…pyc`, and after an ignore file was added, naming
   nothing. Three attempts; not resolved.
4. Step C's message reproduces (`wrong_source; run fettle verify`).
5. `fettle assurance --policy NAME` needs an `[assurance.release.NAME]`
   table whose shape is not discoverable from the error
   ("unknown dimension require").
6. A first `fettle assurance` in a new project shows most dimensions as
   UNKNOWN with no ordering of what to do first.

Also confirmed: the package description on PyPI contains at least twelve
relative links (`docs/README.md`, `docs/INSTALLATION.md`,
`examples/assurance-loop/README.md` and others) that do not resolve from the
PyPI page; `.claude-plugin/plugin.json` reports version 1.6.0 against package
1.15.0; the automatic verification gate is off by default, so the pitch must
describe what a default install does.

## Work packages

Each is one pull request unless stated. Code items follow the pre-review
rule. Acceptance lines are in the work queue; this section gives the design.

### L0. Baseline and housekeeping (documents only; now)

- `docs/engagement/adoption-baseline-2026-12.md`: stars, forks, watchers,
  14-day views, visitors, cloners, top paths and referrers, release download
  counts, open issues, with the date and how each was read. The owner or an
  agent with repository traffic access supplies the figures; the table above
  is the reviewer's reading.
- A drafted reply to issue #45 for the owner to post: whether the proposal
  fits the plan, and where it would land.
- Reconcile stale R1 statuses in `docs/ROADMAP.md` and this directory with the
  published release.

### L1. First-run path works in a new project (code)

- Reproduce defects 1, 3, 5 and 6 from a clean install in a container, as
  scripted cases, before changing anything.
- Test discovery: a project with a `tests/` directory and pytest importable is
  discovered, or the refusal prints the exact two lines to add.
- Verification must not turn red because the test runner wrote its own cache
  files. Decide by evidence whether the cause is the snapshot's treatment of
  untracked cache files, a missing ignore default, or something else; record
  the cause as a class and every place it applies.
- `fettle assurance --policy` with a missing or malformed policy prints a
  minimal valid example.
- Belongs with Q7 and Q9 (first-hour contract, message standard); build
  together where that saves a mutation run.

### L2. Reproducible demonstration (code and example)

- `examples/verified-completion/`: the three-step project, a `README.md`, and
  one script that runs steps A to C and prints each command and result.
- A second built-in demo reachable from the command line that runs the same
  three steps offline in a temporary directory. The existing `fettle demo`
  keeps working; which one is the default is decided in L3 with the owner.
- Clean-machine proof: a CI job installs the built wheel with its declared
  dependencies in a fresh container with an empty home, runs the example
  script and asserts the three outcomes exactly. The same script runs in the
  release rehearsal and against the public package after publication.

### L3. First screen and public discovery path (documents; one metadata step by the owner)

- README first screen: the proposition, three lines of what it checks, the
  supported hosts, install and demo commands, then the three-step result.
  Architecture, mutation orchestration and the capability matrix move below
  or into `docs/`.
- Every relative link in the README that is rendered on PyPI becomes an
  absolute link; a test fails on a relative link in the package description.
  Takes effect on PyPI at the next release.
- One consistent example story: the README, the assurance-loop example and
  the demo show the same scenario or say why they differ.
- Plugin metadata version: reconcile with the package version or state the
  independent numbering where a reader will see it.
- Claims check: a table in the pull request mapping every sentence on the
  first screen to the test or demo step that proves it on a default install.
- Owner step: repository description and topics (settings; not a commit).
  Proposed description: "Verify AI coding agents' work. Catch skipped tests,
  stale results and unsupported completion claims across Claude Code, Codex
  and OpenCode."

### L4. Terminal recording (asset)

- 30 to 45 seconds, captioned, no sound needed, recorded from a real run of
  the L2 script on the published package. The recording script is checked in
  so it can be regenerated after each release. If any part is simulated it
  says so on screen.

### L5. Contributor readiness (documents and issues)

- Three small, genuinely open starter issues with acceptance lines, labelled,
  and not taken by an agent while an outside contributor is active on them.
- `CONTRIBUTING.md`: what to expect, a 24-hour first response during the
  launch fortnight, and how a superseded contribution is credited.
- Issue and pull-request templates checked for a first-time contributor.

### L6. Launch materials (owner writes; agents prepare facts only)

Agents prepare, the owner writes and posts. Community rules forbid generated
post text and coordinated voting; nothing is posted by an agent.

- Fact sheet: every number and claim with its source, and the limits
  (what Fettle does not do; what is off by default; hosts verified).
- Hard questions with honest answers: why not CI alone; why not a linter;
  how it differs from comparable projects; what it costs per edit; what
  happens when a hook is ignored.
- Channel list with each community's current rules, read on the day:
  a Show HN, the agent-tool community showcase threads, Python and testing
  newsletters (submitted early; editorial lead time), one technical article,
  and curated lists as a secondary route.

### L7. Launch fortnight (owner-led)

- Freeze: no risky merge to `main` and no release during the first three
  days. The demo must stay green.
- Daily log in `docs/engagement/launch-log.md`: stars, visitors, referrers,
  reported demo completions, install failures, outside contributions.
- Support: every issue and question answered within 24 hours; onboarding
  defects fixed first.
- Checkpoints: day 5, fewer than 150 relevant visitors means distribution is
  failing, so add channels; day 8, 300 or more visitors but fewer than six
  new stars means the proposition or first run is failing, so investigate
  before posting more; day 11, concentrate on the best-performing story.
- Close: results and lessons, including what did not work, published and
  fed into the plan.

## Targets

Primary: five developers outside the project reproduce the demonstration and
two try Fettle on their own repository, each recorded with a link. Secondary:
50 new stars in the launch fortnight. The star figure is a stretch target
from a cold start, not a forecast.

## Who does what

| Action | Who |
|---|---|
| L0 to L5 build, tests, documents | Implementing agent; code through pre-review |
| Repository description and topics, replies on issues, all public posts | Owner |
| Go decision and date | Owner |
| Review of claims against the product | Reviewer |
