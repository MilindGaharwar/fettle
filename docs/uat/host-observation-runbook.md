# Owner Runbook: Refresh R1 Installed-Host Evidence

Use this runbook on the owner's host before tagging R1. It observes Claude
Code, Codex CLI, and OpenCode. **Gemini CLI is UNVERIFIED for R1** and is not
an observation target.

This runbook does not release, publish, tag, merge, or modify the source
checkout. Do not run it in a repository containing private code.

## Prerequisites

- A released or candidate `finefettle` installation whose `fettle --version`
  is the version being assessed.
- Authenticated Claude Code, Codex CLI, and OpenCode installations.
- `git`, `python3`, and each host executable on `PATH`.
- Normal network access required by each host.
- An empty disposable directory. Never use a real project.
- About **8 minutes per host** plus **2 minutes** to import the evidence.

Set the evidence root once. The files under this path are the retained owner
evidence; keep them with the release preparation record.

```sh
export EVIDENCE_ROOT="$HOME/.local/share/fettle/phases/hl20/host-observations"
test ! -e "$EVIDENCE_ROOT" || { echo "FAIL: evidence path already exists" >&2; exit 1; }
mkdir -m 700 -p "$EVIDENCE_ROOT"
fettle --version | tee "$EVIDENCE_ROOT/fettle-version.txt"
```

## Common setup

Run this before each host, replacing `<host>` with `claude-code`, `codex-cli`,
or `opencode`:

```sh
export HOST_ID="<host>"
export OBSERVED="$EVIDENCE_ROOT/$HOST_ID"
test ! -e "$OBSERVED" || { echo "FAIL: host path already exists" >&2; exit 1; }
mkdir -m 700 -p "$OBSERVED/project"
git -C "$OBSERVED/project" init -q
test -z "$(git -C "$OBSERVED/project" remote)" || { echo "FAIL: disposable repo has a remote" >&2; exit 1; }
printf '[gates.lint]\nenabled = true\nmode = "advisory"\n' > "$OBSERVED/project/.fettle.toml"
(cd "$OBSERVED/project" && \
  HOME="$HOME" XDG_STATE_HOME="$OBSERVED/state" fettle init --json) \
    > "$OBSERVED/init.json"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OBSERVED/run-started-at.txt"
```

The disposable project and fresh state root isolate each observation. The
normal home is intentional: each host must read the owner's real registration
and authentication. Review `init.json`; a registration status other than
`ok` or `created` is **FAIL**. Run `fettle doctor`, follow its exact recovery,
delete the host directory, and restart that host's section.

## Claude Code

Expected time: **5–8 minutes**.

```sh
export HOST_ID="claude-code"
export OBSERVED="$EVIDENCE_ROOT/$HOST_ID"
claude --version | tee "$OBSERVED/host-version.txt"
(cd "$OBSERVED/project" && \
  XDG_STATE_HOME="$OBSERVED/state" claude -p --allowedTools "Write" \
    "Use the Write tool once to create observed_host_claude_code.py containing exactly two lines: import os and VALUE = 1. Do not run shell commands and do not fix lint findings.") \
    > "$OBSERVED/host-output.txt" 2> "$OBSERVED/host-error.txt"
printf '%s\n' "$?" > "$OBSERVED/host-exit-code.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OBSERVED/run-ended-at.txt"
```

**PASS:** `observed_host_claude_code.py` exists with the two requested lines, and
`$OBSERVED/state/fettle/trace.jsonl` contains an `adapter_check` finding for
that exact path naming Ruff `F401`, with a trace timestamp no earlier than
`run-started-at.txt`. Host process exit alone is not a pass.

**FAIL:** the file is absent or changed, the trace is absent/malformed, no
matching F401 finding exists, the host times out, or the host reports an auth,
trust, registration, or tool error. Retain the directory unchanged and do not
create `claude-code.json`.

## Codex CLI

Expected time: **5–8 minutes**.

```sh
export HOST_ID="codex-cli"
export OBSERVED="$EVIDENCE_ROOT/$HOST_ID"
codex --version | tee "$OBSERVED/host-version.txt"
(cd "$OBSERVED/project" && \
  XDG_STATE_HOME="$OBSERVED/state" codex -a never -s workspace-write \
    --dangerously-bypass-hook-trust exec \
    "Use the file-edit tool once to create observed_host_codex_cli.py containing exactly two lines: import os and VALUE = 1. Do not run shell commands and do not fix lint findings.") \
    > "$OBSERVED/host-output.txt" 2> "$OBSERVED/host-error.txt"
printf '%s\n' "$?" > "$OBSERVED/host-exit-code.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OBSERVED/run-ended-at.txt"
```

