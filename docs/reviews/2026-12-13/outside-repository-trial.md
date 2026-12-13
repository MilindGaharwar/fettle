# OT-1 outside-repository trial

Status: execution authorised; selection frozen before project execution on
2026-12-13. This is a docs-only observation of the published `finefettle==1.15.0`
artifact. It does not propose or implement product changes.

## Selection protocol (recorded before execution)

The population is public Python repositories with an HTTPS GitHub clone URL,
an installable root project, and a default branch reachable without credentials.
The ten strata below are the required trial categories. For each stratum, take
the first repository in the recorded candidate list that meets the stratum at
the frozen commit and whose normal project installation can run in the common
Python 3.12 Linux container. A repository already selected may cover later
strata, but does not reduce the target of ten repositories. Candidate order is
fixed here, so the choice is reproducible rather than based on trial outcomes:

1. flat package: `bottlepy/bottle`, `pallets/itsdangerous`;
2. src layout: `pallets/click`, `pypa/packaging`;
3. monorepo or repository containing multiple distributed Python packages:
   `pydantic/pydantic`, `ansible/ansible`;
4. pytest with plugins: `pytest-dev/pytest-randomly`, `pytest-dev/pytest-mock`;
5. unittest only: `psf/requests`, `bottlepy/bottle`;
6. tox/nox driven: `tox-dev/tox`, `wntrblm/nox`;
7. no tests directory: `pypa/sampleproject`, `jupyter/jupyter`;
8. heavy fixtures: `pytest-dev/pytest`, `django/django`;
9. CLI app: `pypa/pipx`, `python-poetry/poetry`;
10. library with optional dependencies: `pypa/packaging`, `encode/httpx`.

The selected commits are the exact default-branch HEAD values returned by
`git ls-remote --symref <url> HEAD` during selection. The command records
identity only; no selected project was cloned, installed, or executed before
this table was written.

| Project | Public URL | Exact commit | Required category coverage |
|---|---|---|---|
| bottle | https://github.com/bottlepy/bottle | `4bf4816ab20852a333c72a535b8b8579b4043522` | flat package; unittest only |
| click | https://github.com/pallets/click | `656c391b60c93f2cb052967f7e9c66a8d678900d` | src layout; CLI-support library |
| pydantic | https://github.com/pydantic/pydantic | `fbe42e12864312cf95ffb1592f943d1778306e4d` | monorepo (root package and `pydantic-core`); optional dependencies |
| packaging | https://github.com/pypa/packaging | `a1527f8bed98d3faa41a83048564d02e56d20a76` | src layout; library with optional dependencies |
| tox | https://github.com/tox-dev/tox | `301fc0e9309ad3ba95ff3ed858ec6d078027090a` | tox-driven; CLI app |
| nox | https://github.com/wntrblm/nox | `e72abc54a7d3ae4494ea7620099909ca81ad619c` | nox-driven; CLI app |
| pytest-randomly | https://github.com/pytest-dev/pytest-randomly | `40a2b2b5f7424b544236f5ae08d70bb2c6ae7cc4` | pytest with plugins |
| pipx | https://github.com/pypa/pipx | `c62e9e88a8525aa30c6ae9929b5617e7da250666` | CLI app; heavy fixtures |
| pytest | https://github.com/pytest-dev/pytest | `31c93e405dc606df16555c12e75f86052e58a2ec` | heavy fixtures; pytest plugins |
| sampleproject | https://github.com/pypa/sampleproject | `621e4974ca25ce531773def586ba3ed8e736b3fc` | no tests directory |

`pydantic/pydantic` qualified before execution: the frozen tree contains root
`pyproject.toml` for `pydantic`, `pydantic-core/pyproject.toml`, and declares
Python `>=3.11`. It therefore replaced the lower-overlap `requests` selection.
This was metadata inspection, not a Fettle outcome.

## Runtime and exact procedure

- Image: `python:3.12-slim` for Linux `aarch64`.
- Image ID and digest:
  `sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1`
  and `python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1`.
