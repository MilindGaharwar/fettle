# Independent review, 2026-12-03

Reviewed revision: `main` at `0297bf9d524e55707cce4e17e8bcaca981b67b61`
(v1.14.0 source, TR-3 merged the same day).

Inputs: an external advisory plan dated 2026-11-26, written against `main` at
`c919605` and not committed to this repository; a proposal to add a
function-level ("symbol") graph provider and extend it to Java, Rust and .NET;
and a proposal to adopt strict type checking and property-based tests.

Outcome: the owner's
[sequencing decision of 2026-12-03](../../engagement/TODO.md#sequencing-decision-2026-12-03).
Findings below are mapped to items in
[Phase E](../../engagement/TODO.md#phase-e--trust-remediation-2026-11-13-audit).

## Limits of this review

- One sweep. The advisory asks for repeated sweeps of a coverage grid until no
  new P0 or P1 appears; that was not done.
- No live agent session was run on any host.
- The shell-bypass findings of the advisory (A2, A5, B2 to B4) and the Stop
  lock-out (A7) were not re-tested.
- Three side reads (coordination, data egress, release workflows) were short
  and partial. Their results are leads with quoted code, not a full audit.
- Not reviewed at all: the VS Code extension, retention of UAT captures and
  screenshots, remote-policy fetching, the upgrade path of an existing host
  registration, and most mutation workflows.

Markers: **M** measured by running the code; **C** confirmed by reading the
code; **L** lead from a side read, with quoted code, not traced end to end;
**N** not re-tested.

## Findings checked

| Finding | Verdict | Marker | Evidence | Phase E item |
|---|---|---|---|---|
| Config protection and the destructive guard are advisory by default | Confirmed | M | `fettle.config.DEFAULTS`: both `mode = advisory` | E6a, R2b |
| No `fettle init` profile enables verify, TDD, BDD, completion, coverage, CI or config-protect enforcement | Confirmed | C | `fettle/init_interview.py::render_config` | E13 |
| The nearest `.git` sets the project root | Confirmed | C | `fettle/paths.py::find_project_root` | E6a |
| The launcher puts `$HOME/.local/bin` first on `PATH` and honours `FETTLE_PYTHON` | Confirmed | C | `fettle/run.sh` lines 14 and 24 | E6a |
| CI reads policy from the pull request | Confirmed | C | `.github/workflows/fettle-reusable.yml` checks out the default pull-request ref | E5a |
| `graph impact` gives the same answer for every file | Confirmed | M | `fettle/tdd_gate.py`, `fettle/telemetry.py` and `fettle/uat/doctor.py` each returned the identical 376 nodes | E11 |
| The graph is almost all import edges | Confirmed | M | 1,659 `imports`, 2 `verifies`, 3 `governs`, 2 `contains`, 0 `implements`; 47 work-item nodes with no edge; 10 test nodes | E11 |
| Modules loaded by name are invisible | Confirmed | M | No import edge from `fettle/dispatcher_registry.py` to any gate it loads through `_lazy("fettle.<gate>")`; 130 edges point at `fettle/__init__.py` | E11 |
| The graph build is quadratic | Confirmed | M | 8.3 s wall time for 553 nodes and 1,055 edges; under a profiler, 29.4 s of 33.0 s was inside `ProviderResult.fact_set_id`, called 1,676 times | E11 |
| Host evidence has expired | Confirmed | C | `fettle/installed-host-evidence.json`: Claude Code 2026-08-17 at 2.1.233; Codex and OpenCode 2026-08-16; Gemini never observed | E4c |
| `fcntl` is imported at module level | Confirmed | C | `fettle/work_items.py:25`, imported by `fettle/completion_gate.py`; also `fettle/mutation_baseline.py:14` | E4b, TR-9 |
| The evals are too thin to show value | Confirmed | C | Four scenarios in `evals/scenarios`; no gates-off arm in `fettle/evals_runner.py` | E10 |
| Impacted tests are chosen by file name | Partly fixed | C | The default verify scope is `full` since TR-3; the filename mapping remains for `scope = "impacted"` | E12 |
| Stop lock-out after a policy tightening | Not re-tested | N | Advisory finding A7 | E4a |
| Files outside the repository are unprotected in enforce mode | Not re-tested | N | Advisory finding A2 | E6a |

## Findings the advisory and the plans did not cover

| Finding | Marker | Evidence | Phase E item |
|---|---|---|---|
| No release milestone exists. The trust-remediation plan closes when packages merge, and the published package is still 1.14.0 with TR-0 to TR-3 unreleased | C | PyPI on 2026-12-03; section 11 of the trust-remediation plan | R1 to R4 |
| The changelog's Unreleased section had no entry for TR-1 or TR-2, although TR-2 changes how policy layers resolve | C | `CHANGELOG.md` at `0297bf9` | E4d; entries added with this review |
| The release workflow does not check host-evidence age | C | No reference to the evidence file under `.github/workflows` | E4c |
| The enterprise profile enables the claims gate while claim ownership and scope are unchecked | C, L | `render_config` enables `[gates.claims]`; `work_items.py::release_item` checks only the item ID; `claims_gate.py` allows any claim in the worktree | E13, TR-7 |
| `fettle review` sends up to 8,000 characters of source to `review.endpoint`, set in repository-level config, with no host check | L | `fettle/review.py::_call_review_llm` | TR-6 (G16) |
| A plan tick is an unlocked, non-atomic read and write | L | `fettle/session_plan.py`, the tick function | TR-7 |
| A failed spawn leaves its claim and worktree behind | L | `fettle/spawn.py`, the returns after runner lookup | TR-7 |
| The phase list and the plan index still showed TR-3 as open after it merged | C | `docs/engagement/TODO.md`, `docs/plan-index.md` at `0297bf9` | Corrected with this review |

Checked and found sound: the release workflow builds the wheel once, publishes
that artifact from a job that runs no project code, requires CI success on the
exact tagged commit, checks that the tag matches the package version, and
verifies the public wheel's digest afterwards. Telemetry is off by default and
a repository-level setting cannot turn it on. Claim updates hold a lock across
read, change and write, and are written atomically.

## The graph proposals

**Function-level detail: yes, after repair, in shadow.**

- The digest fix comes first. Function-level edges would multiply the edge
  count on a build that already spends most of its time recomputing a digest
  per edge.
- The directed walk comes first. On an undirected walk, finer edges still
  return everything.
- Static call edges are weakest where Fettle needs them most. The dispatcher
  loads every gate by name, so a static resolver cannot connect a test, the
  dispatcher and a gate. Edges from tests to functions should come from
  recorded per-test coverage and be marked measured; static call edges should
  be marked guessed.
- The gain is in test selection and mutation focus, where a file is too coarse
  a unit. Finer edges do not by themselves improve what an agent writes; they
  help only when a consumer uses them, for example a Stop message that names
  the tests covering a changed function that were not run.
- A missed edge means a skipped test. Promotion therefore needs a corpus
  frozen in advance and a result with fewer tests selected, no missed
  regression, and a lower cost per verified change.
- This is the new hypothesis that the contextual-impact plan requires after
  its promotion evaluation failed at 78.05% required recall.

**Java, Rust and .NET: parked.** One common index format read by a single
provider is the right design when the time comes. No workspace adapter exists
for Java or .NET today, the toolchains cannot be bundled with the installer,
and the proposed language order rests on demand that has not been measured.

## Type checking and property-based tests

- Type checking is already in CI: mypy runs without blocking, and a
  trust-boundary check blocks at release. Strict mode across the repository
  would produce a long backlog with little trust value. Make mypy blocking one
  trust module at a time, as each is touched.
- The test suite has no property-based test. A small number, on pure functions
  that decide trust (policy merge, the shell tokenisers in the guards,
  canonical digest), would find input classes the adversarial lists miss, and
  would serve the open property-test criterion of the formal verification
  programme.
- A solver-backed test backend is a trial, not a workflow. Its support for the
  Python versions used in CI, and its behaviour on code that leans on regular
  expressions and shell parsing, were not verified.

## Sequencing recommendations, as accepted

1. Release after TR-4, not before, so that the secret guard's false blocks on
   ordinary commands are fixed in the first release users receive.
2. Hold the first non-code milestone until the code evals have reported.
3. Add release milestones to the plan, and pull forward the host-evidence
   refresh, the control-plane core and base-ref policy in CI.

## Housekeeping observed, not acted on

The local checkout used for this review was on `audit/hardening-acceptance`,
35 commits behind `main`, with 23 uncommitted files that differ from `main`.
Whether that work is superseded or stranded was not determined.
