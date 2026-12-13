# Q20 same-pull-request shard reuse

## Contract

A completed passing shard from an earlier terminal failed run of the same pull
request may be reused. Existing content-bound reuse from successful runs stays
compatible across pull requests and with provider `pull_requests: []`. Failed, incomplete,
timed-out, malformed, absent, duplicated, conflicting, or identity-incompatible
shards execute fresh. Aggregation records original provenance and remains
advisory-only.

## Identity and trust boundary

Candidate discovery requires an exact pull-request number from the provider
response only for failed runs; successful discovery preserves its prior
provider compatibility. Retained identity must repeat the same pull-request
number for a failed source. Shard identity binds exact
source/ranges, source bytes, mapped-test bytes, pinned mutation requirements,
Python/mutmut/pytest/test-runner versions, and mutation policy. Any absent or
different field is a cache miss.

The current pull-request head remains the only checkout used by preparation,
fresh execution, and aggregation. Source-run code is never checked out.

## Blind attacks

- A failed run with one passing and one failed shard reuses only the passing
  shard.
- `status: completed` with false or missing `passed` executes fresh.
- A byte-compatible successful report from another pull request remains reusable.
- A report recovered from a failed run of another pull request executes fresh.
- An old identity without pull-request or tool-version binding executes fresh.
- Dependency, source, range, mapped-test, tool-version, or policy mismatch
  executes only affected shards fresh.
- Duplicate or conflicting reports for one shard are not selected.
- Chained provenance must continue to bind the original report.
- Reused aggregate evidence remains `qualification_eligible: false`.

## Predicted matrix

The logical advisory topology remains 256 shards. A subsequent compatible run
dispatches `256 - reusable passing shards` fresh workers. If 255 shards passed
before one failed, the next run dispatches one fresh worker. A global identity
change dispatches all 256.

## Evidence

- Final-stacked mutation-engine and workflow contract suite: 575 passed, 3
  skipped.
- Focused corrected compatibility and failed-run cases: 26 passed. The
  latest separate corrected Q19/Q20 seam selections passed 39 mutation tests
  and 9 CI tests after restacking on Q19's additive reviewed commit.
- A pre-final repository run passed 5,689 tests with 23 skipped in 12m10s.
  Later conclusion-binding, strict-PR, raw-fallback, and malformed-extra fixes
  make it diagnostic only. Exact-tree repository verification remains pending
  after this branch is stacked on the reviewed Q19 tree.
- A later stacked run passed 5,723 tests with 23 skipped, but its Q19 parent was
  independently returned for an exact-source defect; it is diagnostic only.
- The first frozen final-stack run passed 5,727 tests with 23 skipped. Strict
  completion, Ruff, diff checks, and clean built-wheel verification in an empty
  directory and home through both launch modes also passed. Recording this
  result changes the tree, so it is supporting rather than final exact-tree
  evidence.
- Ruff, `git diff --check`, changed-file Fettle scan, and
  `fettle completion validate`: passed.
- The stacked wheel built through the system PEP 517 frontend, installed
  without dependencies into a fresh virtual environment, and passed from an
  empty directory and empty home through `fettle --help`, `python -m fettle
  --help`, and an import of `prepare_advisory_reuse_candidates`.
- Portability scan found no absolute, home, account, region, or model-specific
  shipped path. Candidate artifacts are read from workflow-selected local
  directories; no new persistent external file is written.
- `kgraph impact` for the engine, provider-discovery script, and workflow was
  indeterminate because the index had no stored dirty fingerprint. Direct
  caller search found the CLI dispatch plus tests; the CLI now requires the
  current pull-request identity.

## Differential and changed-test inventory

Against corrected stacked Q19 commit `aee5294`, successful-run exact-content reuse stays allowed, including
cross-pull-request and empty-provider-PR cases. The only
newly allowed case is a completed passing shard from a terminal failed run of
the same pull request. Failed, false-pass, missing-pass, malformed, duplicate,
failed-run cross-pull-request, partial-identity, stale, or conflicting evidence
remains a fresh execution. Identities predating `tool_versions_digest` execute
fresh unless an equivalent tool identity is otherwise proven; this path has no
alternate proof source. No qualification or aggregate authority is added.

No existing test was deleted. The successful empty-`pull_requests` discovery
case was restored and expanded in the mixed terminal-run test. The returned
cross-PR rejection assertion now preserves successful cross-PR reuse, with a
new failed-run cross-PR rejection assertion. One workflow assertion changed
from successful-only discovery to completed terminal discovery and now verifies
that the current PR number is supplied for failed-run recovery. New tests cover
failed-run passing shards, false/missing pass, raw-report lineage, failed-run
cross-PR rejection, malformed failed-run provider arrays, tool versions,
pre-tool-version identity, and provenance.