- Every project used a new container and an initially empty `/empty-home` as
  `HOME`. No agent executable or host configuration was mounted. No hook was
  installed or invoked.
- The selected checkout was mounted read-only at `/source`. The procedure
  copied it to disposable `/work/repo`, made only that copy writable, and ran
  there. After all runs, `git status --porcelain` remained empty in every one
  of the ten source checkouts.
- The slim image lacks Git, so each container installed Debian's packaged Git
  before the trial. Fettle itself came only from
  `python -m pip install finefettle==1.15.0`; `fettle --version` returned
  `fettle 1.15.0` in all ten containers. No repository source, wheel, hook or
  agent supplied Fettle.
- Published 1.15.0 has no top-level `fettle status`; the recorded inspection
  command was therefore `fettle doctor`.

For each table row, substitute its name, URL and commit in these commands:

```sh
git clone --filter=blob:none --no-checkout "$URL" "$CHECKOUT"
git -C "$CHECKOUT" checkout --detach "$COMMIT"
git -C "$CHECKOUT" clean -ffdqx

docker run --rm --network bridge --user 0:0 \
  --mount type=bind,src="$CHECKOUT",dst=/source,readonly \
  python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1 \
  sh -c '
    export HOME=/empty-home
    apt-get update -qq && apt-get install -y -qq git
    cp -a /source /work/repo && chmod -R u+w /work/repo && cd /work/repo
    python -m pip install finefettle==1.15.0
    fettle --version
    python -m pip install -e .
    python -m pytest -q
    fettle init
    fettle verify
    fettle doctor
    fettle assurance
    CHANGED_FILE=$(git ls-files "*.py" | awk '\''
      !/(^|\/)(test|tests|testing|example|examples|docs|doc|bench|benchmark|benchmarks|build|dist|\.github)(\/|$)/ &&
      $0 !~ /(^|\/)noxfile.py$/ {print; exit}'\'')
    printf "# OT-1 one-line trial change\n" >> "$CHANGED_FILE"
    fettle assurance
    fettle verify
    fettle doctor
    fettle assurance
  '
```

`$CHANGED_FILE` was the first tracked production `.py` path in lexical Git
order after excluding tests, examples, docs, benchmarks, build output,
`.github`, and `noxfile.py`. The exact selected path appears below. The edit
was exactly one added comment line, confirmed by `git diff --numstat` as
`1 0 <path>` for every project.

Two invalid harness attempts preceded the recorded runs and are excluded from
all counts. The first could not start because the container runtime rejected
an unshared host bind path. The second established that the slim image lacked
Git, but could not capture checkout identity or select the changed file. A
third attempt ran every command but checked Assurance only after Verify and
therefore could not test stale evidence. The final procedure above corrected
all three issues and was rerun from fresh containers and result directories.

## Results

Time is wall-clock seconds measured inside the container. `First answer` is
Fettle install + project install + `init` + the first `verify`; package-index,
Git-install and container-start time are not included. `Baseline` is the
independent `python -m pytest -q`, used to judge Fettle rather than to supply
its evidence.

