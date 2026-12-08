"""Doctor self-check tests — the fail-visible contract.

Missing optional tools must be warnings (exit 0, consequence stated);
only missing REQUIRED tools may fail the check. A doctor that cries wolf
gets ignored; one that stays silent hides degraded gate coverage.
"""

import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import doctor  # noqa: E402
from fettle import doctor as package_doctor

PLUGIN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = os.path.join(PLUGIN_DIR, "scripts", "doctor.py")


def test_missing_optional_tool_is_warning_not_failure(monkeypatch):
    real_which = doctor._which
    monkeypatch.setattr(
        doctor, "_which",
        lambda name: None if name in ("semgrep", "cargo", "shellcheck", "claude") else real_which(name),
    )
    checks = doctor.check_environment()
    by_name = {c["name"]: c for c in checks}
    for optional in ("semgrep", "cargo", "shellcheck", "claude"):
        assert by_name[optional]["ok"] is False
        assert by_name[optional]["required"] is False
        assert "skipped" in by_name[optional]["detail"] or "unavailable" in by_name[optional]["detail"]
    # Missing optionals alone must not make the environment unhealthy
    assert not [c for c in checks if c["required"] and not c["ok"]]


def test_missing_required_tool_fails(monkeypatch):
    monkeypatch.setattr(doctor, "_which", lambda name: None)
    checks = doctor.check_environment()
    required_failures = [c for c in checks if c["required"] and not c["ok"]]
    assert [c["name"] for c in required_failures] == ["ruff"]
    assert "disabled" in next(c for c in checks if c["name"] == "ruff")["detail"]


@pytest.mark.parametrize("problem", ["required-tool", "malformed-config"])
def test_doctor_reports_degraded_for_required_capability_failures(problem, monkeypatch, capsys):
    failing = {
        "name": "ruff" if problem == "required-tool" else "config",
        "required": problem == "required-tool",
        "ok": False,
        "detail": "not on PATH — install ruff" if problem == "required-tool" else ".fettle.toml unreadable — run: fettle config --validate",
    }
    monkeypatch.setattr(sys, "argv", ["doctor"])
    for name in (
        "check_environment", "check_mutation_readiness", "check_commit_guards",
        "check_org_policy", "check_config_valid", "check_dispatch_health",
        "check_runner_governance", "check_bridge_health", "check_mcp_trust",
        "check_host_enforcement", "check_integrations", "check_workflows",
    ):
        monkeypatch.setattr(package_doctor, name, lambda: [])
    owner = "check_environment" if problem == "required-tool" else "check_config_valid"
    monkeypatch.setattr(package_doctor, owner, lambda: [failing])

    assert package_doctor.main() == 1
    output = capsys.readouterr().out
    assert "degraded" in output.lower()
    assert "healthy" not in output.lower()
    assert "install ruff" in output or "fettle config --validate" in output


def test_tool_installed_beside_interpreter_is_available(monkeypatch, tmp_path):
    executable = tmp_path / ("ruff.exe" if os.name == "nt" else "ruff")
    executable.write_text("")
    executable.chmod(0o755)
    monkeypatch.setattr("fettle.tool_paths.shutil.which", lambda _name: None)
    monkeypatch.setattr("fettle.tool_paths.sys.executable", str(tmp_path / "python"))

    assert package_doctor._which("ruff") == str(executable)


def test_json_mode_shape_and_exit_code():
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--json"],
        capture_output=True, text=True, timeout=60,
    )
    data = json.loads(proc.stdout)
    assert isinstance(data["healthy"], bool)
    names = [c["name"] for c in data["checks"]]
    assert names[0] == "python"
    assert "ruff" in names
    assert proc.returncode == (0 if data["healthy"] else 1)


def test_python_check_reports_interpreter():
    checks = doctor.check_environment()
    py = checks[0]
    assert py["name"] == "python"
    assert py["ok"] is (sys.version_info >= (3, 11))
    assert sys.version.split()[0] in py["detail"]


def test_bridge_health_reports_valid_and_tampered_states(tmp_path, monkeypatch):
    from fettle import bridge

    monkeypatch.setattr(bridge, "bridge_base", lambda: tmp_path / "bridge")
    assert package_doctor.check_bridge_health() == []

    bridge.publish_bridge(dry_run=False)
    healthy = package_doctor.check_bridge_health()[0]
    assert healthy["ok"] is True

    (bridge.bridge_dir() / "opencode" / "fettle.ts").write_text("tampered")
    stale = package_doctor.check_bridge_health()[0]
    assert stale["ok"] is False
    assert "fettle init" in stale["detail"]


