# Q19 version-only mutation scope

## Contract

When root `pyproject.toml` differs from the merge base, skip full pull-request
mutation scope only if both files parse, `project.version` differs, and the
parsed documents are otherwise equal. The only Python change permitted in that
exception is the matching literal `fettle/__init__.py:__version__` assignment,
with the rest of both parsed modules equal. A dependency, tool, test-setting,
other metadata, unreadable, missing, unparseable, extra, or deleted Python
change uses the existing full configured scope.

## Design

- `_get_changed_py_files` retains whether either side of a rename or other Git
  change names root `pyproject.toml`.
- `_is_version_only_pyproject_change` reads exact merge-base files with
  argv-form `git show`, parses project metadata with `tomllib`, parses the
  package module with `ast`, and returns true only for matching literal version
  differences with every source byte outside the literal token equal.
- `write_changed_partition_manifests` calls the classifier only when Git reports
  ordinary modifications to both version files and the exact package module is
  the sole selected Python change. An empty selection cannot use the exception,
  even if configuration excludes the package module. Every false, indeterminate,
  renamed, copied, extra, or deleted result takes the stable configured
  full-scope path.
- Default classifier tests construct their own temporary Git repositories and
  require no checkout-external objects. All real commit IDs live in one
  designated replay module. Ordinary suites skip that module when objects are
  absent; exactly one named required CI job fetches full history and sets the
  environment that converts missing objects to failure.
- A second required job clones the immutable event commit through `file://` at
  depth one, asserts that the clone is shallow and at the exact SHA, and runs the
  full suite with empty HOME, isolated cache, and isolated Fettle state. It
  carries the runner's explicit Cargo and rustup homes so the preinstalled
  toolchain remains executable without exposing user or Fettle state, and uses
  shell-native elapsed timing.
- A literal `pyproject.toml`-only project-version edit is also zero scope. The
  paired exception remains strict: if `fettle/__init__.py` changes too, both
  literal versions must agree and exact UTF-8 bytes outside both tokens must
  match. Module-only and mixed changes remain full scope.

## Blind attacks and expected decisions

| Input | Decision |
|---|---|
| Reordered TOML keys plus version bump | full scope |
| Dependency/tool/build metadata plus version bump | full scope |
| Comment-only edit with unchanged parsed version | full scope |
| Invalid head or base TOML | full scope |
| Missing base or head file | full scope |
| Rename/copy/add/delete involving either version file | full scope |
| Matching `project.version` and literal package `__version__` only | zero scope |
| Comment, directive, extra statement, dynamic version, or second assignment | full scope |
| Version bump plus any other included Python edit or deletion | full scope |
| Both version files modified but package module absent from selection | full scope |
| Unknown Git selection | existing non-pass exception |

## Evidence

- The return regression first reproduced against real commit `888af8a`: the
  earlier candidate selected `fettle/__init__.py` and produced full scope.
- The second post-return focused boundary and incident-replay selection passed
  26 tests, including the independent reviewer's version-plus-comment and real
  CRLF-to-LF reproductions.
- Complete `tests/test_mutation_test.py`: 392 passed on the second post-return
  tree.
- After the hosted-CI correction, the combined workflow and mutation modules
  passed 556 tests with 3 skipped. The dedicated full-history contract and
  coverage-job contract passed 2 tests; removing one `fetch-depth: 0` made the
  new contract fail. The two real replays fail in a depth-one clone and pass
  with full history.
- The first complete rebased run after the evidence disclosure passed 5,704
  tests with 23 skipped in 12m31s. Because recording that result changes this
  document and therefore the tree, it is supporting evidence rather than the
  final exact-tree run; the final run is recorded below.
- Real `888af8a` replay now produces zero manifests. Appending one package
  module statement produces the configured full scope.
- Real code commit `ea9cac7` retains three configured manifests and
  `fettle/mutation_test.py` as its changed source.
- Ruff on changed Python and tests: passed.
- `git diff --check`: passed.
- A wheel built through pip's PEP 517 path, installed without dependencies into
  a fresh virtual environment, and exercised from an empty directory and empty
  home through `fettle --help`, `python -m fettle --help`, and an import of the
  changed helper. An earlier `python -m build` command produced no artifact
  because that frontend was not installed in the branch virtualenv. The first
  exact-tree wheel command also produced no artifact because that virtualenv
  had no `pip`; its dependent install/import commands failed and are not counted
  as evidence. The successful retry used the available system PEP 517 frontend
  with fail-fast shell behavior and an explicit one-wheel existence check.
