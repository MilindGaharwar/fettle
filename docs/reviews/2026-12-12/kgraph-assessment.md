# Advisory graph assessment — 12 December 2026

This is a preparation record, not E11/E12 implementation, acceptance, or a
direction decision. The held graph-direction patch was not applied, advanced,
or used as the oracle. No graph result in this assessment changes a gate, test
selection, workflow, or policy.

Base: `6343b35f273b4f1ca431e827357174b6eaa6719b` (`origin/main` when the
sample was frozen). Engines: the owner's installed read-only `kgraph` and the
repository's advisory `python3 -m fettle.cli graph impact` command.

## Questions and falsification

| Question | Falsified when |
|---|---|
| Does either engine recover source-adjudicated callers for a deterministic function sample? | A fresh result omits any adjudicated caller. |
| Does the result narrow review rather than return a connected-component superset? | Precision is too low to reduce inspection, even if recall is high. |
| Does an uncommitted edit invalidate or change the answer visibly? | The engine reports a current result for changed source without rebuilding or identifying the changed snapshot. |
| Is state isolated by worktree? | Indexing or editing a detached worktree changes another worktree's freshness or result identity. |
| Would either engine have helped inspect five recent merged pull requests? | Changed production seams are not represented, or documentation-only changes receive an unhelpful source closure. |

The research tree was deliberately shallow: **H1**, use symbol callers; **H2**,
project native file impact to caller files; **H3**, rely on source inspection.
H1 and H2 were measured independently against H3. A missed required caller
falsifies promotion; broad inclusion is counted as noise, not safety evidence.

## Frozen sample and oracle

The sample was frozen before either graph was queried. The population was every
function or async function parsed from tracked `fettle/**/*.py`, including
methods and nested functions. For each identity
`path:qualified_symbol:first_line`, compute
`SHA-256(base_commit + NUL + identity)`, sort by hash then identity, and take
the lowest 20. The population was 1,888. The newline-joined identity list has
SHA-256 `c9a1d2d259aa6d39782fbd955e58858fd3e8d6f4817b13ffb3ee346a27127608`.

| # | Frozen identity | Direct caller functions adjudicated from source |
|---:|---|---:|
| 1 | `fettle/work_items.py:_claims_path:172` | 4 |
| 2 | `fettle/ci_gate.py:record_push:567` | 3 |
| 3 | `fettle/doctor.py:_opencode_isolated:355` | 2 |
| 4 | `fettle/suppressions_v3.py:is_suppressed:204` | 5 |
| 5 | `fettle/mutation_test.py:mutation_cache_reusable:3177` | 5 |
| 6 | `fettle/graph_shadow.py:shadow_verify:277` | 0 |
| 7 | `fettle/assurance.py:_provenance_dimension:336` | 1 |
| 8 | `fettle/doctor.py:check_integrations:566` | 1 |
| 9 | `fettle/adapters/python_adapter.py:PythonAdapter._parse_deptry_output:231` | 1 |
| 10 | `fettle/graph_types.py:SourceEntry.create:140` | 8 |
| 11 | `fettle/hypergraph.py:EphemeralGraph.endpoints:82` | 1 |
| 12 | `fettle/semantic.py:_graphify_files:65` | 1 |
| 13 | `fettle/demo.py:_repair_diff:51` | 1 |
| 14 | `fettle/policy_capsule.py:canonical_digest:95` | 5 |
| 15 | `fettle/mutation_test.py:select_bounded_shard_attempts:4820` | 20 |
| 16 | `fettle/worktrees.py:is_linked_worktree:55` | 2 |
| 17 | `fettle/runtime_secret_guard.py:redact_secrets:95` | 3 |
| 18 | `fettle/cli.py:cmd_assurance_baseline:1550` | 1 indirect dispatch-table caller |
| 19 | `fettle/boundary_rules.py:_module_to_path:32` | 1 |
| 20 | `fettle/mutation_test.py:report_from_mutation_checkpoint:1238` | 2 |

Adjudication used AST-generated candidates only as a worksheet. Each candidate
was then checked at its call expression and import/definition. Same-terminal-name
calls such as unrelated `.create()` methods were rejected. The CLI dispatch-table
case was retained as an indirect caller because `main` selects and invokes the
registered function. There are 67 adjudicated caller functions; 18 of 20 sampled
functions have at least one caller.

## Reproducible protocol

