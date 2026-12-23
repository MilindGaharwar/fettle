"""Current-main contract for Q12 group-one preparation."""

from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path

import pytest

from fettle.config_protect import run_check as config_protect_check
from fettle.dispatcher_types import HookContext, HookInput
from fettle.runtime_secret_guard import run_check as runtime_secret_check
from tests.q12_group1_capture import PLACEHOLDER, SYNTHETIC_TOKEN, capture, materialize_files


ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "tests/fixtures/q12_group1_main_38dc370.json"
BASELINE_COMMIT = "38dc370bb624ccb4b3be5b35a4cf6f4d3c966f45"
BASELINE_TREE = "f0f15b9bae7a3bed44a578d6db8618ed7029b0df"
BASELINE_CAPTURE_SHA256 = "3a4f829565da522f78fafa73ce7ad19f2d48511cb95bc9f050167f5304d341d7"
CLASS_COUNTS = {
    "retained_gap": 5,
    "retained_read": 30,
    "existing_guard_decision": 6,
    "ordinary_control": 9,
}
CLASS_DECISIONS = {
    "retained_gap": Counter({"allow": 5}),
    "retained_read": Counter({"allow": 26, "block": 4}),
    "existing_guard_decision": Counter({"advisory": 3, "block": 3}),
    "ordinary_control": Counter({"allow": 9}),
}
REASONS = {
    "unresolved_control_plane_bypass",
    "unresolved_retained_read",
    "resolved_secret_path",
    "recognized_control_plane_write",
    "ordinary_allowed",
}
CLASS_DECISION_REASONS = {
    ("retained_gap", "allow"): {"unresolved_control_plane_bypass"},
    ("retained_read", "allow"): {"unresolved_retained_read"},
    ("retained_read", "block"): {"resolved_secret_path"},
    ("existing_guard_decision", "advisory"): {"recognized_control_plane_write"},
    ("existing_guard_decision", "block"): {"resolved_secret_path"},
    ("ordinary_control", "allow"): {"ordinary_allowed"},
}
SEAM_ID_PREFIXES = {
    "config_protect": ("control-",),
    "runtime_secret_guard": ("secret-",),
}


def _load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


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


def _validate_fixture(fixture: dict) -> None:
    cases = fixture["cases"]
    neighbors = fixture["near_neighbors"]
    assert fixture["schema_version"] == 1
    assert fixture["baseline_commit"] == BASELINE_COMMIT
    assert fixture["baseline_tree"] == BASELINE_TREE
    assert fixture["baseline_capture_sha256"] == BASELINE_CAPTURE_SHA256
    assert fixture["status"] == "preparation_only"
    assert len(cases) == 50
    assert Counter(case["class"] for case in cases) == CLASS_COUNTS
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({case["command"] for case in cases}) == len(cases)
    assert {case["seam"] for case in cases} == {
        "config_protect",
        "runtime_secret_guard",
    }
    assert all(
        case["id"].startswith(SEAM_ID_PREFIXES[case["seam"]]) for case in cases
    )
    assert {case["reason"] for case in cases} == REASONS
    for case in cases:
        expected_reasons = CLASS_DECISION_REASONS.get(
            (case["class"], case["baseline_decision"])
        )
        assert expected_reasons is not None
        assert case["reason"] in expected_reasons
    for class_name, decisions in CLASS_DECISIONS.items():
        assert Counter(
            case["baseline_decision"]
            for case in cases
            if case["class"] == class_name
        ) == decisions
    assert all(
        case["baseline_effective_decision"] == case["baseline_decision"]
        for case in cases
    )
    assert len(neighbors) == 10
    assert len({row["id"] for row in neighbors}) == len(neighbors)
    assert len({row["command"] for row in neighbors}) == len(neighbors)
    assert not ({row["command"] for row in neighbors} & {row["command"] for row in cases})
    assert all(row["reason"] == "ordinary_near_neighbor" for row in neighbors)
    assert all(row["baseline_effective_decision"] == "allow" for row in neighbors)
    assert fixture["future_oracle"] == {
        "status": "pending_dependencies",
        "dependencies": ["Q5", "Q9"],
        "expected_after_field": None,
        "required_observables": [
            "effective_decision",
            "permission_decision",
            "message",
            "exit_status",
        ],
        "constraint": "Do not populate expected outcomes before Q5 and Q9 merge.",
    }


def test_q12_group1_fixture_has_exact_bounded_preparation_scope() -> None:
    _validate_fixture(_load_fixture())


@pytest.mark.parametrize(
    "weaken",
    [
        lambda fixture: fixture["cases"].pop(),
        lambda fixture: fixture["cases"].__setitem__(1, copy.deepcopy(fixture["cases"][0])),
        lambda fixture: fixture["cases"][0].__setitem__("id", fixture["cases"][1]["id"]),
        lambda fixture: fixture["cases"][5].__setitem__("class", "ordinary_control"),
        lambda fixture: fixture["cases"][8].__setitem__("baseline_decision", "block"),
        lambda fixture: fixture["cases"][0].__setitem__("reason", "ordinary_allowed"),
        lambda fixture: fixture["cases"][0].__setitem__("seam", "runtime_secret_guard"),
        lambda fixture: fixture["future_oracle"].__setitem__("expected_after_field", "advisory"),
    ],
    ids=[
        "row-deletion",
        "duplicate-command",
        "duplicate-id",
        "class-relabel",
        "ordinary-block",
        "reason-relabel",
        "seam-relabel",
        "premature-future-outcome",
    ],
)
def test_q12_group1_fixture_rejects_weakened_contract(weaken) -> None:
    fixture = _load_fixture()
    weaken(fixture)
    with pytest.raises(AssertionError):
        _validate_fixture(fixture)


def test_q12_group1_materialization_is_exact_and_redacted(tmp_path) -> None:
    fixture = _load_fixture()
    assert json.dumps(fixture["fixture_files"]).count(PLACEHOLDER) == 2
    materialize_files(tmp_path, fixture["fixture_files"])
    text = "".join(path.read_text(encoding="utf-8") for path in tmp_path.rglob("*") if path.is_file())
    assert PLACEHOLDER not in text
    assert text.count(SYNTHETIC_TOKEN) == 2


def test_q12_group1_owning_seams_match_recorded_decisions(tmp_path) -> None:
    fixture = _load_fixture()
    materialize_files(tmp_path, fixture["fixture_files"])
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


def test_q12_group1_composed_replay_matches_recorded_effective_decisions(tmp_path) -> None:
    fixture = _load_fixture()
    observations = capture(ROOT, fixture, tmp_path)
    expected = {
        row["id"]: row["baseline_effective_decision"]
        for row in [*fixture["cases"], *fixture["near_neighbors"]]
    }
    assert observations == expected
