# Review of an external brief on a minimal agent harness, 2026-12-07

Reviewed revision: `main` at `ffdecdf`.

Input: a brief supplied by the owner on 2026-12-07. It consolidates two
earlier reviews and proposes seven changes to Fettle (labelled R-1 to R-7
there) in the light of a research paper on a minimal agent harness
(arXiv 2612.02442, submitted 2026-12-01). The brief is not committed to
this repository.

Outcome: the owner's
[sequencing addition of 2026-12-07](../../engagement/TODO.md#sequencing-addition-2026-12-07).
This record holds the reasons.

## Limits of this review

- The paper's results were not reproduced. The headline figures and three
  case studies were compared with the paper's abstract and project page
  only. The ablations, appendices and the harness's source were not read.
- No live agent host was run. The reproduction below drives the
  dispatcher directly.
- Whether any host reports files changed by a shell command in another
  way was not checked.

Markers: **M** measured by running the code; **C** confirmed by reading;
**W** wrong or overstated; **N** not checked.

## The brief's claims about Fettle

| Claim | Verdict | Marker | Evidence |
|---|---|---|---|
| Edits made through a shell command do not reach post-edit checks | Confirmed | M | In a temporary repository with the lint gate on, a PostToolUse `Write` of a file with an unused import produced an `adapter_check` Ruff `F401` finding and an edit-journal entry. The same defect introduced by `sed -i`, and a new file written by a heredoc, each reported as a PostToolUse `Bash` event, produced no finding and no journal entry. `fettle/dispatcher.py` records a target only for `Write` and `Edit` |
| The Stop path still notices such edits | Partly | M | With the verify gate enabled in enforce mode, Stop blocked with "source snapshot or HEAD changed". The verify gate is off by default, so with default settings a shell edit receives no feedback at any point |
| Advisory output is capped at three items and 2,048 bytes per turn | Confirmed | C | `fettle/config.py` |
| Verification records duration and treats a timeout as a non-pass | Confirmed | C | `fettle/verify_gate.py` |
| Trajectory inspection is deferred; a session report module exists | Confirmed | C | `docs/agent-trajectory-inspection-decision.md`, `fettle/session_report.py` |
| `hooks/subagent_inject.js` has 324 lines | Wrong | W | 85 lines |
| 17 packaged workflows | Not found | N | No directory of packaged workflows was located |
| 17 commands of about 3,600 words | Confirmed | C | `commands/` |
| Fettle can promote from evidence and has no path to demote | Overstated | W | `fettle ratchet` and `fettle rules demote` exist for rules. Whether they cover gates was not checked |

## How much weight the paper carries

- It is one paper, a week old at the time of this review, with no
  independent reproduction, written by the authors of the harness it
  favours.
- It measures task score, cost and time for an agent. It does not measure
  whether a change is safe to merge, which is what Fettle exists to
  establish. The harness performs no verification.
- Its finding that the best amount of structure depends on the capability
  of the model is relevant to how Fettle's evals are designed.
- Its over-caution case concerns a system prompt of over 3,000 words.
  Fettle's injected text is far smaller and already capped, so applying
  that result to Fettle is an extrapolation to be measured, not assumed.

It is therefore a reason to measure, and not a reason to change defaults
or the order of the plan.

## Decisions and reasons

| Brief item | Decision | Reason |
|---|---|---|
| R-3 Detect edits made through a shell command | Adopt. Phase E item E6d, with TR-6 and release R2a | It is a measured gap in the first promise in the README, on the default configuration, and agents increasingly edit through the shell. It does not depend on the paper |
| R-3's mechanism (a private snapshot repository per folder) | Not adopted yet | Its cost against the PostToolUse hook budget is unmeasured. E6d measures before choosing. Turn-level rollback is out of scope |
| R-3 "ship in shadow" | Not applicable | Post-edit checks are advisory. Routing more files to them adds no blocking behaviour |
| R-1 Eval scenarios with four arms and two tiers | Adopt in a smaller form, as an amendment to E10 | Four arms, two tiers, five rounds and 20 scenarios is about 800 runs. Start with gates off against Fettle as it is, on one tier; add a lower tier on a subset. The two new scenario families (shell-only edits, and benign tasks that use security vocabulary) are added |
| R-2 Compact obligation list | Folded into FH-1 | It is the same facts as `fettle status`. Its `--json` output is the list; no third surface is built. `fettle brief` stays for orchestrators |
| R-6 Descriptive agent-facing text | Folded into FH-2 | The message standard already requires what happened, why and one recovery command, and forbids explaining how to disable a gate. Method advice is added to what it excludes |
| R-5 Outcome and method gates | Classification only, recorded under E13 | The method gates are off by default, so demoting them changes little today. A demotion rule cannot be set before E10 has data |
| R-4 Evidence applicability in handoffs | Parked until TR-5 | It depends on the trust root's signing boundary |
| R-7 Verification meter and detached verification | Parked until E10 reports | No measurement yet shows polling waste in Fettle's own gates |
| The brief's "not recommended" list | Agreed | An agent loop, a one-shell mandate, a transcript store, a host adapter for the harness, dropping outcome gates, and using the advisory graph to waive checks all stay out |
| The brief's order: three documents now, and R-2 as the first experiment after R1 | Not adopted | Nothing is added before R1. After R1 the guards come first, as decided on 2026-12-03. Starting three more documents now repeats the pattern of side work that delayed R1 |

## Answers to the brief's open questions

1. The shell-edit gap is real at the dispatcher. Per-host behaviour was
   not checked and is confirmed inside E6d.
2. The first two eval arms need not wait for R3; this is recorded as a
   proposal under E10.
3. A lower tier is worth a subset of scenarios, not the full matrix.
4. The TDD and BDD gates are method gates. The outcome they serve is that
   tests exist and pass, which the verify gate owns.
5. The obligation list reuses the planned `fettle status --json`.
6. A demotion threshold is set only after E10 reports, by the owner.
7. Unmeasured. E6d measures the cost first and may run the comparison at
   Stop if it does not fit the per-event budget.
8. One conflict: placing R-2 ahead of the guards. Resolved above.
