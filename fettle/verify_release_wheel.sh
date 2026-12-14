#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 || -z "$1" || -z "$2" || -z "$3" ]]; then
  echo "usage: scripts/verify_release_wheel.sh WHEEL VENV DIGEST" >&2
  exit 2
fi

WHEEL=$(realpath "$1")
VENV=$2
DIGEST=$3
PYTHON=${PYTHON:-python}

EXPECTED=$(awk 'NF {print $1; exit}' "$DIGEST")
if [[ ! "$EXPECTED" =~ ^[0-9a-f]{64}$ ]]; then
  echo "wheel digest must contain one lowercase SHA-256" >&2
  exit 2
fi
printf '%s  %s\n' "$EXPECTED" "$WHEEL" | sha256sum -c -

"$PYTHON" -m venv "$VENV"
"$VENV/bin/pip" install --quiet "$WHEEL"
PATH="$VENV/bin:$PATH" "$VENV/bin/fettle" --version
PATH="$VENV/bin:$PATH" "$VENV/bin/fettle" demo
