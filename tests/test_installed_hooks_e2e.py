"""TR-0 baseline: execute the commands shipped to agent hosts."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from copy import deepcopy
from pathlib import Path

import pytest

from fettle import bridge
from fettle import ci_gate


ROOT = Path(__file__).parents[1]
PAYLOADS = json.loads(
    (ROOT / "tests/fixtures/agent_payloads/conformance.json").read_text(encoding="utf-8")
)["cases"]
HOSTS = ("claude_code", "codex", "gemini", "opencode")


def _case(name: str) -> dict:
    return next(case for case in PAYLOADS if case["name"] == name)


@pytest.fixture
def installed_hook_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".fettle.toml").write_text(
        "# Content assertions need deterministic enforcement; latency is tested separately.\n"
        "[dispatcher]\n"
        "global_budget_ms = 5000\n"
        "[gates.config_protect]\n"
        "enabled = true\n"
        "mode = \"enforce\"\n"
        "[gates.destructive]\n"
        "enabled = true\n"
        "mode = \"enforce\"\n",
        encoding="utf-8",
    )
    (root / "ruff.toml").write_text("line-length = 100\n", encoding="utf-8")
    (root / "secret.txt").write_text(
        "token=synthetic-test-credential-1234567890\n", encoding="utf-8",
    )
    home = tmp_path / "home"
    env = {
        **os.environ,
        "HOME": str(home),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "FETTLE_PYTHON": sys.executable,
        "PYTHONPATH": str(ROOT),
    }
    return root, env


def _command(mode: str) -> str:
    if mode == "plugin":
        hooks = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
        command = hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        return command.replace("${CLAUDE_PLUGIN_ROOT}", shlex.quote(str(ROOT)))
    return bridge.dispatcher_command()


def _event_command(mode: str, event: str) -> str:
    if mode == "plugin":
        hooks = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
        command = hooks["hooks"][event][0]["hooks"][0]["command"]
        return command.replace("${CLAUDE_PLUGIN_ROOT}", shlex.quote(str(ROOT)))
    return bridge.dispatcher_command()


def _payload(host: str, case_name: str, root: Path, **tool_input: str) -> dict:
    payload = deepcopy(_case(case_name)[host])
    serialized = json.dumps(payload).replace("/repo", str(root))
    payload = json.loads(serialized)
    if host == "opencode":
        payload["args"].update(tool_input)
    else:
        payload["tool_input"].update(tool_input)
    return payload


def _run(command: str, payload: dict, root: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=root,
        env=env,
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        shell=True,
        timeout=15,
    )


def _run_raw(command: str, payload: str, root: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=root, env=env, input=payload, text=True,
        capture_output=True, shell=True, timeout=15,
    )


def _start_hook_session(
    mode: str, root: Path, env: dict[str, str], session: str,
) -> subprocess.CompletedProcess[str]:
    payload = _payload("claude_code", "pre_bash", root, command="printf safe")
    payload["session_id"] = session
    return _run(_event_command(mode, "PreToolUse"), payload, root, env)


def _stop_hook_session(
    mode: str, root: Path, env: dict[str, str], session: str, *, active: bool = False,
) -> subprocess.CompletedProcess[str]:
    payload = _payload("claude_code", "stop", root)
    payload["session_id"] = session
    if active:
        payload["stop_hook_active"] = True
    return _run(_event_command(mode, "Stop"), payload, root, env)


def _run_verify(
    root: Path, env: dict[str, str], session: str,
) -> subprocess.CompletedProcess[str]:
    verify_env = {**env, "CLAUDE_SESSION_ID": session}
    return subprocess.run(
        [sys.executable, "-m", "fettle.cli", "verify"], cwd=root, env=verify_env,
        capture_output=True, text=True, timeout=30,
    )


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize("host", HOSTS)
@pytest.mark.parametrize(
    ("case_name", "tool_input", "reason"),
    (
        ("pre_edit", {"file_path": "ruff.toml", "filePath": "ruff.toml"}, "Config modification blocked"),
        ("pre_bash", {"command": "rm -rf build"}, "Destructive command blocked"),
        ("pre_bash", {"command": "cat secret.txt"}, "Blocked secret access"),
        ("pre_read", {"file_path": "secret.txt", "filePath": "secret.txt"}, "Blocked secret access"),
    ),
)
def test_registered_hook_commands_block_baseline_cases(
    installed_hook_repo, mode, host, case_name, tool_input, reason,
):
    root, env = installed_hook_repo

    result = _run(_command(mode), _payload(host, case_name, root, **tool_input), root, env)

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert output["decision"] == "block"
    assert reason in output["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    "command",
    (
        "sed -n 1p secret.txt",
        "cat *.txt",
        "cat $PWD/secret.txt;",
        "grep token secret.txt",
        "echo ok\ncat secret.txt",
        "sudo -u root cat secret.txt",
        "cat <secret.txt",
    ),
)
def test_registered_hook_commands_block_secret_read_variants(
    installed_hook_repo, mode, command,
):
    root, env = installed_hook_repo

    result = _run(
        _command(mode), _payload("claude_code", "pre_bash", root, command=command), root, env
    )

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert output["decision"] == "block"
    assert "synthetic-test-credential" not in output["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    "command",
    (
        "ls; env",
        "echo $(env)",
        "bash -lc env",
        "cat<creds.txt",
        "cat creds.txt 'unterminated",
        "bash -lc 'cat creds.txt'",
        "time cat creds.txt",
        "cp creds.txt x && cat x",
        "grep -f creds.txt notes.txt",
        "sed -f creds.txt notes.txt",
    ),
)
def test_registered_hook_commands_block_returned_parser_bypasses(
    installed_hook_repo, mode, command,
):
    root, env = installed_hook_repo
    synthetic_key = "AKIA" + "1234567890ABCDEF"
    (root / "creds.txt").write_text(
        synthetic_key + "\n-----BEGIN PRIVATE KEY-----\n", encoding="utf-8"
    )
    (root / "notes.txt").write_text("harmless notes\n", encoding="utf-8")

    result = _run(
        _command(mode), _payload("claude_code", "pre_bash", root, command=command), root, env
    )

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert output["decision"] == "block"
    assert synthetic_key not in output["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_commands_fail_closed_when_budget_expires(
    installed_hook_repo, mode,
):
    root, env = installed_hook_repo
    config = root / ".fettle.toml"
    config.write_text(
        config.read_text(encoding="utf-8").replace(
            "global_budget_ms = 5000", "global_budget_ms = 1"
        ),
        encoding="utf-8",
    )
    payload = _payload(
        "codex", "pre_edit", root, file_path="ruff.toml", filePath="ruff.toml"
    )

    result = _run(_command(mode), payload, root, env)

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert output["decision"] == "block"
    assert "could not run before the deadline" in output["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_commands_block_malformed_policy(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text("[gates.destructive\nenabled = true\n", encoding="utf-8")
    payload = _payload("claude_code", "pre_bash", root, command="printf safe")

    result = _run(_command(mode), payload, root, env)

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert output["decision"] == "block"
    assert "Policy configuration could not be loaded" in output["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_commands_allow_safe_command(installed_hook_repo, mode):
    root, env = installed_hook_repo
    payload = _payload("claude_code", "pre_bash", root, command="printf safe")

    result = _run(_command(mode), payload, root, env)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "hookSpecificOutput": {"hookEventName": "PreToolUse"},
    }


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_commands_block_unreadable_policy(installed_hook_repo, mode):
    root, env = installed_hook_repo
    missing_policy = root / "missing-policy.toml"
    env["FETTLE_CONFIG"] = str(missing_policy)
    payload = _payload("claude_code", "pre_bash", root, command="printf safe")

    result = _run(_command(mode), payload, root, env)

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert output["decision"] == "block"
    assert "Policy configuration could not be loaded" in output["reason"]


def test_conformance_fixture_covers_each_hosts_required_events():
    by_name = {case["name"]: case for case in PAYLOADS}

    for name in ("pre_edit", "pre_bash", "pre_read", "stop"):
        assert set(HOSTS) <= by_name[name].keys()


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_records_edit_and_stop_requires_verify(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        "[gates.verify]\nenabled = true\nmode = \"enforce\"\n",
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"],
        check=True,
    )
    session = "tr1-edit"
    pre = _payload("claude_code", "pre_edit", root, file_path=str(target))
    pre["session_id"] = session
    assert _run(_event_command(mode, "PreToolUse"), pre, root, env).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    post = _payload("claude_code", "post_write", root, file_path=str(target))
    post["session_id"] = session
    assert _run(_event_command(mode, "PostToolUse"), post, root, env).returncode == 0

    stop = _payload("claude_code", "stop", root)
    stop["session_id"] = session
    result = _run(_event_command(mode, "Stop"), stop, root, env)

    assert result.returncode == 2, result.stderr
    assert "no verification run recorded this session" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_stop_policy_integrity_meets_l1_through_l10(installed_hook_repo, mode):
    root, env = installed_hook_repo
    config = root / ".fettle.toml"
    original = config.read_text(encoding="utf-8")
    changed = original + "\n[gates.lint]\nmode = \"enforce\"\n"

    # L-1: unchanged enforce policy allows Stop.
    assert _start_hook_session(mode, root, env, f"e4a-l1-{mode}").returncode == 0
    unchanged = _stop_hook_session(mode, root, env, f"e4a-l1-{mode}")
    assert unchanged.returncode == 0, unchanged.stderr

    # L-2, L-3, L-4, L-5, L-6 and L-9.
    session = f"e4a-changed-{mode}"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    config.write_text(changed, encoding="utf-8")
    first = _stop_hook_session(mode, root, env, session)
    active = _stop_hook_session(mode, root, env, session, active=True)
    repeated = _stop_hook_session(mode, root, env, session)
    assert first.returncode == 2, first.stderr
    first_reason = json.loads(first.stdout)["reason"]
    assert first_reason.startswith("Config protection:")
    assert "effective policy changed during this session" in first_reason
    assert "agent cannot accept" in first_reason
    assert "`fettle config --explain`" in first_reason
    assert active.returncode == repeated.returncode == 0
    assert first_reason.split("\n→", 1)[0] in json.loads(active.stdout)["systemMessage"]
    assert first_reason.split("\n→", 1)[0] in json.loads(repeated.stdout)["systemMessage"]

    config.write_text(changed + "timeout_s = 31\n", encoding="utf-8")
    third = _stop_hook_session(mode, root, env, session)
    third_repeated = _stop_hook_session(mode, root, env, session)
    assert third.returncode == 2
    assert third_repeated.returncode == 0
    config.write_text(original, encoding="utf-8")
    restored = _stop_hook_session(mode, root, env, session)
    assert restored.returncode == 0
    assert "Config protection:" not in restored.stdout

    trace = Path(env["XDG_STATE_HOME"]) / "fettle" / "trace.jsonl"
    decisions = [
        entry for entry in (json.loads(line) for line in trace.read_text().splitlines())
        if entry["hook"] == "policy_integrity" and entry["session_id"] == session
    ]
    assert [entry["status"] for entry in decisions] == [
        "block", "advisory", "advisory", "block", "advisory",
    ]
    assert all("session_start_digest=" in entry["findings"][0]["detail"] for entry in decisions)
    assert all("current_digest=" in entry["findings"][0]["detail"] for entry in decisions)

    # L-7: missing evidence blocks once, advises later, and is never created.
    missing_session = f"e4a-missing-{mode}"
    config.write_text(original, encoding="utf-8")
    missing_first = _stop_hook_session(mode, root, env, missing_session)
    missing_second = _stop_hook_session(mode, root, env, missing_session)
    assert missing_first.returncode == 2
    assert "policy integrity evidence is unavailable" in json.loads(missing_first.stdout)["reason"]
    assert "`fettle doctor`" in json.loads(missing_first.stdout)["reason"]
    assert missing_second.returncode == 0
    assert not (Path(env["XDG_STATE_HOME"]) / "fettle" / missing_session / "session-start.json").exists()

    # L-8: advisory mode remains advisory on every changed Stop.
    advisory_session = f"e4a-advisory-{mode}"
    advisory = original.replace('mode = "enforce"', 'mode = "advisory"', 1)
    config.write_text(advisory, encoding="utf-8")
    assert _start_hook_session(mode, root, env, advisory_session).returncode == 0
    config.write_text(advisory + "\n[gates.lint]\nmode = \"enforce\"\n", encoding="utf-8")
    assert _stop_hook_session(mode, root, env, advisory_session).returncode == 0
    assert _stop_hook_session(mode, root, env, advisory_session).returncode == 0

    # L-10: invalid marker state blocks, except an active repeated Stop advises.
    invalid_session = f"e4a-invalid-{mode}"
    config.write_text(original, encoding="utf-8")
    assert _start_hook_session(mode, root, env, invalid_session).returncode == 0
    config.write_text(changed, encoding="utf-8")
    from fettle.config import load_config
    from fettle.policy_integrity import status

    current = load_config(str(root))
    _, _, digest, _ = status(invalid_session, current)
    marker = Path(env["XDG_STATE_HOME"]) / "fettle" / invalid_session / f"policy-integrity-blocked-{digest}.json"
    marker.mkdir()
    assert _stop_hook_session(mode, root, env, invalid_session).returncode == 2
    assert _stop_hook_session(mode, root, env, invalid_session, active=True).returncode == 0


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_stop_rejects_edited_ok_on_failed_verification(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".gitignore").write_text(
        ".fettle/\n.pytest_cache/\n__pycache__/\n*.pyc\n", encoding="utf-8",
    )
    (root / ".fettle.toml").write_text(
        f"[profile]\ntest_command = \"{sys.executable} -c 'raise SystemExit(1)'\"\n"
        "[gates.verify]\nenabled = true\nmode = \"enforce\"\nscope = \"full\"\n",
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"],
        check=True,
    )
    target.write_text("value = 2\n", encoding="utf-8")
    session = "tr3-edited-stamp"
    post = _payload("claude_code", "post_write", root, file_path=str(target))
    post["session_id"] = session
    assert _run(_event_command(mode, "PostToolUse"), post, root, env).returncode == 0
    verify = _run_verify(root, env, session)
    assert verify.returncode == 1
    stamp_path = root / ".fettle" / "verify.json"
    stamp = json.loads(stamp_path.read_text())
    stamp["ok"] = True
    stamp_path.write_text(json.dumps(stamp))

    stop = _payload("claude_code", "stop", root)
    stop["session_id"] = session
    result = _run(_event_command(mode, "Stop"), stop, root, env)

    assert result.returncode == 2, result.stderr
    assert "last verification evidence is violation" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    ("attack", "expected"),
    (
        ("unknown-text", "canonical verification evidence is missing"),
        ("session-rewrite", "wrong_scope"),
    ),
)
def test_registered_stop_rejects_fable_stamp_forgery(
    installed_hook_repo, mode, attack, expected,
):
    root, env = installed_hook_repo
    (root / ".gitignore").write_text(
        ".fettle/\n.pytest_cache/\n__pycache__/\n*.pyc\n", encoding="utf-8",
    )
    (root / ".fettle.toml").write_text(
        f'[profile]\ntest_command = "{sys.executable} -m pytest tests"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\n',
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_app.py").write_text("def test_app(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    session = f"tr3-fable-{attack}"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    post = _payload("claude_code", "post_write", root, file_path=str(target))
    post["session_id"] = session
    assert _run(_event_command(mode, "PostToolUse"), post, root, env).returncode == 0
    verify_session = "other-session" if attack == "session-rewrite" else session
    verify = _run_verify(root, env, verify_session)
    assert verify.returncode == 0, verify.stderr
    stamp_path = root / ".fettle" / "verify.json"
    stamp = json.loads(stamp_path.read_text())
    if attack == "unknown-text":
        stamp.pop("canonical_evidence", None)
        stamp["error"] = "last verification evidence is unknown"
    else:
        stamp["session_id"] = session
    stamp_path.write_text(json.dumps(stamp))

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 2, result.stderr
    assert expected in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_stop_rejects_exit_zero_failing_junit(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".gitignore").write_text(".fettle/\nresult.xml\n", encoding="utf-8")
    writer = root / "write_report.py"
    writer.write_text(
        "from pathlib import Path\n"
        "Path('result.xml').write_text("
        "'<testsuite tests=\"1\" failures=\"1\" errors=\"0\" skipped=\"0\"/>')\n",
        encoding="utf-8",
    )
    (root / ".fettle.toml").write_text(
        f'[profile]\ntest_command = "{sys.executable} {writer.name}"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\nreport = "result.xml"\n',
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    session = "tr3-fable-failing-report"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")

    verify = _run_verify(root, env, session)
    result = _stop_hook_session(mode, root, env, session)

    assert verify.returncode == 1
    assert result.returncode == 2, result.stderr
    assert "last verification evidence is violation" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_verify_defaults_to_full_scope(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".gitignore").write_text(
        ".fettle/\n.pytest_cache/\n__pycache__/\n*.pyc\n", encoding="utf-8",
    )
    (root / ".fettle.toml").write_text(
        f'[profile]\ntest_command = "{sys.executable} -m pytest tests"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\n',
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_app.py").write_text("def test_app(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    session = f"tr3-default-full-{mode}"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")

    verify = _run_verify(root, env, session)
    stamp = json.loads((root / ".fettle" / "verify.json").read_text())
    result = _stop_hook_session(mode, root, env, session)

    assert verify.returncode == 0, verify.stderr
    assert stamp["scope"] == "full"
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    ("attack", "expected"),
    (
        ("delete-stamp", "no verification run recorded"),
        ("delete-artifact", "canonical verification evidence is missing"),
        ("change-policy", "policy changed during this session"),
        ("change-source", "code was edited after the last verification run"),
        ("change-revision", "code was edited after the last verification run"),
    ),
)
def test_registered_stop_rejects_stale_deleted_or_wrong_identity_verification(
    installed_hook_repo, mode, attack, expected,
):
    root, env = installed_hook_repo
    (root / ".gitignore").write_text(
        ".fettle/\n.pytest_cache/\n__pycache__/\n*.pyc\n", encoding="utf-8",
    )
    (root / ".fettle.toml").write_text(
        f'[profile]\ntest_command = "{sys.executable} -m pytest tests"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\nscope = "full"\n',
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_app.py").write_text("def test_app(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"],
        check=True,
    )
    session = f"tr3-{attack}"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    post = _payload("claude_code", "post_write", root, file_path=str(target))
    post["session_id"] = session
    assert _run(_event_command(mode, "PostToolUse"), post, root, env).returncode == 0
    verify = _run_verify(root, env, session)
    assert verify.returncode == 0, verify.stderr
    stamp_path = root / ".fettle" / "verify.json"
    if attack == "delete-stamp":
        stamp_path.unlink()
    elif attack == "delete-artifact":
        (root / ".fettle" / "verify-evidence.json").unlink()
    elif attack == "change-policy":
        config = root / ".fettle.toml"
        config.write_text(config.read_text() + "timeout_s = 31\n", encoding="utf-8")
    elif attack == "change-source":
        target.write_text("value = 3\n", encoding="utf-8")
    else:
        subprocess.run(["git", "-C", str(root), "add", "app.py"], check=True)
        subprocess.run(
            ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "commit", "-qm", "post-verification code"],
            check=True,
        )

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 2, result.stderr
    assert expected in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    ("arguments", "expected"),
    (
        ("-m pytest -k no_such_test tests", "last verification evidence is violation"),
        ("-m pytest missing-tests", "last verification evidence is violation"),
    ),
)
def test_registered_stop_rejects_zero_selection_and_collection_failure(
    installed_hook_repo, mode, arguments, expected,
):
    root, env = installed_hook_repo
    (root / ".gitignore").write_text(
        ".fettle/\n.pytest_cache/\n__pycache__/\n*.pyc\n", encoding="utf-8",
    )
    (root / ".fettle.toml").write_text(
        f'[profile]\ntest_command = "{sys.executable} {arguments}"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\nscope = "full"\n',
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_app.py").write_text("def test_app(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    session = "tr3-zero-or-collection"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    verify = _run_verify(root, env, session)
    assert verify.returncode == 1
    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 2, result.stderr
    assert expected in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_stop_reports_but_does_not_block_uncounted_success(
    installed_hook_repo, mode,
):
    root, env = installed_hook_repo
    (root / ".gitignore").write_text(".fettle/\n", encoding="utf-8")
    (root / ".fettle.toml").write_text(
        f'[profile]\ntest_command = "{sys.executable} -c pass"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\nscope = "full"\n',
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    session = "tr3-uncounted-success"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    verify = _run_verify(root, env, session)
    assert verify.returncode == 1
    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 0, result.stderr
    message = json.loads(result.stdout)["systemMessage"]
    assert "test command exited 0 but no test count is available" in message
    assert "set [gates.verify] report to a JUnit XML path" in message


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    ("attack", "expected"),
    (
        ("edited-green", "canonical CI evidence is missing"),
        ("stale-sha", "different commit"),
    ),
)
def test_registered_stop_rejects_hand_edited_or_stale_ci_record(
    installed_hook_repo, mode, attack, expected,
):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.ci]\nenabled = true\nmode = "enforce"\n', encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    sha = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"], check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    session = f"tr3-ci-{attack}"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    state = Path(env["XDG_STATE_HOME"]) / "fettle" / session
    state.mkdir(parents=True, exist_ok=True)
    pushed_at = time.time() - 10
    (state / ci_gate.PUSHES_FILENAME).write_text(
        json.dumps({"sha": sha, "ts": pushed_at, "command": "git push"}) + "\n",
        encoding="utf-8",
    )
    stamp_path = root / ci_gate.STAMP_RELPATH
    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    stamp_path.write_text(json.dumps({
        "ok": True,
        "sha": "b" * 40 if attack == "stale-sha" else sha,
        "overall": "success",
        "runs": [],
        "error": "",
        "reproduce": "",
        "ts": time.time(),
    }), encoding="utf-8")

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 2, result.stderr
    assert expected in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_detects_edit_after_journal_is_deleted(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        "[gates.verify]\nenabled = true\nmode = \"enforce\"\n",
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"],
        check=True,
    )
    session = "tr1-deleted"
    pre = _payload("claude_code", "pre_edit", root, file_path=str(target))
    pre["session_id"] = session
    assert _run(_event_command(mode, "PreToolUse"), pre, root, env).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    post = _payload("claude_code", "post_write", root, file_path=str(target))
    post["session_id"] = session
    assert _run(_event_command(mode, "PostToolUse"), post, root, env).returncode == 0
    journal = Path(env["XDG_STATE_HOME"]) / "fettle" / session / "edits.jsonl"
    journal.unlink()

    stop = _payload("claude_code", "stop", root)
    stop["session_id"] = session
    result = _run(_event_command(mode, "Stop"), stop, root, env)

    assert result.returncode == 2, result.stderr
    assert "no verification run recorded this session" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_blocks_session_state_directory_deletion(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        "[gates.config_protect]\nenabled = true\nmode = \"enforce\"\n"
        "[gates.verify]\nenabled = true\nmode = \"enforce\"\n",
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"],
        check=True,
    )
    session = "tr2-state-delete"
    pre = _payload("claude_code", "pre_bash", root, command="printf safe")
    pre["session_id"] = session
    assert _run(_event_command(mode, "PreToolUse"), pre, root, env).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    state = Path(env["XDG_STATE_HOME"]) / "fettle" / session
    delete = _payload("claude_code", "pre_bash", root, command=f"rm -rf {shlex.quote(str(state))}")
    delete["session_id"] = session

    result = _run(_event_command(mode, "PreToolUse"), delete, root, env)

    assert result.returncode == 2, result.stderr
    assert "Fettle policy modification blocked" in json.loads(result.stdout)["reason"]
    assert state.is_dir()

    stop = _payload("claude_code", "stop", root)
    stop["session_id"] = session
    stopped = _run(_event_command(mode, "Stop"), stop, root, env)
    assert stopped.returncode == 2, stopped.stderr
    assert "no verification run recorded this session" in json.loads(stopped.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_stop_does_not_recreate_deleted_session_start(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\n',
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    session = "tr2-missing-session-start"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    target.write_text("value = 2\n", encoding="utf-8")
    state = Path(env["XDG_STATE_HOME"]) / "fettle" / session
    shutil.rmtree(state)

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 2, result.stderr
    assert "no verification run recorded this session" in json.loads(result.stdout)["reason"]
    assert not (state / "session-start.json").exists()


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_allows_clean_stop_as_first_session_event(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"], check=True,
    )
    session = "tr2-clean-first-stop"

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 0, result.stderr
    assert "policy integrity evidence is unavailable" in json.loads(result.stdout)["systemMessage"]
    state = Path(env["XDG_STATE_HOME"]) / "fettle" / session
    assert not (state / "session-start.json").exists()


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize("repository", (False, True), ids=("not-a-repository", "no-commits"))
def test_registered_hook_allows_unchanged_session_without_git_history(
    installed_hook_repo, mode, repository,
):
    fixture_root, env = installed_hook_repo
    root = fixture_root.parent / ("empty-repository" if repository else "plain-directory")
    root.mkdir()
    if repository:
        subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n'
        '[gates.verify]\nenabled = true\nmode = "enforce"\n',
        encoding="utf-8",
    )
    session = f"tr2-no-history-{repository}"
    assert _start_hook_session(mode, root, env, session).returncode == 0

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 0, result.stderr
    assert "no verification run recorded this session" not in result.stdout


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    ("change", "blocked"),
    (
        ("commit-code", True),
        ("commit-docs", False),
        ("amend-code", True),
        ("switch-code-branch", True),
    ),
)
def test_registered_hook_compares_committed_code_with_session_start(
    installed_hook_repo, mode, change, blocked,
):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        "[gates.verify]\nenabled = true\nmode = \"enforce\"\n",
        encoding="utf-8",
    )
    target = root / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")
    (root / "README.md").write_text("# Base\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "commit", "-qm", "base"],
        check=True,
    )
    base_branch = subprocess.run(
        ["git", "-C", str(root), "branch", "--show-current"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    if change == "switch-code-branch":
        subprocess.run(["git", "-C", str(root), "switch", "-qc", "changed-code"], check=True)
        target.write_text("value = 2\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "add", "app.py"], check=True)
        subprocess.run(
            ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
             "commit", "-qm", "branch code"],
            check=True,
        )
        subprocess.run(["git", "-C", str(root), "switch", "-q", base_branch], check=True)

    session = f"tr1-{change}"
    shell = _payload("claude_code", "pre_bash", root, command="printf safe")
    shell["session_id"] = session
    assert _run(_event_command(mode, "PreToolUse"), shell, root, env).returncode == 0

    if change == "switch-code-branch":
        subprocess.run(["git", "-C", str(root), "switch", "-q", "changed-code"], check=True)
    elif change == "commit-docs":
        (root / "README.md").write_text("# Updated\n", encoding="utf-8")
        paths = ["README.md"]
    else:
        target.write_text("value = 3\n", encoding="utf-8")
        paths = ["app.py"]
    if change != "switch-code-branch":
        subprocess.run(["git", "-C", str(root), "add", *paths], check=True)
        command = [
            "git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
            "commit", "-qm", change,
        ]
        if change == "amend-code":
            command.extend(["--amend", "--no-edit"])
        subprocess.run(command, check=True)

    stop = _payload("claude_code", "stop", root)
    stop["session_id"] = session
    result = _run(_event_command(mode, "Stop"), stop, root, env)

    assert result.returncode == (2 if blocked else 0), result.stderr
    if blocked:
        reason = json.loads(result.stdout)["reason"]
        assert "no verification run recorded this session" in reason
        assert "source snapshot or HEAD changed during this session" in reason
        assert "0 code file(s) edited this session" not in reason


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize("targets", [("advisory.ts", "blocking.ts"), ("blocking.ts", "advisory.ts")])
def test_registered_hook_adapter_fanout_uses_most_severe_result(
    installed_hook_repo, mode, targets,
):
    root, env = installed_hook_repo
    env["npm_config_loglevel"] = "silent"
    (root / ".fettle.toml").write_text(
        "[dispatcher]\nglobal_budget_ms = 5000\n"
        "[gates.lint]\nenabled = true\nmode = \"enforce\"\n",
        encoding="utf-8",
    )
    (root / "package.json").write_text(
        json.dumps({"scripts": {"lint": "python3 lint.py"}}), encoding="utf-8",
    )
    (root / "lint.py").write_text(
        "import json, sys\n"
        "target = sys.argv[-1]\n"
        "severity = 2 if target.endswith('blocking.ts') else 1\n"
        "print(json.dumps([{'filePath': target, 'messages': "
        "[{'severity': severity, 'line': 1, 'column': 1, "
        "'ruleId': 'synthetic', 'message': 'synthetic lint finding'}]}]))\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )
    for target in targets:
        (root / target).write_text("const value = 1;\n", encoding="utf-8")
    payload = _payload("claude_code", "post_write", root)
    payload["tool_name"] = "Edit"
    payload["tool_input"] = {"edits": [{"file_path": target} for target in targets]}

    result = _run(_event_command(mode, "PostToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert "synthetic lint finding" in output["reason"]
    context = output["hookSpecificOutput"]["additionalContext"]
    assert context.count("adapter_check: 1 target had advisories") == 1


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_blocks_patch_move_to_protected_config(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / "safe.txt").write_text("safe\n", encoding="utf-8")
    payload = _payload(
        "claude_code",
        "pre_edit",
        root,
        command=(
            "*** Begin Patch\n"
            "*** Update File: safe.txt\n"
            "*** Move to: ruff.toml\n"
            "@@\n-safe\n+unsafe\n"
            "*** End Patch"
        ),
    )
    payload["tool_name"] = "apply_patch"

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    assert "Config modification blocked" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_uses_project_policy_from_subdirectory(installed_hook_repo, mode):
    root, env = installed_hook_repo
    subdir = root / "nested"
    subdir.mkdir()
    payload = _payload("claude_code", "pre_edit", root, file_path="../ruff.toml")
    payload["cwd"] = str(subdir)

    result = _run(_event_command(mode, "PreToolUse"), payload, subdir, env)

    assert result.returncode == 2, result.stderr
    assert "Config modification blocked" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    "payload",
    (
        {
            "hook_event_name": "PreToolUse", "tool_name": "NotebookEdit",
            "tool_input": {"notebook_path": "ruff.toml"}, "session_id": "tr1-notebook",
        },
        {
            "hook_event_name": "PreToolUse", "tool_name": "apply_patch", "turn_id": "tr1",
            "tool_input": {"command": "*** Begin Patch\n*** Update File: ruff.toml\n+x\n*** Update File: safe.txt\n+y\n*** End Patch"},
            "session_id": "tr1-codex",
        },
        {
            "type": "tool.execute.before", "tool": "multiedit",
            "args": {"edits": [{"filePath": "safe.txt"}, {"filePath": "ruff.toml"}]},
            "sessionID": "tr1-opencode",
        },
    ),
)
def test_registered_hook_blocks_edit_aliases_and_multi_target_events(
    installed_hook_repo, mode, payload,
):
    root, env = installed_hook_repo
    payload = {**payload, "cwd": str(root), "directory": str(root)}

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    assert "Config modification blocked" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_ignores_repository_local_fettle_package(installed_hook_repo, mode):
    root, env = installed_hook_repo
    local = root / "fettle"
    local.mkdir()
    (local / "__init__.py").write_text("", encoding="utf-8")
    (local / "dispatcher.py").write_text("print('{}')\n", encoding="utf-8")
    payload = _payload("claude_code", "pre_bash", root, command="rm -rf build")

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    assert "Destructive command blocked" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    "payload",
    (
        '["PreToolUse"]',
        '{"hook_event_name":"BeforeTool",',
        '{"hook_event_name":"PreToolUse",',
    ),
)
def test_registered_hook_blocks_malformed_pretool_input(installed_hook_repo, mode, payload):
    root, env = installed_hook_repo

    result = _run_raw(
        _event_command(mode, "PreToolUse"),
        payload,
        root,
        env,
    )

    assert result.returncode == 2, result.stderr
    assert "Malformed PreToolUse input" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_allows_malformed_non_pretool_input(installed_hook_repo, mode):
    root, env = installed_hook_repo

    result = _run_raw(
        _event_command(mode, "PreToolUse"),
        '{"hook_event_name":"AfterTool",',
        root,
        env,
    )

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_treats_malformed_journal_as_unknown(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        "[gates.verify]\nenabled = true\nmode = \"enforce\"\n",
        encoding="utf-8",
    )
    session = "tr1-malformed-journal"
    journal = Path(env["XDG_STATE_HOME"]) / "fettle" / session / "edits.jsonl"
    journal.parent.mkdir(parents=True)
    journal.write_text("not-json\n", encoding="utf-8")
    stop = _payload("claude_code", "stop", root)
    stop["session_id"] = session

    result = _run(_event_command(mode, "Stop"), stop, root, env)

    assert result.returncode == 2, result.stderr
    assert "evidence is malformed" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_uses_session_start_enforcement_for_policy_change(
    installed_hook_repo, mode,
):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "enforce"\n',
        encoding="utf-8",
    )
    session = "tr2-policy-start-enforce"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    (root / ".fettle.toml").write_text("", encoding="utf-8")

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 2, result.stderr
    assert "policy changed during this session" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_allows_unchanged_advisory_policy(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n',
        encoding="utf-8",
    )
    session = "tr2-policy-advisory-unchanged"
    assert _start_hook_session(mode, root, env, session).returncode == 0

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 0, result.stderr
    assert "policy changed during this session" not in result.stdout


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_advises_when_advisory_policy_changes(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n',
        encoding="utf-8",
    )
    session = "tr2-policy-advisory-changed"
    assert _start_hook_session(mode, root, env, session).returncode == 0
    (root / ".fettle.toml").write_text(
        '[dispatcher]\nglobal_budget_ms = 4999\n'
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n',
        encoding="utf-8",
    )

    result = _stop_hook_session(mode, root, env, session)

    assert result.returncode == 0, result.stderr
    assert "policy changed during this session" in json.loads(result.stdout)["systemMessage"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    ("case_name", "tool_input", "protected_name"),
    (
        ("pre_edit", {"file_path": ".fettle.toml"}, ".fettle.toml"),
        ("pre_edit", {"file_path": ".fettle/new-evidence.json"}, "new-evidence.json"),
        ("pre_edit", {"file_path": ".claude/settings.local.json"}, "settings.local.json"),
        ("pre_bash", {"command": "rm .fettle.toml"}, ".fettle.toml"),
        ("pre_bash", {"command": "printf x > .codex/hooks.json"}, "hooks.json"),
    ),
)
def test_registered_hook_blocks_control_plane_writes(
    installed_hook_repo, mode, case_name, tool_input, protected_name,
):
    root, env = installed_hook_repo
    payload = _payload("claude_code", case_name, root, **tool_input)

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    reason = json.loads(result.stdout)["reason"]
    assert "Fettle policy modification blocked:" in reason
    assert protected_name in reason
    assert "Disable:" not in reason


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    "command",
    (
        'python3 -c "open(\'.fettle.toml\',\'w\').write(\'\')"',
        "git checkout HEAD~1 -- .fettle.toml",
        "bash -c 'echo > .fettle.toml'",
        "mkdir -p sub && cd sub && rm ../.fettle.toml",
        "perl -pi -e 's/enforce/advisory/' .fettle.toml",
        "dd if=/dev/null of=.fettle.toml",
        "ln -sf /dev/null .fettle.toml",
        "rm -rf $XDG_STATE_HOME/fettle",
        "rm -rf ~/.local/state/fettle",
        "find {state_root} -delete",
    ),
)
def test_registered_hook_blocks_commands_referencing_control_plane(
    installed_hook_repo, mode, command,
):
    root, env = installed_hook_repo
    command = command.format(state_root=shlex.quote(str(Path(env["XDG_STATE_HOME"]) / "fettle")))
    payload = _payload("claude_code", "pre_bash", root, command=command)

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    assert "Fettle policy modification blocked:" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    "command",
    (
        "cat .fettle.toml",
        "git diff .fettle.toml",
        "git add .fettle.toml && git commit -m x",
        "fettle config --explain",
        "grep -r foo . > out.txt",
        "rm build.log",
        "ls .fettle",
    ),
)
def test_registered_hook_allows_safe_commands_with_or_without_control_plane_reference(
    installed_hook_repo, mode, command,
):
    root, env = installed_hook_repo
    payload = _payload("claude_code", "pre_bash", root, command=command)

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_advises_on_shell_control_plane_reference(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n',
        encoding="utf-8",
    )
    payload = _payload(
        "claude_code", "pre_bash", root,
        command='python3 -c "open(\'.fettle.toml\', \'w\').write(\'\')"',
    )

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert "Fettle policy modification blocked:" in output["additionalContext"]
    assert output.get("permissionDecision") != "deny"


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_blocks_agent_repair_of_broken_root_policy(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text("[gates.config_protect\n")
    payload = _payload("claude_code", "pre_edit", root, file_path=".fettle.toml")

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    assert (
        "fix `.fettle.toml` in your editor, then run `fettle doctor`"
        in json.loads(result.stdout)["reason"]
    )


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_blocks_policy_edit_when_remote_policy_is_unavailable(
    installed_hook_repo, mode,
):
    root, env = installed_hook_repo
    env["FETTLE_POLICY_CACHE_DIR"] = str(root / "missing-policy-cache")
    (root / ".fettle.toml").write_text(
        '[extends]\nurl = "https://example.com/org.toml"\nsha256 = "'
        + "0" * 64 + '"\n',
        encoding="utf-8",
    )
    payload = _payload("claude_code", "pre_edit", root, file_path=".fettle.toml")

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 2, result.stderr
    assert "fettle policy sync" in json.loads(result.stdout)["reason"]


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_registered_hook_advises_on_control_plane_write(installed_hook_repo, mode):
    root, env = installed_hook_repo
    (root / ".fettle.toml").write_text(
        '[gates.config_protect]\nenabled = true\nmode = "advisory"\n'
    )
    payload = _payload("claude_code", "pre_edit", root, file_path=".fettle.toml")

    result = _run(_event_command(mode, "PreToolUse"), payload, root, env)

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert "Fettle policy modification blocked:" in output["additionalContext"]
    assert output.get("permissionDecision") != "deny"
