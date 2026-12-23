"""Tests for fettle/verify_gate.py — [gates.verify] verification gate (S7.1).

The `fettle verify` runner is exercised against tiny real projects in
tmp_path using a fast custom test_command (no nested pytest for the
happy paths); one integration test runs real pytest end to end.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from fettle.dispatcher_types import Decision, HookContext, HookInput
from fettle.evidence import parse_artifact
from fettle.verify_gate import (
    EVIDENCE_RELPATH,
    STAMP_RELPATH,
    ResultState,
    SourceStateError,
    impacted_tests,
    run_check,
    run_verify,
)

CLI = [sys.executable, "-m", "fettle.cli"]


def _project(tmp_path: Path, test_command: str) -> Path:
    _git_repo(tmp_path)
    (tmp_path / ".fettle.toml").write_text(
        f'[profile]\ntest_command = "{test_command}"\n'
    )
    _commit_all(tmp_path)
    return tmp_path


def _passing_project(tmp_path: Path) -> Path:
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_pass.py").write_text("def test_pass():\n    assert True\n")
    return _project(tmp_path, f"{sys.executable} -m pytest tests")


def _cfg(**tests) -> dict:
    base = {"enabled": True, "mode": "advisory", "scope": "impacted",
            "timeout_s": 30, "parallel": False}
    base.update(tests)
    return {"gates": {"verify": base}}


def _write_edits(state: Path, files: list[str]) -> Path:
    state.mkdir(parents=True, exist_ok=True)
    edits = state / "edits.jsonl"
    with open(edits, "w") as fh:
        for f in files:
            fh.write(json.dumps({"file": f, "ts": time.time(),
                                 "tool": "Edit", "tested": False}) + "\n")
    return edits


def _git_repo(path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@fettle.invalid"], cwd=path, check=True,
    )
    subprocess.run(["git", "config", "user.name", "T"], cwd=path, check=True)
    (path / ".gitignore").write_text(
        ".fettle/\n.pytest_cache/\n__pycache__/\n*.pyc\nstate/\n"
    )
    return path


def _commit_all(path: Path) -> None:
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=path, check=True)


def _pytest_config():
    from fettle.test_discovery import TestConfig

    return TestConfig(
        framework="pytest", command=f"{sys.executable} -m pytest tests/",
        test_roots=["tests"],
    )


class TestImpactedMapping:
    def test_impl_file_maps_to_convention_tests(self, tmp_path):
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_widget.py").write_text("")
        hits = impacted_tests(str(tmp_path), [str(tmp_path / "pkg_widget/../widget.py")],
                              ["tests"])
        assert hits == ["tests/test_widget.py"]

    def test_edited_test_file_maps_to_itself(self, tmp_path):
        hits = impacted_tests(str(tmp_path), [str(tmp_path / "tests" / "test_x.py")],
                              ["tests"])
        assert hits == ["tests/test_x.py"]

    def test_suffix_convention(self, tmp_path):
        (tmp_path / "spec").mkdir()
        (tmp_path / "spec" / "widget_test.py").write_text("")
        hits = impacted_tests(str(tmp_path), [str(tmp_path / "widget.py")], ["spec"])
        assert hits == ["spec/widget_test.py"]

    def test_outside_project_ignored(self, tmp_path):
        assert impacted_tests(str(tmp_path / "repo"), ["/elsewhere/x.py"], ["tests"]) == []

    def test_no_match_returns_empty(self, tmp_path):
        (tmp_path / "tests").mkdir()
        assert impacted_tests(str(tmp_path), [str(tmp_path / "orphan.py")], ["tests"]) == []


class TestRunVerify:
    def test_green_run_writes_ok_stamp(self, tmp_path):
        repo = _passing_project(tmp_path)
        stamp = run_verify(str(repo), _cfg())
        assert stamp["ok"] and stamp["exit_code"] == 0
        assert stamp["evidence_id"].startswith("ev-")
        on_disk = json.loads((repo / STAMP_RELPATH).read_text())
        assert on_disk["ok"] is True

    def test_green_run_writes_bound_canonical_sidecar_and_reference(self, tmp_path):
        repo = _passing_project(tmp_path)

        stamp = run_verify(str(repo), _cfg(), session_id="sess-1")
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert stamp["canonical_evidence"]["artifact_digest"] == artifact.artifact_digest
        assert stamp["canonical_observation_id"] == artifact.observation_id
        assert artifact.result_state == "pass"
        assert artifact.completeness == "complete"
        assert artifact.source["snapshot_digest"].startswith("sha256:")
        assert artifact.policy_digest == stamp["canonical_evidence"]["expected"]["policy_digest"]
        assert artifact.scope_digest == stamp["canonical_evidence"]["expected"]["scope_digest"]
        assert artifact.observation_id
        assert set(artifact.payload) == {"argv", "exit_code", "scope", "tests"}

    def test_canonical_sidecar_write_failure_cannot_leave_green_run(self, tmp_path):
        repo = _passing_project(tmp_path)

        with patch(
            "fettle.verify_gate._write_bytes_atomic",
            side_effect=[OSError("disk full"), None],
        ):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-1")

        assert stamp["ok"] is False
        assert stamp["canonical_evidence_error"] == "unavailable"
        assert "canonical evidence" in stamp["error"]
        assert not (repo / EVIDENCE_RELPATH).exists()

    def test_stamp_write_failure_cannot_make_new_sidecar_authoritative(self, tmp_path):
        repo = _passing_project(tmp_path)
        src = repo / "src.py"
        src.write_text("x = 1\n")
        state = repo / "state" / "sess-g"
        _write_edits(state, [str(src)])
        run_verify(str(repo), _cfg(), session_id="sess-g")
        old_stamp = (repo / STAMP_RELPATH).read_bytes()

        real_write = __import__("fettle.verify_gate", fromlist=["_write_bytes_atomic"])._write_bytes_atomic

        def fail_stamp(path, content):
            if path.name == "verify.json":
                raise OSError("disk full")
            real_write(path, content)

        with patch("fettle.verify_gate._write_bytes_atomic", side_effect=fail_stamp):
            run_verify(str(repo), _cfg(), session_id="new")

        assert (repo / STAMP_RELPATH).read_bytes() == old_stamp
        old_observation = json.loads(old_stamp)["canonical_observation_id"]
        new_artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())
        assert old_observation != new_artifact.observation_id
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(repo, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "wrong_scope" in result.message

    def test_red_run_records_failure_tail(self, tmp_path):
        repo = _project(
            tmp_path, f"{sys.executable} -c \\\"import sys; print('boom'); sys.exit(1)\\\"")
        stamp = run_verify(str(repo), _cfg())
        assert not stamp["ok"] and stamp["exit_code"] == 1
        assert "boom" in stamp["error"]

    def test_red_pytest_without_drift_is_complete_violation(self, tmp_path):
        repo = _git_repo(tmp_path)
        (repo / "tests").mkdir()
        (repo / "tests" / "test_failure.py").write_text(
            "def test_failure():\n    assert False\n"
        )
        _commit_all(repo)

        with patch(
            "fettle.verify_gate.discover_test_config", return_value=_pytest_config(),
        ):
            stamp = run_verify(str(repo), _cfg(), full=True)
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert stamp["ok"] is False
        assert artifact.result_state == "violation"
        assert artifact.completeness == "complete"

    def test_timeout_is_visible_not_silent(self, tmp_path):
        repo = _project(
            tmp_path, f"{sys.executable} -c \\\"import time; time.sleep(5)\\\"")
        stamp = run_verify(str(repo), _cfg(timeout_s=1))
        assert not stamp["ok"]
        assert "timeout" in stamp["error"]

    def test_timeout_without_drift_is_unknown_tool_error(self, tmp_path):
        repo = _git_repo(tmp_path)
        (repo / "tests").mkdir()
        (repo / "tests" / "test_pass.py").write_text(
            "def test_pass():\n    assert True\n"
        )
        _commit_all(repo)
        real_run = subprocess.run

        def pass_git_then_timeout(cmd, **kwargs):
            if cmd[0] == "git":
                return real_run(cmd, **kwargs)
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

        with (
            patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()),
            patch("fettle.verify_gate.subprocess.run", side_effect=pass_git_then_timeout),
        ):
            stamp = run_verify(str(repo), _cfg(timeout_s=30), full=True)
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert stamp["ok"] is False
        assert artifact.result_state == "tool_error"
        assert artifact.completeness == "unknown"
        assert (
            artifact.source["snapshot_digest"]
            == artifact.source["post_run_snapshot_digest"]
        )

    def test_no_command_discovered(self, tmp_path):
        _git_repo(tmp_path)
        _commit_all(tmp_path)
        stamp = run_verify(str(tmp_path), _cfg())
        assert not stamp["ok"] and stamp["command"] == ""
        assert "test_command" in stamp["error"]

    def test_missing_binary_lands_in_error(self, tmp_path):
        repo = _project(tmp_path, "definitely-not-a-real-binary-xyz")
        stamp = run_verify(str(repo), _cfg())
        assert not stamp["ok"]
        assert "could not launch" in stamp["error"]

    def test_impacted_scoping_with_real_pytest(self, tmp_path):
        """End-to-end: edited impl file scopes the run to its test file."""
        from fettle.test_discovery import TestConfig
        repo = _git_repo(tmp_path)
        (repo / "widget.py").write_text("def double(x):\n    return x * 2\n")
        tests_dir = repo / "tests"
        tests_dir.mkdir()
        (tests_dir / "test_widget.py").write_text(
            "import os, sys\n"
            "sys.path.insert(0, os.getcwd())\n"
            "from widget import double\n\n"
            "def test_double():\n    assert double(2) == 4\n")
        (tests_dir / "test_other.py").write_text(
            "def test_always_red():\n    assert False\n")
        _commit_all(repo)
        state = tmp_path / "state" / "sess-1"
        _write_edits(state, [str(repo / "widget.py")])
        tc = TestConfig(framework="pytest",
                        command=f"{sys.executable} -m pytest tests/",
                        test_roots=["tests"])
        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=tc)):
            stamp = run_verify(str(repo), _cfg(timeout_s=120), session_id="sess-1")
        assert stamp["scope"] == "impacted"
        assert stamp["impacted"] == ["tests/test_widget.py"]
        assert stamp["ok"], stamp["error"]  # red test_other.py NOT in scope

    def test_partial_mapping_falls_back_to_full_real_pytest(self, tmp_path, capsys):
        repo = _git_repo(tmp_path)
        (repo / "pkg").mkdir()
        (repo / "pkg" / "a.py").write_text("VALUE = 1\n")
        (repo / "pkg" / "b.py").write_text("VALUE = 2\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_a.py").write_text(
            "from pkg.a import VALUE\n\ndef test_a(): assert VALUE == 1\n"
        )
        (repo / "tests" / "test_other.py").write_text(
            "from pkg.b import VALUE\n\ndef test_b(): assert VALUE == 2\n"
        )
        _commit_all(repo)
        (repo / "pkg" / "a.py").write_text("VALUE = 1  # edited\n")
        (repo / "pkg" / "b.py").write_text("VALUE = 3\n")
        state = repo / "state" / "sess-g"
        _write_edits(state, [str(repo / "pkg" / "a.py"), str(repo / "pkg" / "b.py")])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(mode="enforce"), session_id="sess-g")
            result = run_check(_gate_ctx(repo, _cfg(mode="enforce")))

        assert stamp["scope"] == "full"
        assert stamp["scope_reason"] == "unmapped_files"
        assert stamp["unmapped"] == ["pkg/b.py"]
        assert stamp["ok"] is False
        assert result.decision == Decision.BLOCK
        assert "pkg/b.py" in capsys.readouterr().out

    def test_no_mappings_still_runs_full_suite(self, tmp_path):
        repo = _git_repo(tmp_path)
        (repo / "orphan.py").write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_other.py").write_text("def test_other(): assert True\n")
        _commit_all(repo)
        (repo / "orphan.py").write_text("VALUE = 2\n")
        state = repo / "state" / "sess-none"
        _write_edits(state, [str(repo / "orphan.py")])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-none")

        assert stamp["ok"] is True
        assert stamp["scope"] == "full"
        assert stamp["scope_reason"] == "unmapped_files"
        assert stamp["unmapped"] == ["orphan.py"]

    def test_deleted_file_is_visible_without_unmapped_fallback_reason(self, tmp_path):
        repo = _git_repo(tmp_path)
        removed = repo / "removed.py"
        removed.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_other.py").write_text("def test_other(): assert True\n")
        _commit_all(repo)
        removed.unlink()
        state = repo / "state" / "sess-deleted"
        _write_edits(state, [str(removed)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-deleted")

        assert stamp["ok"] is True
        assert stamp["edited"] == ["removed.py"]
        assert stamp["unmapped"] == []
        assert "scope_reason" not in stamp

    def test_deleted_test_file_is_visible_but_not_passed_to_pytest(self, tmp_path):
        repo = _git_repo(tmp_path)
        removed = repo / "tests" / "test_removed.py"
        removed.parent.mkdir()
        removed.write_text("def test_removed(): assert True\n")
        (repo / "tests" / "test_other.py").write_text("def test_other(): assert True\n")
        _commit_all(repo)
        removed.unlink()
        state = repo / "state" / "sess-deleted-test"
        _write_edits(state, [str(removed)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-deleted-test")

        assert stamp["ok"] is True
        assert stamp["scope"] == "full"
        assert stamp["edited"] == ["tests/test_removed.py"]
        assert stamp["impacted"] == []

    def test_rename_ignores_deleted_old_path_and_maps_existing_new_path(self, tmp_path):
        repo = _git_repo(tmp_path)
        old = repo / "old.py"
        old.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_new.py").write_text("def test_new(): assert True\n")
        _commit_all(repo)
        new = repo / "new.py"
        old.rename(new)
        state = repo / "state" / "sess-rename"
        _write_edits(state, [str(old), str(new)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-rename")

        assert stamp["ok"] is True
        assert stamp["scope"] == "impacted"
        assert stamp["impacted"] == ["tests/test_new.py"]
        assert stamp["unmapped"] == []

    def test_tracked_source_change_during_pytest_is_tool_error(self, tmp_path):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            "def test_mutates_source():\n"
            "    Path('source.py').write_text('VALUE = 2\\n')\n"
        )
        _commit_all(repo)
        source.write_text("VALUE = 1  # edited\n")
        state = repo / "state" / "sess-g"
        _write_edits(state, [str(source)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(mode="enforce"), session_id="sess-g")
            result = run_check(_gate_ctx(repo, _cfg(mode="enforce")))
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert stamp["ok"] is False
        assert "source tree changed during verification" in stamp["error"]
        assert artifact.result_state == "tool_error"
        assert artifact.completeness == "unknown"
        assert artifact.source["snapshot_digest"] != artifact.source["post_run_snapshot_digest"]
        assert result.decision == Decision.BLOCK

    def test_untracked_source_created_during_pytest_is_tool_error(self, tmp_path):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            "def test_creates_source(): Path('generated.py').write_text('VALUE = 2\\n')\n"
        )
        _commit_all(repo)
        source.write_text("VALUE = 1  # edited\n")
        state = repo / "state" / "sess-untracked"
        _write_edits(state, [str(source)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-untracked")
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert stamp["ok"] is False
        assert "generated.py" in stamp["error"]
        assert artifact.result_state == "tool_error"
        assert artifact.completeness == "unknown"

    def test_untracked_source_content_change_during_pytest_is_tool_error(self, tmp_path):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            "def test_changes_untracked_content():\n"
            "    Path('generated.py').write_text('VALUE = 2\\n')\n"
        )
        _commit_all(repo)
        source.write_text("VALUE = 1  # edited\n")
        generated = repo / "generated.py"
        generated.write_text("VALUE = 1\n")
        state = repo / "state" / "sess-untracked-content"
        _write_edits(state, [str(source)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-untracked-content")
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert generated.read_text() == "VALUE = 2\n"
        assert stamp["ok"] is False
        assert stamp["source_drift"] is True
        assert "source tree changed during verification" in stamp["error"]
        assert artifact.result_state == "tool_error"
        assert artifact.completeness == "unknown"
        assert artifact.source["snapshot_digest"] != artifact.source["post_run_snapshot_digest"]

    @pytest.mark.parametrize("name", ["é.py", 'quote"name.py', "tab\tname.py", "line\nname.py"])
    def test_quoted_untracked_source_change_during_pytest_is_tool_error(
        self, tmp_path, name,
    ):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            f"def test_changes_source(): Path({name!r}).write_text('VALUE = 2\\n')\n"
        )
        _commit_all(repo)
        generated = repo / name
        generated.write_text("VALUE = 1\n")
        state = repo / "state" / "sess-quoted"
        _write_edits(state, [str(source)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-quoted")

        assert stamp["ok"] is False
        assert stamp["source_drift"] is True
        assert name in stamp["error"]

    def test_timeout_after_source_change_preserves_unknown_pre_run_evidence(self, tmp_path):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "def test_source(): assert True\n"
        )
        _commit_all(repo)
        source.write_text("VALUE = 1  # edited\n")
        state = repo / "state" / "sess-g"
        edits = _write_edits(state, [str(source)])
        real_run = subprocess.run

        def change_source_then_timeout(cmd, **kwargs):
            if cmd[0] == "git":
                return real_run(cmd, **kwargs)
            source.write_text("VALUE = 2\n")
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()),
              patch("fettle.verify_gate.subprocess.run", side_effect=change_source_then_timeout)):
            stamp = run_verify(str(repo), _cfg(mode="enforce"), session_id="sess-g")
            result = run_check(_gate_ctx(repo, _cfg(mode="enforce")))
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert stamp["ok"] is False
        assert artifact.result_state == "tool_error"
        assert artifact.completeness == "unknown"
        assert artifact.source["snapshot_digest"] != artifact.source["post_run_snapshot_digest"]
        assert result.decision == Decision.BLOCK
        assert (repo / STAMP_RELPATH).stat().st_mtime >= edits.stat().st_mtime

    def test_generated_ignored_outputs_do_not_change_snapshot(self, tmp_path):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / ".gitignore").write_text(".pytest_cache/\n__pycache__/\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            "def test_generated_outputs():\n"
            "    Path('.fettle').mkdir(exist_ok=True)\n"
            "    Path('.fettle/runtime').write_text('x')\n"
            "    Path('__pycache__').mkdir(exist_ok=True)\n"
            "    Path('__pycache__/runtime').write_text('x')\n"
        )
        _commit_all(repo)
        source.write_text("VALUE = 1  # edited\n")
        state = repo / "state" / "sess-ignore"
        _write_edits(state, [str(source)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-ignore")
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert stamp["ok"] is True
        assert artifact.source["snapshot_digest"] == artifact.source["post_run_snapshot_digest"]

    def test_tracked_fettle_state_changed_during_pytest_is_not_source_drift(self, tmp_path):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        runtime = repo / ".fettle" / "runtime"
        runtime.parent.mkdir()
        runtime.write_text("before\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            "def test_updates_fettle_state():\n"
            "    Path('.fettle/runtime').write_text('after\\n')\n"
        )
        _commit_all(repo)
        subprocess.run(["git", "add", "-f", ".fettle/runtime"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "track fettle fixture"], cwd=repo, check=True)
        source.write_text("VALUE = 2\n")
        state = repo / "state" / "sess-tracked-fettle"
        _write_edits(state, [str(source)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-tracked-fettle")

        assert runtime.read_text() == "after\n"
        assert stamp["ok"] is True
        assert stamp.get("source_drift") is not True
        assert stamp["source_snapshot_digest"] == stamp["post_run_snapshot_digest"]
        assert stamp["dirty_digest"] == stamp["post_run_dirty_digest"]

    def test_tracked_fettle_state_is_excluded_from_all_source_identity_paths(self, tmp_path):
        from fettle.verify_gate import _dirty_digest, _snapshot_status, _source_snapshot

        repo = _git_repo(tmp_path)
        runtime = repo / ".fettle" / "runtime"
        runtime.parent.mkdir()
        runtime.write_text("before\n")
        (repo / "source.py").write_text("VALUE = 1\n")
        _commit_all(repo)
        subprocess.run(["git", "add", "-f", ".fettle/runtime"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "track fettle fixture"], cwd=repo, check=True)
        before = (_dirty_digest(str(repo)), _source_snapshot(str(repo)), _snapshot_status(str(repo)))

        runtime.write_text("after\n")
        after = (_dirty_digest(str(repo)), _source_snapshot(str(repo)), _snapshot_status(str(repo)))

        assert after == before

    def test_literal_backslash_fettle_lookalike_created_during_tests_is_source_drift(
        self, tmp_path,
    ):
        if os.name == "nt":
            pytest.skip("Windows does not permit a literal backslash in a filename")
        repo = _git_repo(tmp_path)
        hostile = ".fettle\\new-source.py"
        (repo / ".gitignore").write_text(".fettle/\n__pycache__/\n*.pyc\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            f"def test_creates_source(): Path({hostile!r}).write_text('VALUE = 1\\n')\n"
        )
        _commit_all(repo)

        with patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()):
            stamp = run_verify(str(repo), _cfg(scope="full"))

        assert (repo / hostile).is_file()
        assert stamp["ok"] is False
        assert stamp["source_drift"] is True
        assert hostile in stamp["error"]

    def test_bare_fettle_file_remains_in_source_identity(self, tmp_path):
        from fettle.verify_gate import _dirty_digest, _snapshot_status, _source_snapshot

        repo = _git_repo(tmp_path)
        lookalike = repo / ".fettle"
        lookalike.write_text("committed\n")
        _commit_all(repo)
        lookalike.write_text("before\n")
        before = (_dirty_digest(str(repo)), _source_snapshot(str(repo)), _snapshot_status(str(repo)))

        lookalike.write_text("after\n")
        after = (_dirty_digest(str(repo)), _source_snapshot(str(repo)), _snapshot_status(str(repo)))

        assert after != before
        assert ".fettle" in after[2]

    @pytest.mark.parametrize(
        ("path", "excluded"),
        [
            (".fettle/runtime", True),
            (".fettle", False),
            (".fettle.toml", False),
            (".fettle-ignore", False),
            ("x/.fettle/runtime", False),
            (".fettle\\runtime", False),
            ("./.fettle/runtime", False),
            ("..fettle/runtime", False),
        ],
    )
    def test_only_root_fettle_descendants_are_state_paths(self, path, excluded):
        from fettle.verify_gate import _is_fettle_state_path

        assert _is_fettle_state_path(path) is excluded

    @pytest.mark.parametrize(
        ("old_name", "new_name"),
        [("source.py", ".fettle/source.py"), (".fettle/source.py", "source.py")],
    )
    def test_rename_across_fettle_boundary_remains_visible(
        self, tmp_path, old_name, new_name,
    ):
        from fettle.verify_gate import _snapshot_status

        repo = _git_repo(tmp_path)
        old = repo / old_name
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_text("VALUE = 1\n")
        subprocess.run(["git", "add", "-f", old_name], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "tracked source"], cwd=repo, check=True)
        new = repo / new_name
        new.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "mv", "-f", old_name, new_name], cwd=repo, check=True)

        status = _snapshot_status(str(repo))

        assert old_name in status
        assert new_name in status

    def test_git_failure_during_source_capture_is_tool_error(self, tmp_path):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text("def test_source(): assert True\n")
        _commit_all(repo)
        state = repo / "state" / "sess-git-failure"
        _write_edits(state, [str(source)])
        real_run = subprocess.run

        def fail_source_git(argv, **kwargs):
            if argv[0] == "git":
                raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 5))
            return real_run(argv, **kwargs)

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()),
              patch("fettle.verify_gate.subprocess.run", side_effect=fail_source_git)):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-git-failure")

        assert stamp["ok"] is False
        assert stamp["source_drift"] is True
        assert "could not inspect source state with Git" in stamp["error"]

    def test_unborn_repository_preserves_green_test_result(self, tmp_path):
        repo = _git_repo(tmp_path)
        (repo / "tests").mkdir()
        (repo / "tests" / "test_green.py").write_text("def test_green(): assert True\n")
        (repo / ".fettle.toml").write_text(
            f'[profile]\ntest_command = "{sys.executable} -m pytest tests"\n'
        )

        stamp = run_verify(str(repo), _cfg(scope="full"))

        assert stamp["ok"] is True
        assert stamp["source_revision"] == ""
        assert stamp.get("source_state_unavailable") is not True

    def test_incomplete_ordinary_status_is_rejected(self, tmp_path):
        from fettle.verify_gate import _source_status_records

        with patch("fettle.verify_gate._source_git_bytes", return_value=b"?? source.py"):
            with pytest.raises(SourceStateError, match="incomplete source status"):
                _source_status_records(str(tmp_path))

    def test_non_utf8_source_path_is_controlled_non_pass(self, tmp_path):
        from fettle.verify_gate import _source_status_records

        with patch(
            "fettle.verify_gate._source_git_bytes", return_value=b"?? bad\xff.py\0",
        ):
            with pytest.raises(SourceStateError, match="not valid UTF-8"):
                _source_status_records(str(tmp_path))

    def test_non_ascii_status_bytes_are_controlled_tool_error(self, tmp_path):
        from fettle import verify_gate

        repo = _git_repo(tmp_path)
        (repo / "tests").mkdir()
        (repo / "tests" / "test_green.py").write_text("def test_green(): assert True\n")
        _commit_all(repo)

        real_git_bytes = verify_gate._source_git_bytes

        def malformed_status(cwd, *args):
            if args[:2] == ("status", "--porcelain=v1"):
                return b"\xff? source.py\0"
            return real_git_bytes(cwd, *args)

        with (patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()),
              patch("fettle.verify_gate._source_git_bytes", side_effect=malformed_status)):
            stamp = run_verify(str(repo), _cfg(scope="full"))

        assert stamp["ok"] is False
        assert stamp["result_state"] == ResultState.TOOL_ERROR
        assert stamp["source_state_unavailable"] is True
        assert "malformed source status" in stamp["error"]

    @pytest.mark.parametrize(
        "status_output",
        [
            b"?? visible.py\0\0?? hidden.py\0",
            b"?? visible.py\0\0garbage\0",
            b"ZZ source.py\0",
        ],
    )
    def test_malformed_status_stream_is_controlled_tool_error(
        self, tmp_path, status_output,
    ):
        from fettle import verify_gate

        repo = _git_repo(tmp_path)
        (repo / "tests").mkdir()
        (repo / "tests" / "test_green.py").write_text("def test_green(): assert True\n")
        _commit_all(repo)

        real_git_bytes = verify_gate._source_git_bytes

        def malformed_status(cwd, *args):
            if args[:2] == ("status", "--porcelain=v1"):
                return status_output
            return real_git_bytes(cwd, *args)

        with (patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()),
              patch("fettle.verify_gate._source_git_bytes", side_effect=malformed_status)):
            stamp = run_verify(str(repo), _cfg(scope="full"))

        assert stamp["ok"] is False
        assert stamp["result_state"] == ResultState.TOOL_ERROR
        assert stamp["source_state_unavailable"] is True
        assert "malformed source status" in stamp["error"]

    @pytest.mark.parametrize(
        ("state", "paths"),
        [
            ("??", ("untracked.py",)),
            ("!!", ("ignored.py",)),
            (" M", ("modified.py",)),
            ("A ", ("added.py",)),
            ("T ", ("type-changed",)),
            ("UU", ("conflicted.py",)),
            ("R ", ("new.py", "old.py")),
            ("C ", ("copy.py", "source.py")),
            (" R", ("new.py", "old.py")),
            (" C", ("copy.py", "source.py")),
            (" A", ("intent-to-add.py",)),
            ("D ", ("staged-delete.py",)),
            ("AD", ("added-then-deleted.py",)),
        ],
    )
    def test_documented_porcelain_v1_statuses_are_accepted(
        self, tmp_path, state, paths,
    ):
        from fettle.verify_gate import _source_status_records

        output = f"{state} {paths[0]}".encode() + b"\0"
        if len(paths) == 2:
            output += paths[1].encode() + b"\0"

        with patch("fettle.verify_gate._source_git_bytes", return_value=output):
            assert _source_status_records(str(tmp_path)) == [(state, paths)]

    @pytest.mark.parametrize(
        "state",
        ["DM", "DC", "DR", "DT", "AC", "AR", "CC", "CR", "MC", "MR",
         "RC", "RR", "TC", "TR"],
    )
    def test_impossible_porcelain_v1_statuses_are_rejected(self, tmp_path, state):
        from fettle.verify_gate import _source_status_records

        output = f"{state} source.py".encode() + b"\0"
        if "R" in state or "C" in state:
            output += b"original.py\0"

        with patch("fettle.verify_gate._source_git_bytes", return_value=output):
            with pytest.raises(SourceStateError, match="malformed source status"):
                _source_status_records(str(tmp_path))

    @pytest.mark.parametrize(
        "output",
        [
            b"", b"not-a-commit\n", b"\xff" * 40 + b"\n", b"A" * 40 + b"\n",
            b"a" * 40, b"a" * 40 + b"\n\n", b" a" * 40 + b"\n",
            b"a" * 40 + b" \n", b"\t" + b"a" * 40 + b"\n",
        ],
    )
    def test_malformed_successful_source_revision_is_rejected(self, tmp_path, output):
        from fettle.verify_gate import _source_revision

        with patch("fettle.verify_gate._source_git_bytes", return_value=output):
            with pytest.raises(SourceStateError, match="malformed source revision"):
                _source_revision(str(tmp_path))

    @pytest.mark.parametrize(
        ("output", "revision"),
        [(b"a" * 40 + b"\n", "a" * 40), (b"b" * 64 + b"\r\n", "b" * 64)],
    )
    def test_sha1_and_sha256_source_revisions_are_accepted(
        self, tmp_path, output, revision,
    ):
        from fettle.verify_gate import _source_revision

        with patch("fettle.verify_gate._source_git_bytes", return_value=output):
            assert _source_revision(str(tmp_path)) == revision

    @pytest.mark.parametrize(
        ("setup", "expected_state"),
        [
            ("intent-add", " A"),
            ("staged-delete", "D "),
            ("add-delete", "AD"),
        ],
    )
    def test_real_git_documented_statuses_are_accepted(
        self, tmp_path, setup, expected_state,
    ):
        from fettle.verify_gate import _source_status_records

        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        if setup == "intent-add":
            source.write_text("VALUE = 1\n")
            subprocess.run(["git", "add", "-N", source.name], cwd=repo, check=True)
        elif setup == "staged-delete":
            source.write_text("VALUE = 1\n")
            _commit_all(repo)
            source.unlink()
            subprocess.run(["git", "add", "-u"], cwd=repo, check=True)
        else:
            source.write_text("VALUE = 1\n")
            subprocess.run(["git", "add", source.name], cwd=repo, check=True)
            source.unlink()

        assert (expected_state, (source.name,)) in _source_status_records(str(repo))

    def test_non_utf8_source_git_text_is_rejected(self, tmp_path):
        from fettle.verify_gate import _source_git_out

        with patch("fettle.verify_gate._source_git_bytes", return_value=b"bad\xff"):
            with pytest.raises(SourceStateError, match="not valid UTF-8"):
                _source_git_out(str(tmp_path), "rev-parse", "HEAD")

    @pytest.mark.parametrize("output", [b"", b"not-a-commit\n", b"a" * 40 + b"\n\n"])
    def test_malformed_source_revision_is_controlled_tool_error(
        self, tmp_path, output,
    ):
        from fettle import verify_gate

        repo = _git_repo(tmp_path)
        (repo / "tests").mkdir()
        (repo / "tests" / "test_green.py").write_text("def test_green(): assert True\n")
        _commit_all(repo)
        real_git_bytes = verify_gate._source_git_bytes

        def malformed_head(cwd, *args):
            if args == ("rev-parse", "--verify", "HEAD^{commit}"):
                return output
            return real_git_bytes(cwd, *args)

        with (patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()),
              patch("fettle.verify_gate._source_git_bytes", side_effect=malformed_head)):
            stamp = run_verify(str(repo), _cfg(scope="full"))

        assert stamp["ok"] is False
        assert stamp["result_state"] == ResultState.TOOL_ERROR
        assert stamp["source_state_unavailable"] is True
        assert "malformed source revision" in stamp["error"]

    @pytest.mark.parametrize("inside", [b"true", b"true\n\n", b" true\n", b"true \n"])
    def test_malformed_unborn_worktree_probe_is_rejected(self, tmp_path, inside):
        from fettle.verify_gate import GitExitError, _source_revision

        def git_result(_cwd, *args):
            if args == ("rev-parse", "--verify", "HEAD^{commit}"):
                raise GitExitError("no HEAD")
            return inside

        with patch("fettle.verify_gate._source_git_bytes", side_effect=git_result):
            with pytest.raises(SourceStateError):
                _source_revision(str(tmp_path))

    @pytest.mark.parametrize("inside", [b"true\n", b"true\r\n"])
    def test_exact_worktree_probe_preserves_unborn_revision(self, tmp_path, inside):
        from fettle.verify_gate import GitExitError, _source_revision

        def git_result(_cwd, *args):
            if args == ("rev-parse", "--verify", "HEAD^{commit}"):
                raise GitExitError("no HEAD")
            return inside

        with patch("fettle.verify_gate._source_git_bytes", side_effect=git_result):
            assert _source_revision(str(tmp_path)) == ""

    def test_transient_pre_run_git_failure_cannot_be_overwritten_by_green_tests(
        self, tmp_path,
    ):
        repo = _git_repo(tmp_path)
        source = repo / "source.py"
        source.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text("def test_source(): assert True\n")
        _commit_all(repo)
        state = repo / "state" / "sess-transient-git"
        _write_edits(state, [str(source)])
        real_run = subprocess.run
        failed = False

        def fail_first_source_git(argv, **kwargs):
            nonlocal failed
            if argv[0] == "git" and not failed:
                failed = True
                raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 5))
            return real_run(argv, **kwargs)

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config()),
              patch("fettle.verify_gate.subprocess.run", side_effect=fail_first_source_git)):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-transient-git")

        assert stamp["exit_code"] == 0
        assert stamp["ok"] is False
        assert stamp["result_state"] == ResultState.TOOL_ERROR
        assert "could not inspect source state with Git" in stamp["error"]

    def test_stop_gate_reports_unavailable_git_as_non_pass(self, tmp_path):
        from fettle.verify_gate import _write_stamp

        _git_repo(tmp_path)
        _commit_all(tmp_path)
        source = tmp_path / "source.py"
        source.write_text("VALUE = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(source)])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "full",
        }, _cfg(mode="enforce"))

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate._source_git_bytes",
                    side_effect=SourceStateError("git unavailable"))):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "canonical verification evidence is unavailable" in result.message

    def test_drift_message_names_only_source_changed_during_verification(self, tmp_path):
        repo = _git_repo(tmp_path)
        existing = repo / "existing.py"
        changed = repo / "changed.py"
        existing.write_text("VALUE = 1\n")
        changed.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_source.py").write_text(
            "from pathlib import Path\n\n"
            "def test_changes_source(): Path('changed.py').write_text('VALUE = 3\\n')\n"
        )
        _commit_all(repo)
        existing.write_text("VALUE = 2\n")
        state = repo / "state" / "sess-precise-drift"
        _write_edits(state, [str(existing)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-precise-drift")

        assert stamp["ok"] is False
        assert stamp["error"].endswith("source tree changed during verification: changed.py")
        assert "existing.py" not in stamp["error"]

    def test_scope_fallback_fields_are_bound_into_canonical_evidence(self, tmp_path):
        repo = _git_repo(tmp_path)
        orphan = repo / "orphan.py"
        orphan.write_text("VALUE = 1\n")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_other.py").write_text("def test_other(): assert True\n")
        _commit_all(repo)
        orphan.write_text("VALUE = 2\n")
        state = repo / "state" / "sess-scope"
        _write_edits(state, [str(orphan)])

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-scope")
        stamp["unmapped"] = []

        from fettle.verify_gate import validate_canonical_evidence
        result = validate_canonical_evidence(str(repo), _cfg(), stamp)

        assert result.validity.value == "wrong_scope"

    def test_full_flag_ignores_scoping(self, tmp_path):
        repo = _passing_project(tmp_path)
        stamp = run_verify(str(repo), _cfg(), full=True)
        assert stamp["scope"] == "full"

    def test_mixed_repo_runs_only_affected_workspaces(self, tmp_path):
        py = tmp_path / "services" / "api"
        web = tmp_path / "apps" / "web"
        untouched = tmp_path / "tools" / "worker"
        for directory in (py, web, untouched):
            directory.mkdir(parents=True)
        (py / "pyproject.toml").write_text('[project]\nname="api"\n')
        (py / "tests").mkdir()
        (web / "package.json").write_text('{"name":"web","scripts":{"test":"vitest run"}}')
        (untouched / "go.mod").write_text("module example.test/worker\n")
        py_file = py / "app.py"
        web_file = web / "app.ts"
        py_file.write_text("x = 1")
        web_file.write_text("const x = 1")
        state = tmp_path / "state" / "sess-mixed"
        _write_edits(state, [str(py_file), str(web_file)])

        counts = {"collected": 1, "executed": 1, "passed": 1,
                  "failed": 0, "errors": 0, "skipped": 0}

        def run_command(argv, **kwargs):
            stdout = (b"a" * 40 + b"\n") if argv == [
                "git", "rev-parse", "--verify", "HEAD^{commit}",
            ] else b""
            return subprocess.CompletedProcess(argv, 0, stdout, b"")

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.read_junit_counts", return_value=counts),
              patch("fettle.verify_gate.subprocess.run", side_effect=run_command) as invoke):
            stamp = run_verify(str(tmp_path), _cfg(), session_id="sess-mixed")

        assert stamp["ok"] is True
        assert [record["path"] for record in stamp["workspaces"]] == ["apps/web", "services/api"]
        assert [call.kwargs["cwd"] for call in invoke.call_args_list if call.args[0][0] != "git"] == [
            str(web), str(py),
        ]
        assert all(record["dirty_digest"] for record in stamp["workspaces"])

    def test_mixed_repo_failure_is_visible_per_workspace(self, tmp_path):
        for path, marker, content in (
            ("api", "pyproject.toml", '[project]\nname="api"\n'),
            ("web", "package.json", '{"name":"web"}'),
        ):
            root = tmp_path / path
            root.mkdir()
            (root / marker).write_text(content)
            (root / ("app.py" if path == "api" else "app.ts")).write_text("")
            if path == "api":
                (root / "tests").mkdir()
        state = tmp_path / "state" / "sess-mixed"
        _write_edits(state, [str(tmp_path / "api" / "app.py"), str(tmp_path / "web" / "app.ts")])
        results = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 2, "", "web failed"),
        ]

        def run_command(argv, **kwargs):
            if argv[0] == "git":
                stdout = (b"a" * 40 + b"\n") if argv == [
                    "git", "rev-parse", "--verify", "HEAD^{commit}",
                ] else b""
                return subprocess.CompletedProcess(argv, 0, stdout, b"")
            return results.pop(0)

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.subprocess.run", side_effect=run_command)):
            stamp = run_verify(str(tmp_path), _cfg(), session_id="sess-mixed")

        assert stamp["ok"] is False
        assert stamp["exit_code"] == 2
        assert stamp["workspaces"][1]["error"] == "web failed"

    def test_one_affected_nested_workspace_runs_from_its_root(self, tmp_path):
        api = tmp_path / "services" / "api"
        web = tmp_path / "apps" / "web"
        api.mkdir(parents=True)
        web.mkdir(parents=True)
        (api / "pyproject.toml").write_text('[project]\nname="api"\n')
        (api / "tests").mkdir()
        source = api / "app.py"
        source.write_text("")
        (web / "package.json").write_text('{"name":"web"}')
        state = tmp_path / "state" / "sess-one"
        _write_edits(state, [str(source)])
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.subprocess.run", return_value=completed) as invoke):
            stamp = run_verify(str(tmp_path), _cfg(), session_id="sess-one")
        test_calls = [call for call in invoke.call_args_list if call.args[0][0] != "git"]
        assert test_calls[0].kwargs["cwd"] == str(api)
        assert stamp["workspaces"][0]["path"] == "services/api"

    def test_deleted_file_still_routes_to_affected_workspace(self, tmp_path):
        api = tmp_path / "services" / "api"
        api.mkdir(parents=True)
        (api / "pyproject.toml").write_text('[project]\nname="api"\n')
        (api / "tests").mkdir()
        deleted = api / "widget.py"
        state = tmp_path / "state" / "sess-deleted"
        _write_edits(state, [str(deleted)])
        completed = subprocess.CompletedProcess([], 0, "", "")

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.subprocess.run", return_value=completed) as invoke):
            stamp = run_verify(str(tmp_path), _cfg(), session_id="sess-deleted")

        test_calls = [call for call in invoke.call_args_list if call.args[0][0] != "git"]
        assert test_calls[0].kwargs["cwd"] == str(api)
        assert stamp["workspaces"][0]["edited"] == ["services/api/widget.py"]

    def test_nested_python_workspace_runs_impacted_tests(self, tmp_path):
        api = tmp_path / "services" / "api"
        tests = api / "tests"
        tests.mkdir(parents=True)
        (api / "pyproject.toml").write_text('[project]\nname="api"\n')
        source = api / "widget.py"
        source.write_text("x = 1\n")
        (tests / "test_widget.py").write_text("def test_widget(): assert True\n")
        (tests / "test_other.py").write_text("def test_other(): assert True\n")
        state = tmp_path / "state" / "sess-impacted"
        _write_edits(state, [str(source)])
        completed = subprocess.CompletedProcess([], 0, "", "")

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.subprocess.run", return_value=completed) as invoke):
            stamp = run_verify(str(tmp_path), _cfg(), session_id="sess-impacted")

        test_call = next(call for call in invoke.call_args_list if call.args[0][0] != "git")
        assert "tests/test_widget.py" in test_call.args[0]
        assert "tests/test_other.py" not in test_call.args[0]
        assert stamp["workspaces"][0]["scope"] == "impacted"
        assert stamp["workspaces"][0]["impacted"] == ["tests/test_widget.py"]

    def test_workspace_impacted_tests_preserve_pytest_flags(self, tmp_path):
        api = tmp_path / "services" / "api"
        tests = api / "tests"
        tests.mkdir(parents=True)
        (api / "pyproject.toml").write_text('[project]\nname="api"\n')
        source = api / "widget.py"
        source.write_text("x = 1\n")
        (tests / "test_widget.py").write_text("def test_widget(): assert True\n")
        state = tmp_path / "state" / "sess-flags"
        _write_edits(state, [str(source)])
        completed = subprocess.CompletedProcess([], 0, "", "")

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile") as detect,
              patch("fettle.verify_gate.subprocess.run", return_value=completed) as invoke):
            from fettle.workspace import Workspace

            detect.return_value.workspaces = [Workspace(
                name="api", path="services/api", language="python",
                marker="pyproject.toml", test_command="python -m pytest tests --cov=src",
                test_roots=["tests"],
            )]
            stamp = run_verify(str(tmp_path), _cfg(), session_id="sess-flags")

        test_call = next(call for call in invoke.call_args_list if call.args[0][0] != "git")
        assert "--cov=src" in test_call.args[0]
        assert stamp["workspaces"][0]["command"].endswith("tests/test_widget.py")

    def test_workspace_partial_mapping_falls_back_to_workspace_full_suite(
        self, tmp_path, capsys,
    ):
        from types import SimpleNamespace

        from fettle.workspace import Workspace

        repo = _git_repo(tmp_path)
        left = repo / "left"
        right = repo / "right"
        for root in (left, right):
            (root / "tests").mkdir(parents=True)
        (left / "a.py").write_text("VALUE = 1\n")
        (left / "tests" / "test_a.py").write_text(
            "from a import VALUE\n\ndef test_a(): assert VALUE == 1\n"
        )
        (right / "b.py").write_text("VALUE = 2\n")
        (right / "tests" / "test_other.py").write_text(
            "from b import VALUE\n\ndef test_b(): assert VALUE == 2\n"
        )
        _commit_all(repo)
        (left / "a.py").write_text("VALUE = 1  # edited\n")
        (right / "b.py").write_text("VALUE = 3\n")
        state = repo / "state" / "sess-workspace"
        _write_edits(state, [str(left / "a.py"), str(right / "b.py")])
        workspaces = [
            Workspace(name="left", path="left", language="python",
                      marker="pyproject.toml",
                      test_command=f"{sys.executable} -m pytest tests/",
                      test_roots=["tests"]),
            Workspace(name="right", path="right", language="python",
                      marker="pyproject.toml",
                      test_command=f"{sys.executable} -m pytest tests/",
                      test_roots=["tests"]),
        ]

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=workspaces))):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-workspace")

        records = {record["path"]: record for record in stamp["workspaces"]}
        assert records["left"]["scope"] == "impacted"
        assert records["right"]["scope"] == "full"
        assert records["right"]["scope_reason"] == "unmapped_files"
        assert records["right"]["unmapped"] == ["b.py"]
        assert records["right"]["ok"] is False
        assert "right/b.py" in capsys.readouterr().out

    def test_workspace_source_change_during_pytest_is_tool_error(self, tmp_path):
        from types import SimpleNamespace

        from fettle.workspace import Workspace

        repo = _git_repo(tmp_path)
        api = repo / "api"
        (api / "tests").mkdir(parents=True)
        source = api / "app.py"
        source.write_text("VALUE = 1\n")
        (api / "tests" / "test_app.py").write_text(
            "from pathlib import Path\n\n"
            "def test_mutates(): Path('app.py').write_text('VALUE = 2\\n')\n"
        )
        _commit_all(repo)
        source.write_text("VALUE = 1  # edited\n")
        state = repo / "state" / "sess-workspace"
        _write_edits(state, [str(source)])
        workspace = Workspace(
            name="api", path="api", language="python", marker="pyproject.toml",
            test_command=f"{sys.executable} -m pytest tests/", test_roots=["tests"],
        )

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=[workspace]))):
            stamp = run_verify(str(repo), _cfg(), session_id="sess-workspace")
        record = stamp["workspaces"][0]
        artifact = parse_artifact((repo / EVIDENCE_RELPATH).read_bytes())

        assert record["ok"] is False
        assert "source tree changed during verification" in record["error"]
        assert record["source_snapshot_digest"] != record["post_run_snapshot_digest"]
        assert artifact.result_state == "tool_error"
        assert artifact.completeness == "unknown"


def _gate_ctx(cwd: Path, config: dict) -> HookContext:
    hook_input = HookInput(
        hook_event_name="Stop", tool_name=None, tool_input={},
        cwd=cwd, session_id="sess-g", raw={},
    )
    return HookContext(
        input=hook_input, config=config,
        plugin_root=Path(__file__).parent.parent,
        hook_start_monotonic=0.0, global_deadline_monotonic=999999.0,
    )


class TestStopGate:
    @pytest.fixture(autouse=True)
    def _real_git_repository(self, tmp_path):
        _git_repo(tmp_path)
        _commit_all(tmp_path)

    def test_disabled_allows(self, tmp_path):
        ctx = _gate_ctx(tmp_path, _cfg(enabled=False))
        assert run_check(ctx).decision == Decision.ALLOW

    def test_no_edits_allows(self, tmp_path):
        state = tmp_path / "state" / "sess-g"
        with patch("fettle.config.state_dir", return_value=state):
            assert run_check(_gate_ctx(tmp_path, _cfg())).decision == Decision.ALLOW

    def test_docs_only_session_allows(self, tmp_path):
        doc = tmp_path / "README.md"
        doc.write_text("x")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(doc)])
        with patch("fettle.config.state_dir", return_value=state):
            assert run_check(_gate_ctx(tmp_path, _cfg())).decision == Decision.ALLOW

    def test_deleted_code_still_requires_verification(self, tmp_path):
        deleted = tmp_path / "removed.py"
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(deleted)])
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "fettle verify" in result.message

    def test_missing_stamp_advisory_with_command(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "fettle verify" in result.message

    def test_enforce_blocks(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))
        assert result.decision == Decision.BLOCK

    def test_green_stamp_without_canonical_evidence_is_rejected(self, tmp_path):
        # Omit-key attack: a hand-written green stamp that simply drops the
        # canonical_evidence key must not skip the canonical layer.
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text(json.dumps({"ok": True, "session_id": "sess-g",
                                     "scope": "full"}))
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "canonical verification evidence is missing" in result.message

    def test_new_stamp_with_tampered_canonical_sidecar_is_rejected(self, tmp_path):
        repo = _git_repo(tmp_path)
        tests = repo / "tests"
        tests.mkdir()
        (tests / "test_pass.py").write_text("def test_pass():\n    assert True\n")
        (repo / ".fettle.toml").write_text(
            f'[profile]\ntest_command = "{sys.executable} -m pytest tests"\n'
        )
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        _commit_all(repo)
        src.write_text("x = 2\n")
        state = tmp_path / "state" / "sess-g"
        edits = _write_edits(state, [str(src)])
        past = time.time() - 60
        import os
        os.utime(edits, (past, past))
        with patch("fettle.config.state_dir", return_value=state):
            run_verify(str(repo), _cfg(scope="full"), session_id="sess-g")
        sidecar = repo / EVIDENCE_RELPATH
        artifact = json.loads(sidecar.read_text())
        artifact["payload"]["exit_code"] = 1
        sidecar.write_text(json.dumps(artifact, sort_keys=True, separators=(",", ":")))

        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg(scope="full")))

        assert result.decision == Decision.ADVISORY
        assert "tampered" in result.message
        assert "Run: fettle verify" in result.message

    def test_new_stamp_cannot_authorize_changed_effective_policy(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        repo = _passing_project(tmp_path)
        with patch("fettle.config.state_dir", return_value=state):
            run_verify(str(repo), _cfg(), session_id="sess-g")

        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg(timeout_s=31)))

        assert result.decision == Decision.ADVISORY
        assert "wrong_policy" in result.message

    def test_new_stamp_rejects_unsupported_reference_schema(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        repo = _passing_project(tmp_path)
        with patch("fettle.config.state_dir", return_value=state):
            run_verify(str(repo), _cfg(), session_id="sess-g")
        stamp_path = repo / STAMP_RELPATH
        stamp = json.loads(stamp_path.read_text())
        stamp["canonical_evidence"]["schema_version"] = "999"
        stamp_path.write_text(json.dumps(stamp))

        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))

        assert result.decision == Decision.ADVISORY
        assert "unsupported" in result.message

    def test_stale_1150_implementation_stamp_is_rejected(self, tmp_path):
        repo = _git_repo(tmp_path)
        (repo / ".fettle.toml").write_text(
            f'[profile]\ntest_command = "{sys.executable} -m pytest tests"\n'
        )
        (repo / "tests").mkdir()
        (repo / "tests" / "test_pass.py").write_text("def test_pass(): assert True\n")
        src = repo / "src.py"
        src.write_text("x = 1\n")
        _commit_all(repo)
        src.write_text("x = 2\n")
        state = repo / "state" / "sess-g"
        _write_edits(state, [str(src)])
        with patch("fettle.config.state_dir", return_value=state):
            run_verify(str(repo), _cfg(), session_id="sess-g")
        sidecar = repo / EVIDENCE_RELPATH
        artifact = json.loads(sidecar.read_text())
        assert artifact["producer"]["version"] == "1.15.0"

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate._producer_digest", return_value="sha256:" + "0" * 64)):
            result = run_check(_gate_ctx(repo, _cfg()))

        assert result.decision == Decision.ADVISORY
        assert "wrong_producer" in result.message

    def test_fettle_runtime_files_do_not_invalidate_their_own_evidence(self, tmp_path):
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.email", "test@fettle.invalid"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        tests = tmp_path / "tests"
        tests.mkdir()
        (tests / "test_pass.py").write_text("def test_pass():\n    assert True\n")
        (tmp_path / ".gitignore").write_text(
            ".fettle/\n.pytest_cache/\n__pycache__/\n*.pyc\nstate/\n"
        )
        (tmp_path / ".fettle.toml").write_text(
            f'[profile]\ntest_command = "{sys.executable} -m pytest tests"\n'
        )
        subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp_path, check=True)
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])

        with patch("fettle.config.state_dir", return_value=state):
            run_verify(str(tmp_path), _cfg(), session_id="sess-g")
            result = run_check(_gate_ctx(tmp_path, _cfg()))

        assert result.decision == Decision.ALLOW

    def test_stale_stamp_advisory(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text(json.dumps({"ok": True, "session_id": "sess-g",
                                     "scope": "full"}))
        state = tmp_path / "state" / "sess-g"
        edits = _write_edits(state, [str(src)])  # written AFTER the stamp
        past = time.time() - 60
        import os
        os.utime(stamp, (past, past))
        os.utime(edits)  # now
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "stale" in result.message

    def test_red_stamp_surfaces_detail(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text(json.dumps({"ok": False, "error": "2 failed",
                                     "session_id": "sess-g", "scope": "full"}))
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "2 failed" in result.message

    def test_unknown_stamp_explains_missing_count_and_junit_recovery(self, tmp_path):
        repo = _git_repo(tmp_path)
        (repo / ".fettle.toml").write_text(
            f'[profile]\ntest_command = "{sys.executable} -c pass"\n'
        )
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        _commit_all(repo)
        src.write_text("x = 2\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])

        with patch("fettle.config.state_dir", return_value=state):
            stamp = run_verify(str(repo), _cfg(mode="enforce"), session_id="sess-g")
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert stamp["result_state"] == "unknown"
        assert "canonical_evidence" in stamp
        assert result.decision == Decision.ADVISORY
        assert "test command exited 0 but no test count is available" in result.message
        assert "set [gates.verify] report to a JUnit XML path" in result.message

    def test_corrupt_stamp_advisory(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text("{not json")
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "unreadable" in result.message

    # --- WP-7 (audit M-04): stamp binding ---

    def test_cross_session_stamp_rejected(self, tmp_path):
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text(json.dumps({"ok": True, "session_id": "sess-OTHER",
                                     "scope": "full"}))
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "another session" in result.message

    def test_legacy_stamp_without_session_rejected(self, tmp_path):
        """A hand-written or pre-WP-7 stamp proves nothing — fail closed."""
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text(json.dumps({"ok": True}))
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "another session" in result.message

    def test_impacted_stamp_not_covering_edits_rejected(self, tmp_path):
        """Edited file maps to a test the impacted run never executed."""
        src = tmp_path / "widget.py"
        src.write_text("x = 1\n")
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_widget.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text(json.dumps({
            "ok": True, "session_id": "sess-g", "scope": "impacted",
            "impacted": ["tests/test_unrelated.py"],
        }))
        from fettle.test_discovery import TestConfig
        tc = TestConfig(framework="pytest", command="pytest tests/",
                        test_roots=["tests"])
        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=tc)):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "did not cover" in result.message

    def test_impacted_stamp_covering_edits_allows(self, tmp_path):
        from fettle.verify_gate import _write_stamp
        src = tmp_path / "widget.py"
        src.write_text("x = 1\n")
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_widget.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(src)])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "impacted",
            "impacted": ["tests/test_widget.py"],
        }, _cfg())
        from fettle.test_discovery import TestConfig
        tc = TestConfig(framework="pytest", command="pytest tests/",
                        test_roots=["tests"])
        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=tc)):
            assert run_check(_gate_ctx(tmp_path, _cfg())).decision == Decision.ALLOW

    def test_new_unmappable_edit_rejects_stale_impacted_scope(self, tmp_path):
        from fettle.verify_gate import _write_stamp

        mapped = tmp_path / "widget.py"
        mapped.write_text("x = 1\n")
        unmapped = tmp_path / "orphan.py"
        unmapped.write_text("x = 1\n")
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_widget.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(mapped), str(unmapped)])
        _write_stamp(str(tmp_path), {
            "ok": True, "exit_code": 0, "session_id": "sess-g",
            "scope": "impacted", "impacted": ["tests/test_widget.py"],
        }, _cfg(mode="enforce"))

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "orphan.py" in result.message

    def test_workspace_impacted_stamp_must_cover_each_edited_file(self, tmp_path):
        from types import SimpleNamespace

        from fettle.workspace import Workspace

        api = tmp_path / "api"
        (api / "tests").mkdir(parents=True)
        mapped = api / "widget.py"
        mapped.write_text("x = 1\n")
        unmapped = api / "orphan.py"
        unmapped.write_text("x = 1\n")
        (api / "tests" / "test_widget.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(mapped), str(unmapped)])
        from fettle.verify_gate import _write_stamp
        _write_stamp(str(tmp_path), {
            "ok": True, "session_id": "sess-g", "scope": "workspace",
            "exit_code": 0,
            "workspaces": [{
                "path": "api", "ok": True, "result_state": "pass", "scope": "impacted",
                "impacted": ["tests/test_widget.py"],
            }],
        }, _cfg(mode="enforce"))
        workspace = Workspace(
            name="api", path="api", language="python", marker="pyproject.toml",
            test_command="pytest tests/", test_roots=["tests"],
        )

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=[workspace]))):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "orphan.py" in result.message

    def test_workspace_impacted_stamp_omitting_mapped_test_is_blocked(self, tmp_path):
        from types import SimpleNamespace

        from fettle.verify_gate import _write_stamp
        from fettle.workspace import Workspace

        api = tmp_path / "api"
        (api / "tests").mkdir(parents=True)
        edited = [api / "alpha.py", api / "beta.py"]
        for source in edited:
            source.write_text("VALUE = 1\n")
            (api / "tests" / f"test_{source.stem}.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(source) for source in edited])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "workspace",
            "workspaces": [{
                "path": "api", "ok": True, "result_state": "pass", "scope": "impacted",
                "impacted": ["tests/test_alpha.py"],
            }],
        }, _cfg(mode="enforce"))
        workspace = Workspace(
            name="api", path="api", language="python", marker="pyproject.toml",
            test_command="pytest tests/", test_roots=["tests"],
        )

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=[workspace]))):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "did not cover every file edited in workspace api" in result.message

    def test_workspace_impacted_stamp_covering_all_mapped_tests_allows(self, tmp_path):
        from types import SimpleNamespace

        from fettle.verify_gate import _write_stamp
        from fettle.workspace import Workspace

        api = tmp_path / "api"
        (api / "tests").mkdir(parents=True)
        edited = [api / "alpha.py", api / "beta.py"]
        for source in edited:
            source.write_text("VALUE = 1\n")
            (api / "tests" / f"test_{source.stem}.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(source) for source in edited])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "workspace",
            "workspaces": [{
                "path": "api", "ok": True, "result_state": "pass", "scope": "impacted",
                "impacted": ["tests/test_alpha.py", "tests/test_beta.py"],
            }],
        }, _cfg())
        workspace = Workspace(
            name="api", path="api", language="python", marker="pyproject.toml",
            test_command="pytest tests/", test_roots=["tests"],
        )

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=[workspace]))):
            result = run_check(_gate_ctx(tmp_path, _cfg()))

        assert result.decision == Decision.ALLOW

    def test_second_workspace_impacted_coverage_deficiency_is_blocked(self, tmp_path):
        from types import SimpleNamespace

        from fettle.verify_gate import _write_stamp
        from fettle.workspace import Workspace

        workspaces = []
        edited = []
        records = []
        for name in ("a-full", "b-impacted"):
            root = tmp_path / name
            (root / "tests").mkdir(parents=True)
            source = root / "widget.py"
            source.write_text("VALUE = 1\n")
            (root / "tests" / "test_widget.py").write_text("")
            edited.append(str(source))
            workspaces.append(Workspace(
                name=name, path=name, language="python", marker="pyproject.toml",
                test_command="pytest tests/", test_roots=["tests"],
            ))
            records.append({
                "path": name,
                "ok": True,
                "result_state": "pass",
                "scope": "full" if name == "a-full" else "impacted",
                "impacted": [],
            })
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, edited)
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "workspace",
            "workspaces": records,
        }, _cfg(mode="enforce"))

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=workspaces))):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "did not cover every file edited in workspace b-impacted" in result.message

    def test_full_then_complete_impacted_workspace_allows(self, tmp_path):
        from types import SimpleNamespace

        from fettle.verify_gate import _write_stamp
        from fettle.workspace import Workspace

        workspaces = []
        edited = []
        records = []
        for name in ("a-full", "b-impacted"):
            root = tmp_path / name
            (root / "tests").mkdir(parents=True)
            source = root / "widget.py"
            source.write_text("VALUE = 1\n")
            (root / "tests" / "test_widget.py").write_text("")
            edited.append(str(source))
            workspaces.append(Workspace(
                name=name, path=name, language="python", marker="pyproject.toml",
                test_command="pytest tests/", test_roots=["tests"],
            ))
            records.append({
                "path": name,
                "ok": True,
                "result_state": "pass",
                "scope": "full" if name == "a-full" else "impacted",
                "impacted": (
                    [] if name == "a-full" else ["tests/test_widget.py"]
                ),
            })
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, edited)
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "workspace",
            "workspaces": records,
        }, _cfg())

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=workspaces))):
            result = run_check(_gate_ctx(tmp_path, _cfg()))

        assert result.decision == Decision.ALLOW

    def test_workspace_unmapped_deficiency_is_not_overwritten_by_later_workspace(self, tmp_path):
        from types import SimpleNamespace

        from fettle.verify_gate import _write_stamp
        from fettle.workspace import Workspace

        workspaces = []
        edited = []
        records = []
        for name in ("a-covered", "b-unmapped", "c-later"):
            root = tmp_path / name
            (root / "tests").mkdir(parents=True)
            source = root / "widget.py"
            source.write_text("VALUE = 1\n")
            if name != "b-unmapped":
                (root / "tests" / "test_widget.py").write_text("")
            edited.append(str(source))
            workspaces.append(Workspace(
                name=name, path=name, language="python", marker="pyproject.toml",
                test_command="pytest tests/", test_roots=["tests"],
            ))
            records.append({
                "path": name, "ok": True, "result_state": "pass", "scope": "impacted",
                "impacted": ["tests/test_widget.py"] if name == "a-covered" else [],
            })
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, edited)
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "workspace",
            "workspaces": records,
        }, _cfg(mode="enforce"))

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=workspaces))):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "b-unmapped/widget.py" in result.message
        assert "workspace c-later" not in result.message

    def test_workspace_coverage_deficiency_is_not_overwritten_by_later_workspace(self, tmp_path):
        from types import SimpleNamespace

        from fettle.verify_gate import _write_stamp
        from fettle.workspace import Workspace

        workspaces = []
        edited = []
        records = []
        for name in ("a-covered", "b-missing", "c-later"):
            root = tmp_path / name
            (root / "tests").mkdir(parents=True)
            source = root / "widget.py"
            source.write_text("VALUE = 1\n")
            if name != "c-later":
                (root / "tests" / "test_widget.py").write_text("")
            edited.append(str(source))
            workspaces.append(Workspace(
                name=name, path=name, language="python", marker="pyproject.toml",
                test_command="pytest tests/", test_roots=["tests"],
            ))
            records.append({
                "path": name, "ok": True, "result_state": "pass", "scope": "impacted",
                "impacted": ["tests/test_widget.py"] if name == "a-covered" else [],
            })
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, edited)
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "workspace",
            "workspaces": records,
        }, _cfg(mode="enforce"))

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=workspaces))):
            result = run_check(_gate_ctx(tmp_path, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "workspace b-missing" in result.message
        assert "c-later/widget.py" not in result.message

    def test_deleted_file_does_not_make_root_impacted_stamp_unmapped(self, tmp_path):
        from fettle.verify_gate import _write_stamp

        live = tmp_path / "widget.py"
        live.write_text("VALUE = 1\n")
        deleted = tmp_path / "removed.py"
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_widget.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(deleted), str(live)])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "impacted",
            "impacted": ["tests/test_widget.py"],
        }, _cfg())

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.discover_test_config", return_value=_pytest_config())):
            result = run_check(_gate_ctx(tmp_path, _cfg()))

        assert result.decision == Decision.ALLOW

    def test_deleted_file_does_not_make_workspace_impacted_stamp_unmapped(self, tmp_path):
        from types import SimpleNamespace

        from fettle.verify_gate import _write_stamp
        from fettle.workspace import Workspace

        api = tmp_path / "api"
        (api / "tests").mkdir(parents=True)
        live = api / "widget.py"
        live.write_text("VALUE = 1\n")
        deleted = api / "removed.py"
        (api / "tests" / "test_widget.py").write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(deleted), str(live)])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "workspace",
            "workspaces": [{
                "path": "api", "ok": True, "result_state": "pass", "scope": "impacted",
                "impacted": ["tests/test_widget.py"],
            }],
        }, _cfg())
        workspace = Workspace(
            name="api", path="api", language="python", marker="pyproject.toml",
            test_command="pytest tests/", test_roots=["tests"],
        )

        with (patch("fettle.config.state_dir", return_value=state),
              patch("fettle.verify_gate.detect_profile",
                    return_value=SimpleNamespace(workspaces=[workspace]))):
            result = run_check(_gate_ctx(tmp_path, _cfg()))

        assert result.decision == Decision.ALLOW

    def test_mtime_stale_stamp_redeemed_by_matching_tree(self, tmp_path):
        """Stamp older than edits but git tree identical to verify time — fresh."""
        import subprocess as sp
        sp.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        sp.run(["git", "config", "user.email", "test@fettle.invalid"], cwd=tmp_path, check=True)
        sp.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
        src = tmp_path / "src.py"
        src.write_text("x = 1\n")
        sp.run(["git", "add", "."], cwd=tmp_path, check=True)
        sp.run(["git", "commit", "-qm", "init"], cwd=tmp_path, check=True)
        from fettle.verify_gate import _dirty_digest, _head_sha, _write_stamp
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text("{}")  # placeholder so the untracked listing is final
        state = tmp_path / "state" / "sess-g"
        edits = _write_edits(state, [str(src)])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "full",
            "head_sha": _head_sha(str(tmp_path)),
            "dirty_digest": _dirty_digest(str(tmp_path)),
        }, _cfg())
        import os
        past = time.time() - 60
        os.utime(stamp, (past, past))
        os.utime(edits)  # edits mtime newer than stamp
        with patch("fettle.config.state_dir", return_value=state):
            assert run_check(_gate_ctx(tmp_path, _cfg())).decision == Decision.ALLOW

    def test_mtime_stale_stamp_with_matching_head_but_different_tree_is_rejected(self, tmp_path):
        from fettle.verify_gate import _dirty_digest, _head_sha, _write_stamp

        repo = _git_repo(tmp_path)
        src = repo / "src.py"
        src.write_text("x = 1\n")
        _commit_all(repo)
        state = repo / "state" / "sess-g"
        edits = _write_edits(state, [str(src)])
        _write_stamp(str(repo), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "full",
            "head_sha": _head_sha(str(repo)),
            "dirty_digest": _dirty_digest(str(repo)),
        }, _cfg(mode="enforce"))
        src.write_text("x = 2\n")
        stamp = repo / STAMP_RELPATH
        import os
        past = time.time() - 60
        os.utime(stamp, (past, past))
        os.utime(edits)

        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(repo, _cfg(mode="enforce")))

        assert result.decision == Decision.BLOCK
        assert "stale" in result.message

    def test_multi_workspace_stamp_omitting_affected_workspace_is_rejected(self, tmp_path):
        for path, marker, filename in (
            ("api", "pyproject.toml", "app.py"),
            ("web", "package.json", "app.ts"),
        ):
            root = tmp_path / path
            root.mkdir()
            (root / marker).write_text("{}" if marker == "package.json" else '[project]\nname="api"\n')
            (root / filename).write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(tmp_path / "api" / "app.py"), str(tmp_path / "web" / "app.ts")])
        stamp = tmp_path / STAMP_RELPATH
        stamp.parent.mkdir(parents=True)
        stamp.write_text(json.dumps({
            "ok": True, "session_id": "sess-g", "scope": "full",
            "workspaces": [{"path": "api", "ok": True, "result_state": "pass", "scope": "full"}],
        }))
        with patch("fettle.config.state_dir", return_value=state):
            result = run_check(_gate_ctx(tmp_path, _cfg()))
        assert result.decision == Decision.ADVISORY
        assert "web" in result.message

    def test_multi_workspace_stamp_covering_affected_workspaces_allows(self, tmp_path):
        from fettle.verify_gate import _write_stamp
        for path, marker, filename in (
            ("api", "pyproject.toml", "app.py"),
            ("web", "package.json", "app.ts"),
        ):
            root = tmp_path / path
            root.mkdir()
            (root / marker).write_text("{}" if marker == "package.json" else '[project]\nname="api"\n')
            (root / filename).write_text("")
        state = tmp_path / "state" / "sess-g"
        _write_edits(state, [str(tmp_path / "api" / "app.py"), str(tmp_path / "web" / "app.ts")])
        _write_stamp(str(tmp_path), {
            "ok": True, "result_state": "pass", "exit_code": 0,
            "session_id": "sess-g", "scope": "full",
            "workspaces": [
                {"path": "api", "ok": True, "result_state": "pass", "scope": "full"},
                {"path": "web", "ok": True, "result_state": "pass", "scope": "full"},
            ],
        }, _cfg())
        with patch("fettle.config.state_dir", return_value=state):
            assert run_check(_gate_ctx(tmp_path, _cfg())).decision == Decision.ALLOW


class TestRegistryAndCLI:
    def test_registered_as_stop_gate(self):
        from fettle.dispatcher_registry import CHECKS
        spec = next(s for s in CHECKS if s.name == "verify_gate")
        assert spec.events == frozenset({"Stop"})
        assert spec.budget_ms <= 100  # reads a stamp; never runs tests

    def test_cli_verify_green_exit_0(self, tmp_path):
        repo = _passing_project(tmp_path)
        r = subprocess.run([*CLI, "verify"], cwd=repo,
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert "green" in r.stdout

    def test_cli_verify_red_exit_1(self, tmp_path):
        repo = _project(
            tmp_path, f"{sys.executable} -c \\\"import sys; sys.exit(3)\\\"")
        r = subprocess.run([*CLI, "verify", "--json"], cwd=repo,
                           capture_output=True, text=True)
        assert r.returncode == 1
        assert json.loads(r.stdout)["exit_code"] == 3

    def test_cli_verify_no_command_exit_2(self, tmp_path):
        _git_repo(tmp_path)
        _commit_all(tmp_path)
        r = subprocess.run([*CLI, "verify"], cwd=tmp_path,
                           capture_output=True, text=True)
        assert r.returncode == 2
        assert "test_command" in r.stderr
