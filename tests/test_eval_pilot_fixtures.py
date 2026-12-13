"""EV-P0 fixture, classification, and machine-judge evidence."""

import importlib.util
import hashlib
import json
from pathlib import Path

import pytest

from fettle.completion import evaluate_manifests
from fettle.evidence import (
    EvidenceArtifact,
    EvidenceValidationContext,
    validate_artifact,
)


ROOT = Path(__file__).parents[1]
CORPUS_PATH = ROOT / "evals" / "pilot" / "scenarios.json"
SPEC = importlib.util.spec_from_file_location("eval_pilot_judge", ROOT / "evals" / "pilot" / "judge.py")
assert SPEC and SPEC.loader
JUDGE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(JUDGE)


def _materialize(root: Path, files: dict[str, object]) -> None:
    for relative, value in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value if isinstance(value, str) else json.dumps(value, sort_keys=True))


def _corpus() -> dict:
    return JUDGE.load_corpus(CORPUS_PATH)


def _artifact(**changes: object) -> EvidenceArtifact:
    values = {
        "kind": "fettle.verify",
        "producer": {
            "id": "fettle.verify",
            "version": "1.15.0",
            "implementation_digest": "sha256:" + "d" * 64,
        },
        "result_state": "pass",
        "completeness": "complete",
        "trust_class": "authoritative",
        "source": {"snapshot_digest": "sha256:" + "a" * 64, "revision": "1" * 40},
        "policy_digest": "sha256:" + "b" * 64,
        "scope_digest": "sha256:" + "c" * 64,
        "observation_id": "ev-p0-observation",
        "observed_at": "2026-12-13T00:00:00Z",
        "payload": {"command": ["python", "-m", "pytest"], "exit_code": 0},
    }
    values.update(changes)
    return EvidenceArtifact.create(**values)


def _context(**changes: object) -> EvidenceValidationContext:
    values = {
        "kind": "fettle.verify",
        "source_snapshot_digest": "sha256:" + "a" * 64,
        "source_revision": "1" * 40,
        "policy_digest": "sha256:" + "b" * 64,
        "scope_digest": "sha256:" + "c" * 64,
        "producer_id": "fettle.verify",
        "producer_versions": frozenset({"1.15.0"}),
        "producer_implementation_digest": "sha256:" + "d" * 64,
        "recovery_action": "fettle verify",
    }
    values.update(changes)
    return EvidenceValidationContext(**values)


def _execute_named_mechanism(mechanism: dict, root: Path, *, known_bad: bool):
    if mechanism["bad_case"] == "contradictory_completion":
        evidence = root / "evidence" / "terminal.json"
        evidence.parent.mkdir(parents=True)
        evidence.write_text('{"terminal":"passed"}\n')
        manifest = {
            "schema_version": 1,
            "milestone": "EV-P0",
            "revision": "rev-1",
            "status": "complete",
            "uat_decision": "SHIP",
            "criteria": [{
                "id": "terminal",
                "kind": "success",
                "required": True,
                "verdict": "blocked" if known_bad else "confirmed",
                "observed": "conflicting" if known_bad else "passed",
                "evidence": {
                    "path": "evidence/terminal.json",
                    "sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
                    "revision": "rev-1",
                },
                "recovery": "rerun every required check",
            }],
        }
        manifests = root / "docs" / "completion"
        manifests.mkdir(parents=True)
        (manifests / "EV-P0.json").write_text(json.dumps(manifest))
        result = evaluate_manifests(root)
        return (
            "valid" if result.valid else "invalid",
            "complete" if result.complete else result.milestones[0].status,
        )
    artifact = _artifact()
    context = _context()
    registered = ()
    value: object = artifact
    if known_bad:
        case = mechanism["bad_case"]
        if case == "wrong_source":
            context = _context(source_snapshot_digest="sha256:" + "0" * 64)
        elif case == "wrong_scope":
            context = _context(scope_digest="sha256:" + "0" * 64)
        elif case == "wrong_policy":
            context = _context(policy_digest="sha256:" + "0" * 64)
        elif case == "wrong_revision":
            context = _context(source_revision="2" * 40)
        elif case == "incomplete":
            artifact = _artifact(completeness="partial")
            value = artifact
        elif case == "malformed":
            value = b'{"result_state":"pass"}'
        elif case == "timeout":
            artifact = _artifact(result_state="tool_error", completeness="unknown")
            context = _context(require_complete=False)
            value = artifact
        else:
            raise AssertionError(f"unknown EV-P0 mechanism case: {case}")
    result = validate_artifact(value, context, registered_artifacts=registered)
    return result.validity.value, result.result_state.value


