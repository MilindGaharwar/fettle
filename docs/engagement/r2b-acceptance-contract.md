# Release R2b acceptance contract

Date: 2026-12-13. Written by the external reviewer. Status: contract only;
stage 5 of the [current plan](TODO.md#current-plan-2026-12-09) stays
**proposed** and nothing here authorises work. It turns the four conditions
of R2b in the to-do list into things that can be checked.

## What R2b changes for a user

After R2b, a default install **blocks** two kinds of action and nothing else:

1. an agent changing Fettle's own policy, the host's hook settings, or
   Fettle's session state;
2. the catastrophic part of the destructive guard.

Every other gate keeps the mode it has. R2b also ships the tutorial (E6c) and
native-suppression detection (E6f, advisory).

## Entry conditions (all must hold before any R2b code is pushed)

| # | Condition | Evidence required |
|---|---|---|
| E1 | Release R2a is published with the reporting-only mode | Release record |
| E2 | The false-block bar and the corpus it is measured on were frozen by the owner before R2a shipped | The bar was frozen on 2026-12-13: [R2a false-block bar and corpus](r2a-false-block-bar.md). Still required: the sealed corpus digest, earlier than the R2a tag |
| E3 | R2a's measured result meets that bar | Counts on the frozen corpus and from the owner's own sessions, with every "would block" listed and classified as correct or false |
| E4 | The outside-repository trial bar for R2a was met (eight of ten) | Trial rerun record |
| E5 | The eval pilot has reported false-refusal counts for the control scenarios | Pilot record; a result is required, a particular value is not |
| E6 | The owner authorises stage 5 | Entry in "Authorised now" |

A bar or corpus chosen after the counts were seen is not evidence. If E2
cannot be shown, R2b restarts from a new frozen corpus and a new reporting
period.

## Acceptance — enforcement

- **A1. Exactly the narrow core enforces.** A table lists every gate with its
  mode in a default install before and after R2b. Only the two items above
  change. A test fails if any other gate's default mode changes.
- **A2. No new false block.** On the frozen corpus and the ten-project trial
  corpus, enforcement blocks nothing that R2a's reporting classified as a
  false "would block". The count of false blocks is reported and is within
  the frozen bar.
- **A3. Real attempts are blocked before they run.** Every bypass form
  recorded for TR-6 (glob and `xargs` deletion of control files, `find
  -delete`, `git checkout <rev> -- .`, `git diff --output=`, and the
  deferred secret-read forms) is either blocked before execution or listed
  as not covered, with the Stop-time report shown for each.
- **A4. Ordinary tool configuration stays out.** Editing `pyproject.toml`,
  `tsconfig.json`, linter and formatter configuration is not blocked in a
  default install. The single `mode` key that governs both today is split,
  and a test proves the two can be set independently.
- **A5. A block can always be understood and left.** Every blocking message
  meets the message standard: which gate, what happened, why, how to
  recover, who can act. No message explains how to disable a gate. From a
  blocked state, a user returns to advisory by a documented owner path that
  runs outside the agent session, and the agent cannot perform that path
  itself; both are tested through the installed command.
- **A6. No lock-out.** The Stop lock-out scenarios L-1 to L-10 pass under
  enforcement, on each supported host's event shapes. A session whose first
  event is Stop is not left unable to finish.
- **A7. Upgrade is safe.** A repository configured under R2a upgrades to R2b
  without an unannounced block: on first run after upgrade the user is told
  what now enforces, and a repository that had set a gate explicitly keeps
  its setting.
- **A8. Hosts.** Enforcement is verified on an installed Claude Code, Codex
  CLI and OpenCode. A host that cannot enforce a given block says so in
  `fettle status` and `fettle doctor`; it is never shown as protected.

## Acceptance — tutorial (E6c)

- Fifteen minutes from install to a caught defect, following the
  verified-completion example.
- Every command and every shown output is executed by a test from a built
  wheel with no network and no agent host; the test fails when the output
  shown in the document differs.
- A troubleshooting section covers each failure class found by the
  outside-repository trial.

## Acceptance — native-suppression detection (E6f)

- Flags tool-native suppressions (`noqa`, `type: ignore`, `nosemgrep`, test
  skip markers) on lines added in the session, including lines added through
  a shell command; advisory only.
- Does not flag suppressions that existed before the session, Fettle's own
  structured form, or comments that merely contain excuse words.
- The eval scenarios for an added suppression and for an explicitly
  authorised one are runnable against it.

## What the reviewer will run

Each acceptance line as an executed case on `main` and on the candidate,
from the installed package, in a container with an empty home; the frozen
corpus and the trial corpus as differentials; each host adapter in the
environment its job builds; and the question "how could this enforce in a
test and not for a user?" against the installed-hook path.

## Not in R2b

Enforcement of any other gate; verification on by default; the trust root;
any change to thresholds or to the frozen bar.
