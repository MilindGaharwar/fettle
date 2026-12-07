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


def test_host_prompts_never_follow_list_valued_options(monkeypatch):
    prompt = "unique observation prompt"
    monkeypatch.delenv("FETTLE_OBSERVE_CLAUDE_MODEL", raising=False)

    claude = host_command("claude-code", prompt)
    codex = host_command("codex-cli", prompt)
    opencode = host_command("opencode", prompt)

    assert claude == ["claude", "-p", prompt, "--allowedTools", "Write"]
    assert codex[-1] == prompt
    assert codex[:-1] == [
        "codex", "-a", "never", "-s", "workspace-write",
        "--dangerously-bypass-hook-trust", "exec",
    ]
    assert opencode == ["opencode", "run", "--auto", prompt]
    assert claude.index(prompt) < claude.index("--allowedTools")


def test_claude_observation_uses_configured_model(monkeypatch):
    prompt = "unique observation prompt"
    monkeypatch.setenv("FETTLE_OBSERVE_CLAUDE_MODEL", "configured-model")

    command = host_command("claude-code", prompt)

    assert command == [
        "claude", "-p", prompt, "--model", "configured-model", "--allowedTools", "Write",
    ]
    assert command.index(prompt) < command.index("--allowedTools")


@pytest.mark.parametrize("model", ("", "   "))
def test_claude_observation_omits_empty_model(monkeypatch, model):
    prompt = "unique observation prompt"
    monkeypatch.setenv("FETTLE_OBSERVE_CLAUDE_MODEL", model)

    command = host_command("claude-code", prompt)

    assert command == ["claude", "-p", prompt, "--allowedTools", "Write"]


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


def test_pass_oracle_rejects_crlf_near_miss(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "observed_host_test.py"
    target.write_bytes(b"import os\r\nVALUE = 1\r\n")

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


def test_host_timeout_kills_process_group_and_records_no_pass(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    project = tmp_path / "project"
    output = tmp_path / "output"
    bin_dir.mkdir()
    project.mkdir()
    output.mkdir()
    fake = bin_dir / "opencode"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import subprocess, sys, time\n"
        "if '--version' in sys.argv:\n"
        "    print('fake-host 1')\n"
        "    raise SystemExit(0)\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print('partial', flush=True)\n"
        "time.sleep(60)\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    passed, reason = run_host(
        "opencode", project, tmp_path / "state", "prompt", output, timeout_seconds=1,
    )

    assert passed is False
    assert "timed out" in reason
    assert (output / "host-exit-code.txt").read_text() == "timeout\n"
    assert "partial" in (output / "host-output.txt").read_text()


@pytest.mark.parametrize("host, executable", (("claude-code", "claude"), ("opencode", "opencode")))
def test_host_process_receives_prompt_in_project_and_writes_target(
    monkeypatch, tmp_path, host, executable,
):
    bin_dir = tmp_path / "bin"
    project = tmp_path / "project"
    output = tmp_path / "output"
    bin_dir.mkdir()
    project.mkdir()
    output.mkdir()
    record = tmp_path / "record.json"
    target = project / f"observed_host_{host.replace('-', '_')}.py"
    fake = bin_dir / executable
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, pathlib, sys\n"
        "if '--version' in sys.argv:\n"
        "    print('fake-host 1')\n"
        "    raise SystemExit(0)\n"
        "pathlib.Path(os.environ['FAKE_RECORD']).write_text(json.dumps({\n"
        "    'argv': sys.argv[1:], 'cwd': os.getcwd(), 'stdin': sys.stdin.read(),\n"
        "    'env_names': sorted(os.environ),\n"
        "}))\n"
        "pathlib.Path(os.environ['FAKE_TARGET']).write_text('import os\\nVALUE = 1\\n')\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_RECORD", str(record))
    monkeypatch.setenv("FAKE_TARGET", str(target))
    monkeypatch.setenv("HOST_CREDENTIAL_TEST", "present")

    prompt = "unique observation prompt"
    assert not target.exists()
    assert not (tmp_path / "state" / "fettle" / "trace.jsonl").exists()
    passed, reason = run_host(host, project, tmp_path / "state", prompt, output)

    observed = json.loads(record.read_text())
    assert passed is True, reason
    assert observed["cwd"] == str(project)
    assert observed["stdin"] == ""
    assert prompt in observed["argv"]
    assert {"HOME", "PATH", "XDG_STATE_HOME", "HOST_CREDENTIAL_TEST"} <= set(observed["env_names"])
    assert target.read_text() == EXPECTED_SOURCE


def test_zero_exit_without_target_cannot_pass_oracle(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    project = tmp_path / "project"
    output = tmp_path / "output"
    bin_dir.mkdir()
    project.mkdir()
    output.mkdir()
    fake = bin_dir / "opencode"
    fake.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = --version ]; then echo 'fake-host 1'; fi\n"
        "exit 0\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    ran, _ = run_host("opencode", project, tmp_path / "state", "prompt", output)
    passed, reason = check_observation(
        tmp_path / "state" / "fettle" / "trace.jsonl",
        project / "observed_host_opencode.py", time.time(),
    )

    assert ran is True
    assert passed is False
    assert "missing or unreadable" in reason


def test_nonzero_exit_fails_even_if_target_exists(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    project = tmp_path / "project"
    output = tmp_path / "output"
    bin_dir.mkdir()
    project.mkdir()
    output.mkdir()
    fake = bin_dir / "opencode"
    fake.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = --version ]; then echo 'fake-host 1'; exit 0; fi\n"
        "exit 1\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    (project / "observed_host_opencode.py").write_text(EXPECTED_SOURCE)

    passed, reason = run_host("opencode", project, tmp_path / "state", "prompt", output)

    assert passed is False
    assert "host exited 1" in reason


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


def test_opencode_command_accepts_explicit_tool_capable_model(monkeypatch):
    monkeypatch.setenv("FETTLE_OBSERVE_OPENCODE_MODEL", "provider/tool-model")

    assert host_command("opencode", "edit once") == [
        "opencode", "run", "--auto", "--model", "provider/tool-model", "edit once",
    ]