Run from a clean checkout of the base commit. The temporary paths below are
examples, not repository or user-specific paths.

```bash
git rev-parse HEAD
git ls-files 'fettle/*.py' 'fettle/**/*.py'
# Parse FunctionDef/AsyncFunctionDef identities, rank with the algorithm above,
# write the first 20, and hash the newline-joined identities before any query.

kgraph status --repo . --json
kgraph index --repo . --no-embed
kgraph status --repo . --json
kgraph search --repo . --json _claims_path
kgraph callers --repo . --json --transitive _claims_path
python3 -m fettle.cli graph status --root . --json
python3 -m fettle.cli graph impact --root . --json fettle/work_items.py
```

Repeat the two caller/impact commands for every frozen identity/path. For the
oracle, list direct `ast.Call` candidates whose terminal name matches, then read
the call, binding/import, and target definition. Record exact true callers,
false candidates, dynamic calls, and ambiguity. Do not infer truth from either
graph.

For edit and worktree behavior:

```bash
git worktree add --detach <temporary-worktree> HEAD
kgraph index --repo <temporary-worktree> --no-embed
kgraph status --repo <temporary-worktree> --json
printf '\n# freshness probe\n' >> <temporary-worktree>/fettle/work_items.py
kgraph status --repo <temporary-worktree> --json
kgraph callers --repo <temporary-worktree> --json _claims_path
python3 -m fettle.cli graph status --root <temporary-worktree> --json
git worktree remove --force <temporary-worktree>
```

The external index writes tool-owned cache outside the repository. The commands
were read-only with respect to tracked repository files. No embedding, network
query, graph patch, mutation workflow, or model call was used.

## Measurements

### Caller sample

`kgraph search` found the sampled definitions, but fresh `kgraph callers
--transitive` returned zero callers for all 20 names. This is 0/67 direct-caller
recall (0%) and 0/18 function-with-callers recall (0%). Empty output for the two
true no-entry-point samples is not positive precision evidence. Qualified-name
queries produced the same empty result.

Native `fettle graph impact` has no function node or caller command. At the only
common projection available, each sampled source file returned 384 affected
nodes. This is the known undirected connected-component behavior, not a caller
answer. It included external caller files broadly but excludes the seed module,
so same-file callers are absent. It therefore cannot meet function-caller recall,
and a 384-result answer does not narrow manual review. It must not be scored as
67 recovered callers merely because many caller files occur in a superset.

The native status build reported 570 nodes and 1,090 edges. Provider notes also
reported unresolved trace markers and unknown work-item specs. Those partial
semantic relationships were not converted into a pass.

### Freshness, edits, and worktrees

- Before indexing, `kgraph status` was explicitly stale. After `--no-embed`, it
  was fresh at the base commit with 532 files, zero parse failures, and Python,
  TypeScript, JavaScript, and Go coverage.
- In a detached second worktree, indexing produced a fresh worktree-specific
  result. Appending an uncommitted source comment changed status to stale with
  reason `working tree changed since last index`; a caller query preserved the
  stale flag instead of claiming fresh emptiness.
- The original worktree remained fresh after the second-worktree edit. This is
  evidence of repository/worktree state separation for this probe, not proof for
  concurrent indexing or every cache operation.
- Native `fettle graph status` rebuilds ephemerally. A comment-only source edit
  kept the same graph digest, node count, and edge count. That is expected for a
  non-semantic edit, but the output carries no source-snapshot identity or dirty
  marker, so a consumer cannot distinguish “unchanged facts” from “stale facts.”

### Five merged pull requests

The last five merged pull requests at the frozen base were inspected from their
GitHub file lists and merge diffs:

| PR | Merge | Inspection result |
|---:|---|---|
| #94 | `d99a7e2` | Changed workflows, scripts, six production Python files, and tests. This is the only one of five where caller/impact guidance could materially narrow runtime review; neither measured engine supplies dependable function callers today. |
| #95 | `a93f902` | Release metadata and one review-playbook edit. Source-graph impact is not the owning review mechanism. |
| #96 | `e47a245` | Documentation-only operating records. Source-graph impact would not establish cross-document consistency. |
| #97 | `d8402d4` | One measurement document. A code graph adds no useful acceptance evidence. |
| #99 | `6343b35` | Three planning documents. A code graph adds no useful acceptance evidence. |

