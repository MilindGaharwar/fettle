"""Historical incident replays; ordinary suites may skip when objects are absent."""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

from fettle.mutation_test import load_partition_manifest, write_changed_partition_manifests


ROOT = Path(__file__).parents[1]
RELEASE_SCOPE = "888af8a"
CODE_CHANGE = "ea9cac7"
RELEASE_INCIDENT = "888af8a0a85d12875506be0a7fd6aab395da4108"
RELEASE_REPAIR = "4ee6a798ca4b70b1817c1e2db9564ce524da8338"


def _require_objects(*refs: str) -> None:
    missing = [
        ref for ref in refs
        if subprocess.run(
            ["git", "cat-file", "-e", f"{ref}^{{commit}}"],
            cwd=ROOT, capture_output=True, check=False,
        ).returncode
    ]
    if not missing:
        return
    message = f"real-history replay requires commit objects: {', '.join(missing)}"
    if os.environ.get("FETTLE_REQUIRE_REAL_HISTORY") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _clone_at(tmp_path: Path, ref: str) -> Path:
    clone = tmp_path / ref
    subprocess.run(
        ["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)], check=True,
    )
    subprocess.run(["git", "checkout", "-q", ref], cwd=clone, check=True)
    return clone


def _archive(ref: str, destination: Path) -> None:
    archive = subprocess.run(
        ["git", "archive", "--format=tar", ref], cwd=ROOT,
        check=True, capture_output=True,
    ).stdout
    with tarfile.open(fileobj=BytesIO(archive), mode="r:") as bundle:
        bundle.extractall(destination, filter="data")


def _check_release(candidate: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "fettle.release_conditions", "--root", str(candidate)],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True, text=True,
    )


def test_real_release_history_replays_incident_and_repair(tmp_path):
    _require_objects(RELEASE_INCIDENT, RELEASE_REPAIR)
    incident = tmp_path / "historical-incident"
    repaired = tmp_path / "historical-repair"
    incident.mkdir()
    repaired.mkdir()
    _archive(RELEASE_INCIDENT, incident)
    _archive(RELEASE_REPAIR, repaired)

    incident_result = _check_release(incident)
    repaired_result = _check_release(repaired)

    assert incident_result.returncode == 1
    assert incident_result.stderr.strip() == (
        "missing authored release notes: docs/engagement/v1.15.0-release-notes.md"
    )
    assert repaired_result.returncode == 0, repaired_result.stderr
    assert "release conditions passed for v1.15.0" in repaired_result.stdout


def test_real_release_commit_version_pair_is_the_only_python_zero_scope(tmp_path):
    _require_objects(RELEASE_SCOPE, f"{RELEASE_SCOPE}^")
    clone = _clone_at(tmp_path, RELEASE_SCOPE)
    config = {
        "paths": ["fettle/"], "exclude": [], "advisory_exclude": [],
        "default_chunk_lines": 60, "full_shards": 1,
    }

    paths, changed = write_changed_partition_manifests(
        str(clone), config, tmp_path / "release-manifests", f"{RELEASE_SCOPE}^",
    )

    assert paths == []
    assert changed == []

    with (clone / "fettle/__init__.py").open("a") as stream:
        stream.write("\nREVIEW_RETURN_REGRESSION = True\n")
    paths, changed = write_changed_partition_manifests(
        str(clone), config, tmp_path / "extra-line-manifests", f"{RELEASE_SCOPE}^",
    )

    assert len(paths) == 1
    assert changed == ["fettle/__init__.py"]


def test_real_code_change_job_count_uses_selected_line_budget(tmp_path):
    _require_objects(CODE_CHANGE, f"{CODE_CHANGE}^")
    clone = _clone_at(tmp_path, CODE_CHANGE)
    config = {
        "paths": ["fettle/"], "exclude": [], "advisory_exclude": [],
        "default_chunk_lines": 60, "full_shards": 3,
    }

    paths, changed = write_changed_partition_manifests(
        str(clone), config, tmp_path / "code-manifests", f"{CODE_CHANGE}^",
    )

    assert len(paths) == 3
    assert all(
        sum(item["end"] - item["start"] + 1 for item in load_partition_manifest(path)["ranges"]) <= 60
        for path in paths
    )
    assert changed == ["fettle/mutation_test.py"]


def test_required_real_history_cannot_skip_missing_objects(monkeypatch, tmp_path):
    monkeypatch.setenv("FETTLE_REQUIRE_REAL_HISTORY", "1")
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: subprocess.CompletedProcess([], 1))

    with pytest.raises(pytest.fail.Exception, match="real-history replay requires commit objects"):
        _require_objects(RELEASE_SCOPE)
