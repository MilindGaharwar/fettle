#!/usr/bin/env bash
set -euo pipefail

RUN_ROOT=$(mktemp -d "${RUNNER_TEMP:-/tmp}/fettle-release-candidate.XXXXXX")
trap 'rm -rf "$RUN_ROOT"' EXIT

rm -rf dist artifact-contract sbom
python -m pytest tests/ -q --cov=fettle --cov-branch --cov-report=
mv .coverage .coverage.main
coverage run --rcfile=.github/coverage-subprocess.toml \
  -m pytest tests/test_quality_ratchet_subprocess.py -q
coverage combine
coverage report
coverage json -o coverage.json
python -m fettle.quality_ratchet coverage --policy .github/quality-ratchet.json --report coverage.json
fettle completion validate

python -m build
mkdir -p artifact-contract
WHEEL=$(realpath dist/*.whl)
sha256sum "$WHEEL" | sed 's#  .*/#  #' > artifact-contract/wheel.sha256
cp scripts/verify_release_wheel.sh artifact-contract/
cp scripts/verify_installed_governance.sh artifact-contract/

bash artifact-contract/verify_release_wheel.sh "$WHEEL" "$RUN_ROOT/smoke" \
  artifact-contract/wheel.sha256
"$RUN_ROOT/smoke/bin/python" -c \
  "from fettle._resources import rules_dir, commands_dir; r = rules_dir(); c = commands_dir(); assert r.is_dir() and any(r.glob('*.yml')), r; assert c.is_dir() and len(list(c.glob('*.md'))) == 17, c"
"$RUN_ROOT/smoke/bin/python" -c "import playwright, pytest, yaml"
"$RUN_ROOT/smoke/bin/python" -I -c \
  "from fettle.providers import default_providers; import fettle.graph_cli; assert len(default_providers()) == 5"
"$RUN_ROOT/smoke/bin/python" -c \
  "from pathlib import Path; bindir = Path('$RUN_ROOT/smoke/bin'); assert all((bindir / tool).is_file() for tool in ('fettle', 'mutmut', 'ruff', 'semgrep'))"

python -m venv "$RUN_ROOT/all-smoke"
"$RUN_ROOT/all-smoke/bin/pip" install --quiet "${WHEEL}[all]"
"$RUN_ROOT/all-smoke/bin/python" -c \
  "import fettle.evals_runner, playwright, pytest, yaml"
"$RUN_ROOT/all-smoke/bin/python" -c \
  "from pathlib import Path; bindir = Path('$RUN_ROOT/all-smoke/bin'); assert all((bindir / tool).is_file() for tool in ('deptry', 'mutmut', 'pre-commit', 'pyright', 'ruff', 'semgrep'))"

export PIPX_HOME="$RUN_ROOT/pipx"
export PIPX_BIN_DIR="$RUN_ROOT/bin"
pipx install "$WHEEL"
"$RUN_ROOT/bin/fettle" demo
PIPX_PYTHON="$RUN_ROOT/pipx/venvs/finefettle/bin/python"
test -x "$PIPX_PYTHON"
(
  cd /tmp
  "$PIPX_PYTHON" -c \
    "from pathlib import Path; import fettle; Path(fettle.__file__).resolve().relative_to(Path('$RUN_ROOT/pipx/venvs/finefettle').resolve())"
  "$PIPX_PYTHON" -m fettle.installed_artifact_canary \
    --stage candidate \
    --wheel "$WHEEL" \
    --output "$GITHUB_WORKSPACE/artifact-contract/candidate.json" \
    --work-root "$RUN_ROOT/candidate-canary" \
    --checkout-root "$GITHUB_WORKSPACE" \
    --pipx-version 1.7.1
)

python -m venv "$RUN_ROOT/sdist-smoke"
"$RUN_ROOT/sdist-smoke/bin/pip" install --quiet dist/*.tar.gz
"$RUN_ROOT/sdist-smoke/bin/python" -c \
  "from fettle._resources import rules_dir, commands_dir; assert any(rules_dir().glob('*.yml')); assert len(list(commands_dir().glob('*.md'))) == 17"
"$RUN_ROOT/sdist-smoke/bin/fettle" workflows list
"$RUN_ROOT/sdist-smoke/bin/fettle" demo
"$RUN_ROOT/sdist-smoke/bin/python" -I -c \
  "from fettle.providers import default_providers; import fettle.graph_cli; assert len(default_providers()) == 5"
"$RUN_ROOT/sdist-smoke/bin/python" -c \
  "from fettle.bridge import _source_subagent_hook; assert _source_subagent_hook().is_file()"

mkdir -p sbom
cyclonedx-py environment "$RUN_ROOT/smoke/bin/python" \
  --output-reproducible -o "sbom/finefettle-${RELEASE_VERSION}.cdx.json"
