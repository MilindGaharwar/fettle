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
- The hosted repository-suite and coverage checkouts now fetch full history so
  the real-commit replays are available. No shard topology, exclusion,
  threshold, timeout, reuse, aggregate, D4, or configuration behavior changes.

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

## Differential and changed-test inventory

Against merged `main` at `e47a245`, the real two-file release-version decision changes from full
configured scope to zero scope. A root `pyproject.toml` change with no included
Python change was zero scope on main; it now becomes full scope unless it is a
parsed `project.version`-only change. This intentional fail-closed difference
covers dependency, tool, build, test-setting, comment-only, malformed, missing,
and unreadable project changes. Ordinary included-Python changes keep their
existing applicability and configured shard count.

No existing test was deleted. No version-only manifest test existed on parent
`e47a245`; the earlier record incorrectly described one as renamed. The new
manifest assertion requires the matching package literal and both Git statuses
to be ordinary modifications. The changed-selection tests add assertions for
the new status field. New tests add the exact `888af8a` replay, one-extra-line
and exact-source fail-closed cases, excluded/deleted-Python boundaries, and
unchanged real-code shard count. The semantic-difference matrix originally
allowed key reordering; its expected decision is now full scope to enforce the
exact-source contract, with new version-plus-comment and spacing regressions.
The new CI workflow test adds one assertion for each repository-suite checkout:
both `test` and `coverage` must use `fetch-depth: 0`.

## Remaining gate

Queue acceptance: “tests show full scope for a dependency, tool or test-setting
change and for an unparseable file, and no full scope for a version-only edit.”
Met by the parsed semantic-difference matrix, fail-closed manifest tests, and
real `888af8a` replay above.

Independent review must pass this exact tree before push. Predicted advisory
matrix: zero shards because the only production file changed is
advisory-excluded.
