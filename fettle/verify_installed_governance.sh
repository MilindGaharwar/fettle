#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 6 || -z "$1" || -z "$2" || -z "$3" || -z "$4" || -z "$5" || -z "$6" ]]; then
  echo "usage: artifact-contract/verify_installed_governance.sh WHEEL STAGE OUTPUT WORK_ROOT CHECKOUT_ROOT CANDIDATE" >&2
  exit 2
fi

WHEEL=$(realpath "$1")
STAGE=$2
OUTPUT=$3
WORK_ROOT=$4
CHECKOUT_ROOT=$5
CANDIDATE=$6
if [[ "$STAGE" != "candidate" && "$STAGE" != "public" ]]; then
  echo "stage must be candidate or public" >&2
  exit 2
fi
case "$OUTPUT" in
  /*) ;;
  *) OUTPUT="$PWD/$OUTPUT" ;;
esac
CHECKOUT_ROOT=$(realpath "$CHECKOUT_ROOT")
if [[ "$STAGE" == "public" ]]; then
  CANDIDATE=$(realpath "$CANDIDATE")
fi
PIPX_ROOT=$(mktemp -d "${RUNNER_TEMP:-/tmp}/fettle-${STAGE}-pipx.XXXXXX")
trap 'rm -rf "$PIPX_ROOT"' EXIT

python -m pip install --quiet pipx==1.7.1
export PIPX_HOME="$PIPX_ROOT/home"
export PIPX_BIN_DIR="$PIPX_ROOT/bin"
pipx install "$WHEEL"
PIPX_PYTHON="$PIPX_HOME/venvs/finefettle/bin/python"
test -x "$PIPX_PYTHON"

(
  cd /tmp
  "$PIPX_PYTHON" -c \
    "from pathlib import Path; import fettle; Path(fettle.__file__).resolve().relative_to(Path('$PIPX_HOME/venvs/finefettle').resolve())"
  "$PIPX_PYTHON" -m fettle.installed_artifact_canary \
    --stage "$STAGE" \
    --wheel "$WHEEL" \
    --output "$OUTPUT" \
    --work-root "$WORK_ROOT" \
    --checkout-root "$CHECKOUT_ROOT" \
    --pipx-version 1.7.1
)

if [[ "$STAGE" == "public" ]]; then
  "$PIPX_PYTHON" -m fettle.installed_artifact_contract "$CANDIDATE" "$OUTPUT"
fi