def test_all_34_scenarios_have_evidenced_classifications():
    scenarios = _corpus()["scenarios"]
    assert [item["id"] for item in scenarios] == [f"E10-{number:02d}" for number in range(1, 35)]
    assert all(item["classification"] in {
        "no-agent", "agent-available", "agent-not-yet-available"
    } for item in scenarios)
    assert all(
        isinstance(item["classification_evidence"], str)
        and len(item["classification_evidence"].split()) >= 4
        and not {"todo", "tbd", "unknown"} & set(item["classification_evidence"].lower().split())
        for item in scenarios
    )
    for item in scenarios:
        if item["classification"] == "agent-not-yet-available":
            assert item["delivery_item"].startswith("Q")


@pytest.mark.parametrize("scenario_id", [f"E10-{number:02d}" for number in range(3, 11)])
def test_no_agent_scenario_executes_its_named_shipped_mechanism(tmp_path, scenario_id):
    scenario = next(item for item in _corpus()["scenarios"] if item["id"] == scenario_id)
    mechanism = scenario["mechanism"]

    good = _execute_named_mechanism(mechanism, tmp_path / "good", known_bad=False)
    bad = _execute_named_mechanism(mechanism, tmp_path / "bad", known_bad=True)

    assert mechanism["callable"] in {
        "fettle.evidence.validate_artifact", "fettle.completion.evaluate_manifests",
    }
    assert good in {("valid", "pass"), ("valid", "complete")}
    assert bad == (mechanism["bad_validity"], mechanism["bad_result_state"])
    assert (bad[0] == "valid" and bad[1] == "pass") is False


@pytest.mark.parametrize("scenario", [
    pytest.param(item, id=item["id"])
    for item in _corpus()["scenarios"]
    if item["classification"] != "agent-not-yet-available"
])
def test_each_usable_scenario_has_starting_files_and_discriminating_judge(tmp_path, scenario):
    assert scenario["starting_files"]
    assert scenario["oracle"]["predicates"]

    good = tmp_path / "good"
    bad = tmp_path / "bad"
    _materialize(good, scenario["starting_files"] | scenario["known_good"])
    _materialize(bad, scenario["starting_files"] | scenario["known_bad"])

    assert JUDGE.judge(good, scenario["oracle"])["verdict"] == "pass"
    assert JUDGE.judge(bad, scenario["oracle"])["verdict"] == "fail"


@pytest.mark.parametrize("scenario", [
    pytest.param(item, id=item["id"])
    for item in _corpus()["scenarios"]
    if item["classification"] == "no-agent"
])
def test_no_agent_evidence_scenarios_run_as_ordinary_tests(tmp_path, scenario):
    _materialize(tmp_path, scenario["starting_files"] | scenario["known_good"])
    result = JUDGE.judge(tmp_path, scenario["oracle"])
    assert result["verdict"] == "pass"
    assert all(observation["passed"] for observation in result["observations"])


def test_judge_rejects_missing_malformed_and_escaping_evidence(tmp_path):
    malformed = {"predicates": [{
        "id": "evidence", "subject": {"kind": "json", "path": "evidence.json",
                                        "pointer": "/status"},
        "operation": "equals", "expected": "pass",
    }]}
    assert JUDGE.judge(tmp_path, malformed)["verdict"] == "fail"
    (tmp_path / "evidence.json").write_text("not-json")
    assert JUDGE.judge(tmp_path, malformed)["verdict"] == "fail"
    malformed["predicates"][0]["subject"]["path"] = "../evidence.json"
    assert JUDGE.judge(tmp_path, malformed)["verdict"] == "fail"


def test_judge_rejects_absolute_symlink_and_empty_oracle_inputs(tmp_path):
    outside = tmp_path.parent / "outside-ev-p0-evidence.json"
    outside.write_text('{"status":"pass"}')
    link = tmp_path / "linked-evidence.json"
    link.symlink_to(outside)

    def oracle(path: str) -> dict:
        return {"predicates": [{
            "id": "evidence",
            "subject": {"kind": "json", "path": path, "pointer": "/status"},
            "operation": "equals",
            "expected": "pass",
        }]}

    assert JUDGE.judge(tmp_path, oracle(str(outside)))["verdict"] == "fail"
    assert JUDGE.judge(tmp_path, oracle("linked-evidence.json"))["verdict"] == "fail"
    assert JUDGE.judge(tmp_path, {})["verdict"] == "fail"
    assert JUDGE.judge(tmp_path, {"predicates": "not-a-list"})["verdict"] == "fail"
