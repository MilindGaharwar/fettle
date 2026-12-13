# Change impact plan

Date: 2026-12-13. Status: planned; stage 4b of the
[current plan](TODO.md#current-plan-2026-12-09). Items are G0 to G10 in the
[work queue](work-queue.md#change-impact-g0-to-g10). This plan carries out
Phase E items E11 and E12 and supersedes the held graph-direction patch of
2026-12-10.

## Decision (owner, 2026-12-13)

Change impact is the next priority after the faster mutation pipeline
(stage 3) and release R2a (stage 4), ahead of R2b, R3 and the stages after
them. The public launch (stage 4a) is owner-led and runs alongside; it does
not wait for this plan and this plan does not wait for it.

## What a user gets

Three questions, answered from the working tree, offline, with no setup:

1. **What does this change affect?** The functions changed, what depends on
   them, and the tests that cover them.
2. **Who calls this function?** Each caller with file and line.
3. **Did the work stay inside the task?** Edits and their impact compared
   with the declared scope.

And one property that separates this from a code-search tool: **every answer
says which code it describes, how complete it is, and what it could not
see.**

## Evidence this plan starts from

| Source | Finding |
|---|---|
| Independent review, `main` at `0297bf9` | `fettle graph impact` returns the rest of one connected component (377 of 486 modules) for any file in it; 88 modules return nothing; 2 `verifies` edges and no `implements` edge; build about 8 s |
| [kgraph assessment](../reviews/2026-12-12/kgraph-assessment.md), `main` at `e47a245` | External `kgraph`: 0 of 67 hand-adjudicated direct callers across a frozen sample of 20 functions. Native graph: no function nodes; 384 nodes for every sampled file. `kgraph` freshness is sound: results bound to head and a dirty fingerprint, visibly stale after an edit, isolated per worktree. Native output carries no source identity |
| Contextual-impact work (P48) | Held-out required-impact recall 78.05% against a required 100% |
| Same assessment | Four of the five most recent merged pull requests were documents; recent history alone is a poor corpus |

Open question recorded, not assumed: a zero for every one of 20 functions
suggests the external tool's caller stage was not built or not reachable in
that run (it was indexed without embeddings), not only that it is inaccurate.
G0 settles this.

## Design decisions

1. **One graph, inside Fettle.** The existing provider contract, ephemeral
   hypergraph and `SourceIdentity` / `FreshnessAssessment` types are kept and
   repaired. `kgraph` stays an external, advisory tool. What is taken from it
   is its freshness behaviour, and, later and only as an optional adapter,
   its multi-language parsing. Nothing requires embeddings, a network or a
   private service.

2. **Two kinds of fact, never mixed.**
   - *Measured*: produced by running code. Test-to-function edges come from
     per-test coverage recorded on the unmutated baseline (the data Q21
     records).
   - *Static*: read from syntax. Each static edge is `resolved` (the target
     is proven by import and binding analysis), `inferred` (matched by name
     with more than one candidate or an unknown receiver) or absent.
   Every edge carries its kind, its confidence and the file and line that
   create it.

3. **The answer contract.** Every command and every JSON answer contains:
   - `source`: commit, dirty fingerprint, worktree identity;
   - `freshness`: fresh, or stale with the reason;
   - `completeness`: per provider, complete or partial with counted reasons;
   - `results`: items, each with evidence;
   - `unknowns`: sites that could reach the subject but could not be
     resolved (dynamic import, call through a registry, reflection, string
     reference, unknown receiver type), each with file and line.
   An empty `results` means "none" only when completeness is complete and
   `unknowns` is empty. Otherwise the answer reads "none found; N sites
   could not be resolved" and exits distinctly.

4. **Dynamic dispatch is modelled, not ignored.** Fettle loads its own gates
   by name, so a purely static resolver misses them. The call provider
   therefore reads registries it can prove from syntax (literal module names
   passed to an importer, entry-point tables, registration decorators,
   literal `getattr`) and marks everything else as an unknown against the
   functions it could reach. A function exported, registered or referenced
   by string is flagged "open: callers outside static view are possible".

5. **Safe direction.** A consumer that would *narrow* work (fewer tests, a
   smaller mutation scope) uses an answer only when it is fresh and complete
   for the question asked; anything else falls back to today's wider
   behaviour and records why. A consumer that only *informs* (status,
   review, scope report) shows the answer with its labels.

6. **Shadow, then advisory, then used.** Each capability first runs beside
   current behaviour and is compared; it becomes visible advice after it
   meets its frozen bar on a held-out corpus; it influences what runs only
   with the owner's separate authorisation. Nothing in this plan blocks a
   user action.

7. **One definition of "changed function".** Q22 (mutate only changed
   functions) and this plan need the same thing: the definitions whose
   source differs between two snapshots, including nested, decorated,
   renamed and moved ones. There is exactly one module for it. Whichever of
   Q22 and G3 is built first owns it; the other adopts it and adds cases.

8. **Speed is part of trust.** Per-file facts are cached by content hash
   and assembled in memory. Targets on this repository: cold build under
   10 s, warm answer under 1 s, both measured and reported. Nothing runs in
   a hook until a later, separately authorised step.

## Measurement

Thresholds below are proposals. G1 freezes them with the owner and the
reviewer before any build; they are not changed afterwards without a
recorded decision, and never after seeing held-out results.

| Corpus | Contents | Used for | Proposed bar |
|---|---|---|---|
| Caller, development | The frozen 20 functions and 67 callers of the assessment | Building and debugging | None; it has been seen |
| Caller, held-out | At least 40 functions, stratified: same-module, cross-module, methods, decorated, nested, re-exported, dynamically dispatched, no callers. Chosen by a seeded draw recorded before adjudication; adjudicated from source by someone other than the builder; the reviewer re-adjudicates a sample | Promotion of G4 | Every true caller is either returned or counted in that function's `unknowns` (100%); at least 95% returned outright; at least 80% of `resolved` results are true callers; no `resolved` result is a different symbol of the same name |
| File dependents | Every static local import in the repository as ground truth, plus a hand list of by-name loads | Promotion of G2 | 100% of static imports; by-name loads returned or reported partial; median answer under 25% of modules |
| Change impact | At least 30 merged code pull requests, stratified by size and kind, excluding document-only ones. Ground truth: tests that execute a changed line (from coverage) and tests whose result changed | Promotion of G5 to G7 | Required-impact recall 100% whenever the answer claims complete; reduction in tests selected reported, with no bar |
| Mutation oracle | The Q21 equivalence set (at least 500 mutants, five files) | Cross-check of G5 | For every killed mutant, a killing test is among the tests the graph gives for its function |
| Other repositories | Three public Python projects of different shape (flat package, `src` layout with plugins, application with dynamic loading) | G9 | Build completes; partial states are reported, not hidden; a 10-function caller sample per project meets the held-out bar or the misses are explained as a class |

A missed required item fails promotion. Breadth is noise, not safety: an
answer that returns most of the repository does not pass by containing the
right items.

## Work packages

Code items follow the pre-review rule; each is its own pull request unless
bundling saves a mutation run. Acceptance lines are in the work queue.

### G0. Why the external tool returned no callers (documents; now)

Read-only on the owner's tool. Establish which stage produces call edges,
whether it ran, and whether a correctly built index recovers callers on the
same frozen sample. Deliver the cause, the corrected measurement if any, and
a reuse decision: nothing, freshness design only, or parsing as an optional
adapter. Give the adviser the real query outputs.

### G1. Contract, corpora and thresholds (documents and fixtures; now)

- The answer contract as a schema with examples for fresh, stale, partial
  and empty-with-unknowns.
- A short interface specification for `fettle impact` in the message
  standard's voice: what a user sees first, what they do next.
- The held-out caller sample drawn and sealed (digest recorded) before any
  G4 code exists; adjudication by a separate agent; reviewer spot-check.
- The change-impact pull-request list selected by rule, recorded.
- Thresholds proposed to the owner and frozen.
- Pre-mortem with the adviser: how could each bar be met without the
  property being true?

### G2. File level is correct (code; E11 steps 1 to 4)

- Provider digest computed once per provider result.
- Imports resolved correctly, including modules loaded by literal name at
  lower confidence; an unresolved local import makes the provider partial,
  with a count.
- Trace markers read from the syntax tree; fixture and example nodes
  dropped; test and module nodes of one file joined; work items linked to
  real specifications.
- Default `graph impact` is a directed walk of dependents; `--contextual`
  stays opt-in.
- Every output carries source identity, freshness and completeness.
- No new block: `stop_quality_gate` reads the same import graph and its
  decisions on the existing corpus do not change.

### G3. Definitions and definition diff (code)

- Function, method and class nodes with stable keys (file, qualified name)
  and `defines` edges; nested and decorated definitions; properties;
  conditional definitions reported as partial.
- Definition diff between two snapshots: changed, added, removed, renamed,
  moved; changed module-level statements reported separately; whitespace and
  comment-only changes are not changes.
- Shared with Q22 under design decision 7.

### G4. Static callers, in shadow (code)

- Call sites resolved through imports, aliases, attribute access on known
  modules and classes, `self` and class methods, re-exports.
- Registry-aware resolution and "open" marking under design decision 4.
- `fettle graph callers NAME` and `fettle graph dependents PATH`, labelled
  advisory, with the full answer contract.
- Measured on the development set while building; promoted only on the
  held-out set.

### G5. Tests for a function, measured (code)

- Test-to-function edges from recorded per-test coverage, marked measured,
  with the snapshot they were recorded on; stale coverage is reported, not
  used.
- Static fallback (tests importing the module) marked as such.
- Cross-checked against the mutation oracle.
- Depends on Q21's coverage recording being merged.

### G6. `fettle impact` (code; the user-facing step)

- `fettle impact` with no argument: the working tree against its merge base.
  With a reference, paths, or `path::function`: that subject.
- Human output, in this order: what changed; who is affected (callers,
  dependents); which tests cover it and whether they have run since the
  change; what could not be determined; the one next command.
- `--json` is the answer contract.
- One line in `fettle status` when a change is present.
- Under two seconds warm on this repository.

### G7. Consumers, in shadow (code; each promotion needs the owner)

Each consumer records what it would have done beside what was done:

- test selection for `fettle verify`;
- mutation scope and covering tests (comparison with Q21 and Q22);
- review packet lines: "changed function X has N callers this change does
  not touch";
- scope report: edits and impact outside the declared work-item scope.

Promotion of any consumer from shadow to effect is a separate owner
decision with its held-out evidence.

### G8. Change record (code; reporting only)

For a session or work item: the definitions changed, the snapshot before
and after, what depended on each, and which tests were run after the last
change. Answers "what did this piece of work change, and what would a
revert touch". Reverting stays a version-control action; this supplies the
list.

### G9. Other repositories and other languages (measurement, then documents)

- The three-repository run under the measurement table.
- A proposal, not an implementation, for file-level support in other
  languages through an optional parser adapter, with what each language
  would need to reach the same bars. Java, Rust and .NET stay parked until
  Python passes.

### G10. Replace the external tool in instructions (documents; E11 step 5)

After G6 meets its acceptance: planning documents and agent instructions
refer to `fettle impact`, advisory, with direct source inspection still
required for anything the answer marks unknown.

## Order and dependencies

```
now ─ G0, G1 (documents)
after stage 3 and R2a ─ G2 → G3 → G4 ─┐
                              Q21 ─ G5 ┼→ G6 → G7 (shadow) → owner decisions
                                       └→ G8
after G4 ─ G9      after G6 ─ G10
```

Releases: G2 to G6 ship in the next release after R2a as reporting-only
features. No version number is assigned here.

## What this plan does not do

- No gate, block or enforcement.
- No narrowing of tests or mutation scope without a separate owner decision.
- No claim of accuracy beyond the measured corpora, and no claim for
  languages other than Python.
- No dependence on embeddings, a network service or the external tool.

## Risks

| Risk | Handling |
|---|---|
| Static analysis of a dynamic language misses calls | Unknowns are first-class; narrowing requires completeness; measured edges from coverage where they exist |
| A bar is met on a seen corpus only | Held-out sets sealed before code; new held-out set for each promotion |
| Answers go stale silently | Source identity and freshness on every answer; a test edits a file and requires the stale label |
| Build cost creeps into every command | Budgets measured in CI; nothing in hooks |
| Two definitions of "changed function" diverge | One shared module (design decision 7); a test fails if a second implementation appears |
| Scope grows into a general code-intelligence product | The three user questions are the scope; anything else is proposed separately |