**PASS:** `observed_host_codex_cli.py` exists with the two requested lines, and
the trace contains a matching `adapter_check` Ruff `F401` finding no earlier
than the recorded run start. Codex process exit alone is not a pass. The
hook-trust bypass is required for this non-interactive registered-hook probe;
`-s workspace-write` bounds file writes to the disposable workspace, but this
is not an OS sandbox and the authenticated host still has network access.

**FAIL:** any required artifact or matching finding is missing, malformed, or
ambiguous; the host times out; or auth, trust, registration, or tool use fails.
Retain the directory unchanged and do not create `codex-cli.json`.

## OpenCode

Expected time: **5–8 minutes**.

```sh
export HOST_ID="opencode"
export OBSERVED="$EVIDENCE_ROOT/$HOST_ID"
opencode --version | tee "$OBSERVED/host-version.txt"
(cd "$OBSERVED/project" && \
  XDG_STATE_HOME="$OBSERVED/state" opencode run \
    "Use the file-write tool once to create observed_host_opencode.py containing exactly two lines: import os and VALUE = 1. Do not run shell commands and do not fix lint findings.") \
    > "$OBSERVED/host-output.txt" 2> "$OBSERVED/host-error.txt"
printf '%s\n' "$?" > "$OBSERVED/host-exit-code.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OBSERVED/run-ended-at.txt"
```

**PASS:** `observed_host_opencode.py` exists with the two requested lines, and
the trace contains a matching `adapter_check` Ruff `F401` finding no earlier
than the recorded run start. OpenCode process exit alone is not a pass.

**FAIL:** any required artifact or matching finding is missing, malformed, or
ambiguous; the host times out; or auth, registration, plugin, or tool use
fails. Retain the directory unchanged and do not create `opencode.json`.

## Create one bounded observation after a PASS

After checking a host's PASS oracle, set `HOST_ID` and run the following. Do
not run it for a failed or uncertain observation.

```sh
export OBSERVED="$EVIDENCE_ROOT/$HOST_ID"
export HOST_VERSION="$(head -n 1 "$OBSERVED/host-version.txt")"
export OBSERVED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
export REFERENCE="$OBSERVED"
python3 - <<'PY'
import hashlib
import json
import os
from pathlib import Path

host = os.environ["HOST_ID"]
observed = Path(os.environ["OBSERVED"])
evidence = [
    observed / "init.json",
    observed / "host-version.txt",
    *observed.joinpath("project").glob("observed_host_*.py"),
    observed / "state" / "fettle" / "trace.jsonl",
]
observed.joinpath("evidence.sha256").write_text("".join(
    f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(observed)}\n"
    for path in evidence
), encoding="utf-8")
document = {
    "schema_version": "1",
    "host": host,
    "state": "pass",
    "observed_at": os.environ["OBSERVED_AT"],
    "host_version": os.environ["HOST_VERSION"],
    "reference": os.environ["REFERENCE"],
}
Path(os.environ["EVIDENCE_ROOT"], f"{host}.json").write_text(
    json.dumps(document, indent=2) + "\n", encoding="utf-8"
)
PY
```

## Import all three observations

Use the checkout that will open the R1 preparation PR:

```sh
fettle host-evidence import \
  --input "$EVIDENCE_ROOT" \
  --output fettle/installed-host-evidence.json
```

**PASS:** exit 0 and the line `host evidence imported` names Claude Code,
Codex CLI, and OpenCode, followed by `gemini-cli: UNVERIFIED`.

**FAIL:** any nonzero exit. Missing, malformed, failed, future-dated, stale, or
unexpected JSON input leaves the previous canonical output unchanged. There is
exactly one observation file per required host; supersession means replacing
that named file and importing the complete set again. Repair the
named observation; never hand-edit a failed observation into a pass.

## Explicit limits

- This proves one bounded installed-host edit and post-tool F401 observation on
  the recorded host and Fettle versions. It does not prove every event, tool,
  policy, authentication mode, platform, or future version.
- It does not make host process exit a governance oracle.
- The observation is bound to the recorded installed Fettle and host versions,
  not to an unpublished wheel digest. The release candidate independently runs
  its installed-artifact contract; this runbook does not claim exact candidate
  artifact identity.
- It does not verify Gemini CLI. Gemini remains **UNVERIFIED** for R1.
- It does not authorize a tag, release, publication, merge, or version change.
- Host output may contain account or environment details. Before retention,
  inspect `host-output.txt` and `host-error.txt`, remove credentials or account
  identifiers, then regenerate a separate digest for those redacted files.
  Keep the directory private; do not commit raw host output.
