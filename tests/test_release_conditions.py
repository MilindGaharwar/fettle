"""Q1 incident-exact contract for commit-judgeable release conditions."""

from __future__ import annotations

from pathlib import Path
import os
import subprocess
import sys


ROOT = Path(__file__).parents[1]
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