def test_runner_governance_distinguishes_registration_from_verification(tmp_path, monkeypatch):
    home = tmp_path / "home"
    claude = home / ".claude" / "plugins" / "fettle"
    (claude / "hooks").mkdir(parents=True)
    (claude / "hooks" / "hooks.json").write_text(json.dumps({
        "hooks": {"PreToolUse": [{"hooks": [{
            "command": "python -m fettle.dispatcher",
        }]}]},
    }))
    (home / ".codex").mkdir()
    (home / ".codex" / "hooks.json").write_text(json.dumps({
        "hooks": {"PreToolUse": [{"hooks": [{
            "command": "python -m fettle.dispatcher",
        }]}]},
    }))
    (home / ".gemini").mkdir()
    (home / ".gemini" / "settings.json").write_text(json.dumps({
        "hooks": {"BeforeTool": [{"hooks": [{
            "command": "python -m fettle.dispatcher",
        }]}]},
    }))
    (home / ".config" / "opencode" / "plugins").mkdir(parents=True)
    plugin = tmp_path / "fettle.ts"
    plugin.write_text('spawn(python, ["-m", "fettle.dispatcher"])')
    (home / ".config" / "opencode" / "plugins" / "fettle.ts").write_text(plugin.read_text())
    monkeypatch.setattr(package_doctor.Path, "home", staticmethod(lambda: home))
    monkeypatch.setattr(package_doctor, "_which", lambda name: f"/bin/{name}")

    checks = package_doctor.check_runner_governance()

    assert len(checks) == 4
    assert all(check["states"]["installed"] for check in checks)
    assert all(check["states"]["registered"] for check in checks)
    assert all(not check["states"]["verified"] for check in checks)
    assert all(not check["ok"] for check in checks)


def test_opencode_isolation_accepts_clone_and_installed_launch_modes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    clone_root = home / ".claude" / "plugins" / "fettle"
    launcher = clone_root / "fettle" / "run.sh"
    launcher.parent.mkdir(parents=True)
    launcher.write_text('exec "$PYTHON" -P "$SCRIPT_DIR/$TARGET" "$@"\n')
    clone_transport = tmp_path / "clone.ts"
    clone_transport.write_text(
        'const launcher = join(pluginRoot, "fettle", "run.sh")\n'
        'spawn("/bin/bash", [launcher, "dispatcher.py"])\n'
    )
    installed_transport = tmp_path / "installed.ts"
    installed_transport.write_text(
        'spawn(python, ["-P", "-m", "fettle.dispatcher"])\n'
    )
    monkeypatch.setattr(package_doctor.Path, "home", staticmethod(lambda: home))

    assert package_doctor._opencode_isolated(clone_transport)
    assert package_doctor._opencode_isolated(installed_transport)