This mix warns against evaluating graph value by recent-PR coverage alone: four
of five are documentation-led, while the one code PR is unusually large. A
future frozen corpus should stratify small/large code changes, dynamic dispatch,
same-module calls, renamed definitions, tests, and non-code changes.

## Findings and limitations

1. **Do not rely on either engine for function callers now.** The external
   engine indexed symbols but returned no callers; the native engine does not
   model functions and returns the broad connected component.
2. **Freshness behavior is materially better in the external tool.** It binds an
   index to head and dirty fingerprint and fails visibly stale after an edit.
   Native ephemeral construction avoids a persistent stale cache but exposes no
   source identity, which prevents evidence binding.
3. **The existing E11 order remains justified.** Repair file direction and
   completeness first; freeze precision/recall bars; only then consider E12
   function nodes in shadow. This assessment supplies preparation evidence, not
   authority to apply the held direction patch.
4. The sample is deterministic but only 20 functions in one Python repository.
   Terminal-name matching is weak for overloads and methods; manual binding
   reduced that error but is not a full Python runtime call oracle. Dynamic
   import, decorators, callbacks, reflection, and subprocess entry points remain
   limited or unresolved.
5. Timings were not retained as a portability claim. Hardware-dependent elapsed
   time would not answer caller correctness, and this lane did not benchmark
   repeated/concurrent cache operations.

## Adversarial review

The repository adviser route was unavailable under the task constraints. The
available adviser requires a retained external model request, first-use user
acceptance, and a sanitised prompt; supplying the actual private repository
files/callers required by the playbook would violate this lane's restriction on
repository private context. No substitute model was used.

A source-based adversarial pass found and resolved these issues:

- **False precision from empty results:** two sampled functions have no direct
  callers. Resolution: report aggregate recall and do not count empty/empty as a
  precision success.
- **Wrong oracle from terminal names:** `.create()` and `canonical_digest()` are
  ambiguous. Resolution: inspect bindings/imports and reject unrelated symbols.
- **Unfair engine comparison:** native impact is file-level, while the question
  is function callers. Resolution: state the capability mismatch and use file
  projection only to test narrowing, never as function-caller correctness.
- **Comment edit as a weak semantic test:** an unchanged native digest is
  legitimate for a comment. Resolution: use it only to test whether source
  identity/freshness is exposed, not whether graph facts should change.
- **Recent-PR selection bias:** four of five recent PRs are docs-led. Resolution:
  do not infer code-change effectiveness from this history and require a future
  stratified held-out corpus.

## Preparation-only recommendation

Keep `kgraph` and native graph output advisory and require direct source
inspection. Before any graph implementation, record an E11 acceptance corpus
with exact source snapshot identity, directed file dependents, explicit partial
states, and predeclared recall/precision thresholds. Re-run this frozen sample
only as development evidence; freeze a new held-out sample before E12. Do not
replace repository `kgraph` instructions, apply the held direction patch, create
obligations, narrow tests, or advance E12 from this result.

Not verified: runtime calls, concurrency, other repositories/languages,
embedding behavior, performance distribution, or independent reviewer replay.
Missing independent/adviser evidence remains a non-pass.

## Preparation validation

- Documentation, completion, work-item, and plan tests: 104 passed under fresh
  home and XDG state.
- Strict completion validation: valid and complete. This validates existing
  milestone records; it does not complete E11 or E12.
- Full Fettle scan: zero errors or tool errors and three inherited warning-level
  `debug-print-statement` findings in `fettle/post_edit.py` (two) and
  `fettle/quality_gate.py` (one). The same unchanged source is present at the
  base; no warning was suppressed or edited. The scanner's overall status is
  therefore `violation`, not a clean pass.
- Scrub audit and selected-file private-path/model/conversation-marker scan:
  clean. `git diff --check`: clean. The diff contains documentation only; no
  existing test or assertion changed. The change reads/writes no user file at
  runtime. The assessment procedure wrote only the external graph tool's cache
  and disposable temporary worktrees.
- Initial environment attempts are retained as failures: system `python3`
  lacked pytest; `uv sync --frozen` had no lockfile; hash-required installation
  rejected the repository's range requirements. Installing the declared local
  `dev` extra into this worktree's disposable environment enabled the passing
  test run without changing tracked files.
- A behavior differential and built-wheel two-mode run are not applicable to
  this documents-only measurement. The document diff was compared in full with
  the base. No mutation workflow was run or dispatched.

Status: PREPARATION READY
