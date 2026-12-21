"""Static current-main observations for Q12 group 1 preparation."""

import json
from pathlib import Path

from fettle.config_protect import run_check as config_protect_check
from fettle.dispatcher_types import HookContext, HookInput
from fettle.runtime_secret_guard import run_check as runtime_secret_check


ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "tests/fixtures/q12_group1_main_38dc370.json"
BASELINE_COMMIT = "38dc370bb624ccb4b3be5b35a4cf6f4d3c966f45"


def _context(root: Path, command: str) -> HookContext:
    return HookContext(
        input=HookInput(
            hook_event_name="PreToolUse",
            tool_name="Bash",
            tool_input={"command": command},
            cwd=root,
            session_id="q12-group1-preparation",
            raw={},
            invocation_cwd=root,
        ),
        config={},
        plugin_root=root,
        hook_start_monotonic=0.0,
        global_deadline_monotonic=999.0,
    )


def _load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _materialize_files(root: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        content = content.replace(
            "synthetic_github_token",
            "ghp_" + "1234567890abcdefghijklmnopqrstuvwxyz",
        )
        target.write_text(content, encoding="utf-8")


def test_q12_group1_fixture_has_bounded_preparation_scope() -> None:
    fixture = _load_fixture()
    cases = fixture["cases"]

    assert fixture["schema_version"] == 1
    assert fixture["baseline_commit"] == BASELINE_COMMIT
    assert fixture["status"] == "preparation_only"
    assert len(cases) >= 30
    assert len({case["id"] for case in cases}) == len(cases)
    assert {case["seam"] for case in cases} == {
        "config_protect",
        "runtime_secret_guard",
    }
    assert {case["class"] for case in cases} == {
        "retained_gap",
        "retained_read",
        "existing_guard_decision",
        "ordinary_control",
    }
    assert {case["baseline_decision"] for case in cases} <= {
        "allow",
        "advisory",
        "block",
    }
    assert sum(case["class"] == "retained_gap" for case in cases) == 5
    assert sum(case["class"] == "retained_read" for case in cases) == 30
    assert sum(case["class"] == "ordinary_control" for case in cases) >= 7


def test_q12_group1_fixture_replays_current_main_without_running_commands(tmp_path) -> None:
    fixture = _load_fixture()
    _materialize_files(tmp_path, fixture["fixture_files"])
    checks = {
        "config_protect": config_protect_check,
        "runtime_secret_guard": runtime_secret_check,
    }

    observations = {
        case["id"]: checks[case["seam"]](
            _context(tmp_path, case["command"])
        ).decision.value
        for case in fixture["cases"]
    }

    assert observations == {
        case["id"]: case["baseline_decision"] for case in fixture["cases"]
    }
