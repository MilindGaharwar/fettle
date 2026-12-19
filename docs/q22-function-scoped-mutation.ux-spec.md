# UX Spec: Q22 function-scoped mutation

## Jobs to Be Done

When I open a pull request, I want mutation work limited to the production
definitions and module statements I changed, so I receive useful feedback
without waiting for unrelated files. When Fettle cannot prove that narrower
scope is complete, I want it to use today's wider scope and tell me why, so an
optimization can never hide a changed function.

When I maintain `main`, I want a periodic whole-file run to revisit every file
changed since the last accepted scheduled run, so pull-request narrowing does
not erase mutation debt.

## Personas and journey

| Persona | Entry | Sees | Exit | Risk controlled |
|---|---|---|---|---|
| New contributor | Opens or updates a pull request | The ordinary mutation check and a retained scope reason | Acts on survivors or continues after a clean advisory result | No new command or configuration to learn |
| Power user | Inspects the retained JSON | Exact head/base/merge base, selected ranges, fallback reasons, and counts | Reproduces the selection from the same identity | No opaque narrowing |
| Accessible user | Reads line-oriented logs or JSON without color | Text status, counts, reason, and recovery action | Understands success or non-pass without visual cues | No color-only status or animated output |
| Maintainer | Reviews the scheduled `main` result | Whole-file catch-up scope and survivor debt | Plans debt work; no merge gate changes | Incremental blind spots are revisited |

## User flow and budgets

1. The contributor opens or updates a pull request; no extra action is needed.
2. Preparation resolves the exact merge base and reports either
   `changed_definitions` or `whole_file_fallback` for every applicable file.
3. Existing shard execution and aggregation run against the retained ranges.
4. The contributor reads the ordinary advisory result and, only when needed,
   expands the retained scope details.

Interaction budget: zero added clicks and zero added commands. Preparation must
stay inside the existing job timeout. Narrowing must not change the mutation
runner, score policy, exclusions, shard concurrency, or execution timeout.

## States

- First-time empty: no applicable production or mapped-test change yields the
  existing explicit `not_applicable` result, never a blank report.
- Cleared empty: a proven version-only release edit retains Q19's zero scope.
- Filtered empty: a changed production file whose changed statements generate
  no mutants still retains its selected ranges and zero count.
- Loading brief: preparation reports that it is resolving merge-base ranges.
- Loading long: existing worker progress remains visible; Q22 adds no spinner or
  rewritten terminal output.
- Populated: retained evidence lists selection mode, ranges, changed files,
  fallback reasons, and terminal mutant counts.
- Error recoverable: an unreadable base blob, unparseable source, ambiguous
  rename, or unsupported definition shape uses whole-file scope and names the
  reason.
- Error fatal: missing or malformed Git identity keeps the existing non-pass;
  it must not be converted into a whole-file success under an unproven base.
- Offline: local Git objects are sufficient; selection makes no network call.
- Stale: retained ranges bound to another head, base, merge base, source digest,
  or policy are rejected by the existing evidence checks.

## Information architecture and progressive disclosure

Q22 adds no command, navigation item, or default output block. The common view
remains the existing pull-request mutation check. Exact range and fallback data
live in `prepare-changed.json` and the separate scope record; partition
manifests retain their current schema. The scheduled result is an advisory
artifact of the existing mutation workflow, not a required check.

## Accessibility

All statuses and reasons are words in text and JSON. No meaning depends on
color, cursor movement, timing, or a graphical control. Paths are
repository-relative. Long range lists remain in retained JSON instead of
flooding terminal output.

## Behavior contract

The selected head ranges are the union of exact changed module-level lines and
the complete head ranges of directly changed definitions. Definition ranges
start at the earliest decorator, otherwise at `def`, `async def`, or `class`,
and end at `end_lineno`. A definition's *own source* is its decorators, header,
docstring, and body after descendant definition intervals are removed. A
method or nested definition edit therefore does not select its class or outer
function unless the enclosing definition's own source also changed.

