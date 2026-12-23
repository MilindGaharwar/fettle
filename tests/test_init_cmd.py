"""WP-141 — `fettle init` tests.

All steps are idempotent and never touch the real $HOME: tests monkeypatch
Path.home() into tmp_path.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, PLUGIN_DIR)

from fettle import __version__  # noqa: E402
from fettle import init_cmd  # noqa: E402
from fettle.init_cmd import run_init  # noqa: E402


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Isolated repo + fake $HOME (no agents installed)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    proj = tmp_path / "proj"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    return proj


def _by_name(steps):
    return {s.name: s for s in steps}


class TestRepoScaffolding:
    def test_creates_config_files(self, repo) -> None:
        steps, code = run_init(repo)
        named = _by_name(steps)
        assert named[".fettle.toml"].status == "created"
        assert named[".fettle-ignore"].status == "created"
        assert (repo / ".fettle.toml").is_file()
        assert code == 0

    def test_idempotent(self, repo) -> None:
        run_init(repo)
        steps, code = run_init(repo)
        named = _by_name(steps)
        assert named[".fettle.toml"].status == "ok"
        assert named[".fettle-ignore"].status == "ok"
        assert code == 0

    def test_dry_run_writes_nothing(self, repo) -> None:
        steps, _ = run_init(repo, dry_run=True)
        assert not (repo / ".fettle.toml").exists()
        assert not (repo / ".pre-commit-config.yaml").exists()

    def test_dry_run_summary_does_not_claim_fettle_is_wired(self, capsys) -> None:
        init_cmd.print_steps([
            init_cmd.Step(".fettle.toml", "created", "(dry-run) would create")
        ], dry_run=True)

        output = capsys.readouterr().out
        assert "Fettle is wired" not in output
        assert "No changes made" in output

    def test_offers_fettle_state_gitignore_without_editing_existing_file(self, repo) -> None:
        gitignore = repo / ".gitignore"
        gitignore.write_text("__pycache__/\n")

        named = _by_name(run_init(repo)[0])

        assert named[".gitignore"].status == "action"
        assert "add .fettle/" in named[".gitignore"].detail.lower()
        assert gitignore.read_text() == "__pycache__/\n"

    def test_no_gitignore_offer_when_fettle_state_is_already_ignored(self, repo) -> None:
        (repo / ".gitignore").write_text(".fettle/\n")

        named = _by_name(run_init(repo)[0])

        assert named[".gitignore"].status == "ok"

    def test_one_ignored_fettle_file_does_not_claim_directory_is_ignored(self, repo) -> None:
        (repo / ".gitignore").write_text(".fettle/runtime\n")

        named = _by_name(run_init(repo)[0])

        assert named[".gitignore"].status == "action"
        assert "add .fettle/" in named[".gitignore"].detail.lower()

    def test_gitignore_probe_failure_keeps_manual_recovery_visible(
        self, repo, monkeypatch,
    ) -> None:
        real_run = init_cmd.subprocess.run

        def fail_check_ignore(argv, **kwargs):
            if argv[:2] == ["git", "check-ignore"]:
                raise OSError("git unavailable")
            return real_run(argv, **kwargs)

        monkeypatch.setattr(init_cmd.subprocess, "run", fail_check_ignore)

        named = _by_name(run_init(repo)[0])

        assert named[".gitignore"].status == "action"
        assert "add .fettle/" in named[".gitignore"].detail.lower()


class TestAgentDetection:
    def test_wheel_bridge_static_hook_asset_is_packaged(self) -> None:
        from fettle.bridge import _source_subagent_hook

        assert _source_subagent_hook().is_file()

    def test_no_agents_skipped(self, repo) -> None:
        named = _by_name(run_init(repo)[0])
        assert named["claude-code"].status == "skipped"
        assert named["opencode"].status == "skipped"
        assert named["codex"].status == "skipped"
        assert named["gemini"].status == "skipped"

    def test_claude_code_symlink_created(self, repo) -> None:
        (Path.home() / ".claude").mkdir()
        named = _by_name(run_init(repo)[0])
        assert named["claude-code"].status == "created"
        link = Path.home() / ".claude" / "plugins" / "fettle"
        assert link.is_symlink()
        assert link.resolve() == Path(PLUGIN_DIR).resolve()
        settings = json.loads((Path.home() / ".claude" / "settings.json").read_text())
        command = settings["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
        assert command.endswith("/fettle/run.sh dispatcher.py")
        subagent = settings["hooks"]["SubagentStart"][0]["hooks"][0]["command"]
        assert subagent.endswith("/hooks/subagent_inject.js")

    def test_claude_code_refreshes_owned_settings_hook_and_preserves_foreign(self, repo) -> None:
        claude = Path.home() / ".claude"
        claude.mkdir()
        settings_path = claude / "settings.json"
        settings_path.write_text(json.dumps({
            "theme": "dark",
            "hooks": {
                "PostToolUse": [{
                    "matcher": "Write",
                    "hooks": [
                        {"type": "command", "command": "bash /old/fettle/run.sh dispatcher.py"},
                        {"type": "command", "command": "foreign-hook"},
                        {"type": "command", "command": "bash /foreign/run.sh dispatcher.py"},
                    ],
                }],
            },
        }))

        named = _by_name(run_init(repo)[0])

        assert named["claude-code"].status == "created"
        settings = json.loads(settings_path.read_text())
        assert settings["theme"] == "dark"
        post = settings["hooks"]["PostToolUse"]
        commands = [hook["command"] for group in post for hook in group["hooks"]]
        assert "foreign-hook" in commands
        assert "bash /foreign/run.sh dispatcher.py" in commands
        assert "bash /old/fettle/run.sh dispatcher.py" not in commands
        assert sum(command.endswith("/fettle/run.sh dispatcher.py") for command in commands) == 1
        assert post[0]["matcher"] == "*"

    def test_claude_code_idempotent(self, repo) -> None:
        (Path.home() / ".claude").mkdir()
        run_init(repo)
        named = _by_name(run_init(repo)[0])
        assert named["claude-code"].status == "ok"

    def test_claude_code_foreign_link_flagged(self, repo, tmp_path) -> None:
        other = tmp_path / "other"
        other.mkdir()
        plugins = Path.home() / ".claude" / "plugins"
        plugins.mkdir(parents=True)
        (plugins / "fettle").symlink_to(other)
        named = _by_name(run_init(repo)[0])
        assert named["claude-code"].status == "action"

    def test_opencode_registration(self, repo) -> None:
        (Path.home() / ".config" / "opencode").mkdir(parents=True)
        named = _by_name(run_init(repo)[0])
        assert named["opencode"].status == "created"
        plugin = Path.home() / ".config" / "opencode" / "plugins" / "fettle.ts"
        assert "FettlePlugin" in plugin.read_text()

    def test_opencode_transport_uses_current_launcher(self) -> None:
        transport = (Path(PLUGIN_DIR) / "integrations" / "opencode" / "fettle.ts").read_text()
        assert 'join(pluginRoot, "fettle", "run.sh")' in transport
        assert 'join(pluginRoot, "scripts", "run.sh")' not in transport
        assert 'shell: "Bash"' in transport
        assert 'id: "fettle.policy"' in transport
        assert 'ctx.tool.hook("execute.before"' in transport
        assert "Array.isArray(event.result?.content)" in transport
        assert "ctx.event.subscribe({ signal: controller.signal })" in transport
        assert 'result.blocked ? "error" : "warning"' in transport
        assert "server: FettlePlugin" in transport

    def test_opencode_preserves_existing_config(self, repo) -> None:
        oc_dir = Path.home() / ".config" / "opencode"
        oc_dir.mkdir(parents=True)
        config_path = oc_dir / "opencode.jsonc"
        config_path.write_text('{"theme": "dark", "plugins": ["foreign"]}\n')
        named = _by_name(run_init(repo)[0])
        assert named["opencode"].status == "created"
        assert config_path.read_text() == '{"theme": "dark", "plugins": ["foreign"]}\n'

    def test_opencode_removes_owned_legacy_entry_and_preserves_foreign_config(self, repo, monkeypatch) -> None:
        from fettle import bridge

        oc_dir = Path.home() / ".config" / "opencode"
        oc_dir.mkdir(parents=True)
        owned_root = Path.home() / "owned-bridge" / "1.13.0"
        owned_plugin = owned_root / "opencode" / "fettle.ts"
        owned_plugin.parent.mkdir(parents=True)
        owned_plugin.write_text("owned")
        (owned_root / "manifest.json").write_text(json.dumps({
            "schema_version": 1, "fettle_version": "1.13.0",
        }))
        monkeypatch.setattr(bridge, "bridge_base", lambda: Path.home() / "owned-bridge")
        legacy = oc_dir / "config.json"
        foreign = "file:///foreign/plugin.ts"
        legacy.write_text(json.dumps({
            "theme": "dark", "plugin": [owned_plugin.as_uri(), foreign],
        }))
        current = oc_dir / "opencode.json"
        current_text = '{"plugins":["foreign-package"]}\n'
        current.write_text(current_text)

        named = _by_name(run_init(repo)[0])

        assert named["opencode"].status == "created"
        assert json.loads(legacy.read_text()) == {"theme": "dark", "plugin": [foreign]}
        assert current.read_text() == current_text

    def test_opencode_idempotent(self, repo) -> None:
        (Path.home() / ".config" / "opencode").mkdir(parents=True)
        run_init(repo)
        named = _by_name(run_init(repo)[0])
        assert named["opencode"].status == "ok"

    def test_opencode_foreign_discovery_file_is_action_not_overwritten(self, repo) -> None:
        oc_dir = Path.home() / ".config" / "opencode"
        plugin = oc_dir / "plugins" / "fettle.ts"
        plugin.parent.mkdir(parents=True)
        plugin.write_text("export default foreign\n")
        named = _by_name(run_init(repo)[0])
        assert named["opencode"].status == "action"
        assert plugin.read_text() == "export default foreign\n"

    def test_codex_registration(self, repo) -> None:
        (Path.home() / ".codex").mkdir()
        named = _by_name(run_init(repo)[0])
        assert named["codex"].status == "created"
        assert named["codex-trust"].status == "action"
        assert "/hooks" in named["codex-trust"].detail
        config = json.loads((Path.home() / ".codex" / "hooks.json").read_text())
        for event in ("PreToolUse", "PostToolUse", "Stop"):
            groups = config["hooks"][event]
            assert any("dispatcher.py" in h["command"]
                       for g in groups for h in g["hooks"])
        assert config["hooks"]["PreToolUse"][0]["matcher"] == "*"

    def test_codex_idempotent_and_preserves_existing(self, repo) -> None:
        codex_dir = Path.home() / ".codex"
        codex_dir.mkdir()
        (codex_dir / "hooks.json").write_text(json.dumps({
            "hooks": {"PreToolUse": [{"matcher": "Bash",
                                       "hooks": [{"type": "command", "command": "other-hook"}]}]},
        }))
        run_init(repo)
        named = _by_name(run_init(repo)[0])
        assert named["codex"].status == "ok"
        config = json.loads((codex_dir / "hooks.json").read_text())
        pre = config["hooks"]["PreToolUse"]
        assert any(h["command"] == "other-hook" for g in pre for h in g["hooks"])
        assert any("dispatcher.py" in h["command"] for g in pre for h in g["hooks"])

    def test_codex_upgrades_fettle_matcher_without_changing_foreign_hook(self, repo) -> None:
        codex_dir = Path.home() / ".codex"
        codex_dir.mkdir()
        old_command = "/old/venv/bin/python -m fettle.dispatcher"
        old_events = {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command", "command": "other-hook"}]},
                {"matcher": "Write|Edit|Bash", "hooks": [
                    {"type": "command", "command": old_command},
                ]},
            ],
            "PostToolUse": [{"matcher": "Write|Edit|Bash|Read", "hooks": [
                {"type": "command", "command": old_command},
            ]}],
        }
        (codex_dir / "hooks.json").write_text(json.dumps({"hooks": old_events}))

        run_init(repo)

        groups = json.loads((codex_dir / "hooks.json").read_text())["hooks"]["PreToolUse"]
        assert groups[0]["matcher"] == "Bash"
        assert groups[0]["hooks"][0]["command"] == "other-hook"
        fettle_group = next(
            group for group in groups
            if any("dispatcher.py" in hook["command"] for hook in group["hooks"])
        )
        assert fettle_group["matcher"] == "*"
        post = json.loads((codex_dir / "hooks.json").read_text())["hooks"]["PostToolUse"]
        assert post[0]["matcher"] == "shell|local_shell|apply_patch"

    def test_codex_malformed_config_is_action_not_crash(self, repo) -> None:
        codex_dir = Path.home() / ".codex"
        codex_dir.mkdir()
        (codex_dir / "hooks.json").write_text("{not json")
        named = _by_name(run_init(repo)[0])
        assert named["codex"].status == "action"

    def test_gemini_registration(self, repo) -> None:
        (Path.home() / ".gemini").mkdir()
        named = _by_name(run_init(repo)[0])
        assert named["gemini"].status == "created"
        config = json.loads((Path.home() / ".gemini" / "settings.json").read_text())
        for event in ("BeforeTool", "AfterTool", "AfterAgent"):
            groups = config["hooks"][event]
            assert any("dispatcher.py" in h["command"]
                       for g in groups for h in g["hooks"])
        before = config["hooks"]["BeforeTool"][0]
        assert before["matcher"] == ".*"
        assert before["hooks"][0]["timeout"] == 10000  # Gemini timeouts are ms

    def test_gemini_idempotent_and_preserves_existing(self, repo) -> None:
        gemini_dir = Path.home() / ".gemini"
        gemini_dir.mkdir()
        (gemini_dir / "settings.json").write_text(json.dumps({"theme": "dark"}))
        run_init(repo)
        named = _by_name(run_init(repo)[0])
        assert named["gemini"].status == "ok"
        config = json.loads((gemini_dir / "settings.json").read_text())
        assert config["theme"] == "dark"

    def test_gemini_malformed_config_is_action_not_crash(self, repo) -> None:
        gemini_dir = Path.home() / ".gemini"
        gemini_dir.mkdir()
        (gemini_dir / "settings.json").write_text("{not json")
        named = _by_name(run_init(repo)[0])
        assert named["gemini"].status == "action"

    def test_wheel_mode_publishes_bridge_and_registers_all_hosts(
        self, repo, monkeypatch, tmp_path
    ) -> None:
        from fettle import bridge

        for directory in (".claude", ".codex", ".gemini"):
            (Path.home() / directory).mkdir()
        (Path.home() / ".config" / "opencode").mkdir(parents=True)
        monkeypatch.setattr(init_cmd, "_is_clone_mode", lambda: False)
        monkeypatch.setattr(bridge, "bridge_base", lambda: tmp_path / "bridge")

        named = _by_name(run_init(repo)[0])

        assert named["bridge"].status == "created"
        assert named["claude-code"].status == "created"
        assert named["codex"].status == "created"
        assert named["gemini"].status == "created"
        assert named["opencode"].status == "created"
        assert bridge.validate_bridge().ok

    def test_wheel_mode_dry_run_does_not_write_home(self, repo, monkeypatch, tmp_path) -> None:
        from fettle import bridge

        (Path.home() / ".codex").mkdir()
        before = sorted(str(path.relative_to(Path.home())) for path in Path.home().rglob("*"))
        monkeypatch.setattr(init_cmd, "_is_clone_mode", lambda: False)
        monkeypatch.setattr(bridge, "bridge_base", lambda: tmp_path / "bridge")

        named = _by_name(run_init(repo, dry_run=True)[0])

        after = sorted(str(path.relative_to(Path.home())) for path in Path.home().rglob("*"))
        assert before == after
        assert named["bridge"].status == "created"
        assert not tmp_path.joinpath("bridge").exists()

    def test_wheel_mode_upgrades_owned_bridge_registrations(
        self, repo, monkeypatch, tmp_path
    ) -> None:
        from fettle import bridge

        for directory in (".claude", ".codex", ".gemini"):
            (Path.home() / directory).mkdir()
        opencode_dir = Path.home() / ".config" / "opencode"
        opencode_dir.mkdir(parents=True)
        base = tmp_path / "bridge"
        old = base / "1.11.0"
        old.mkdir(parents=True)
        (old / "manifest.json").write_text(json.dumps({
            "schema_version": 1, "fettle_version": "1.11.0", "files": {"old": "digest"},
        }))
        plugins = Path.home() / ".claude" / "plugins"
        plugins.mkdir()
        (plugins / "fettle").symlink_to(old)
        config_path = opencode_dir / "opencode.jsonc"
        config_text = '{"theme": "dark", "plugins": ["foreign"]}\n'
        config_path.write_text(config_text)
        old_command = "/old/venv/bin/python -m fettle.dispatcher"
        current_command = f"{sys.executable} -m fettle.dispatcher"
        codex_config = {"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "foreign-hook"}]},
            {"matcher": "Write|Edit|Bash", "hooks": [{"type": "command", "command": old_command}]},
            {"matcher": "Write|Edit|Bash", "hooks": [{"type": "command", "command": current_command}]},
        ]}}
        gemini_config = {"hooks": {"BeforeTool": [
            {"matcher": "run_shell_command", "hooks": [{"type": "command", "command": "foreign-hook"}]},
            {"matcher": "run_shell_command|write_file|replace",
             "hooks": [{"type": "command", "command": old_command}]},
            {"matcher": "run_shell_command|write_file|replace",
             "hooks": [{"type": "command", "command": current_command}]},
        ]}}
        (Path.home() / ".codex" / "hooks.json").write_text(json.dumps(codex_config))
        (Path.home() / ".gemini" / "settings.json").write_text(json.dumps(gemini_config))
        monkeypatch.setattr(init_cmd, "_is_clone_mode", lambda: False)
        monkeypatch.setattr(bridge, "bridge_base", lambda: base)

        named = _by_name(run_init(repo)[0])

        current = bridge.bridge_dir()
        assert named["claude-code"].status == "created"
        assert (plugins / "fettle").resolve() == current.resolve()
        assert config_path.read_text() == config_text
        discovered = opencode_dir / "plugins" / "fettle.ts"
        assert discovered.read_bytes() == (current / "opencode" / "fettle.ts").read_bytes()
        for path in (Path.home() / ".codex" / "hooks.json",
                     Path.home() / ".gemini" / "settings.json"):
            text = path.read_text()
            assert old_command not in text
            assert "foreign-hook" in text
            assert text.count("-m fettle.dispatcher") == 3

    @pytest.mark.parametrize("prior_state", ["dangling", "missing-manifest", "malformed-manifest"])
    def test_wheel_mode_preserves_unverified_prior_registrations(
        self, repo, monkeypatch, tmp_path, prior_state
    ) -> None:
        from fettle import bridge

        claude_dir = Path.home() / ".claude"
        claude_dir.mkdir()
        opencode_dir = Path.home() / ".config" / "opencode"
        opencode_dir.mkdir(parents=True)
        base = tmp_path / "bridge"
        prior = base / "1.11.0"
        if prior_state != "dangling":
            prior.mkdir(parents=True)
            if prior_state == "malformed-manifest":
                (prior / "manifest.json").write_text("{not json")
        plugins = claude_dir / "plugins"
        plugins.mkdir()
        link = plugins / "fettle"
        link.symlink_to(prior)
        config_path = opencode_dir / "opencode.jsonc"
        config_text = '{"theme": "dark", "plugins": ["foreign"]}\n'
        config_path.write_text(config_text)
        monkeypatch.setattr(init_cmd, "_is_clone_mode", lambda: False)
        monkeypatch.setattr(bridge, "bridge_base", lambda: base)

        named = _by_name(run_init(repo)[0])

        assert named["bridge"].status == "created"
        assert named["claude-code"].status == "action"
        assert link.is_symlink()
        assert link.readlink() == prior
        assert config_path.read_text() == config_text
        discovered = opencode_dir / "plugins" / "fettle.ts"
        assert discovered.read_bytes() == (bridge.bridge_dir() / "opencode" / "fettle.ts").read_bytes()


class TestPreCommit:
    def test_writes_config(self, repo) -> None:
        named = _by_name(run_init(repo)[0])
        assert named["pre-commit-config"].status == "created"
        config = (repo / ".pre-commit-config.yaml").read_text()
        assert "fettle-check" in config
        assert f"rev: v{__version__}" in config

    def test_existing_config_untouched(self, repo) -> None:
        (repo / ".pre-commit-config.yaml").write_text("repos: []\n")
        named = _by_name(run_init(repo)[0])
        assert named["pre-commit-config"].status == "ok"
        assert (repo / ".pre-commit-config.yaml").read_text() == "repos: []\n"

    def test_stale_fettle_revision_is_reported_without_overwrite(self, repo) -> None:
        config = """repos:
  - repo: https://github.com/MilindGaharwar/fettle
    rev: v0.1.0
