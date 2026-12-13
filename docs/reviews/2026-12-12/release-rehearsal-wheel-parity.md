# Release and rehearsal wheel-verification parity

Date: 2026-12-12

## Outcome

Release and no-publish rehearsal now verify the candidate wheel through the
same script. The build copies that script into `artifact-contract/`; the public
canary downloads that exact artifact and runs it against the public wheel.
Both paths install declared dependencies, prepend the isolated environment to
`PATH`, verify the approved SHA-256, and run `fettle --version` and
`fettle demo`.

No tag, publication, workflow dispatch, version change, or release artifact is
part of this change.

## Incident replay

The public `finefettle==1.15.0` wheel was downloaded afresh. With the failed
workflow's dependency-free installation and a PATH containing no global Ruff,
`fettle demo` exited 1 at `REPAIR NOT VERIFIED`. The shared verifier installed
the same wheel with its declared dependencies under the same restricted parent
PATH, exposed only the new environment's tools, and exited 0 after Ruff found
the violation and the repaired tests passed.

An earlier local replay incorrectly exited 0 because the author's global Ruff
was on PATH. That result is a non-pass. It led to the explicit venv-PATH
contract, which prevents the same false evidence in candidate verification.

## Caller inventory

| Caller | Candidate source | Verification |
|---|---|---|
| `release.yml` build | locally built wheel | copied `artifact-contract/verify_release_wheel.sh` |
| `release-rehearsal.yml` build | locally built wheel | same `release_candidate.sh`, therefore the same copied verifier |
| `release.yml` public canary | digest-matched public PyPI wheel | downloaded copied verifier |

The release and rehearsal workflows each use a read-only, post-upload
`candidate-canary` in `python:3.11-slim`. Each installs Git, downloads its wheel
and contract, and runs the same verifier before host-evidence validation. The
publish job downloads both artifacts but checks only SHA-256 before the
publisher action; it never installs or executes package code while holding OIDC
publication authority. A deliberately wrong digest exits 1 before the verifier
creates its environment.

`pip download --no-deps` remains intentional: that step retrieves only the
wheel whose digest is checked. Dependency-free *installation* was removed.

## Changed tests

- The candidate smoke assertion previously required direct `pip install` and
  `fettle demo` commands in `release_candidate.sh`; it now requires one call to
  the shared verifier.
- The public smoke assertion previously required dependency-free prefix
  installation, package inventory, and a hand-written exit capture; it now
  forbids dependency-free installation and requires the same shared verifier.
- New contracts require the build to copy the verifier into the artifact,
  normal dependency installation, explicit venv PATH ownership, version output,
  and demo execution.

No test was deleted. The old dependency-free assertion was intentionally
reversed because it exactly encoded the published-release incident.

## Adversarial review

The independent attack returned six points:

1. **Dependency-free public demo:** valid against the incident tree, already
   repaired in the supplied diff. Reproduced on the public wheel under a clean
   PATH; the old path exits 1 and the shared path exits 0.
2. **Rehearsal stopped before public-canary behavior:** accepted. Rehearsal now
   downloads the uploaded wheel and contract in `candidate-canary` and runs the
   same verifier before host evidence.
3. **Publish trusted transferred artifacts before digest verification:**
   accepted, then tightened after external review. Publish downloads the
   contract and checks the wheel digest before the irreversible publisher
   action, but all package installation and execution occurs in the preceding
   read-only candidate canary.
4. **PATH leakage:** accepted before the review arrived after an initial local
   replay falsely passed via globally installed Ruff. The verifier prepends its
   own environment to PATH; clean-PATH replay passes only through that path.
5. **Retry loop or alternate wheel could evade identity:** not reproduced. A
   missing or multiple wheel makes the single `realpath` expansion fail, and a
   different wheel fails SHA-256 before execution. No weakening was made.
6. **Stale build directories:** not reproduced. `release_candidate.sh` removes
   all three output directories under `set -euo pipefail` before building;
   duplicating cleanup in workflow YAML would create another drifting owner.

## Limits

- The author is not the independent verifier.
- Hosted OIDC publication, artifact transfer, and the Linux container were not
  run. The public-wheel replay used macOS with Python 3.12; the workflow remains
  Python 3.11 on Linux.
- `kgraph impact` reported only the three supplied seams, but its index was
  stale, so that result is not relied upon.

## Exact implementation-tree evidence

