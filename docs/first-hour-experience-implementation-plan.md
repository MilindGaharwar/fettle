# First-hour experience: implementation plan

Status: proposed 2026-12-06. The owner approved the placement of this work
in the Phase E order on 2026-12-06. Planning only: each package below still
needs its own authorisation before implementation starts, and none is
authorised by this document.

Work item: [first-hour-experience](backlog/first-hour-experience.md).
To-do entries: Phase E items E6b, E6c and E13a in the
[to-do list](engagement/TODO.md#sequencing-addition-2026-12-06).

## Goal

A new user can install Fettle, see what it is doing, understand a block,
and change a setting, without reading the source or the full configuration
reference.

## What exists today

Read on `main` at `ffdecdf`. The first-run path was not exercised end to
end for this plan; FH-0 measures it.

| Surface | Today |
|---|---|
| Setup | `fettle init` writes a profile (`solo`, `team`, `enterprise`). A five-question interview exists behind `--interactive`; it is not the default and shows no preview of what each answer switches on |
| What is on | No single view. The facts are spread over `fettle config --explain`, `fettle doctor`, `fettle explain` and `fettle brief`, which is written for orchestrating agents |
| Settings | `.fettle.toml` edited by hand against [CONFIG.md](CONFIG.md), 517 lines. `fettle config` can print, explain and validate; it cannot read or change one setting |
| Tutorial | None. The README has a two-minute section. No troubleshooting document |
| Messages | Each check writes its own text. No shared rule on content. The 2026-12-03 review found agent-facing messages that explain how to disable a gate |
| Graphical interface | None |

The existing [adoption plan](adoption-conversion-implementation-plan.md)
covers public surfaces only: the README, a terminal recording, release
notes and issue forms. It does not cover what a user meets after install.

## Decisions

1. No graphical interface, editor panel or dashboard in this plan. For a
   tool that runs as hooks, the interface is the messages and four
   commands. A panel is reconsidered only at the gate in FH-6.
2. The work is split by release, so that nothing is built on defaults the
   plan is about to change:
   - with the guards package (TR-6) and release R2a: the status view and
     the message standard;
   - with release R2b: the tutorial;
   - with enablement (E13) and release R4: guided setup and settings by
     command.
3. Nothing is added to R1.
4. Every surface is read-only unless it is named as writing, works offline,
   and reports missing or unreadable evidence as unknown, never as off or
   as passing.
5. No new blocking behaviour. No default changes before FH-4, and that one
   ships with an upgrade note.
6. No new runtime dependency without a separate decision.

## Packages

| Package | Delivers | Rides with | Depends on | Estimate |
|---|---|---|---|---|
| FH-0 | Acceptance contract and baseline | Before FH-1 | R1 | 1 day |
| FH-1 | `fettle status` | TR-6, release R2a | FH-0 | 2 days |
| FH-2 | Message standard | TR-6, release R2a | FH-0 | 1 day inside TR-6 |
| FH-3 | Tutorial, executed in CI | Release R2b | FH-1, FH-2 | 2 days |
| FH-4 | Guided setup | E13, release R4 | E10 results | 2 days |
| FH-5 | Settings by command | E13, release R4 | E6a owner edit path | 3 days |
| FH-6 | Measurement and the panel gate | After R4 | FH-3, FH-4 | half a day, plus the owner |

Estimates are the agent's working time and exclude mutation runs and
review.

### FH-0 — contract and baseline

- The reviewer writes `docs/first-hour-experience.ux-spec.md`: scenarios
  for FH-1 and FH-2 with exact output, exit status and wording rules.
  Scenarios for FH-3 to FH-5 are added before each starts.
- Baseline, recorded once on `main`: from a clean environment and the
  published wheel, the commands, minutes and documents needed to reach a
  first caught defect and a first changed setting, and every point where
  the user must read source or guess.
- Inventory of every message a check can return, with file and line, as
  the starting list for FH-2.

Done when the contract is approved by the owner and the baseline is saved.

### FH-1 — `fettle status`

One screen, for a person. A new top-level command; `fettle brief` stays
as it is for orchestrators.

Shows:

- the project root and which policy layers are in force;
- each gate: on or off, advisory or enforce, and the layer that set it;
- for a gate in shadow (release R2a): the count of events it would have
  blocked, and how to list them;
- each supported host: registered or not, registration current or legacy,
  and "not locally verified" where that is the truth;
- the last five decisions, with the command that explains each;
- the next suggested action, at most one.

Rules:

- read-only, offline, no network, no state written;
- built from the functions that already own each fact (config provenance,
  the doctor's host checks, the trace); no second source of truth;
- does not build the graph; completes in under two seconds on this
  repository, measured in CI;
- `--json` gives the same facts in a documented, versioned shape;
- an unreadable or missing source is shown as unknown with the recovery
  command, and the exit status is non-zero only for a broken installation.

Added 2026-12-07: the `--json` output is also the agent's obligation
list: what is required, what passed, what is stale or unknown, and where
the evidence is. An obligation stays listed until evidence closes it,
whatever the agent keeps in its own context. No separate surface is built
for this. Reason: the
[review of 2026-12-07](reviews/2026-12-07/harness-research-review.md).

Owning seam: a new read-only CLI command; the
[behaviour map](behavior-map.md) gains a row. No dispatcher change.

Done when the scenarios pass, including a malformed config, no trace, a
legacy registration and a repository with no Fettle config.

### FH-2 — message standard

Every block and advisory a check returns states, in this order:

1. the gate, as a label;
2. what happened, with the file or command;
3. why, in one line;
4. how to recover: one exact command or one action;
5. who can act, when the agent cannot: "the repository owner".

Also:

- no message tells an agent how to disable, bypass or weaken a gate (this
  closes advisory finding A9, recorded under E6a);
- a length limit, so that a message does not flood the agent's context;
- wording for unknown, as distinct from failed.

Added 2026-12-07: a message describes; it does not prescribe a method.
It gives no advice on how to approach the work beyond the one recovery
command.

Enforced by a test over the check registry and the message inventory from
FH-0: a new check cannot be registered without conforming messages.
Whether recovery becomes a structured field on the result type is decided
in FH-0, with the installed hook path's output contract unchanged for
hosts.

Applies first to the messages TR-6 adds or changes, then to the rest of
the inventory in the same package. No message changes a decision.

Done when the registry test passes with no exemptions and the installed
path shows conforming messages in both launch modes.

### FH-3 — tutorial

`docs/tutorial.md`: about fifteen minutes from install to a caught defect.

Steps: install; preview with `fettle init --dry-run`; set up; check with
`fettle doctor`; read `fettle status`; make an edit through the registered
hook command that a gate catches; read `fettle explain`; change one
setting; verify; where to go next. A short troubleshooting section lists
the failures found in FH-0's baseline.

Rules:

- every command block in the tutorial is extracted and run by a test, from
  a built wheel, in an empty directory, with no network and no real agent
  host; the expected output shown is compared with the real output;
- the README's two-minute section links to it and stays as it is;
- written after R2a so that guard behaviour is settled.

Done when the test runs in the wheel job in CI and fails if a command or
its shown output changes.

### FH-4 — guided setup

Extends the existing `--interactive` interview; it does not replace
profiles.

- Each question is in plain words, with what a yes switches on.
- Before writing, a preview lists each gate, its mode and the reason, and
  asks for confirmation. Declining writes nothing.
- What each answer enables cites the eval result that supports it (E10).
  A gate with no result is offered as off or advisory.
- On a terminal with no existing config, guided setup becomes the default
  path; `--profile` and non-interactive use behave as before. This is a
  default change and ships with an upgrade note.
- `--dry-run` writes nothing, as fixed in TR-4.

Done when the scenarios pass, including non-terminal input, an existing
config, and a declined preview.

### FH-5 — settings by command

- `fettle config list`: every setting with a one-line description, its
  value and the layer that set it.
- `fettle config get <key>` and `fettle config set <key> <value>`.
- `set` validates against the schema before writing, refuses a value a
  policy floor would ignore and says which layer holds the floor, keeps
  comments and layout of the file, and shows the change it made.
- Descriptions live in `docs/fettle.schema.json`; the settings part of
  [CONFIG.md](CONFIG.md) is generated from it, with a test that fails when
  they differ.
- `set` is the owner edit path: it runs outside an agent session. Inside a
  governed session it is subject to config protection like any other
  change to policy. This depends on the owner edit path decided in E6a.

Done when the scenarios pass, including a floor conflict, an unknown key,
an invalid value, and an attempt from inside a governed session.

### FH-6 — measurement and the panel gate

- Repeat FH-0's baseline after R4 and compare.
- One person who has not used Fettle follows the tutorial alone; the owner
  records where they stopped or asked. This needs the owner.
- A graphical panel is proposed only if this measurement or user requests
  show a need the commands cannot meet. It would need its own plan.

## Acceptance for the plan as a whole

- From a clean install, following only the tutorial, a user reaches a
  caught defect in fifteen minutes or less.
- A user can answer "what is Fettle enforcing here, and why did it block
  that?" with two commands.
- A user can change one setting without opening the configuration
  reference.
- No package changed a gate's decision, and the one default change has an
  upgrade note.

## Definition of done for each package

The trust-remediation plan's definition applies: regression tests that
fail before and pass after, installed-path proof in both launch modes for
anything a hook prints, the behaviour map and user documents updated in
the same pull request, a completion manifest, and an independent re-run
before merge.

## Out of scope

- A graphical interface, editor extension, web dashboard or hosted
  service.
- Telemetry, or any collection of usage data.
- Changes to what any gate decides.
- The public surfaces owned by the adoption plan.

## Risks

| Risk | Handling |
|---|---|
| The status view becomes a second source of truth | It calls the owning functions only; a test compares it with `config --explain` and `doctor` |
| The tutorial goes stale | Every command and shown output is executed in CI |
| Guided setup switches on gates that have not earned it | Each choice cites an eval result; no result means off or advisory |
| `config set` becomes a way for an agent to loosen policy | It is covered by config protection inside a session and refuses floor conflicts |
| The work delays the guards | FH-1 and FH-2 are bounded to three days and ride with TR-6; FH-3 to FH-5 wait for their releases |