Narrowing is allowed for a pure addition, or for an ordinary replacement only
when every removed base line and added head line maps to one unique pair of
base/head definitions with the same AST kind and lexical qualified name. The
entire head definition is then selected. Matching uses no body similarity,
location guess, or fuzzy rename rule. A deletion-only hunk, unmatched line,
changed qualified name, kind change, move, split/merge, duplicate ambiguity,
or any other unproved base/head correspondence widens the affected existing
head file to whole-file scope. A wholly deleted file is retained as a deletion
with no executable head range. Fixtures pin pure addition, ordinary
replacement, mixed replacement-plus-addition, pure deletion, and structural
ambiguity to exact modes and ranges.

| Change shape | Pull-request scope | Required evidence |
|---|---|---|
| Sync or async function body | Complete head definition | Diff hunk intersects its AST range |
| Method, property, setter, deleter, staticmethod, or classmethod | Complete head method; containing class only when its own non-descendant source also differs | Stacked and multiline decorators are included |
| Decorated function or class | Complete definition from first decorator through body | Decorator-only edits select the definition |
| Multiline signature, annotations, defaults, return annotation, class base, or class keyword | Complete definition and import-time marker | Header-only edits select the definition; Q21 must use all mapped tests |
| Nested function, async function, or class | Complete directly changed nested definition; enclosing definition only when its own non-descendant source changed | Exact intervals prove no accidental whole-outer selection |
| Lambda or comprehension inside a definition | Complete enclosing definition | No synthetic definition identity is invented |
| Class body statement, base, keyword, decorator, annotation, default, or docstring | Complete class and import-time marker | Q21 must use all mapped tests for import-time ranges |
| Any changed module-level `ast.stmt` supported by the pinned Python grammar | Exact added or modified physical head lines, normalized into non-overlapping ranges, with an import-time marker | Includes `Assert`, `Raise`, `Delete`, `Global`, `Nonlocal`, `Pass`, `Break`, `Continue`, `AsyncFor`, `AsyncWith`, `TryStar`, `TypeAlias`, clause-only edits, match guards, multiline strings, and semicolon-separated statements; unchanged continuation lines are excluded; Q21 runs all mapped tests; an unknown future node widens the file |
| Added definition | Complete added head definition interval | Added file/blob parses under the head |
| Added module statement | Exact added physical head lines only | Unchanged continuation lines of a multiline statement are excluded |
| Replaced line inside a uniquely paired surviving definition | Complete paired head definition | The hunk has removed and added lines; same kind and lexical qualified name are required on both sides |
| Deletion-only body line, nested node, module statement, or unmatched deleted line | Whole-file head scope for that file | A deletion-only hunk never narrows to zero |
| Wholly deleted definition or split/merged definitions | Whole-file head scope when the file remains; deleted file recorded with no head range | No structural identity is guessed |
| Renamed or moved definition, including edited rename, duplicate body, swap, or pure move | Whole-file head scope | Renames satisfy non-omission through conservative widening |
| Renamed or copied production file | Whole-file new path for uncertainty about that file | Uncertainty about one file never widens unrelated files |
| Added, modified, or deleted test function, fixture, assertion, or test file | Whole-file scope for the union of every available base and head mapping | A purely added test uses its head-side mapping; a deleted test uses its base-side mapping |
| Changed `conftest.py`, imported test helper, test configuration, unparseable test, or test with no proven production mapping | Today's whole configured PR scope | Shared-support or mapping uncertainty fails closed in the pull request and is never deferred to the run on `main` |
| Changed mutation mapping configuration | Today's configured PR scope | The report identifies the main-equivalent fallback |
| Production and mapped-test changes together | Union of changed-definition scope and mapped whole-file scope | Whole-file mapping wins for overlaps |
| Syntax error, undecodable blob, unsupported AST, symlink, missing blob, overlapping/conflicting diff, or path escape | Today's whole-file scope for the affected production file | Machine-readable fallback reason |
| Missing or malformed base/head/merge-base identity | Non-pass | No narrowing and no inferred success |
| Excluded mutation-engine file | Existing explicit exclusion | Q22 does not alter exclusion policy |
| Version-only release metadata | Existing Q19 zero scope | Q22 does not broaden it |
| Scheduled `main` catch-up | Whole-file scope for every head production file changed since the last accepted scheduled identity, using `[mutation].paths` minus standard `exclude` only | PR-only `advisory_exclude` does not apply; survivors are debt and do not gate |
| Missing, stale, partial, malformed, or conflicting scheduled ledger | Conservative whole configured scope, non-gating | Ledger is never advanced by a failed run |

