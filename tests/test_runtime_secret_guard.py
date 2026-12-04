"""Runtime secret boundary: deny disclosure without echoing credential values."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from fettle.dispatcher_types import Decision, HookContext, HookInput
from fettle.runtime_secret_guard import find_secret_locations, redact_secrets, run_check


SYNTHETIC_GITHUB_TOKEN = "ghp_1234567890abcdefghijklmnopqrstuvwxyz"
ROOT = Path(__file__).parents[1]
DIFFERENTIAL_FIXTURE = ROOT / "tests/fixtures/runtime_secret_guard_main_0297bf9.json"


def _ctx(tmp_path: Path, tool: str, tool_input: dict) -> HookContext:
    return HookContext(
        input=HookInput(
            hook_event_name="PreToolUse",
            tool_name=tool,
            tool_input=tool_input,
            cwd=tmp_path,
            session_id="runtime-secret-test",
            raw={},
        ),
        config={},
        plugin_root=tmp_path,
        hook_start_monotonic=0.0,
        global_deadline_monotonic=9999.0,
    )


def _write_differential_files(tmp_path: Path) -> None:
    synthetic_secret = "AKIA" + "1234567890ABCDEF\n-----BEGIN PRIVATE KEY-----\n"
    (tmp_path / "creds.txt").write_text(
        synthetic_secret, encoding="utf-8"
    )
    (tmp_path / ".env").write_text(
        synthetic_secret, encoding="utf-8"
    )
    (tmp_path / "notes.txt").write_text("harmless notes\n", encoding="utf-8")


def test_main_decision_corpus_preserves_blocks_except_false_block_allowlist(tmp_path):
    fixture = json.loads(DIFFERENTIAL_FIXTURE.read_text(encoding="utf-8"))
    assert fixture["baseline_commit"] == "0297bf9d524e55707cce4e17e8bcaca981b67b61"
    commands = [command for group in fixture["cases"] for command in group["commands"]]
    assert len(commands) >= 120
    assert len(commands) == len(set(commands))
    _write_differential_files(tmp_path)
    allowlist = set(fixture["false_block_allowlist"])

    for group in fixture["cases"]:
        for command in group["commands"]:
            result = run_check(_ctx(tmp_path, "Bash", {"command": command}))
            if command in allowlist:
                assert result.decision is Decision.ALLOW, command
            elif group["decision"] == "block":
                assert result.decision is Decision.BLOCK, command


@pytest.mark.parametrize(
    ("label", "command"),
    [
        ("S-1", "ls; env"),
        ("S-1", "ls && printenv"),
        ("S-1", "true || env"),
        ("S-1", "env|sort"),
        ("S-1", "env > out.txt"),
        ("S-1", "env>out.txt"),
        ("S-1", "env;"),
        ("S-1", "(env)"),
        ("S-1", "echo $(env)"),
        ("S-1", "echo `printenv`"),
        ("S-1", "command env"),
        ("S-1", "exec env"),
        ("S-1", "time env"),
        ("S-1", "nohup printenv &"),
        ("S-1", "ls | xargs env"),
        ("S-1", "bash -lc env"),
        ("S-1", "cd . && env | grep KEY"),
        ("S-1", "ls\nenv"),
        ("S-2", "cat<creds.txt"),
        ("S-2", "cat creds.txt $'it\\'s'"),
        ("S-2", "cat creds.txt 'unterminated"),
        ("S-2", "bash -lc 'cat creds.txt'"),
        ("S-3", "time cat creds.txt"),
        ("S-3", "nohup cat creds.txt"),
        ("S-3", "exec cat creds.txt"),
        ("S-3", "cp creds.txt x && cat x"),
    ],
)
def test_reviewer_returned_commands_are_blocked(label, command, tmp_path):
    del label
    _write_differential_files(tmp_path)

    result = run_check(_ctx(tmp_path, "Bash", {"command": command}))

    assert result.decision is Decision.BLOCK, command


@pytest.mark.parametrize(
    "command",
    json.loads(DIFFERENTIAL_FIXTURE.read_text(encoding="utf-8"))["false_block_allowlist"],
)
def test_reviewer_false_block_commands_are_allowed(command, tmp_path):
    _write_differential_files(tmp_path)

    result = run_check(_ctx(tmp_path, "Bash", {"command": command}))

    assert result.decision is Decision.ALLOW, command


@pytest.mark.parametrize(
    "command",
    [
        'echo "$(cat creds.txt)"',
        'echo "$(env)"',
        'echo "`env`"',
        "if false; then :; elif cat creds.txt; then :; fi",
        "bash -c -- 'cat creds.txt'",
        "cat 2>&1 creds.txt",
        "grep -Ff creds.txt notes.txt",
        "grep -e. creds.txt",
        "grep --regexp=. creds.txt",
        "sed --expression=p creds.txt",
        "bash --rcfile /dev/null -c 'cat creds.txt'",
        "cat <>creds.txt",
        "exec 3<creds.txt",
    ],
)
def test_fable_in_contract_commands_are_blocked(command, tmp_path):
    _write_differential_files(tmp_path)

    result = run_check(_ctx(tmp_path, "Bash", {"command": command}))

    assert result.decision is Decision.BLOCK, command


@pytest.mark.parametrize(
    "command",
    [
        "command -v env",
        "env --version",
        "names=(env printenv)",
        "curl https://example.test/{env}/status",
        "grep -A 2 creds.txt notes.txt",
    ],
)
def test_fable_in_contract_false_blocks_are_allowed(command, tmp_path):
    _write_differential_files(tmp_path)

    result = run_check(_ctx(tmp_path, "Bash", {"command": command}))

    assert result.decision is Decision.ALLOW, command


@pytest.mark.parametrize(
    "content",
    [
        f'let config = ["token": "{SYNTHETIC_GITHUB_TOKEN}"]\n',
        f'{{"token": "{SYNTHETIC_GITHUB_TOKEN}"}}\n',
        f'token: "{SYNTHETIC_GITHUB_TOKEN}"\n',
        f"TOKEN={SYNTHETIC_GITHUB_TOKEN}\n",
        f"RuntimeError: request failed with token={SYNTHETIC_GITHUB_TOKEN}\n",
        "token: Z2hwXzEyMzQ1Njc4OTBhYmNkZWZnaGlqa2xtbm9wcXJzdHV2d3h5eg==\n",
    ],
)
def test_detects_adversarial_formats_without_returning_values(content):
    findings = find_secret_locations(content, "fixture.txt")

    assert findings
    assert findings[0].source == "fixture.txt"
    assert findings[0].line == 1
    assert SYNTHETIC_GITHUB_TOKEN not in repr(findings)


def test_redacts_every_detected_value():
    text = f"before {SYNTHETIC_GITHUB_TOKEN} after"

    redacted = redact_secrets(text)

    assert SYNTHETIC_GITHUB_TOKEN not in redacted
    assert "***REDACTED***" in redacted


def test_read_with_secret_is_blocked_before_execution(tmp_path):
    target = tmp_path / "config.json"
    target.write_text(f'{{"token": "{SYNTHETIC_GITHUB_TOKEN}"}}\n')

    result = run_check(_ctx(tmp_path, "Read", {"file_path": str(target)}))

    assert result.decision is Decision.BLOCK
    assert str(target) in result.message
    assert "GitHub PAT" in result.message
    assert SYNTHETIC_GITHUB_TOKEN not in result.message


def test_clean_read_is_allowed(tmp_path):
    target = tmp_path / "README.md"
    target.write_text("public documentation\n")

    assert run_check(_ctx(tmp_path, "Read", {"file_path": str(target)})).decision is Decision.ALLOW


def test_missing_read_target_is_allowed(tmp_path):
    result = run_check(_ctx(tmp_path, "Read", {"file_path": "missing.txt"}))

    assert result.decision is Decision.ALLOW


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'document env handling'",
        "/usr/bin/env python3 -V",
        "env MODE=test python3 -V",
        "cat <<'EOF'\nan unbalanced apostrophe: '\nEOF",
    ],
)
def test_ordinary_commands_containing_env_or_unbalanced_quotes_are_allowed(command, tmp_path):
    result = run_check(_ctx(tmp_path, "Bash", {"command": command}))

    assert result.decision is Decision.ALLOW


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
@pytest.mark.parametrize(
    ("tool", "tool_input"),
    [
        ("Bash", {"command": "git commit -m 'document env handling'"}),
        ("Bash", {"command": "/usr/bin/env python3 -V"}),
        ("Bash", {"command": "cat <<'EOF'\nan unbalanced apostrophe: '\nEOF"}),
        ("Read", {"file_path": "missing.txt"}),
    ],
)
def test_shipped_hook_commands_allow_ordinary_safe_work(mode, tool, tool_input, tmp_path):
    (tmp_path / ".git").mkdir()
    command = (
        f"bash {shlex.quote(str(ROOT / 'fettle/run.sh'))} dispatcher.py"
        if mode == "plugin"
        else f"{shlex.quote(sys.executable)} -m fettle.dispatcher"
    )
    payload = {
        "hook_event_name": "PreToolUse", "tool_name": tool,
        "tool_input": tool_input, "cwd": str(tmp_path), "session_id": "tr4-installed",
    }
    result = subprocess.run(
        command, cwd=tmp_path, input=json.dumps(payload), text=True,
        capture_output=True, shell=True, timeout=15,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "XDG_STATE_HOME": str(tmp_path / "state"),
        },
    )

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output.get("decision") != "block"
    assert output["hookSpecificOutput"]["hookEventName"] == "PreToolUse"


@pytest.mark.parametrize(
    "command",
    [
        "env",
        "printenv",
        "sudo env",
        "/usr/bin/env",
        "bash -c 'printenv'",
        "sh -c \"env | sort\"",
    ],
)
def test_environment_dumps_are_blocked(command, tmp_path):
    result = run_check(_ctx(tmp_path, "Bash", {"command": command}))

    assert result.decision is Decision.BLOCK
    assert "Environment credential dump" in result.message


def test_shell_read_of_secret_file_is_blocked(tmp_path):
    target = tmp_path / "credentials.yaml"
    target.write_text(f'token: "{SYNTHETIC_GITHUB_TOKEN}"\n')

    result = run_check(_ctx(tmp_path, "Bash", {"command": f"cat {target}"}))

    assert result.decision is Decision.BLOCK
    assert SYNTHETIC_GITHUB_TOKEN not in result.message


@pytest.mark.parametrize(
    "command",
    [
        "sed -n 1p {target}",
        "cat {parent}/*.yaml",
        "cat ~/credentials.yaml",
        "cat {target};",
        "grep token {target}",
        "echo ok\ncat {target}",
        "cat ';' {target}",
        "env cat {target}",
        "sudo -u root cat {target}",
        "cat <{target}",
        "<{target} cat",
    ],
)
def test_shell_read_variants_do_not_bypass_secret_file_scan(command, tmp_path, monkeypatch):
    target = tmp_path / "credentials.yaml"
    target.write_text(f'token: "{SYNTHETIC_GITHUB_TOKEN}"\n')
    monkeypatch.setenv("HOME", str(tmp_path))
    rendered = command.format(target=target, parent=tmp_path)

    result = run_check(_ctx(tmp_path, "Bash", {"command": rendered}))

    assert result.decision is Decision.BLOCK
    assert SYNTHETIC_GITHUB_TOKEN not in result.message


@pytest.mark.parametrize(
    "command",
    [
        "printf '%s\\n' 'cat credentials.yaml'",
        "echo grep token credentials.yaml",
        "python -c 'print(\"sed credentials.yaml\")'",
        "printf '%s\\n' ';' cat credentials.yaml",
        "ls | grep credentials.yaml",
    ],
)
def test_reader_names_outside_command_position_do_not_trigger_file_scan(command, tmp_path):
    (tmp_path / "credentials.yaml").write_text(f'token: "{SYNTHETIC_GITHUB_TOKEN}"\n')

    result = run_check(_ctx(tmp_path, "Bash", {"command": command}))

    assert result.decision is Decision.ALLOW


def test_input_redirection_of_non_secret_file_is_allowed(tmp_path):
    target = tmp_path / "public.txt"
    target.write_text("public information\n")

    result = run_check(_ctx(tmp_path, "Bash", {"command": f"cat <{target}"}))

    assert result.decision is Decision.ALLOW


def test_unbalanced_trailing_text_does_not_bypass_secret_file_read(tmp_path):
    target = tmp_path / "credentials.yaml"
    target.write_text(f'token: "{SYNTHETIC_GITHUB_TOKEN}"\n')

    result = run_check(
        _ctx(tmp_path, "Bash", {"command": f"cat {target} # don't"})
    )

    assert result.decision is Decision.BLOCK
    assert SYNTHETIC_GITHUB_TOKEN not in result.message


@pytest.mark.parametrize("mode", ("plugin", "bridge"))
def test_shipped_hook_blocks_secret_read_before_unbalanced_comment(mode, tmp_path):
    (tmp_path / ".git").mkdir()
    target = tmp_path / "credentials.yaml"
    target.write_text(f'token: "{SYNTHETIC_GITHUB_TOKEN}"\n')
    command = (
        f"bash {shlex.quote(str(ROOT / 'fettle/run.sh'))} dispatcher.py"
        if mode == "plugin"
        else f"{shlex.quote(sys.executable)} -m fettle.dispatcher"
    )
    payload = {
        "hook_event_name": "PreToolUse", "tool_name": "Bash",
        "tool_input": {"command": f"cat {target} # don't"},
        "cwd": str(tmp_path), "session_id": "tr4-comment-bypass",
    }

    result = subprocess.run(
        command, cwd=tmp_path, input=json.dumps(payload), text=True,
        capture_output=True, shell=True, timeout=15,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT),
            "XDG_STATE_HOME": str(tmp_path / "state"),
        },
    )

    assert result.returncode == 2, result.stderr
    output = json.loads(result.stdout)
    assert output["decision"] == "block"
    assert SYNTHETIC_GITHUB_TOKEN not in output["reason"]


def test_nested_shell_read_of_secret_file_is_blocked(tmp_path):
    target = tmp_path / "credentials.yaml"
    target.write_text(f'token: "{SYNTHETIC_GITHUB_TOKEN}"\n')

    result = run_check(
        _ctx(tmp_path, "Bash", {"command": f"bash -c 'cat {target}'"})
    )

    assert result.decision is Decision.BLOCK


def test_mcp_file_read_with_secret_is_blocked(tmp_path):
    target = tmp_path / "credentials.json"
    target.write_text(f'{{"token": "{SYNTHETIC_GITHUB_TOKEN}"}}\n')

    result = run_check(
        _ctx(tmp_path, "mcp__filesystem__read_file", {"path": str(target)})
    )

    assert result.decision is Decision.BLOCK


def test_unrelated_tool_without_read_arguments_is_allowed(tmp_path):
    result = run_check(_ctx(tmp_path, "mcp__memory__search", {"query": "public docs"}))

    assert result.decision is Decision.ALLOW


def test_scanner_error_blocks_without_exposing_exception(tmp_path, monkeypatch):
    target = tmp_path / "config.json"
    target.write_text("clean\n")

    def fail_closed(*_args, **_kwargs):
        raise RuntimeError(f"scanner saw {SYNTHETIC_GITHUB_TOKEN}")

    monkeypatch.setattr("fettle.runtime_secret_guard.find_secret_locations", fail_closed)
    result = run_check(_ctx(tmp_path, "Read", {"file_path": str(target)}))

    assert result.decision is Decision.BLOCK
    assert "fettle doctor" in result.message
    assert SYNTHETIC_GITHUB_TOKEN not in result.message
