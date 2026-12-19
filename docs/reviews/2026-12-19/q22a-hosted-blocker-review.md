# Q22a hosted-check blocker review — candidate `b517d55`

## Verdict and identity

**INTERNAL PASS.** I independently reviewed candidate commit
`b517d551b1d7e8c5bcd4fc2e46dafa0918f872b3`, exact candidate tree
`9a16508ec2752d0e39a474f947bf454a27cecd50`, against base
`08f61c1a5f2aa1687188fcc6be5ad272993d1319`. The base is an ancestor of the
candidate, the checkout was clean at entry, and `pyproject.toml` and
`fettle/__init__.py` both declare version `1.15.0`.

This record is added after that review. Its commit and tree are record identity,
not candidate identity. I did not push, merge, alter the candidate, or run a
held-out full mutation campaign.

## Incident replay and repair isolation

PR #108 still points to old head `606c124a0e57ee2b4e509b0cbca0cface05fc063`.
Hosted run `50467864116` showed the admission worker exiting 2 with
`Q22 mutation partition manifest requires a valid scope record`. Hosted run
`50467864118` reproduced the same fixture failure in coverage and the isolated
depth-1 suite, and its direct aggregate integration test exited 2 because
`--aggregate-advisory` lacked `--aggregate-scope-record`. The resulting
admission, coverage, isolated depth-1, mutation-evidence, and `CI required`
failures all derive from those stale calls; the ordinary OS matrix passed.

The repair commit changes only two files, with 9 insertions and 1 deletion:

- `.github/scripts/mutation_admission_fixture.py` supplies
  `manifests/mutation-pr-scope.json` to both worker paths and the aggregate.
- `tests/test_ci.py` supplies the same scope record to the direct aggregate
  entry-point test.

The prior reviewed candidate tree was
`63943bfc4cc810b3a70d1c0d7e03780625e3a364`. The only other intervening file is
the immutable final internal-review record. There is no production, workflow,
threshold, score, exclusion, timeout, budget, concurrency, permission, or
version change in the blocker repair.

I reviewed the complete base-to-candidate diff, the behavior map, Q22 UX and
implementation contracts, mutation and review playbooks, work-queue acceptance,
and final internal review 4. The added arguments restore the already-required
Q22 identity contract; they do not create a new passing path or narrow evidence.

## Executed evidence

With mutation tooling available through
`uv run --no-sync --with whatthepatch==1.0.7`, the three hosted-dependent tests
reported `3 passed`:

- `test_pr_advisory_admission_negative_fixtures_fail_before_fanout`
- `test_mutation_admission_fixture_accepts_relative_evidence_path`
- `test_pr_advisory_real_entry_points_bind_manifests_and_fail_closed`

A separate direct fixture run produced a completed positive advisory aggregate
with `passed: true` and `qualification_eligible: false`. Every negative remained
retained and non-pass:

| Scenario | Exit | Retained outcome |
|---|---:|---|
| broken aggregate flag | 2 | `passed: false` |
| removed shard report | 2 | `unknown`, no completed attempt for shard 1 |
| mismatched manifest digest | 2 | `unknown`, manifest digest differs from scope |
| missing runtime dependency | 2 | `tool_error`, pinned mutmut unavailable |

The direct entry-point test also proved that a missing report and a mismatched
manifest still exit 2 with `passed: false`. The changed test is stronger than
the old form: its success path now supplies the identity required by production,
while its existing missing-report and digest-conflict assertions are unchanged.

Three independent scratch archives made the passing evidence fail:

1. Omitting the worker `--scope-record` exited 2 with
   `Q22 mutation partition manifest requires a valid scope record`.
2. Omitting `--aggregate-scope-record` exited 2 with the explicit aggregate
   scope-argument contract error.
3. Corrupting the scope-record digest exited 2 with
   `Q22 mutation scope record digest does not match content`.

These controls prove missing and malformed scope evidence still fails closed and
that the repaired tests are sensitive to the supplied identity.

Focused regressions passed:

- `tests/test_ci.py -k 'pr_advisory or mutation_admission or q22 or scope or aggregate'`:
  `25 passed, 150 deselected`.
- `tests/test_mutation_test.py -k 'q22 or scope_record or aggregate_advisory or changed_manifest or not_applicable'`:
  `91 passed, 419 deselected`.
- Actionlint, Ruff on both repaired Python files, and `git diff --check` passed.
- `fettle check --all` exited zero with only the three inherited warning-level
  debug-print findings in unchanged `fettle/post_edit.py` and
  `fettle/quality_gate.py`.
- `fettle completion validate --json` returned `valid: true` and
  `complete: true`.

## Workflow alignment, recurring defects, and portability

The real `.github/workflows/mutation-pr.yml` supplies `--scope-record` to both
bounded worker waves and `--aggregate-scope-record` to advisory aggregation.
Repository-wide caller search found no stale PR worker or advisory aggregate
path. Other `--aggregate-scope` callers are D4 or full-run paths with their own
preflight/corpus contracts, not Q22 advisory callers.

I checked the recurring CI defect classes:

- **Shallow history:** the repaired integration path creates its own complete
  two-commit fixture; no external history is assumed.
- **Missing workflow tools:** the missing-mutmut scenario remains a retained
  `tool_error`, not a pass.
- **Inherited environment:** the fixture uses an isolated home and restricted
  path for the missing-dependency case; the positive relative-output test runs
  outside the repository root.
- **Hosted/local and rehearsal parity:** the fixture invokes the same module and
  scope arguments as the real worker and aggregate workflow steps.
- **Version/docs-only triggering:** unchanged by this repair.
- **Deleted-test claims and unsafe shared-state narrowing:** unchanged, and the
  focused Q22 selector regressions passed.
- **Publish-capable execution:** no permission, secret, OIDC, package, or write
  capability changed.
- **Evidence that cannot fail:** the three deliberate argument/digest breakages
  failed at the expected boundary.

The repair adds only repository-relative manifest paths. It introduces no home
or absolute path, account, region, model, installer, platform assumption,
external file read/write, or upgrade migration. A repository-wide pattern
search found apparent absolute paths only in pre-existing portability test data,
not in the repair. `kgraph impact` returned only the two changed files but marked
its index stale and exited 2, so it supplies no impact proof.

## Not verified

- The repaired commit has not been pushed, so no hosted run validates this exact
  candidate tree; PR #108's hosted evidence is incident evidence for its older
  head only.
- I did not run the complete repository suite, a fresh wheel/empty-home launch,
  provider artifact upload/download/readback, or the five-PR historical replay;
  those passed for the prior candidate and the repair does not alter their code.
- I did not spend a fresh full mutation campaign or verify actual hosted matrix
  scheduling and worker availability.
- The stale kgraph index could not provide authoritative cross-file impact
  analysis.

## Findings

INTERNAL PASS 9a16508ec2752d0e39a474f947bf454a27cecd50