Scope details live in a separately digest-bound `mutation-pr-scope.json`, not
as extra fields in the exact seven-field partition manifest schema. It binds
head, base, merge base, source and diff digests, normalized ranges, selection
modes, deletions, fallback reasons, configuration/policy, the ordered canonical
partition-manifest digests, and its own digest. Prepare identity and every
execution report contain both the scope-record digest and the applicable
manifest digest. Reuse, projection, and aggregation require both identities to
match. Partition manifests contain no scope metadata. Execution validates
supplied ranges against the external scope record rather than recomputing
whole-file chunks. Missing, extra, overlapping, out-of-bounds, stale, tampered,
or valid-manifest/wrong-scope substitutions are non-pass.

Prepare dispatches every manifest that contains a non-empty selected source
range; it does not generate mutants or infer mutant presence. For selected
Q22 scope, ranges are ordered per file and packed into jobs of at most that
file's `[mutation].chunk_lines` value, or `default_chunk_lines` when no
per-file value exists. A range may be split at the budget boundary, no empty
manifest is emitted, and each selected physical line appears exactly once.
GitHub's 256-job matrix limit is an orchestration boundary, not a selection
limit: jobs 0 through 255 dispatch in the first matrix and jobs 256 through
511 dispatch in a second matrix. Each matrix retains `max-parallel: 20`, the
same worker contract, and globally indexed manifest and artifact identities.
More than 512 selected jobs fails preparation explicitly before either matrix;
it never truncates, widens silently, or claims complete dispatch.
The existing 256-manifest topology remains unchanged for whole-configured
rule-e fallback and full runs. A worker that generates no mutants records
`not_applicable`, `score: null`, and `No mutants in range`; this is a
successful terminal worker result but never a mutation-score pass. Aggregation
retains those ranges as not applicable and scores only actual mutant outcomes;
when every range is not applicable, the aggregate is also not applicable.

Advisory reuse remains content- and identity-bound to the exact manifest
ranges, source and mapped-test bytes, mutation requirements, and policy. A
rerun of one pull-request head can therefore reuse compatible jobs within that
pull request. Per-pull-request ranges normally differ across pull requests, so
there is no cross-pull-request reuse unless the full reuse identity happens to
match exactly; index or apparent range similarity alone never permits reuse.

The existing runtime projection is not bypassed. A narrow range may dispatch
only when compatible range evidence satisfies the unchanged 21,300-second
engine budget and 85% admission ratio. Otherwise preparation widens to today's
whole-file topology or remains non-pass. The 360-minute worker timeout and
maximum parallelism of 20 remain unchanged.

## UAT scenarios

### Scenario: changed function is narrow and complete

Given one production function changes and its file contains unrelated functions
When pull-request mutation scope is prepared
Then every line of the changed function that can generate mutants is in scope,
the unrelated functions are out of scope, and the retained report says
`changed_definitions`.

### Scenario: every definition shape remains visible

Given edits to sync, async, nested, decorated, multiline-header, method,
property, and class definitions, including one rename
When scope is prepared
Then each edited head definition is wholly represented and no changed
definition is omitted.

### Scenario: deletion widens safely

Given a body line, nested definition, decorator, or whole definition is deleted
When scope is prepared
Then the affected existing head file uses whole-file scope, a wholly deleted
file retains no executable range, and no deletion becomes zero scope.

### Scenario: changed existing test preserves mapped source scope

Given an existing test function, fixture, or assertion changes and maps to two production files
When scope is prepared
Then both production files retain today's whole-file ranges.

### Scenario: added tests preserve mapped source scope

Given a new test function or new test file is added without changing existing tests
When scope is prepared
Then every production file mapped by the head-side test retains today's
whole-file ranges.

### Scenario: uncertain shared test support fails closed