Implementation commit `244965c93fbd1c953ebd910395ea050b637f1273`, tree
`9c7761560743aff7f6e6cd5e0aa671a54599da75`, passed:

- 38 affected release, rehearsal, and quality-ratchet workflow tests;
- Ruff, ShellCheck, diff checks, strict completion validation, scrub audit,
  changed-file Fettle checks, consistency hooks, and completion hooks;
- built-wheel verification under empty HOME and isolated cache/state;
- digest verification before environment creation;
- `fettle --version`, `python -m fettle --version`, shared-verifier demo, and
  module-launch demo from an unrelated empty directory.

Two environment interruptions do not count as evidence: the new worktree first
lacked its hook-required `.venv`, and the first artifact command assumed pip was
installed in the uv-managed environment. The corrected artifact run used
`uv build` and a fresh Python 3.12 environment. A subsequent attempt reached the
verifier but macOS's restricted PATH omitted `/sbin/sha256sum`; exposing that
system directory produced the passing run. Hosted Ubuntu already supplies
`sha256sum` on its standard PATH.

Review commit `b7eacc2e60ebb129873636ec847e5973da25cadb`, tree
`56888b5daf1ac95386559e0c57793cbed5d49d8b`, then passed the full repository
suite with 5,680 tests passed and 23 skipped in 12m13s. The explicit Fettle
quality scan, strict completion validation, diff check, and clean-worktree check
also passed. The documentation-only successor records those results; no
implementation changed after the built-wheel or full-suite runs.

## External review return

Tree `17639feec216d17c0a772b503636415392ea22f4` was not passed. The returned
findings required four changes:

1. remove third-party package execution from the OIDC-enabled publish job;
2. run candidate canaries in the same `python:3.11-slim` container with the
   same Git prerequisite in release and rehearsal;
3. enforce ordered counterparts for every non-publishing release job and step,
   with an explicit allowlist for tag-only checks, provenance attestation, and
   the three publishing jobs;
4. pin publish permissions and forbid package installation or execution from
   its run steps.

All four contracts failed against the returned workflow pair before the repair.
The behavior table below is the acceptance boundary for the successor tree.

Successor commit `2babdc63592e31f0688d34dc5facc677dc292002`, tree
`8f1da68552376f69bd4f35bf0c772e7fab26d6f6`, passes:

- 41 release-candidate, release-workflow, and quality-ratchet workflow tests;
- 5,689 repository tests with 48 skipped;
- Ruff, ShellCheck, diff checks, explicit Fettle quality scan, strict completion
  validation, scrub audit, consistency hooks, and completion hooks.

The author-side evidence does not replace independent review. Hosted artifact
transfer and either release workflow remain unrun and unauthorised.

| Behavior | Release | Rehearsal | Authority |
|---|---|---|---|
| Build candidate | `build` via `scripts/release_candidate.sh` | same job and script | release may attest; rehearsal is read-only |
| Verify transferred candidate | `candidate-canary`, `python:3.11-slim`, Git, shared verifier | same job, container, prerequisite, script, and order | read-only in both |
| Validate host evidence | after candidate canary | after candidate canary | read-only in both |
| Verify publish input | SHA-256 only in `publish` | candidate-canary SHA-256 plus behavior check | publish retains only `id-token: write` |
| Install and execute wheel | candidate and public canaries | candidate canary | never in `publish` |
| Publish / public canary / GitHub release | publish-only allowlisted jobs | absent | release workflow only |

## External re-review return: public-canary parity

Tree `9131dc3f53b4beee2555b727c57d59bbf4847c44` was not passed. Its parity
allowlist treated the whole `public-canary` job as publication-only even though
two steps execute the installed package. The exemption is now limited to public
PyPI wheel download and digest verification.

Both package-executing public paths have read-only candidate twins in the same
`python:3.11-slim` container:

- demo verification uses the transferred `verify_release_wheel.sh` in both;
- installed-governance verification uses the transferred
  `verify_installed_governance.sh` in both. The candidate twin uploads its
  report, and the public path compares against that container-produced report.

The parity contract classifies every public run step. A newly added public
package command without a transferred script fails, and a transferred script
not present in candidate-canary fails. PyPI retrieval and SHA-256 verification
remain exempt because no package code executes there. The unrelated
`tests/test_mutation_test.py` patch-target change inherited during a merge was
restored to `origin/main` and is absent from this pull request's final diff.