"""
        path = repo / ".pre-commit-config.yaml"
        path.write_text(config)

        named = _by_name(run_init(repo)[0])

        assert named["pre-commit-config"].status == "action"
        assert f"v{__version__}" in named["pre-commit-config"].detail
        assert path.read_text() == config


class TestInstallTools:
    def test_present_tools_reported_ok(self, repo, monkeypatch) -> None:
        monkeypatch.setattr(init_cmd.shutil, "which", lambda name: f"/fake/bin/{name}")
        named = _by_name(run_init(repo, tools=True)[0])
        for tool in init_cmd.PINNED_TOOLS:
            assert named[f"tool:{tool}"].status == "ok"

    def test_missing_uv_is_action(self, repo, monkeypatch) -> None:
        monkeypatch.setattr(init_cmd, "_is_clone_mode", lambda: True)
        monkeypatch.setattr(init_cmd.shutil, "which", lambda name: None)
        monkeypatch.setattr(init_cmd.os.path, "isfile", lambda p: False)
        named = _by_name(run_init(repo, tools=True)[0])
        assert named["install-tools"].status == "action"


class TestCLI:
    def test_init_via_cli_json(self, repo, monkeypatch) -> None:
        monkeypatch.chdir(repo)
        proc = subprocess.run(
            [sys.executable, os.path.join(PLUGIN_DIR, "fettle", "cli.py"),
             "init", "--dry-run", "--json"],
            capture_output=True, text=True, timeout=30, cwd=str(repo),
            env={**os.environ, "HOME": str(Path.home())},
        )
        assert proc.returncode == 0
        steps = json.loads(proc.stdout)
        assert any(s["name"] == ".fettle.toml" for s in steps)
