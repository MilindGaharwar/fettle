# Q22 function-scoped mutation implementation plan

## User story

As a pull-request author, I want mutation work limited to definitions and
module statements I changed, so feedback arrives sooner without hiding any
changed function. As a maintainer, I want periodic whole-file catch-up so the
narrow path cannot turn untested survivors into invisible debt.

## Assumptions

- The independently accepted Q18 supplemental generation is the definition
  replay oracle: #94 `5451/1807`, #91 `0/0`, #88 `7/0`, #86 `6718/2218`, and
  #85 `340/116` for changed-file/changed-definition mutants. This is a
  separately replayed reference oracle. Q22's final conservative-policy sets
  are a distinct derived oracle and must be retained and independently checked
  before implementation evidence passes; fallback may make them wider.
- The existing partition manifest is the owning execution seam. Q22 changes
  range preparation, not mutmut invocation or terminal-outcome semantics.
- Q20 reuse identities already bind manifest ranges; changed Q22 ranges will
  therefore invalidate incompatible retained shards without special cases.
- Q21 may remain shadow-only. Q22 does not depend on active per-test selection.

## Hypothesis tree

Root hypothesis: source-aware ranges can reduce pull-request mutation work while
never omitting changed behavior.

1. **AST intervals intersected with zero-context Git hunks (selected).** This
   preserves Python definition boundaries and exact changed module lines.
   Ordinary replacements narrow only through a unique same-kind,
   same-qualified-name base/head definition pair. Unmatched deletions, renames,
   moves, and ambiguous correspondence widen before generation. It fails if
   either replay oracle differs or any behavior-table shape is omitted.
2. **Text/regex definition detection (rejected before execution).** Simpler,
   but falsified by decorators, multiline headers, nesting, and modern syntax.
3. **Generate whole-file mutants, then filter cache rows (rejected).** It may
   reduce tests but not generation cost and couples selection to mutmut's local
   cache schema.

Reusable constraint: ambiguity must widen before mutant generation. It must not
be repaired after a narrow cache has already omitted candidates.

## Tradeoffs

| Decision | Benefit | Cost / mitigation |
|---|---|---|
| AST over concrete syntax tree | Standard library, stable semantics | Comments are not AST nodes; comment-only changes retain explicit zero mutant lines, while unknown statement nodes widen the file |
| Whole-file fallback per affected file | Prevents false negatives | Less saving on malformed or deletion-heavy diffs; reason is retained |
| Separate digest-bound scope record | Preserves exact seven-field manifest loader while binding selection semantics | Prepare, execute, reuse, projection, and aggregate must all validate the same scope digest |
| Preserve projection and runtime limits | No hidden timeout, runner, topology, or concurrency change | If narrow observations are incompatible, widen to today's topology or non-pass; never bypass projection |
| Scheduled ledger advances only on complete evidence | No debt gaps | Failed schedules repeat wider work rather than silently advancing |

## Work packages

1. **Contract-only commit.** Add this plan and UX/BDD contract; append the
   accepted Q18 supplement without rewriting the original retained-evidence
   result. Have an independent adviser attack the behavior table and premortem.
2. **Selection tests.** Add failing tests for every table row, base/head inverse
   test mapping, exact Q18 fingerprint projections, malformed identity,
   per-file fallback, deterministic normalization, and unchanged Q19/Q20
   behavior. Existing tests are not edited merely to make them pass.
3. **Selector and scope identity.** Add a private AST/Git seam in
   `fettle/mutation_test.py`; emit a digest-bound scope record with typed mode,
   ranges, source/diff identities, deletions, and fallback reasons. Any
   deletion-only or unmatched deletion, or structural ambiguity, widens before
   generation. No new public command or configuration.
4. **Manifest integration.** Keep the exact seven-field manifest schema; bind
   each manifest to the separate scope digest through prepare/execute/aggregate
   evidence, validate supplied ranges rather than recomputing whole-file
   chunks, and reject tampering. Retain existing runner, policy, timeout,
   exclusion, reuse, and projection behavior. Update `docs/behavior-map.md` in
   this implementation commit.
5. **Scheduled debt path.** Add separately named jobs to the existing scheduled
   workflow. Validate the predecessor chain and select its unique nearest
   ancestor tip independent of API order, apply standard exclusions but not
   PR-only advisory exclusions, run whole-file changed head files, and publish
   separate execution-completeness and debt decisions. Never alter the existing
   scheduled preflight route.
6. **Replay and review evidence.** Reproduce all five Q18 counts, run focused
   and full tests, differential base/candidate corpus, built-wheel clean-home
   checks where applicable, Fettle scan, completion validation, and external
   exact-tree pre-review. A real scheduled run is still required before the
   acceptance criterion is complete.

## Blast radius

- `fettle/mutation_test.py`: changed-range derivation and manifest preparation.
- `tests/test_mutation_test.py`: contract, boundary, error, replay, and
  regression evidence.
- `.github/workflows/mutation.yml`: additive scheduled whole-file catch-up and
  debt publication only; existing scheduled preflight behavior remains.
- `tests/test_ci.py`: parsed workflow contract and negative controls.
- `docs/behavior-map.md`, Q18 review supplement, handover, and Q22 evidence.
- No config schema, threshold, target, exclusion, timeout, mutmut runner,
  release workflow, public CLI, or blocking policy changes.

## Effort and task contract

Estimated implementation: two focused code/test commits plus one evidence/docs
commit. Each work package has one binary check. If replay counts do not match,
the selector is not tuned to the expected numbers; the mismatch is diagnosed
against exact source/diff and the contract is returned for review.

Implementation may begin only after the contract commit is independently
attacked with no standing finding. Q22 is not ready for pre-review until all
automated gates pass and a real scheduled run has completed once. Code remains
local until exact-tree external pre-review passes.

