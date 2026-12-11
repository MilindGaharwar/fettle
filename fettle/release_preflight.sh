#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || -z "$1" ]]; then
  echo "usage: scripts/release_preflight.sh ASSESSMENT_ID" >&2
  exit 2
fi

ASSESSMENT_ID=$1
if [[ -z "${FETTLE_STATE_DIR:-}" ]]; then
  echo "FETTLE_STATE_DIR must name a fresh isolated state root" >&2
  exit 2
fi
if [[ -e "$FETTLE_STATE_DIR" ]] && [[ -n "$(find "$FETTLE_STATE_DIR" -mindepth 1 -print -quit)" ]]; then
  echo "FETTLE_STATE_DIR must be empty before release preflight" >&2
  exit 2
fi
mkdir -p "$FETTLE_STATE_DIR"

CAPSULE_STATE_ROOT=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/fettle-release-capsule.XXXXXX")
trap 'rm -rf "$CAPSULE_STATE_ROOT"' EXIT

export FETTLE_ASSESSMENT_ID="$ASSESSMENT_ID"
export FETTLE_ASSESSMENT_NONCE
FETTLE_ASSESSMENT_NONCE=$(python -c 'import secrets; print(secrets.token_hex(32))')
export FETTLE_POLICY_CAPSULE
FETTLE_POLICY_CAPSULE=$(FETTLE_STATE_DIR="$CAPSULE_STATE_ROOT" python - <<'PY'
from fettle.config import load_config
from fettle.policy_capsule import write_capsule

policy = load_config(".", strict=True)
print(write_capsule(policy, {"actor": "github-actions", "workflow": "release-preflight"}))
PY
)

run_stage() {
  local name=$1
  shift
  local started=$SECONDS
  echo "::group::$name"
  set +e
  "$@"
  local status=$?
  set -e
  local elapsed=$((SECONDS - started))
  if [[ $status -eq 0 ]]; then
    echo "$name completed in ${elapsed}s"
  else
    echo "$name failed in ${elapsed}s; fix this stage and start a fresh assessment" >&2
  fi
  echo "::endgroup::"
  return "$status"
}

RELEASE_CONDITION_ARGS=(--root .)
if [[ -n "${RELEASE_VERSION:-}" ]]; then
  RELEASE_CONDITION_ARGS+=(--expected-version "$RELEASE_VERSION")
fi
run_stage "Replay release incident history" \
  env FETTLE_REQUIRE_RELEASE_HISTORY=1 python -m pytest \
    tests/test_release_conditions.py -q \
    -k test_real_release_history_replays_incident_and_repair
run_stage "Check commit release conditions" \
  python -m fettle.release_conditions "${RELEASE_CONDITION_ARGS[@]}"
run_stage "Check critical type ratchet" \
  python -m fettle.quality_ratchet types --policy .github/quality-ratchet.json
run_stage "Begin Assurance assessment" \
  fettle assurance begin --session "$ASSESSMENT_ID" --root . --json
run_stage "Verify full behavior" fettle verify --full
run_stage "Review security" \
  python -m fettle.security_review --path . --json
run_stage "Anchor evidence ledger" fettle ledger anchor
run_stage "Evaluate production Assurance" \
  fettle assurance --policy production --json