- Changed-file Fettle scan: passed.
- Portability scan found no absolute, home, account, region, or model-specific
  shipped path. The change adds no external file read or write.
- `kgraph impact fettle/mutation_test.py` was indeterminate because the index
  had no stored dirty fingerprint; direct caller search found three production
  callers, all of which read named fields rather than enforce an exact
  dictionary shape. The first attempted command used the obsolete `--file`
  option and failed before analysis; it is not counted as evidence.
- The first rebased repository-suite command reached 10% without a reported
  test failure, then the 120-second harness limit sent `SIGTERM` (exit 143). A
  timeout never confirms success; that run is retained as non-pass evidence.
- A separate run completed with 5,703 passed and 23 skipped, but it began before
  the rebase onto merged `main`; it is diagnostic only and does not certify this
  tree.

## Final exact-tree verification

- The pre-return exact tree passed 5,704 tests with 23 skipped, but independent
  review returned it for the TOML exact-source defect above. That run no longer
  certifies the corrected tree.
- The first post-return tree passed 5,706 tests with 23 skipped, but independent
  re-review returned it for newline translation before byte comparison. That
  run no longer certifies the second corrected tree.
- Exact-head CI run `48928236508` passed mutation admission/preparation,
  release preflight, lint, typecheck, completion, Windows bridge, and Linux
  wheel, but every repository-suite and coverage job failed because the two
  real-commit replay tests could not check out historical commits from the
  shallow clone. This terminal failure is not counted as passing evidence.
- The first frozen hosted-CI correction tree passed 5,708 tests with 23
  skipped, strict completion, Ruff, diff checks, and clean built-wheel checks
  in an empty directory and home through both launch modes. Because recording
  that result changes the tree, it is supporting rather than final exact-tree
  evidence.
- Repository suite: pending on the evidence-complete hosted-CI correction tree.
- Exact commit and tree: reported by the independent pre-review record after
  this document is final; they are not self-referential fields in this commit.

## Adversarial review findings

1. **Claim:** the applicability condition sends classifier failure to zero
   scope. **Dismissed by execution.** The privileged branch returns zero only
   after an explicit true classification; false or indeterminate results return
   configured full-scope manifests. The consequential/unreadable test proves
   both cases.
2. **Claim:** absent or false `pyproject_changed` should force full scope.
   **Dismissed as contrary to the acceptance contract and prior behavior.** If
   no included Python and no root-project change exists, scope remains zero.
   `test_changed_manifests_engine_only_change_uses_zero_scope` supplies a
   selection without the new key and proves compatibility.
3. **Claim:** adding result keys may break exact-shape callers. **Dismissed
   by caller inspection.** Repository callers read named fields and do not
   compare the selection dictionary's exact key set.
4. **Claim:** AST equality can hide changed comments or directives. **Accepted
   and repaired.** AST validates one direct literal assignment and no other
   version store; exact UTF-8 source bytes must match after replacing only that
   literal token. Comment, directive, chained, annotated, f-string, and nested
   reassignment cases now force full scope.
5. **Claim:** rename/copy status can masquerade as an ordinary change.
   **Accepted and repaired.** Selection records both version-file statuses and
   permits the exception only when Git reports `M` for each.
6. **Claim:** a merge-base symlink could escape the repository. **Dismissed.**
   `git show <sha>:pyproject.toml` reads the blob stored in the Git object
   database; it does not follow a working-tree symlink. The head path rejects
   symlinks before reading.
7. **Claim:** missing or malformed merge-base identity may raise or fail open.
   **Dismissed for current callers.** Completed selection always contains the
   merge-base field; the classifier independently rejects anything except a
   40-hex identity. Selection failures raise the existing non-pass exception.
8. **Suggestion:** add a speculative TOML size cap. **Not adopted.** Q19 does
   not establish a new file source or network boundary, and an arbitrary cap
   would make a valid repository file unexpectedly force scope. Parse failure
   already fails closed to full scope.
9. **Finding:** parsed TOML equality ignored comments and formatting outside the
   version literal. **Accepted and repaired after independent return.** Both
   documents must now have one single-line literal `version` assignment in one
   direct `[project]` table. Only that token is normalized; all remaining UTF-8
   source must match exactly. The reviewer's version-plus-comment reproduction,
   key reordering, and assignment-spacing changes now force full scope.
