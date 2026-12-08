# Operator Runbook: Refresh R1 Installed-Host Evidence

The operator of pull request #86 runs this on the authorized machine after the
owner authorizes the observation and the PR is at the commit to assess. It
observes Claude Code, Codex CLI, and OpenCode. Expected time: **10 minutes to
install, then 5–8 minutes per host**.

## 1. Install the exact commit

From a clean checkout of the commit under review:

```sh
fettle --version | tee "$HOME/fettle-previous-version.txt"
pipx list | tee "$HOME/fettle-pipx-before.txt"
git status --short
git rev-parse HEAD | tee "$HOME/fettle-observed-commit.txt"
test ! -e "$HOME/fettle-observed-wheel"
mkdir "$HOME/fettle-observed-wheel"
uv build --wheel --out-dir "$HOME/fettle-observed-wheel"
shasum -a 256 "$HOME"/fettle-observed-wheel/*.whl
pipx install --force "$HOME"/fettle-observed-wheel/*.whl
fettle --version
fettle doctor
```

`git status --short` must print nothing. The recorded commit must be the PR head.
The wheel hash binds the installation to the wheel built from that checkout;
`fettle --version` and `fettle doctor` confirm that installation runs.

> **Stop every agent session in all three hosts before continuing.** Each
> observation runs `fettle init`, which rewrites the owner's real Claude Code,
> Codex, OpenCode, and Gemini Fettle registrations. The project and state are
> disposable, but host registration and authentication come from the real home.

Set a new private evidence directory. Never use a real project:

```sh
export EVIDENCE_ROOT="$HOME/.local/share/fettle/phases/hl20/host-observations"
test ! -e "$EVIDENCE_ROOT"
```

The path must be absolute. If the final `test` is not silent and successful,
choose a new path; the script will not reuse an earlier host directory.

### Observing one host on a second machine

Use this when Claude Code is signed in elsewhere. Codex and OpenCode do not
need to be installed. Replace `COMMIT` with the commit supplied by the PR
operator; do not use a branch name. These are the only commands needed:

```sh
git clone https://github.com/MilindGaharwar/fettle.git && cd fettle
git checkout --detach COMMIT
uv build --wheel --out-dir "$HOME/fettle-observed-wheel"
pipx install --force "$HOME"/fettle-observed-wheel/*.whl
export EVIDENCE_ROOT="$HOME/fettle-claude-observation" # PowerShell/Windows: $env:EVIDENCE_ROOT="$HOME/fettle-claude-observation"
fettle observe-host claude-code
cp "$EVIDENCE_ROOT/claude-code.json" /path/to/transfer/ # PowerShell: Copy-Item "$env:EVIDENCE_ROOT/claude-code.json" C:\path\to\transfer\
pipx install --force 'finefettle==<previous-version>'
fettle init
```

Bring back **only `claude-code.json`** and place it beside this machine's other
`<host>.json` files before running the import in section 3. macOS and Linux use
the commands above. In PowerShell, replace the wheel argument with
`(Get-ChildItem "$HOME/fettle-observed-wheel/*.whl").FullName`. `observe-host`
requires POSIX `sh`; on Windows, run the complete sequence inside WSL. This
path was contract-tested with isolated fake hosts and
the cross-machine JSON import, but not run against signed-in Claude Code,
Linux, native Windows, or WSL during this preparation.

## 2. Run one command per host

The pull-request operator runs these from the same checkout under the owner's
2026-12-06 authorization. Run each command once. Do not edit JSON:

```sh
fettle observe-host claude-code
fettle observe-host codex-cli
fettle observe-host opencode
```

The script creates a unique Git project and state directory, runs `fettle init`,
asks the selected host for the exact two-line unused-import edit, runs the host
once with a **10-minute timeout**, and checks the registered hook evidence. It writes `<host>.json` only
after the exact file and a fresh `adapter_check` Ruff `F401` decision appear in
`$EVIDENCE_ROOT/<host>/state/fettle/trace.jsonl`.

**PASS** looks like:

```text
PASS: fresh adapter_check Ruff F401 decision recorded for the exact edit
```

**FAIL** starts with `FAIL:` and names the absent, stale, malformed, host-exit,
registration, or tool evidence. A failure never creates the host JSON. Retain
the directory for diagnosis. To retry, move that host directory and JSON out of
`EVIDENCE_ROOT`; never turn a failed observation into a pass by editing files.

The operator recorded each installed host's `--help` before the run. These are
the verified non-interactive forms:

| Host | Verified command shape | If the host rejects it |
|---|---|---|
| Claude Code | `claude -p <prompt> [--model "$FETTLE_OBSERVE_CLAUDE_MODEL"] --allowedTools Write` | Check `claude --help`; keep the prompt before the list-valued `--allowedTools` option. Set `FETTLE_OBSERVE_CLAUDE_MODEL` if your default model cannot be used; otherwise no `--model` option is passed. |
| Codex CLI | `codex -a never -s workspace-write --dangerously-bypass-hook-trust exec <prompt>` | Check both `codex --help` and `codex exec --help`; keep the workspace-write sandbox and registered-hook trust flag. Do not use an unrestricted sandbox. |
| OpenCode | `opencode run --auto [--model "$FETTLE_OBSERVE_OPENCODE_MODEL"] <prompt>` | Check `opencode run --help`; set `FETTLE_OBSERVE_OPENCODE_MODEL` when the configured default lacks tool calls. Auto-approval is bounded to the disposable observation project and does not override explicit denials. |

If a fallback is needed, record the accepted replacement flags with the retained
output and do not claim PASS until the unchanged script oracle prints PASS.

## 3. Import the evidence required by policy

Tell the PR operator which commands printed PASS. After the authorized attempt
limit, the operator—not the owner—imports and commits the files required by
`fettle/host-capabilities.json` in PR #86:

```sh
fettle host-evidence import \
  --input "$EVIDENCE_ROOT" \
  --output fettle/installed-host-evidence.json
```

For R1, Codex CLI remains required. The importer also accepts valid optional
host files, including `claude-code.json` copied from a second machine, and
keeps omitted hosts `UNVERIFIED`. Missing required, malformed, failed, future,
stale, absolute/home-bearing, or unknown-host evidence fails closed and leaves
the canonical file unchanged. Raw host output and failed attempt directories
stay private and must not be committed.

## 4. Restore the previous installation

If the earlier version was a PyPI release, restore it and its registrations:

```sh
pipx install --force 'finefettle==<previous-version>'
fettle init
fettle --version
fettle doctor
```

If it came from another wheel or checkout, reinstall that exact source instead,
then run the last three commands. Keep all host sessions stopped until restore
and `fettle init` finish.

Each passing probe proves one installed-host edit on the recorded version. It
does not prove every event, tool, platform, authentication mode, unverified
host, or future version, and it authorizes no merge, tag, release, or
publication.