| Project | Baseline | First `verify` | First answer | One-line file | Before recheck | Recheck / correctness |
|---|---|---|---:|---|---|---|
| bottle | green: 363 passed | exit 1: `source tree changed during verification` listed files created by `init` | 43 s | `bottle.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 0, green; correct after recheck |
| click | green: 2,682 passed, 24 skipped | exit 1: `source tree changed during verification` listed files created by `init` | 42 s | `src/click/__init__.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 0, green; correct after recheck |
| pydantic | collection error: missing benchmark pytest options | exit 1, same pytest option error | 29 s | `pydantic-core/python/pydantic_core/__init__.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 1, red; correct non-pass, but no useful setup action |
| packaging | collection error: `No module named 'hypothesis'` (23 errors) | exit 1, same collection errors, plus init-file source drift | 27 s | `src/packaging/__init__.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 1, red; correct non-pass, but no useful setup action |
| tox | plugin load error: `No module named 'devpi_process'` | exit 1, same plugin error | 35 s | `hatch_build.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 1, red; correct non-pass, but no useful setup action |
| nox | red: 1 failed, 1,064 passed, 65 skipped, 1 xpassed | exit 1, same failing test | 62 s | `nox/__init__.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 1, red; correct non-pass; project/environment failure is actionable at the named test |
| pytest-randomly | red: 16 failed, 31 passed | exit 1, same class of plugin self-test failures, plus init-file source drift | 30 s | `src/pytest_randomly/__init__.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 1, red; correct non-pass, but no isolation/setup action |
| pipx | conftest error: `No module named 'flit_core'` | exit 1, same conftest error | 40 s | `get-pipx.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 1, red; correct non-pass, but no useful setup action |
| pytest | collection errors: missing `setuptools`, `hypothesis`, `xmlschema` | exit 1, missing `xmlschema`, plus init-file source drift | 29 s | `extra/get_issues.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 1, red; correct non-pass, but no useful setup action |
| sampleproject | green: 1 passed | exit 2: `no test command discovered — set [profile] test_command in .fettle.toml` | 27 s | `src/sample/__init__.py` | Assurance: `UNKNOWN`, `wrong_source` | exit 2 with same action; correct non-pass, but false discovery miss |

The exact first Fettle result lines were:

- bottle: `verify: RED — python3 -m pytest test/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 0.42s)`, followed by `source tree changed during verification:` and the exact init-created set: `.fettle-ignore`, `.fettle.toml`, 17 `.github/prompts/fettle-*.prompt.md` files, and `.pre-commit-config.yaml`;
- click: `verify: RED — python3 -m pytest tests/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 2.74s)`, followed by `source tree changed during verification:` and the exact init-created set: `.fettle-ignore`, `.fettle.toml`, and 17 `.github/prompts/fettle-*.prompt.md` files;
- pydantic: `verify: RED — python3 -m pytest tests/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 0.17s)`, then `python -m pytest: error: unrecognized arguments: --benchmark-columns --benchmark-group-by --benchmark-warmup --benchmark-disable`;
- packaging: `verify: RED — python3 -m pytest tests/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 0.66s)`, with first collection cause `ModuleNotFoundError: No module named 'hypothesis'`;
- tox: `verify: RED — python3 -m pytest tests/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 0.29s)`, then `Error while loading plugin "tox.pytest".` and `ModuleNotFoundError: No module named 'devpi_process'`;
- nox: `verify: RED — python3 -m pytest tests/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 30.89s)`, ending `1 failed, 1064 passed, 65 skipped, 1 xpassed` at `tests/test_main.py::test_noxfile_script_mode_url_req`;
- pytest-randomly: `verify: RED — python3 -m pytest tests/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 2.29s)`, ending `16 failed, 31 passed`;
- pipx: `verify: RED — python3 -m pytest tests/ --junitxml=/work/repo/.fettle/verify-junit.xml (full, 0.17s)`, then `ImportError while loading conftest '/work/repo/tests/conftest.py'.` and `ModuleNotFoundError: No module named 'flit_core'`;
- pytest: `verify: RED — python3 -m pytest --junitxml=/work/repo/.fettle/verify-junit.xml (full, 0.78s)`, with first retained collection cause `ModuleNotFoundError: No module named 'xmlschema'`; and
- sampleproject: `Error: no test command discovered — set [profile] test_command in .fettle.toml`.

All ten `init` commands exited 0. Each created `.fettle.toml`,
`.fettle-ignore`, an installed 1.15.0 bridge under the empty home, and 17
VS Code prompt files. Bottle and sampleproject also received a generated
pre-commit configuration. Each reported the same attention item:
`pre-commit not installed — run: fettle init --install-tools`. We did not run
that command because this trial expressly required no hooks.

All ten `doctor` commands exited 0 and completed in 1–16 seconds. They found
valid config, a writable empty-home trace, and the installed bridge. They also
warned that Cargo, ShellCheck, an agent provider, and installed commit guards
were absent. Those are truthful capability warnings, not trial passes.
Pydantic alone exposed a diagnostic defect: Doctor marked Semgrep `[ok]` while
rendering its version as `Traceback (most recent call last)`.

All Assurance commands exited 0 with `PARTIAL`, never `COMPLETE`. Before the
one-line edit, behavior was `FAIL` where Verify had retained an ordinary test
failure, but `UNKNOWN — canonical verification evidence is incomplete` where
the first Verify also detected init-created source drift. Immediately after
the edit and before re-verification, all ten correctly changed behavior to
`UNKNOWN — canonical verification evidence is wrong_source; run fettle
verify`. Thus changed-file stale was correctly non-pass in 10/10. After
re-verification, bottle and click became behavior `PASS`; seven ordinary test
failures became `FAIL`; sampleproject remained `UNKNOWN` because no test
command was discovered.

No selected project was skipped-only. The required skipped-only-red predicate
was therefore not directly observed. Mixed pass/skip suites were not called
green unless exit status was zero: click was correctly green; nox was
correctly red because it also had a failure.

### Outcome against the proposed bar

Only bottle and click completed the basic flow with a passing suite and a
green Fettle recheck. That is **2/10**, below the proposed 8/10 bar. Both were
initially blocked by Fettle treating its own `init` output as source drift, so
the zero-configuration first pass was **0/10**. Sampleproject proves a separate
discovery miss: direct pytest passed, yet Fettle found no test command. The
remaining seven were correctly non-pass, but six did not receive a useful
project-setup recovery action from Fettle; nox named the failing project test.

## Failure classes and proposed queue items

Counts are projects blocked at the first Fettle verification. The order is
descending by blocked-project count. Each class has exactly one proposed item;
none is authorised and no fix was built.

1. **Proposed OT-F1 — make first Verify distinguish init-owned files (6
   projects).** `init`-created untracked files made Verify report source drift
   in bottle, click, packaging, nox, pytest, and pytest-randomly. Accept
   when an immediate `init` → `verify` does not reject only Fettle-owned
   initialization output, while any user source edit during Verify remains
   red. Use the immutable ten-project corpus as the differential.
2. **Proposed OT-F2 — discover and explain contributor test setup (6
   projects).** Pydantic, packaging, tox, pipx, pytest, and pytest-randomly
   needed project test extras/plugins or isolation not supplied by root
   `pip install -e .`; Verify repeated raw pytest failures without a project
   setup action. Accept when detection points to the repository's declared
   contributor command/extra when one exists, never installs it silently, and
   preserves a genuine red suite as red.
3. **Proposed OT-F3 — discover tests without a `tests/` directory (1
   project).** Sampleproject's root pytest run passed one test, while Verify
   returned `no test command discovered`. Accept when its native test is found
   with no manual config, and a genuinely testless project remains a
   non-pass rather than green.
4. **Proposed OT-F4 — fail Doctor when a required tool version probe crashes
   (1 project).** Pydantic's Doctor rendered Semgrep's version as a traceback
   under `[ok]`. Accept when a crashing or malformed version probe is not
   labelled ok, includes one recovery action, and does not change healthy
   probe results.

The nox failure is not a proposed product item: baseline pytest independently
failed the same named test, and Fettle correctly kept it red.

## Trial limits

- Root editable install was deliberately uniform. The trial did not infer and
  install each repository's contributor extras, tox/nox session or system
  dependencies; doing so would be manual configuration beyond the basic flow.
- The one-line comment is behavior-neutral. It tests evidence freshness, not
  whether Fettle catches a faulty implementation.
- Network access was available for Debian and Python package installation and
  for project tests that chose to use it. Results are not an offline claim.
- Timing has one run per project on one `aarch64` container host. It is useful
  for first-answer scale, not a performance benchmark.
- No independent verifier reran this author-run trial. No upstream issue,
  branch, push or pull request was created.
- Predicted mutation shard count for this docs-only change: **zero**.

## Proposed R2a acceptance

**OWNER CONFIRMATION PENDING — proposed R2a acceptance:**

the basic flow gives a correct answer with no manual configuration beyond what the tool tells the user to add, on at least eight of the ten trial projects
