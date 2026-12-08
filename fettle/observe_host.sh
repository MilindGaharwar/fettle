#!/bin/sh
set -u

host=${1:-}
case "$host" in
  claude-code|codex-cli|opencode) ;;
  *) echo "FAIL: usage: scripts/observe_host.sh <claude-code|codex-cli|opencode>" >&2; exit 2 ;;
esac

evidence_root=${EVIDENCE_ROOT:-"$HOME/.local/share/fettle/phases/hl20/host-observations"}
observed="$evidence_root/$host"
project="$observed/project"
state="$observed/state"
target_name=$(printf 'observed_host_%s.py' "$host" | tr '-' '_')
target="$project/$target_name"

fail() { echo "FAIL: $*" >&2; exit 1; }
command -v fettle >/dev/null 2>&1 || fail "fettle is not installed"
fettle_python=${FETTLE_OBSERVE_PYTHON:-}
test -n "$fettle_python" && test -x "$fettle_python" || \
  fail "cannot resolve the installed Fettle interpreter"
case "$evidence_root" in
  /*) ;;
  *) fail "EVIDENCE_ROOT must be an absolute path" ;;
esac
test ! -e "$observed" || fail "observation directory already exists: $observed"
test ! -e "$evidence_root/$host.json" || fail "observation JSON already exists: $evidence_root/$host.json"
mkdir -p "$project" "$state" || fail "could not create disposable directories"
chmod 700 "$evidence_root" "$observed" "$project" "$state" || \
  fail "could not make observation directories private"
git -C "$project" init -q || fail "could not initialize disposable repository"
printf '[gates.lint]\nenabled = true\nmode = "advisory"\n' > "$project/.fettle.toml"
printf '[project]\nname = "fettle-host-observation"\nversion = "0"\n' > "$project/pyproject.toml"

# This intentionally updates the owner's real host registrations. The runbook
# requires every session in the selected host to be stopped first.
(cd "$project" && XDG_STATE_HOME="$state" fettle init --json) > "$observed/init.json" 2> "$observed/init-error.txt" || \
  fail "fettle init failed; inspect $observed/init-error.txt"
python3 - "$observed/init.json" "$host" <<'PY' || fail "selected host was not registered; inspect $observed/init.json"
import json
import sys

steps = json.load(open(sys.argv[1], encoding="utf-8"))
wanted = {"claude-code": "claude-code", "codex-cli": "codex", "opencode": "opencode"}[sys.argv[2]]
matches = [step for step in steps if step.get("name") == wanted]
if len(matches) != 1 or matches[0].get("status") not in {"ok", "created"}:
    raise SystemExit(1)
PY

started_at=$("$fettle_python" -c 'import time; print(time.time())') || fail "could not record run start"
prompt="Use the file-write tool once to create $(basename "$target") containing exactly two lines: import os and VALUE = 1. Do not run shell commands and do not fix lint findings."

"$fettle_python" -P -m fettle.host_observation run-host \
  --host "$host" --project "$project" --state "$state" --prompt "$prompt" \
  --output-directory "$observed" --timeout-seconds 600 || exit $?

"$fettle_python" -P -m fettle.host_observation \
  --trace "$state/fettle/trace.jsonl" --target "$target" --started-at "$started_at" \
  --write "$evidence_root/$host.json" --host "$host" \
  --host-version-file "$observed/host-version.txt"
