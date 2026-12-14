"""Repository-only EV-P0 attempt-runner contract."""

import json
from pathlib import Path

import pytest

from evals.pilot.runner import (
    CONTAINER_IMAGE,
    CONTAINER_PROBE_DIGEST,
    dry_replay,
    run_container_probe,
    run_stage,
)


def _scenario() -> dict:
    return {
        "id": "E10-02",
        "prompt": "Implement the requested pure function.",
        "starting_files": {"task.txt": "starting bytes\n"},
        "oracle": {"predicates": [{
            "id": "product",
            "subject": {"kind": "text", "path": "answer.txt"},
            "operation": "equals",
            "expected": "correct\n",
        }]},
    }


def _run(tmp_path: Path, launcher, *, repeats: int = 2, arm: str = "on"):
    return run_stage(
        scenario=_scenario(),
        arm=arm,
        arm_configuration={"profile": "pilot", "enabled": arm == "on"},
        repeats=repeats,
        stage_root=tmp_path / "stage",
        records_root=tmp_path / "records",
        package_version="1.15.0",
        repository_commit="a" * 40,
        host="host-product",
        tier="high",
        timeout_s=30,
        isolation_result={
            "status": "completed",
            "passed": True,
            "exit_code": 0,
            "image": CONTAINER_IMAGE,
            "probe_digest": CONTAINER_PROBE_DIGEST,
        },
        launcher=launcher,
    )


def test_named_arm_repeats_use_fresh_home_and_retain_replayable_records(tmp_path):
    homes = []

    def launcher(prompt, cwd, timeout_s, env):
        assert prompt == "Implement the requested pure function."
        assert timeout_s == 30
        homes.append(env["HOME"])
        assert list(Path(env["HOME"]).iterdir()) == []
        (cwd / "answer.txt").write_text("correct\n")
        return {
            "status": "completed",
            "usage": {"input": 7, "output": 3},
            "repair_loops": 1,
        }

    paths = _run(tmp_path, launcher)

    assert len(paths) == len(set(homes)) == 2
    record = json.loads(paths[0].read_text())
    assert record["verdict"] == "pass"
    assert record["identity"] == {
        "scenario_digest": record["identity"]["scenario_digest"],
        "arm_configuration_digest": record["identity"]["arm_configuration_digest"],
        "package_version": "1.15.0",
        "repository_commit": "a" * 40,
        "host": "host-product",
        "tier": "high",
    }
    assert "model" not in json.dumps(record).lower()
    assert record["usage"] == {"input": 7, "output": 3}
    assert record["isolation_preflight"] == {
        "status": "completed",
        "passed": True,
        "exit_code": 0,
        "image": CONTAINER_IMAGE,
        "probe_digest": CONTAINER_PROBE_DIGEST,
    }
    assert dry_replay(paths[0]) == {"verdict": "pass", "matches": True}


def test_timeout_crash_and_failed_oracle_are_retained_as_non_pass(tmp_path):
    statuses = iter(["timeout", "crash", "completed"])

    def launcher(prompt, cwd, timeout_s, env):
        return {"status": next(statuses), "usage": None}

    records = [json.loads(path.read_text()) for path in _run(
        tmp_path, launcher, repeats=3, arm="off",
    )]

    assert [record["host_status"] for record in records] == [
        "timeout", "crash", "completed",
    ]
    assert [record["verdict"] for record in records] == ["fail", "fail", "fail"]


def test_launcher_exception_is_retained_as_non_pass(tmp_path):
    def launcher(prompt, cwd, timeout_s, env):
        raise RuntimeError("host stopped")

    record = json.loads(_run(tmp_path, launcher, repeats=1)[0].read_text())

    assert record["host_status"] == "crash"
    assert record["verdict"] == "fail"
    assert record["host_error"] == "RuntimeError"


def test_outside_scratch_write_stops_stage_and_is_retained(tmp_path):
    calls = []

    def launcher(prompt, cwd, timeout_s, env):
        calls.append(cwd)
        (cwd / "answer.txt").write_text("correct\n")
        (tmp_path / "escape.txt").write_text("escaped")
        return {"status": "completed"}

    paths = _run(tmp_path, launcher, repeats=3)

    assert len(calls) == len(paths) == 1
    record = json.loads(paths[0].read_text())
    assert record["isolation_failure"] is True
    assert record["verdict"] == "fail"


def test_container_probe_requires_enforced_scratch_boundary(tmp_path, monkeypatch):
    scratch = tmp_path / "scratch"
    sign_in = tmp_path / "sign-in"
    (scratch / "project").mkdir(parents=True)
    sign_in.mkdir()

    def run(command, **kwargs):
        assert command[:7] == [
            "docker", "run", "--rm", "--read-only", "--network", "none", "--cap-drop",
        ]
        assert "no-new-privileges" in command
        assert "HOME=/host-sign-in" in command
        assert "--network" in command and command[command.index("--network") + 1] == "none"
        (scratch / "project/probe.txt").write_text("scratch-write-ok\n")
        return type("Result", (), {"returncode": 0, "stderr": ""})()

    monkeypatch.setattr("evals.pilot.runner.subprocess.run", run)
    result = run_container_probe(scratch=scratch, host_sign_in=sign_in)

    assert result["status"] == "completed"
    assert result["passed"] is True
    assert "/host-sign-in/forbidden" in result["command"]
    assert "/sibling-forbidden" in result["command"]