Given `conftest.py`, an imported test helper, or test configuration changes
When scope is prepared
Then the pull-request run uses the whole configured scope rather than deferring
the changed-test obligation to a later run on `main`.

### Scenario: missing or malformed test mapping fails closed

Given a changed test is malformed or maps to no production file on either side
When scope is prepared
Then the pull-request run uses the whole configured scope, and an empty
configured scope returns a non-pass instead of silent zero scope.

### Scenario: ambiguity widens instead of hiding work

Given an unparseable head source or an ambiguous deletion or rename
When scope is prepared
Then the affected production file uses whole-file scope and the fallback reason
is retained.

### Scenario: invalid identity remains a non-pass

Given the merge base cannot be proven
When scope is prepared
Then preparation returns non-pass and does not claim narrowed or whole-file
success.

### Scenario: large narrow scope crosses the matrix boundary

Given changed definitions produce 257 non-empty selected-range jobs
When pull-request mutation scope is prepared and dispatched
Then jobs 0 through 255 run in the first matrix, job 256 runs in the second,
both matrices retain maximum parallelism 20, and aggregation requires all 257
globally indexed reports.

### Scenario: selected scope exceeds the bounded wave capacity

Given changed definitions produce 513 non-empty selected-range jobs
When pull-request mutation scope is prepared
Then preparation fails before fanout with an explicit 512-job capacity message
and no selected manifest is reported as dispatched.

### Scenario: scheduled catch-up reports debt

Given two production files changed since the last accepted scheduled run
When the scheduled `main` workflow runs
Then both files run whole-file, survivors are reported as debt without gating,
and the ledger advances only after complete compatible evidence.

The scheduled ledger is an authenticated retained artifact selected from
successful scheduled runs of the same repository and workflow on an ancestor
of the current head. All candidates are validated as a predecessor-linked
chain. Selection chooses the unique compatible chain tip whose accepted head is
the nearest ancestor of the current head, by Git ancestry—not timestamp or API
order. Multiple competing tips, duplicate artifacts for one run/attempt,
broken links, or incomparable accepted heads select whole configured scope.
The ledger binds repository, workflow path and ref, workflow SHA, run ID and
attempt, predecessor and selected-predecessor artifact digests, accepted head
and tree, policy/config, manifests, aggregate report, and publication/readback
outcomes. Missing, expired, fork-origin, non-ancestor, or rerun-conflicting
predecessors also select whole configured scope.

Scheduled output separates `execution_complete` from `debt_clean`. The ledger
advances only after every required range has one compatible terminal outcome
and every artifact uploads and reads back byte-identically. Survivors set
`debt_clean: false` but may advance and leave the additive job successful and
non-gating. Missing, malformed, partial, job-timeout, suspicious, untested,
mutant-timeout, or conflicting evidence does not advance. A proven empty
interval advances the accepted head so it is not repeated forever.

## Success criteria

1. Replaying #94, #91, #88, #86, and #85 gives fewer or equal mutants than
   main on every one whose tests were not modified, and the side-by-side table
   of files, range lines, generated mutants, dispatched jobs, and applied rule
   is reproduced by the reviewer.
2. Each replay retains exact base, head, resolved merge base, zero-context diff
   digest, base/head source digests, selector policy/version digest, normalized
   range digest, and pre/post-projection fingerprint digests.
3. Differential fixtures prove every behavior-table row can fail against
   current `main` and pass after Q22, or prove an unchanged fail-closed result.
   Each row pins mode, ranges, fallback reason, and fingerprint set, and a
   negative mutation makes the asserted property fail.
4. Existing full-scope, Q19 zero-scope, Q20 reuse, and Q21 runner contracts do
   not weaken.
5. Q22a contains no scheduled-run implementation. The separately reviewed Q22b
   owns the run-on-main proof.
6. Structural tests freeze the PR runner, mutmut version, score fields,
   exclusions, 21,300-second engine timeout, 360-minute worker timeout,
   max-parallel 20 in both bounded matrices, the 512-job fail-closed ceiling,
   projection ratio, and existing scheduled preflight behavior. Scheduled debt
   jobs are additive and separately named.