def test_runner_governance_rejects_malformed_registration(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    (home / ".codex" / "hooks.json").write_text("{not json")
    monkeypatch.setattr(package_doctor.Path, "home", staticmethod(lambda: home))
    monkeypatch.setattr(
        package_doctor, "_which", lambda name: "/bin/codex" if name == "codex" else None
    )

    check = package_doctor.check_runner_governance()[0]

    assert check["states"] == {
        "installed": True,
        "registered": False,
        "trusted": False,
        "executed": False,
        "verified": False,
    }
    assert check["status"] == "installed"


def test_runner_governance_does_not_accept_unrelated_fettle_text(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    (home / ".gemini" / "settings.json").write_text('{"note":"fettle"}')
    monkeypatch.setattr(package_doctor.Path, "home", staticmethod(lambda: home))
    monkeypatch.setattr(
        package_doctor, "_which", lambda name: "/bin/gemini" if name == "gemini" else None
    )

    check = package_doctor.check_runner_governance()[0]

    assert check["states"]["registered"] is False


def test_runner_governance_flags_legacy_registration_without_isolated_mode(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    (home / ".codex" / "hooks.json").write_text(json.dumps({
        "hooks": {"PreToolUse": [{"hooks": [{
            "command": "python -m fettle.dispatcher",
        }]}]},
    }))
    monkeypatch.setattr(package_doctor.Path, "home", staticmethod(lambda: home))
    monkeypatch.setattr(package_doctor, "_which", lambda name: "/bin/codex" if name == "codex" else None)

    check = package_doctor.check_runner_governance()[0]

    assert check["status"] == "legacy-registration"
    assert check["states"]["registered"] is True
    assert "rerun: fettle init" in check["detail"]


def test_doctor_has_r1_upgrade_notice():
    notice = package_doctor.check_upgrade_notices()[0]

    assert notice["name"] == "upgrade:r1"
    assert "v1.14.0" in notice["detail"]
    assert "fettle init" in notice["detail"]


def test_current_clone_launcher_counts_as_isolated(tmp_path):
    launcher = tmp_path / "run.sh"
    launcher.write_text('exec "$PYTHON" -P "$SCRIPT_DIR/$TARGET" "$@"\n')

    assert package_doctor._dispatch_command_isolated(
        f"bash {launcher} dispatcher.py",
    ) is True


def test_mutation_readiness_is_informational_when_disabled(monkeypatch):
    monkeypatch.setattr("fettle.config.load_config", lambda _root: {
        "mutation": {"enabled": False},
    })

    check = package_doctor.check_mutation_readiness()[0]

    assert check == {
        "name": "mutation", "required": False, "ok": True,
        "status": "disabled",
        "detail": "disabled — enable [mutation] before running mutation preflight",
    }


def test_mutation_readiness_names_missing_tool_recovery(monkeypatch):
    monkeypatch.setattr("fettle.config.load_config", lambda _root: {
        "mutation": {"enabled": True},
    })
    monkeypatch.setattr(package_doctor, "_which", lambda _name: None)

    check = package_doctor.check_mutation_readiness()[0]

    assert check["ok"] is False
    assert check["status"] == "unavailable"
    assert "mutmut==2.5.1" in check["detail"]
    assert "requirements-mutation.txt" in check["detail"]


def test_mutation_readiness_rejects_unsupported_version(monkeypatch):
    monkeypatch.setattr("fettle.config.load_config", lambda _root: {
        "mutation": {"enabled": True},
    })
    monkeypatch.setattr(package_doctor, "_which", lambda _name: "/bin/mutmut")
    monkeypatch.setattr(package_doctor, "_version_of", lambda *_args: "mutmut version 3.0.0")

    check = package_doctor.check_mutation_readiness()[0]

    assert check["ok"] is False
    assert check["status"] == "unsupported"
    assert "expected 2.5.1" in check["detail"]


def test_mutation_readiness_ready_has_preflight_next_action(monkeypatch):
    monkeypatch.setattr("fettle.config.load_config", lambda _root: {
        "mutation": {"enabled": True},
    })
    monkeypatch.setattr(package_doctor, "_which", lambda _name: "/bin/mutmut")
    monkeypatch.setattr(package_doctor, "_version_of", lambda *_args: "mutmut version 2.5.1")

    check = package_doctor.check_mutation_readiness()[0]

    assert check["ok"] is True
    assert check["status"] == "ready"
    assert "fettle mutation preflight" in check["detail"]


# ─── WP-16: SYSTEM_TOOLS tier (shellcheck via brew/apt) ─────────────────────


def test_system_install_argv_prefers_brew():
    from fettle.supply_chain import system_install_argv
    argv = system_install_argv("shellcheck", which=lambda n: "/opt/homebrew/bin/brew" if n == "brew" else None)
    assert argv == ["brew", "install", "shellcheck"]


def test_system_install_argv_apt_uses_noninteractive_sudo():
    from fettle.supply_chain import system_install_argv
    argv = system_install_argv("shellcheck", which=lambda n: "/usr/bin/apt-get" if n == "apt-get" else None)
    assert argv == ["sudo", "-n", "apt-get", "install", "-y", "shellcheck"]


def test_system_install_argv_none_without_package_manager():
    from fettle.supply_chain import system_install_argv, system_install_hint
    assert system_install_argv("shellcheck", which=lambda n: None) is None
    hint = system_install_hint("shellcheck", which=lambda n: None)
    assert "shellcheck" in hint and "package manager" in hint


def test_system_install_hint_strips_sudo_n_flag():
    from fettle.supply_chain import system_install_hint
    hint = system_install_hint("shellcheck", which=lambda n: "/usr/bin/apt-get" if n == "apt-get" else None)
    assert hint == "sudo apt-get install -y shellcheck"


def test_missing_shellcheck_warn_carries_install_command(monkeypatch):
    real_which = doctor._which
    monkeypatch.setattr(
        doctor, "_which",
        lambda name: None if name == "shellcheck" else real_which(name),
    )
    checks = doctor.check_environment()
    sc = next(c for c in checks if c["name"] == "shellcheck")
    assert sc["ok"] is False and sc["required"] is False
    assert "install:" in sc["detail"]  # exact per-OS command on the warn line


def test_fix_installs_missing_system_tool():
    installed = {"done": False}

    def fake_run(cmd, **kw):
        installed["done"] = True
        assert cmd == ["brew", "install", "shellcheck"]
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def fake_which(name):
        if name == "brew":
            return "/opt/homebrew/bin/brew"
        if name == "shellcheck" and installed["done"]:
            return "/opt/homebrew/bin/shellcheck"
        return None

    checks = [{"name": "shellcheck", "required": False, "ok": False, "detail": "not on PATH"}]
    log = doctor.apply_mechanical_fixes(checks, run=fake_run, which=fake_which)
    assert log == ["fixed: installed shellcheck"]
    assert checks[0]["ok"] is True
    assert "/opt/homebrew/bin/shellcheck" in checks[0]["detail"]


def test_fix_system_tool_without_package_manager_reports_not_errors():
    checks = [{"name": "shellcheck", "required": False, "ok": False, "detail": "not on PATH"}]
    log = doctor.apply_mechanical_fixes(checks, run=None, which=lambda n: None)
    assert len(log) == 1 and log[0].startswith("cannot fix shellcheck:")
    assert checks[0]["ok"] is False  # never claim success


def test_fix_system_tool_surfaces_installer_failure():
    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "Error: no bottle available")

    checks = [{"name": "shellcheck", "required": False, "ok": False, "detail": "not on PATH"}]
    log = doctor.apply_mechanical_fixes(
        checks, run=fake_run,
        which=lambda n: "/opt/homebrew/bin/brew" if n == "brew" else None,
    )
    assert log == ["fix failed for shellcheck: Error: no bottle available"]
    assert checks[0]["ok"] is False


def test_install_system_tools_reports_present_tool_ok(monkeypatch):
    from fettle import init_cmd
    monkeypatch.setattr(init_cmd.shutil, "which", lambda n: f"/usr/bin/{n}")
    steps = init_cmd.install_system_tools(dry_run=False)
    assert [(s.name, s.status) for s in steps] == [("tool:shellcheck", "ok")]


def test_install_system_tools_dry_run_names_the_command(monkeypatch):
    from fettle import init_cmd
    monkeypatch.setattr(
        init_cmd.shutil, "which",
        lambda n: "/opt/homebrew/bin/brew" if n == "brew" else None,
    )
    steps = init_cmd.install_system_tools(dry_run=True)
    assert steps[0].status == "created"
    assert "brew install shellcheck" in steps[0].detail


def test_install_system_tools_no_manager_is_actionable(monkeypatch):
    from fettle import init_cmd
    monkeypatch.setattr(init_cmd.shutil, "which", lambda n: None)
    steps = init_cmd.install_system_tools(dry_run=False)
    assert steps[0].status == "action"
    assert "shellcheck" in steps[0].detail


# ─── Host enforcement disclosure (2026-08 audit) ─────────────────────────────


def test_host_enforcement_reports_opencode_notify_only_downgrade(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr(
        doctor, "_which", lambda name: "/bin/x" if name == "opencode" else None)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".fettle.toml").write_text("")

    checks = doctor.check_host_enforcement()

    check = next(item for item in checks if item["name"] == "enforcement:opencode")
    assert check["name"] == "enforcement:opencode"
    assert check["ok"] is True  # informational when nothing enforces
    assert "PostToolUse, Stop" in check["detail"]
    assert "never block" in check["detail"]


def test_host_enforcement_fails_when_enforce_gates_cannot_block(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr(
        doctor, "_which", lambda name: "/bin/x" if name == "opencode" else None)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".fettle.toml").write_text(
        '[gates.verify]\nenabled = true\nmode = "enforce"\n')

    checks = doctor.check_host_enforcement()

    assert checks[0]["ok"] is False
    assert "verify" in checks[0]["detail"]


def test_host_enforcement_silent_when_gap_host_not_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(
        doctor, "_which", lambda name: "/bin/x" if name == "claude" else None)
    monkeypatch.chdir(tmp_path)

    assert doctor.check_host_enforcement() == []


def test_host_enforcement_reports_unsupported_output_filtering(monkeypatch):
    monkeypatch.setattr(doctor, "_which", lambda name: f"/bin/{name}")
    monkeypatch.setattr("fettle.config.load_config", lambda *args: {"gates": {}})

    checks = doctor.check_host_enforcement()

    unsupported = {check["name"]: check for check in checks if "output-filtering" in check["name"]}
    assert unsupported["output-filtering:codex"]["status"] == "unsupported"
    assert unsupported["output-filtering:opencode"]["status"] == "unsupported"