10. **Finding:** text-mode Git and filesystem reads normalized CRLF to LF before
    source comparison. **Accepted and repaired after independent re-review.**
    The classifier now captures Git blobs as bytes, reads working-tree files as
    bytes, and decodes both as strict UTF-8 without universal-newline
    translation. A real-Git CRLF-base/LF-head reproduction with matching version
    bumps now forces full scope.
11. **Hosted-CI finding:** the real historical replay tests cloned the default
    shallow checkout, where `888af8a` and `ea9cac7` were absent. **Accepted after
    exact-head CI failed.** The repository-suite `test` and `coverage` jobs now
    fetch full history. A workflow contract binds both checkout steps to
    `fetch-depth: 0`; lint, packaging, release, mutation, thresholds, and
    timeouts are unchanged. The two tests were reproduced failing in a local
    depth-one clone before this correction.
12. **Owner return:** ordinary full-suite callers still depended on historical
    objects, including shallow release and rehearsal build jobs. **Accepted and
    replaced.** Synthetic repositories now prove ordinary classifier behavior;
    real incidents moved to one optional-by-default module, required by exactly
    one named full-history CI job. The `test`, `coverage`, and `release-preflight`
    jobs no longer fetch full history. A new required job independently runs the
    full suite from a genuine depth-one exact-SHA clone with empty HOME and
    isolated state/cache.
13. **Owner return:** pyproject-only literal version edits still selected all
    configured shards. **Accepted and repaired.** Selection records ordinary
    modification of root `pyproject.toml`; only an exact literal project-version
    change with no Python change can now take zero scope. Rename/copy/add/delete,
    formatting, comments, dependencies, malformed TOML, module-only edits, and
    all mixed edits remain full scope.
14. **Blind pre-mortem:** local clones may ignore `--depth`, a replay job may
    silently skip, and `__init__.py`-only could accidentally inherit the new
    exception. **Accepted.** CI clones over `file://`, asserts Git's shallow bit
    and exact SHA, required replay mode turns missing objects into failure, and
    an explicit module-only test requires all configured shards.
15. **Failed evidence commands:** the first focused run found uncommitted
    synthetic heads, a missing mocked selection field, a second full-history
    checkout, and an over-broad text regex. The first complete module run then
    found undersized shard fixtures and stale topology assertions; a second run
    found two remaining stale literals. None is counted as pass evidence. The
    corrected affected-module run passes 610 tests with 3 skipped.
16. **Depth-one attempt 1:** 5,707 passed, 26 skipped, and 4 failed in 12m42s.
    Two failures came from launching pytest through an editable interpreter
    owned by the source worktree, so checkout identity was wrong; two Rust
    checks could not see the HOME-managed compiler after HOME isolation. This
    is a non-pass and not evidence for the workflow.
17. **Depth-one attempt 2:** the command changed into the clone but still
    borrowed the source worktree's editable interpreter and supplied malformed
    PATH/tool ownership. It produced 34 failures and is a non-pass. Diagnosis
    exposed a workflow defect: unlike the ordinary test job, the new shallow
    job installed dependencies but did not install Fettle, so subprocess tests
    that change working directory could not import the candidate. A workflow
    contract was first shown failing, then the job gained the same editable
    candidate install used by the ordinary test job. The final attempt uses a
    fresh Python 3.12 virtual environment inside the isolated root.
18. **Depth-one attempt 3:** 5,702 passed, 34 skipped, and 1 failed in 13m51s,
    within the 15-minute budget. The sole failure was an existing CI test that
    extracted the coverage job by slicing text from `coverage:` through
    `windows-bridge:`. The two new jobs now occupy that interval, so the test
    falsely attributed the shallow job's editable install to coverage. The
    assertion now parses YAML and serializes only `jobs.coverage`. Its focused
    regression must pass, but no fourth held-out full run is allowed under the
    three-attempt stop rule. Therefore an exact-tree full-suite pass remains
    explicitly unverified and Q19 cannot be called READY on author evidence.