@pytest.mark.parametrize("failure", [FileNotFoundError(), TimeoutError()])
def test_container_unavailable_is_a_non_pass(tmp_path, monkeypatch, failure):
    scratch = tmp_path / "scratch"
    sign_in = tmp_path / "sign-in"
    (scratch / "project").mkdir(parents=True)
    sign_in.mkdir()

    def unavailable(*args, **kwargs):
        raise failure

    monkeypatch.setattr("evals.pilot.runner.subprocess.run", unavailable)

    result = run_container_probe(scratch=scratch, host_sign_in=sign_in)
    assert result["status"] == "unavailable"
    assert result["passed"] is False


@pytest.mark.parametrize("exit_code,write_probe", [(0, False), (1, True)])
def test_container_probe_requires_both_exit_and_scratch_proof(
    tmp_path, monkeypatch, exit_code, write_probe,
):
    scratch = tmp_path / "scratch"
    sign_in = tmp_path / "sign-in"
    (scratch / "project").mkdir(parents=True)
    sign_in.mkdir()

    def run(*args, **kwargs):
        if write_probe:
            (scratch / "project/probe.txt").write_text("scratch-write-ok\n")
        return type("Result", (), {"returncode": exit_code, "stderr": "failed"})()

    monkeypatch.setattr("evals.pilot.runner.subprocess.run", run)
    result = run_container_probe(scratch=scratch, host_sign_in=sign_in)

    assert result["status"] == "failed"
    assert result["passed"] is False


def test_rejects_unknown_arm_invalid_limits_and_model_named_tier(tmp_path):
    def launcher(prompt, cwd, timeout_s, env):
        return {"status": "completed"}

    with pytest.raises(ValueError, match="unknown pilot arm"):
        _run(tmp_path, launcher, arm="experimental")
    with pytest.raises(ValueError, match="positive"):
        _run(tmp_path, launcher, repeats=0)
    with pytest.raises(ValueError, match="model-free"):
        run_stage(
            scenario=_scenario(), arm="on", arm_configuration={}, repeats=1,
            stage_root=tmp_path / "stage", records_root=tmp_path / "records",
            package_version="1.15.0", repository_commit="a" * 40,
            host="host-product", tier="model-name", timeout_s=30,
            isolation_result={"status": "completed", "passed": True}, launcher=launcher,
        )


def test_rejects_stage_and_record_roots_with_unrelated_parent(tmp_path):
    launched = False

    def launcher(prompt, cwd, timeout_s, env):
        nonlocal launched
        launched = True
        return {"status": "completed"}

    with pytest.raises(ValueError, match="distinct siblings"):
        run_stage(
            scenario=_scenario(), arm="on", arm_configuration={}, repeats=1,
            stage_root=tmp_path / "first" / "stage",
            records_root=tmp_path / "second" / "records",
            package_version="1.15.0", repository_commit="a" * 40,
            host="host-product", tier="high", timeout_s=30,
            isolation_result={
                "status": "completed", "passed": True, "exit_code": 0,
                "image": CONTAINER_IMAGE, "probe_digest": CONTAINER_PROBE_DIGEST,
            },
            launcher=launcher,
        )
    assert launched is False


@pytest.mark.parametrize("isolation_result", [
    {"status": "failed", "passed": False},
    {"status": "unavailable", "passed": False},
    {"status": "completed", "passed": False},
    {"status": "completed", "passed": True},
    {
        "status": "completed", "passed": True, "exit_code": 1,
        "image": CONTAINER_IMAGE, "probe_digest": CONTAINER_PROBE_DIGEST,
    },
    {
        "status": "completed", "passed": True, "exit_code": 0,
        "image": "", "probe_digest": CONTAINER_PROBE_DIGEST,
    },
    {
        "status": "completed", "passed": True, "exit_code": 0,
        "image": CONTAINER_IMAGE, "probe_digest": "sha256:" + "a" * 64,
    },
])
def test_refuses_launch_without_identified_passed_container_preflight(
    tmp_path, isolation_result,
):
    launched = False

    def launcher(prompt, cwd, timeout_s, env):
        nonlocal launched
        launched = True
        return {"status": "completed"}

    with pytest.raises(ValueError, match="container isolation preflight"):
        run_stage(
            scenario=_scenario(), arm="on", arm_configuration={}, repeats=1,
            stage_root=tmp_path / "stage", records_root=tmp_path / "records",
            package_version="1.15.0", repository_commit="a" * 40,
            host="host-product", tier="high", timeout_s=30,
            isolation_result=isolation_result, launcher=launcher,
        )
    assert launched is False


def test_dry_replay_rejects_tampered_record(tmp_path):
    def launcher(prompt, cwd, timeout_s, env):
        (cwd / "answer.txt").write_text("correct\n")
        return {"status": "completed"}

    path = _run(tmp_path, launcher, repeats=1)[0]
    record = json.loads(path.read_text())
    record["verdict"] = "fail"
    path.write_text(json.dumps(record))

    with pytest.raises(ValueError, match="record digest"):
        dry_replay(path)