The final adversarial checkpoint found that selection did not carry each
candidate's conclusion into its sorted tuple. A later candidate could therefore
change whether a failed source received raw-report lineage checks. The tuple now
binds its own conclusion; a mixed-order regression proves that an unbound failed
report stays fresh. Failed-source provider and retained PR numbers also require
strict integers, rejecting booleans, strings, floats, zero, and negatives.
Raw-report fallback is now limited to failed sources; a successful source with
an incomplete selected set cannot launder copied raw output. Any malformed
extra report invalidates the whole candidate instead of being ignored.
Independent exact-tree review then found that a failed candidate could copy a
successful run's already chained report and enter the generic provenance
branch, bypassing the failed source's exact run, attempt, and fresh-execution
checks. The reviewer reproduced both shards from successful run `699/1` being
reused when presented as failed run `700/1`. Failed-source candidates now reject
every report with pre-existing `reuse_provenance`; only genuinely fresh raw
reports can enter failed-run recovery. Successful-source provenance chaining
remains unchanged. The copied-report reproduction and successful chaining
regression pass together.
Independent re-review then found that checking the field value allowed an
explicit JSON `null` to masquerade as an absent field. The failed-source gate
now checks key presence and rejects `reuse_provenance` whether its value is
null, empty, malformed, or valid. A parameterized regression covers null, an
empty object, and malformed text; the copied-valid-provenance and successful
chaining cases remain separate.

## Remaining gate

Queue acceptance: “a failed, incomplete or timed-out shard is never reused; any
digest difference forces a fresh run; the aggregate records the source run of
each reused shard; the existing reuse tests still pass.” The focused cases,
module suite, and first frozen repository/wheel run met this locally, but
independent review returned that tree for copied provenance laundering. Fresh
the first corrected tree passed 576 module tests with 3 skipped and 5,728
repository tests with 23 skipped, plus strict completion, Ruff, diff, and clean
built-wheel checks, but independent re-review returned its null-provenance
boundary. The second corrected frozen tree passes 579 module tests with 3
skipped and 5,731 repository tests with 23 skipped, plus strict completion,
Ruff, diff, and clean built-wheel checks in an empty directory and home through
both launch modes. Because recording these results changes the tree, the final
evidence-complete exact-tree run and independent review remain pending.

Q20 must be stacked on Q19. Its final focused, repository, built-wheel,
completion, Fettle, differential, and portability evidence must be regenerated
on that exact tree. Independent review must then pass the exact Q20 tree before
push.

## External review return: execution identity

Tree `4a744dae799213ec0980481ced530d71e18e4f95` was not passed. Although the
digest-bound tool-version repair was confirmed, the bundled phase-timing work
changed `_TEST_RUNNER` by loading `fettle.mutation_timing`. That value is an
execution identity, not reporting metadata. It made existing mutation baselines
unsupported while one execution path still used the earlier command. The
timing plugin, timing report fields, runner change, and timing-only tests have
therefore been removed from Q20. Q20 is shard reuse only.

The restored runner identity is
`python -m pytest -x --assert=plain {mapped_tests}`. Stored artifacts are handled
as follows:

- `.fettle/mutation-baseline.json` and retained qualification reports carrying
  the restored identity remain loadable under their existing validation rules;
- shard reports and advisory reuse identities created by the rejected timing
  tree carry a different `test_runner` or `tool_versions_digest` and are cache
  misses/non-qualification evidence, so they execute fresh and cannot be
  promoted;
- no schema version or digest algorithm changed, and no artifact is rewritten
  or migrated by this repair.

The owner directed restoration of the existing execution identity in the
2026-12-13 standing instruction. Any future phase measurement must live outside
the shipped package, require an explicit flag, and must not change the runner or
another execution/evidence identity.

## Adversarial review findings

- **Missing pull-request argument:** confirmed and hardened. Candidate loading
  now requires a positive current pull-request number in both discovery and
  engine selection. Missing identity is a non-pass/cache miss.
- **Malformed provider pull-request list:** confirmed and hardened for failed
  sources. Successful sources retain prior compatibility with empty or stale
  provider PR arrays because their content identity remains authoritative.
- **Guard should be same-PR scoped:** dismissed. The repository rule permits
  only one Mutation PR advisory matrix globally, so the guard intentionally
  defers for any other active advisory run.
- **Direct reuse accepts `passed: false`:** dismissed as stale against the
  reviewed tree. Both direct and candidate paths require `status: completed`
  and `passed is True`; focused tests cover false and missing values.
- **Tool-version mismatch reason is too terse:** not a correctness defect. The
  report names `tool_versions_digest` as the exact incompatible field and
  conservatively executes the shard fresh.