19. **Hosted reviewed-tree result:** external pre-review passed commit
    `e00aefb9e72930ee82e5a4bfa5001e8cd60d270c`, tree
    `c6ad45ee754a529cdadf3df9fd19c17e3a1e1ee7`, and that exact commit was
    pushed to PR #98. Run `48970647625` confirmed the predicted zero-shard
    advisory result and passed every job except the required depth-one suite.
    That suite reached 5,687 passes and 48 skips, then failed two Rust checks:
    empty `HOME` hid the runner's rustup-managed toolchain, so both checks
    failed open with exit 0. `CI required` consequently failed. An exact local
    depth-one reproduction fails those two tests with empty `HOME` and passes
    them when only the original `CARGO_HOME` and `RUSTUP_HOME` are explicit.
    The successor keeps HOME, cache, and Fettle state isolated while carrying
    those toolchain roots, and replaces external `time` with shell-native
    elapsed timing. Because this changes the reviewed tree, fresh exact-tree
    evidence and external pre-review are required before another push.
20. **Successor held-out attempt 1:** exact shallow commit `a5503c8`, tree
    `acd649a`, completed 5,700 tests with 34 skips and three failures in 15m15s.
    The two Rust tests again returned exit 0, and one eventual-observer test
    returned `tool_error` instead of `stale`. This is a non-pass. Reproduction
    inside that retained exact clone showed that inline fallback expansion in
    the environment assignment selected the newly assigned empty `HOME` for
    `CARGO_HOME` and `RUSTUP_HOME`; rustup therefore had no default toolchain.
    Capturing both original roots into local variables before assigning the
    isolated home made all three failed cases pass. The workflow and structural
    contract now require that ordering. The ordinary repository suite on
    `a5503c8` separately passed 5,714 tests with 23 skips; that does not replace
    the failed depth-one evidence.
21. **Corrected successor depth-one pass:** commit `a672452`, tree `f6c236c`,
    passed 5,714 tests with 23 skips in 14m26s from an asserted shallow clone at
    the exact commit. The two Rust checks and the eventual-observer check passed.
    The clone retained empty HOME, cache, and Fettle state while using the
    pre-isolation Cargo and rustup roots. This is valid repair evidence, but the
    evidence-record edit changes the tree; final-tree full-suite gates still
    precede readiness.
22. **Documentation-bearing successor pass:** commit `05053cc`, tree `9586d69`,
    passed 5,703 tests with 34 skips in 14m07s from the exact asserted shallow
    clone, then independently passed 5,714 repository tests with 23 skips in
    12m26s. This line is the final evidence-record change. Both authoritative
    suites must pass once more on the resulting frozen tree; no later evidence
    edit will be made before external pre-review.

## Differential and changed-test inventory

Against merged `main` at `e47a245`, the real two-file release-version decision
changes from full configured scope to zero scope. A literal project-version-only
change remains zero scope as required. Dependency, tool, build, test-setting,
comment-only, malformed, missing, and unreadable project changes become or stay
full scope. Module-only and ordinary included-Python changes keep their existing
applicability and configured shard count.

No existing test was deleted. No version-only manifest test existed on parent
`e47a245`; the earlier record incorrectly described one as renamed. The new
manifest assertion requires the matching package literal and both Git statuses
to be ordinary modifications. The changed-selection tests add assertions for
the new status field. New tests add the exact `888af8a` replay, one-extra-line
and exact-source fail-closed cases, excluded/deleted-Python boundaries, and
unchanged real-code shard count. The semantic-difference matrix originally
allowed key reordering; its expected decision is now full scope to enforce the
exact-source contract, with new version-plus-comment and spacing regressions.
The earlier CI assertion requiring full history in ordinary `test` and `coverage`
jobs is reversed: both must use default shallow checkout. New assertions require
one and only one named full-history replay job, bind it into `CI required`, bind
the isolated depth-one full suite into `CI required`, and inspect executable
Python AST so literal Git history revisions outside the designated replay module
fail without confusing opaque SHA-valued evidence fixtures with dependencies.
The release-preflight stage-order assertions remove the historical replay stage
and decrement its expected call/group counts. The stable-required-check test
adds both new required jobs and changes the exact failing-result count from 7 to
9. The owner-mapping assertion adds the new replay module because it imports the
mutation seam. No existing test was deleted; the real-history tests moved from
two ordinary modules into the designated module.

## Remaining gate

Queue acceptance: “tests show full scope for a dependency, tool or test-setting
change and for an unparseable file, and no full scope for a version-only edit.”
Met by the parsed semantic-difference matrix, fail-closed manifest tests, and
real `888af8a` replay above.

Independent review must pass this exact tree before push. Predicted advisory
matrix: zero shards because the only production file changed is
advisory-excluded.
