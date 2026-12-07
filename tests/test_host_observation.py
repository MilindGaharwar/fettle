import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fettle.bridge import dispatcher_command
from fettle.cli import main
from fettle.host_observation import EXPECTED_SOURCE, check_observation, host_command, run_host


ROOT = Path(__file__).parent.parent


def test_host_prompts_never_follow_list_valued_options():
    prompt = "unique observation prompt"

    claude = host_command("claude-code", prompt)
    codex = host_command("codex-cli", prompt)
    opencode = host_command("opencode", prompt)

    assert claude == [
        "claude", "-p", prompt, "--model", "sonnet", "--allowedTools", "Write",
    ]
    assert codex[-1] == prompt
    assert codex[:-1] == [
        "codex", "-a", "never", "-s", "workspace-write",
        "--dangerously-bypass-hook-trust", "exec",
    ]
    assert opencode == ["opencode", "run", "--auto", prompt]
    assert claude.index(prompt) < claude.index("--allowedTools")


def _run_hook(command: str, project: Path, target: Path, state: Path) -> None:
    payload = {
        "hook_event_name": "PostToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": str(target)},
        "cwd": str(project),
        "session_id": "host-observation-test",
    }
    env = {**os.environ, "XDG_STATE_HOME": str(state)}
    result = subprocess.run(
        shlex.split(command), input=json.dumps(payload), text=True, capture_output=True,
        cwd=project, env=env, timeout=30,
    )
    assert result.returncode == 0, result.stderr


def _run_script_oracle(trace: Path, target: Path, started_at: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable, "-P", "-m", "fettle.host_observation",
            "--trace", str(trace), "--target", str(target),
            "--started-at", str(started_at),
        ],
        cwd=ROOT, text=True, capture_output=True, timeout=30,
    )


@pytest.mark.parametrize(
    "command",
    (
        f"bash {shlex.quote(str(ROOT / 'fettle' / 'run.sh'))} dispatcher.py",
        dispatcher_command(),
    ),
    ids=("clone-registration", "installed-registration"),
)
def test_registered_hook_launch_modes_satisfy_pass_oracle(tmp_path, command):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "observed_host_test.py"
    target.write_text(EXPECTED_SOURCE)
    (project / ".fettle.toml").write_text('[gates.lint]\nenabled = true\nmode = "advisory"\n')
    (project / "pyproject.toml").write_text('[project]\nname = "host-observation"\nversion = "0"\n')
    started_at = time.time() - 0.01

    _run_hook(command, project, target, tmp_path / "state")

    result = _run_script_oracle(
        tmp_path / "state" / "fettle" / "trace.jsonl", target, started_at,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("PASS:")


def test_pass_oracle_fails_when_hook_not_registered(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "observed_host_test.py"
    target.write_text(EXPECTED_SOURCE)

    passed, reason = check_observation(tmp_path / "state" / "fettle" / "trace.jsonl", target, time.time())

    assert passed is False
    assert "trace is missing" in reason


def test_pass_oracle_fails_when_host_writes_wrong_content(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "observed_host_test.py"
    target.write_text("VALUE = 1\n")

    passed, reason = check_observation(
        tmp_path / "state" / "fettle" / "trace.jsonl", target, time.time(),
    )

    assert passed is False
    assert "exact requested edit" in reason


def test_pass_oracle_fails_when_finding_absent(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "observed_host_test.py"
    target.write_text(EXPECTED_SOURCE)
    trace = tmp_path / "state" / "fettle" / "trace.jsonl"
    trace.parent.mkdir(parents=True)
    trace.write_text(json.dumps({"hook": "adapter_check", "ts": time.time(), "file": str(target), "findings": []}) + "\n")

    passed, reason = check_observation(trace, target, time.time() - 1)

    assert passed is False
    assert "finding" in reason and "absent" in reason


def test_pass_oracle_fails_when_finding_predates_run(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "observed_host_test.py"
    target.write_text(EXPECTED_SOURCE)
    trace = tmp_path / "state" / "fettle" / "trace.jsonl"
    trace.parent.mkdir(parents=True)
    trace.write_text(json.dumps({
        "hook": "adapter_check", "ts": 10.0, "file": str(target),
        "findings": [{"checker": "ruff", "code": "F401"}],
    }) + "\n")

    passed, reason = check_observation(trace, target, 11.0)

    assert passed is False
    assert "older than" in reason


def test_host_timeout_is_a_fail_and_records_no_pass(monkeypatch, tmp_path):
    class Timeout:
        returncode = 0
        stdout = "host 1\n"
        stderr = ""

    calls = 0

    def fake_run(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return Timeout()
        raise subprocess.TimeoutExpired(cmd="fake-host", timeout=1, output="partial", stderr="slow")

    monkeypatch.setattr(subprocess, "run", fake_run)
    project = tmp_path / "project"
    project.mkdir()

    passed, reason = run_host(
        "opencode", project, tmp_path / "state", "prompt", tmp_path, timeout_seconds=1,
    )

    assert passed is False
    assert "timed out" in reason
    assert (tmp_path / "host-exit-code.txt").read_text() == "timeout\n"


def test_installed_cli_observe_host_dispatches_packaged_script(monkeypatch):
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["fettle", "observe-host", "opencode"])

    with pytest.raises(SystemExit, match="0"):
        main()

    assert captured["command"][0] == "sh"
    assert captured["command"][1].endswith("fettle/observe_host.sh")
    assert captured["command"][2] == "opencode"
    assert captured["env"]["FETTLE_OBSERVE_PYTHON"] == sys.executable
