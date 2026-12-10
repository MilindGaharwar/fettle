"""Q1 incident-exact contract for commit-judgeable release conditions."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import os
import subprocess
import sys
import tarfile

import pytest


ROOT = Path(__file__).parents[1]
INCIDENT = "888af8a0a85d12875506be0a7fd6aab395da4108"
REPAIRED = "4ee6a798ca4b70b1817c1e2db9564ce524da8338"
def _release_candidate(destination: Path) -> None:
    (destination / "fettle").mkdir(parents=True)
    (destination / "docs" / "engagement").mkdir(parents=True)
    (destination / "pyproject.toml").write_text(
        '[project]\nname = "finefettle"\nversion = "1.15.0"\n', encoding="utf-8",
    )
    (destination / "fettle" / "__init__.py").write_text(
        '__version__ = "1.15.0"\n', encoding="utf-8",
    )
    (destination / "CITATION.cff").write_text(
        "version: 1.15.0\ndate-released: 2026-12-10\n", encoding="utf-8",
    )
    (destination / "CHANGELOG.md").write_text(
        "# Changelog\n\n## v1.15.0 — Release\n\n**Released 2026-12-10**\n",
        encoding="utf-8",
    )
    (destination / "docs" / "engagement" / "v1.15.0-release-notes.md").write_text(
        "# v1.15.0 release notes\n", encoding="utf-8",
    )


def _archive(ref: str, destination: Path) -> None:
    archive = subprocess.run(
        ["git", "archive", "--format=tar", ref],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=BytesIO(archive), mode="r:") as bundle:
        bundle.extractall(destination, filter="data")


def _has_commit(ref: str) -> bool:
    try:
        return subprocess.run(
            ["git", "cat-file", "-e", f"{ref}^{{commit}}"],
            cwd=ROOT,
            capture_output=True,
            check=False,
        ).returncode == 0
    except FileNotFoundError:
        return False


def _check(candidate: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "fettle.release_conditions",
            "--root",
            str(candidate),
            *arguments,
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def test_incident_commit_fails_for_missing_authored_release_notes(tmp_path):
    candidate = tmp_path / "incident"
    candidate.mkdir()
    _release_candidate(candidate)
    (candidate / "docs" / "engagement" / "v1.15.0-release-notes.md").unlink()

    result = _check(candidate)

    assert result.returncode == 1
    assert "docs/engagement/v1.15.0-release-notes.md" in result.stderr


def test_repaired_release_commit_passes_all_commit_conditions(tmp_path):
    candidate = tmp_path / "repaired"
    candidate.mkdir()
    _release_candidate(candidate)

    result = _check(candidate)

    assert result.returncode == 0, result.stderr
    assert "release conditions passed for v1.15.0" in result.stdout


def test_unreleased_top_heading_passes_trivially(tmp_path):
    candidate = tmp_path / "ordinary-change"
    (candidate / "fettle").mkdir(parents=True)
    (candidate / "pyproject.toml").write_text(
        '[project]\nname = "finefettle"\nversion = "9.9.9"\n', encoding="utf-8",
    )
    (candidate / "fettle" / "__init__.py").write_text(
        '__version__ = "different"\n', encoding="utf-8",
    )
    (candidate / "CITATION.cff").write_text("version: another\n", encoding="utf-8")
    (candidate / "CHANGELOG.md").write_text(
        "# Changelog\n\n## Unreleased\n\n- Work in progress.\n", encoding="utf-8",
    )

    result = _check(candidate)

    assert result.returncode == 0, result.stderr
    assert "not applicable: top changelog heading is Unreleased" in result.stdout


def test_tagged_release_cannot_treat_unreleased_as_not_applicable(tmp_path):
    candidate = tmp_path / "tagged-unreleased"
    (candidate / "fettle").mkdir(parents=True)
    (candidate / "pyproject.toml").write_text(
        '[project]\nname = "finefettle"\nversion = "9.9.9"\n', encoding="utf-8",
    )
    (candidate / "fettle" / "__init__.py").write_text(
        '__version__ = "9.9.9"\n', encoding="utf-8",
    )
    (candidate / "CITATION.cff").write_text("version: 9.9.9\n", encoding="utf-8")
    (candidate / "CHANGELOG.md").write_text(
        "# Changelog\n\n## Unreleased\n\n- Work in progress.\n", encoding="utf-8",
    )

    result = _check(candidate, "--expected-version", "9.9.9")

    assert result.returncode == 1
    assert "expected released changelog heading v9.9.9" in result.stderr


def test_released_heading_requires_three_equal_versions_and_date(tmp_path):
    candidate = tmp_path / "bad-versions"
    (candidate / "fettle").mkdir(parents=True)
    (candidate / "docs" / "engagement").mkdir(parents=True)
    (candidate / "pyproject.toml").write_text(
        '[project]\nname = "finefettle"\nversion = "2.0.0"\n', encoding="utf-8",
    )
    (candidate / "fettle" / "__init__.py").write_text(
        '__version__ = "2.0.1"\n', encoding="utf-8",
    )
    (candidate / "CITATION.cff").write_text(
        "version: 2.0.2\ndate-released: 2026-12-10\n", encoding="utf-8",
    )
    (candidate / "CHANGELOG.md").write_text(
        "# Changelog\n\n## v2.0.0 — Candidate\n\n- No release date.\n", encoding="utf-8",
    )
    (candidate / "docs" / "engagement" / "v2.0.0-release-notes.md").write_text(
        "# Notes\n", encoding="utf-8",
    )

    result = _check(candidate)

    assert result.returncode == 1
    assert "version disagreement" in result.stderr
    assert "dated top changelog heading" in result.stderr


def test_date_from_older_release_cannot_satisfy_top_heading(tmp_path):
    candidate = tmp_path / "stale-date"
    (candidate / "fettle").mkdir(parents=True)
    (candidate / "docs" / "engagement").mkdir(parents=True)
    (candidate / "pyproject.toml").write_text(
        '[project]\nname = "finefettle"\nversion = "2.0.0"\n', encoding="utf-8",
    )
    (candidate / "fettle" / "__init__.py").write_text(
        '__version__ = "2.0.0"\n', encoding="utf-8",
    )
    (candidate / "CITATION.cff").write_text(
        "version: 2.0.0\ndate-released: 2026-12-10\n", encoding="utf-8",
    )
    (candidate / "CHANGELOG.md").write_text(
        "# Changelog\n\n## v2.0.0 — Candidate\n\n- Missing date.\n\n"
        "## v1.9.0 — Older\n\n**Released 2026-12-10**\n",
        encoding="utf-8",
    )
    (candidate / "docs" / "engagement" / "v2.0.0-release-notes.md").write_text(
        "# Notes\n", encoding="utf-8",
    )

    result = _check(candidate)

    assert result.returncode == 1
    assert "dated top changelog heading" in result.stderr


def test_release_condition_files_must_not_be_symlinks(tmp_path):
    candidate = tmp_path / "symlinked-notes"
    candidate.mkdir()
    _release_candidate(candidate)
    notes = candidate / "docs" / "engagement" / "v1.15.0-release-notes.md"
    outside = tmp_path / "outside-notes.md"
    outside.write_text(notes.read_text(encoding="utf-8"), encoding="utf-8")
    notes.unlink()
    notes.symlink_to(outside)

    result = _check(candidate)

    assert result.returncode == 1
    assert "must be a regular in-tree file" in result.stderr


def test_real_release_history_replays_incident_and_repair(tmp_path):
    missing = [ref for ref in (INCIDENT, REPAIRED) if not _has_commit(ref)]
    if missing:
        message = f"release-history replay requires commit objects: {', '.join(missing)}"
        if os.environ.get("FETTLE_REQUIRE_RELEASE_HISTORY") == "1":
            pytest.fail(message)
        pytest.skip(message)

    incident = tmp_path / "historical-incident"
    repaired = tmp_path / "historical-repair"
    incident.mkdir()
    repaired.mkdir()
    _archive(INCIDENT, incident)
    _archive(REPAIRED, repaired)

    incident_result = _check(incident)
    repaired_result = _check(repaired)

    assert incident_result.returncode == 1
    assert incident_result.stderr.strip() == (
        "missing authored release notes: docs/engagement/v1.15.0-release-notes.md"
    )
    assert repaired_result.returncode == 0, repaired_result.stderr
    assert "release conditions passed for v1.15.0" in repaired_result.stdout


def test_required_release_history_cannot_skip_missing_objects(tmp_path, monkeypatch):
    monkeypatch.setenv("FETTLE_REQUIRE_RELEASE_HISTORY", "1")
    monkeypatch.setattr(__name__ + "._has_commit", lambda _ref: False)

    with pytest.raises(pytest.fail.Exception, match="release-history replay requires commit objects"):
        test_real_release_history_replays_incident_and_repair(tmp_path)


def test_release_history_without_git_obeys_optional_and_required_modes(
    tmp_path, monkeypatch,
):
    def no_git(*_args, **_kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", no_git)
    with pytest.raises(pytest.skip.Exception, match="release-history replay requires commit objects"):
        test_real_release_history_replays_incident_and_repair(tmp_path)

    monkeypatch.setenv("FETTLE_REQUIRE_RELEASE_HISTORY", "1")
    with pytest.raises(pytest.fail.Exception, match="release-history replay requires commit objects"):
        test_real_release_history_replays_incident_and_repair(tmp_path)
