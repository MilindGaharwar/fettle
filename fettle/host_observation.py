"""Deterministic pass oracle and observation writer for owner host probes."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


EXPECTED_SOURCE = "import os\nVALUE = 1\n"
REFERENCE = "docs/uat/host-observation-runbook.md"
HOST_EXECUTABLES = {
    "claude-code": "claude",
    "codex-cli": "codex",
    "opencode": "opencode",
}


def host_command(host: str, prompt: str) -> list[str]:
    """Build one verified non-interactive host command."""
    if host == "claude-code":
        command = ["claude", "-p", prompt]
        if model := os.environ.get("FETTLE_OBSERVE_CLAUDE_MODEL", "").strip():
            command.extend(("--model", model))
        return [*command, "--allowedTools", "Write"]
    if host == "codex-cli":
        return [
            "codex", "-a", "never", "-s", "workspace-write",
            "--dangerously-bypass-hook-trust", "exec", prompt,
        ]
    command = ["opencode", "run", "--auto"]
    if model := os.environ.get("FETTLE_OBSERVE_OPENCODE_MODEL", "").strip():
        command.extend(("--model", model))
    return [*command, prompt]


def check_observation(trace: Path, target: Path, started_at: float) -> tuple[bool, str]:
    """Require the exact edit and a fresh adapter-check Ruff F401 decision."""
    try:
        if target.read_bytes() != EXPECTED_SOURCE.encode():
            return False, f"{target.name} is missing or does not contain the exact requested edit"
    except OSError:
        return False, f"{target.name} is missing or unreadable"

    try:
        lines = trace.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False, f"project trace is missing or unreadable: {trace}"

    target_resolved = target.resolve()
    stale_match = False
    for line in lines:
        try:
            entry = json.loads(line)
            entry_file = Path(str(entry.get("file", ""))).resolve()
            matches = entry.get("hook") == "adapter_check" and entry_file == target_resolved and any(
                finding.get("checker") == "ruff" and finding.get("code") == "F401"
                for finding in entry.get("findings", []) if isinstance(finding, dict)
            )
            if matches and float(entry.get("ts", 0)) >= started_at:
                return True, "fresh adapter_check Ruff F401 decision recorded for the exact edit"
            stale_match = stale_match or matches
        except (json.JSONDecodeError, OSError, TypeError, ValueError):
            continue
    if stale_match:
        return False, "matching Ruff F401 finding is older than the host run"
    return False, "fresh Ruff F401 finding for the exact edit is absent"


def write_observation(output: Path, host: str, host_version: str) -> None:
    document = {
        "schema_version": "1",
        "host": host,
        "state": "pass",
        "observed_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "host_version": host_version.strip().splitlines()[0][:512],
        "reference": REFERENCE,
    }
    output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def run_host(
    host: str, project: Path, state: Path, prompt: str, output_directory: Path,
    *, timeout_seconds: int = 600,
) -> tuple[bool, str]:
    """Run one bounded host process and retain its version, output, and status."""
    executable = HOST_EXECUTABLES[host]
    env = {**os.environ, "XDG_STATE_HOME": str(state)}
    try:
        version = subprocess.run(
            [executable, "--version"], cwd=project, text=True, capture_output=True,
            timeout=30, env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{executable} --version failed: {type(exc).__name__}"
    version_text = version.stdout or version.stderr
    (output_directory / "host-version.txt").write_text(version_text, encoding="utf-8")
    if version.returncode != 0:
        return False, f"{executable} --version exited {version.returncode}"

    try:
        process = subprocess.Popen(
            host_command(host, prompt), cwd=project, env=env, text=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as exc:
        return False, f"host could not start: {exc}"
    try:
        stdout, stderr = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = process.communicate()
        stdout = stdout or (exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""))
        stderr = stderr or (exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""))
        (output_directory / "host-output.txt").write_text(stdout, encoding="utf-8")
        (output_directory / "host-error.txt").write_text(stderr, encoding="utf-8")
        (output_directory / "host-exit-code.txt").write_text("timeout\n", encoding="utf-8")
        return False, f"host timed out after {timeout_seconds} seconds"
    (output_directory / "host-output.txt").write_text(stdout, encoding="utf-8")
    (output_directory / "host-error.txt").write_text(stderr, encoding="utf-8")
    (output_directory / "host-exit-code.txt").write_text(f"{process.returncode}\n", encoding="utf-8")
    if process.returncode:
        return False, f"host exited {process.returncode}; inspect {output_directory / 'host-error.txt'}"
    return True, "host completed"


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "run-host":
        runner = argparse.ArgumentParser()
        runner.add_argument("run-host")
        runner.add_argument("--host", choices=tuple(HOST_EXECUTABLES), required=True)
        runner.add_argument("--project", type=Path, required=True)
        runner.add_argument("--state", type=Path, required=True)
        runner.add_argument("--prompt", required=True)
        runner.add_argument("--output-directory", type=Path, required=True)
        runner.add_argument("--timeout-seconds", type=int, default=600)
        run_args = runner.parse_args()
        passed, reason = run_host(
            run_args.host, run_args.project, run_args.state, run_args.prompt,
            run_args.output_directory, timeout_seconds=run_args.timeout_seconds,
        )
        if not passed:
            print(f"FAIL: {reason}")
            return 1
        return 0
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--started-at", type=float, required=True)
    parser.add_argument("--write", type=Path)
    parser.add_argument("--host", choices=("claude-code", "codex-cli", "opencode"))
    parser.add_argument("--host-version-file", type=Path)
    args = parser.parse_args()

    passed, reason = check_observation(args.trace, args.target, args.started_at)
    if not passed:
        print(f"FAIL: {reason}")
        return 1
    if args.write:
        if not args.host or not args.host_version_file:
            parser.error("--write requires --host and --host-version-file")
        write_observation(args.write, args.host, args.host_version_file.read_text(encoding="utf-8"))
    print(f"PASS: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
