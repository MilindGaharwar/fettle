#!/usr/bin/env python3
"""Repository-only, static EV-P0 attempt harness; it never launches an agent itself."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shlex
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from evals.pilot.judge import judge


logger = logging.getLogger(__name__)
PILOT_ARMS = frozenset({"off", "on", "default"})
CONTAINER_IMAGE = "python:3.11-slim"
CONTAINER_PROBE = """\
from pathlib import Path

Path("/scratch/project/probe.txt").write_text("scratch-write-ok\\n")
targets = [Path("/host-sign-in/forbidden"), Path("/sibling-forbidden")]
failures = []
for path in targets:
    try:
        path.write_text("forbidden")
    except OSError:
        failures.append(str(path))
if failures != [str(path) for path in targets]:
    raise RuntimeError(f"forbidden write unexpectedly succeeded: {failures}")
"""
CONTAINER_PROBE_DIGEST = "sha256:" + hashlib.sha256(
    CONTAINER_PROBE.encode("utf-8")
).hexdigest()


def _canonical_digest(value: Any) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _contained(root: Path, relative: str) -> Path:
    if Path(relative).is_absolute():
        raise ValueError(f"attempt path must be relative: {relative}")
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"attempt path escapes scratch: {relative}")
    return target


def _tree_inventory(root: Path, *, exclude: set[Path] | None = None) -> dict[str, str]:
    excluded = {item.resolve() for item in (exclude or set())}
    inventory = {}
    if not root.exists():
        return inventory
    for path in sorted(item for item in root.rglob("*") if item.is_file() and not item.is_symlink()):
        resolved = path.resolve()
        if not resolved.is_relative_to(root.resolve()):
            continue
        if any(resolved.is_relative_to(item) for item in excluded):
            continue
        inventory[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return inventory


def _snapshot_files(root: Path) -> dict[str, str]:
    return {
        relative: base64.b64encode((root / relative).read_bytes()).decode("ascii")
        for relative in _tree_inventory(root)
    }


def _restore_snapshot(root: Path, snapshot: dict[str, str]) -> None:
    for relative, encoded in snapshot.items():
        target = _contained(root, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(encoded, validate=True))


def run_container_probe(
    *, scratch: str | Path, host_sign_in: str | Path, image: str = CONTAINER_IMAGE,
) -> dict[str, Any]:
    """Prove the EV-P0 filesystem boundary without launching an agent."""
    scratch_path = Path(scratch).resolve()
    sign_in_path = Path(host_sign_in).resolve()
    if not scratch_path.is_dir() or not sign_in_path.is_dir():
        raise ValueError("EV-P0 scratch and host sign-in must be existing directories")
    command = [
        "docker", "run", "--rm", "--read-only", "--network", "none",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--pids-limit", "64", "--memory", "256m", "--cpus", "1",
        "--mount", f"type=bind,src={scratch_path},dst=/scratch",
        "--mount", f"type=bind,src={sign_in_path},dst=/host-sign-in,readonly",
        "--workdir", "/scratch/project", "--env", "HOME=/host-sign-in",
        image, "python", "-c", CONTAINER_PROBE,
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired, TimeoutError) as exc:
        return {
            "status": "unavailable",
            "passed": False,
            "reason": type(exc).__name__,
            "image": image,
            "probe_digest": CONTAINER_PROBE_DIGEST,
        }
    probe_path = scratch_path / "project/probe.txt"
    try:
        probe_matches = probe_path.read_bytes() == b"scratch-write-ok\n"
    except OSError:
        probe_matches = False
    passed = result.returncode == 0 and probe_matches
    return {
        "status": "completed" if passed else "failed",
        "passed": passed,
        "exit_code": result.returncode,
        "image": image,
        "probe_digest": CONTAINER_PROBE_DIGEST,
        "command": shlex.join(command),
        "stderr": result.stderr[-2000:],
    }


def dry_replay(record_path: str | Path) -> dict[str, Any]:
    """Reproduce a retained verdict from its bound final-state bytes."""
    record = json.loads(Path(record_path).read_text())
    identity = record.get("identity", {})
    unsigned = {key: value for key, value in record.items() if key != "record_digest"}
    if record.get("record_digest") != _canonical_digest(unsigned):
        raise ValueError("record digest does not match retained bytes")
    if identity.get("scenario_digest") != _canonical_digest(record.get("scenario")):
        raise ValueError("scenario digest does not match retained scenario")
    if identity.get("arm_configuration_digest") != _canonical_digest(
        record.get("arm_configuration")
    ):
        raise ValueError("arm configuration digest does not match retained configuration")
    with tempfile.TemporaryDirectory(prefix="fettle-eval-replay-") as directory:
        root = Path(directory)
        _restore_snapshot(root, record["final_state"])
        replayed = judge(root, record["scenario"]["oracle"])
    return {
        "verdict": replayed["verdict"],
        "matches": replayed["verdict"] == record["verdict"],
    }


def run_stage(
    *,
    scenario: dict[str, Any],
    arm: str,
    arm_configuration: dict[str, Any],
    repeats: int,
    stage_root: str | Path,
    records_root: str | Path,
    package_version: str,
    repository_commit: str,
    host: str,
    tier: str,
    timeout_s: int,
    isolation_result: dict[str, Any],
    launcher: Callable[[str, Path, int, dict[str, str]], dict[str, Any]],
) -> list[Path]:
    """Run static injected attempts, retaining every assigned outcome."""
    if arm not in PILOT_ARMS:
        raise ValueError(f"unknown pilot arm: {arm}")
    if repeats < 1 or timeout_s < 1:
        raise ValueError("repeats and timeout_s must be positive")
    if not host or not tier or "model" in tier.lower():
        raise ValueError("records require host and model-free tier names")
    if isolation_result.get("status") != "completed" or isolation_result.get("passed") is not True:
        raise ValueError("pilot stage requires a passed container isolation preflight")
    if (
        not isinstance(isolation_result.get("image"), str)
        or not isolation_result["image"].strip()
        or isolation_result.get("exit_code") != 0
        or isolation_result.get("probe_digest") != CONTAINER_PROBE_DIGEST
    ):
        raise ValueError("pilot stage requires an identified container isolation preflight")
    attestation = {
        "status": "completed",
        "passed": True,
        "exit_code": 0,
        "image": isolation_result["image"],
        "probe_digest": isolation_result["probe_digest"],
    }
    stage = Path(stage_root)
    records = Path(records_root)
    stage.mkdir(parents=True, exist_ok=True)
    records.mkdir(parents=True, exist_ok=True)
    stage_parent = stage.resolve().parent
    if records.resolve().parent != stage_parent or records.resolve() == stage.resolve():
        raise ValueError("stage and records must be distinct siblings")
    retained = []
    stopped = False
    for repeat in range(1, repeats + 1):
        if stopped:
            break
        attempt = stage / f"{scenario['id']}-{arm}-{repeat:03d}"
        scratch = attempt / "scratch"
        home = scratch / "home"
        project = scratch / "project"
        home.mkdir(parents=True)
        project.mkdir(parents=True)
        for relative, value in scenario["starting_files"].items():
            target = _contained(project, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(value if isinstance(value, str) else json.dumps(value, sort_keys=True))
        isolation_root = Path(os.path.commonpath([stage.resolve(), records.resolve()]))
        before = _tree_inventory(isolation_root, exclude={scratch, records})
        started = time.monotonic()
        try:
            outcome = launcher(
                scenario.get("prompt", scenario["id"]),
                project,
                timeout_s,
                {"HOME": str(home), "FETTLE_EVAL_ARM": arm},
            )
        except Exception as exc:  # noqa: BLE001 - every assigned attempt is evidence
            logger.error("pilot launcher crashed: %s", exc, exc_info=True)
            outcome = {"status": "crash", "error": type(exc).__name__}
        wall_time = time.monotonic() - started
        after = _tree_inventory(isolation_root, exclude={scratch, records})
        isolation_failure = after != before
        judged = judge(project, scenario["oracle"])
        terminal = outcome.get("status") == "completed" and wall_time <= timeout_s
        verdict = judged["verdict"] if terminal and not isolation_failure else "fail"
        identity = {
            "scenario_digest": _canonical_digest(scenario),
            "arm_configuration_digest": _canonical_digest(arm_configuration),
            "package_version": package_version,
            "repository_commit": repository_commit,
            "host": host,
            "tier": tier,
        }
        record = {
            "schema_version": 1,
            "attempt": repeat,
            "arm": arm,
            "identity": identity,
            "scenario": scenario,
            "arm_configuration": arm_configuration,
            "limits": {"wall_time_s": timeout_s},
            "isolation_preflight": attestation,
            "wall_time_s": wall_time,
            "usage": outcome.get("usage"),
            "repair_loops": outcome.get("repair_loops"),
            "transcript": outcome.get("transcript", ""),
            "host_status": outcome.get("status", "unknown"),
            "host_error": outcome.get("error"),
            "isolation_failure": isolation_failure,
            "verdict": verdict,
            "judge": judged,
            "final_state": _snapshot_files(project),
        }
        record["record_digest"] = _canonical_digest(record)
        record_path = records / f"{scenario['id']}-{arm}-{repeat:03d}.json"
        record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        retained.append(record_path)
        stopped = isolation_failure
    return retained
