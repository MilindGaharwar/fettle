#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "usage: scripts/require_exact_ci.sh TARGET_SHA (--require-main|--if-main)" >&2
  exit 2
fi

TARGET_SHA=$1
MODE=$2
if ! git merge-base --is-ancestor "$TARGET_SHA" refs/remotes/origin/main; then
  if [[ "$MODE" == "--if-main" ]]; then
    echo "Exact commit CI check not applicable: $TARGET_SHA is not contained in current main"
    exit 0
  fi
  echo "::error::$TARGET_SHA is not contained in current main" >&2
  exit 2
fi
if [[ "$MODE" != "--require-main" && "$MODE" != "--if-main" ]]; then
  echo "unknown option: $MODE" >&2
  exit 2
fi

: "${GH_TOKEN:?GH_TOKEN is required}"
: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is required}"

for attempt in $(seq 1 80); do
  RUN=$(gh api -X GET \
    "repos/${GITHUB_REPOSITORY}/actions/workflows/ci.yml/runs?head_sha=$TARGET_SHA&branch=main&event=push&per_page=10" \
    --jq '[.workflow_runs[] | select(.head_branch == "main")][0] // empty')
  if [[ -z "$RUN" ]]; then
    echo "Waiting for CI run for $TARGET_SHA ($attempt/80)"
    sleep 15
    continue
  fi
  STATUS=$(jq -r '.status' <<<"$RUN")
  CONCLUSION=$(jq -r '.conclusion // ""' <<<"$RUN")
  URL=$(jq -r '.html_url' <<<"$RUN")
  if [[ "$STATUS" == "completed" ]]; then
    if [[ "$CONCLUSION" == "success" ]]; then
      echo "Exact commit CI succeeded: $URL"
      exit 0
    fi
    echo "::error::Exact commit CI concluded $CONCLUSION: $URL" >&2
    exit 1
  fi
  echo "Waiting for CI run $URL ($STATUS, $attempt/80)"
  sleep 15
done
echo "::error::Timed out waiting for CI success for $TARGET_SHA" >&2
exit 1
