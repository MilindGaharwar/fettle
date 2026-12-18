"""Historical incident replays; ordinary suites may skip when objects are absent."""

from __future__ import annotations

import hashlib
import json
import os
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

from fettle.mutation_test import load_partition_manifest, write_changed_partition_manifests


ROOT = Path(__file__).parents[1]
Q22A_REPLAY_EVIDENCE = ROOT / "tests/fixtures/q22a_repaired_replay_evidence.json"
RELEASE_SCOPE = "888af8a"
CODE_CHANGE = "ea9cac7"
RELEASE_INCIDENT = "888af8a0a85d12875506be0a7fd6aab395da4108"
RELEASE_REPAIR = "4ee6a798ca4b70b1817c1e2db9564ce524da8338"


def _validate_q22a_replay_evidence(evidence: dict) -> None:
    assert evidence["schema_version"] == "1"
    assert evidence["kind"] == "q22a_repaired_five_pr_replay"
    assert [record["pr"] for record in evidence["records"]] == [94, 91, 88, 86, 85]
    assert [
        (record["files"], record["lines"], record["jobs"])
        for record in evidence["records"]
    ] == [(204, 47324, 256), (5, 1797, 273), (0, 0, 0),
          (202, 46680, 256), (11, 5124, 90)]
    assert [
        record["generation"]["generated"] for record in evidence["records"]
    ] == [44597, 1933, 0, 44025, 5336]
    for record in evidence["records"]:
        generation = record["generation"]
        assert generation["generated"] == generation["canonicalized"]
        assert generation["collisions"] == 0
        fingerprints = generation.get("fingerprints")
        if fingerprints is None:
            continue
        assert len(fingerprints) == generation["generated"]
        assert len(set(fingerprints)) == len(fingerprints)
        assert hashlib.sha256(
            json.dumps(sorted(fingerprints), separators=(",", ":")).encode()
        ).hexdigest() == generation["fingerprint_list_sha256"]


def test_q22a_repaired_replay_evidence_is_complete_and_digest_bound():
    _validate_q22a_replay_evidence(json.loads(Q22A_REPLAY_EVIDENCE.read_text()))


def test_q22a_repaired_replay_evidence_rejects_corrupted_fingerprint():
    evidence = json.loads(Q22A_REPLAY_EVIDENCE.read_text())
    evidence["records"][1]["generation"]["fingerprints"][0] = "0" * 64

    with pytest.raises(AssertionError):
        _validate_q22a_replay_evidence(evidence)


def test_q22a_repaired_replay_evidence_matches_available_history_objects():
    evidence = json.loads(Q22A_REPLAY_EVIDENCE.read_text())
    refs = [value for record in evidence["records"] for value in (
        record["base"], record["head"],
    )]
    _require_objects(*refs)

    for record in evidence["records"]:
        assert subprocess.run(
            ["git", "rev-parse", f'{record["base"]}^{{tree}}'], cwd=ROOT,
            check=True, capture_output=True, text=True,
        ).stdout.strip() == record["base_tree"]
        assert subprocess.run(
            ["git", "rev-parse", f'{record["head"]}^{{tree}}'], cwd=ROOT,
            check=True, capture_output=True, text=True,
        ).stdout.strip() == record["head_tree"]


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


def test_real_code_and_test_change_keeps_mapped_whole_file_scope(tmp_path):
    _require_objects(CODE_CHANGE, f"{CODE_CHANGE}^")
    clone = _clone_at(tmp_path, CODE_CHANGE)
    config = {
        "paths": ["fettle/"], "exclude": [], "advisory_exclude": [],
        "default_chunk_lines": 60, "full_shards": 3,
    }

    paths, changed = write_changed_partition_manifests(
        str(clone), config, tmp_path / "code-manifests", f"{CODE_CHANGE}^",
    )

    manifests = [load_partition_manifest(path) for path in paths]
    assert len(paths) == 131
    assert all(
        sum(item["end"] - item["start"] + 1 for item in manifest["ranges"]) <= 60
        for manifest in manifests
    )
    assert sum(
        item["end"] - item["start"] + 1
        for manifest in manifests for item in manifest["ranges"]
    ) == 7703
    assert changed == [
        "fettle/__init__.py",
        "fettle/config.py",
        "fettle/mutation_baseline.py",
        "fettle/mutation_test.py",
    ]


def test_required_real_history_cannot_skip_missing_objects(monkeypatch, tmp_path):
    monkeypatch.setenv("FETTLE_REQUIRE_REAL_HISTORY", "1")
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: subprocess.CompletedProcess([], 1))

    with pytest.raises(pytest.fail.Exception, match="real-history replay requires commit objects"):
        _require_objects(RELEASE_SCOPE)
