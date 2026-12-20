"""P34 mutation evidence integrity contracts."""

import json
import importlib.metadata
import os
import platform
import re
from copy import deepcopy
from pathlib import Path
import subprocess
import sqlite3
import sys
from unittest.mock import Mock, patch

import pytest

from fettle.mutation_test import (
    _TEST_RUNNER,
    build_mutation_cache_identity,
    build_advisory_reuse_identity,
    build_mutation_report_artifact,
    build_capacity_recovery_lineage,
    collect_mutation_dependency_identities,
    restore_mutation_native_cache,
    save_mutation_native_cache,
    mutation_cache_reusable,
    _checkpoint_environment_digest,
    _canonical_digest,
    _runtime_cache_identity,
    _source_tree_digest,
    _shard_files,
    _shard_ranges,
    _patch_for_ranges,
    _mapped_tests,
    aggregate_shards,
    aggregate_d4_shards,
    build_d4_corpus_identity,
    build_d4_evidence_index,
    evaluate_d4_admission,
    aggregate_capacity_validation_shards,
    _get_all_py_files,
    _get_changed_py_files,
    _git_path_is_added,
    _select_changed_mutation_scope,
    _find_replacement,
    _parse_result_ids,
    _collect_range_results,
    _reset_generated_mutants,
    _canonical_mutant,
    _collect_mutant_records,
    _is_version_only_pyproject_change,
    _parse_show_all,
    _validate_report_schema,
    _rerun_mutant,
    _run_mutmut,
    _run_mutmut_process,
    _terminate_process_tree,
    _MutationProcessTerminationError,
    _preflight_mutmut,
    aggregate_preflight_shards,
    _run_shard_modules,
    evaluate_stability,
    evaluate_policy,
    compute_score,
    format_report,
    format_github_summary,
    write_timeout_evidence,
    main,
    run_mutation_test,
    run_mutation_preflight,
    merge_mutation_checkpoints,
    pending_mutation_records,
    execute_pending_mutations,
    evaluate_advisory_projection,
    report_from_mutation_checkpoint,
    prepare_shard_replay_matrix,
    prepare_advisory_reuse,
    prepare_advisory_reuse_candidates,
    select_shard_attempts,
    select_shard_subset_attempts,
    select_bounded_shard_attempts,
    run_resumable_mutation_shard,
    validate_capacity_validation_results,
    validate_capacity_recovery_lineage,
    validate_capacity_recovery_results,
    validate_captured_runtime_environment,
    load_partition_manifest,
    load_mutation_pr_scope,
    reconcile_capacity_provider_accounting,
    write_partition_manifests,
    write_changed_partition_manifests,
)

FIXTURES = Path(__file__).parent / "fixtures" / "mutation"


def _capacity_manifest(index, line_range):
    manifest = {
        "schema_version": "1", "revision": "a" * 40, "shard_index": index,
        "shard_count": 6, "files": [line_range["file"]], "ranges": [line_range],
    }
    manifest["digest"] = _canonical_digest(manifest)
    return manifest








class _OsNameProxy:
    """Override the mutation module's platform without mutating global os.name."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, name):
        return getattr(os, name)


def _use_mutation_os(monkeypatch, name):
    monkeypatch.setattr("fettle.mutation_test.os", _OsNameProxy(name))


def test_historical_failure_fixture_references_executable_regressions():
    scenarios = json.loads((FIXTURES / "historical-failures.json").read_text())["scenarios"]

    assert len(scenarios) == 9
    assert all(callable(globals().get(case["regression_test"])) for case in scenarios)
    assert all("shard" not in case and "engine_id" not in case for case in scenarios)


def _proc(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


def test_mutmut_process_timeout_restores_all_python_sources_and_removes_backup(tmp_path):
    source = tmp_path / "src" / "nested.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o744)
    initial_mode = source.stat().st_mode & 0o777
    script = (
        "from pathlib import Path; import time; "
        "p=Path('src/nested.py'); "
        "Path('src/nested.py.bak').write_bytes(p.read_bytes()); "
        "p.write_text(\"VALUE = 'mutated'\\n\"); p.chmod(0o600); time.sleep(30)"
    )

    with pytest.raises(subprocess.TimeoutExpired):
        _run_mutmut_process(
            [sys.executable, "-c", script, "--paths-to-mutate=src/nested.py"],
            str(tmp_path),
            0.2,
        )

    assert source.read_text() == "VALUE = 'original'\n"
    assert source.stat().st_mode & 0o777 == initial_mode
    assert not (tmp_path / "src/nested.py.bak").exists()


@pytest.mark.parametrize("filename", ["quality_scan.py", "import_graph.py"])
def test_mutmut_process_stops_descendants_after_leader_exits(tmp_path, filename):
    source = tmp_path / "fettle" / filename
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o744)
    initial_mode = source.stat().st_mode & 0o777
    child = (
        "import time; from pathlib import Path; "
        f"time.sleep(0.15); Path('fettle/{filename}').write_text(\"VALUE = 'late-mutant'\\n\")"
    )
    parent = (
        "import subprocess,sys; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}], "
        "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
    )

    result = _run_mutmut_process([sys.executable, "-c", parent], str(tmp_path), 5)
    __import__("time").sleep(0.35)

    assert result.returncode == 0
    assert source.read_text() == "VALUE = 'original'\n"
    assert source.stat().st_mode & 0o777 == initial_mode


def test_windows_cleanup_targets_descendants_after_leader_exit(monkeypatch):
    process = Mock(pid=123)
    process.poll.return_value = 0
    close_job = Mock()
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr("fettle.mutation_test._close_windows_kill_job", close_job)

    _terminate_process_tree(process)

    close_job.assert_called_once_with(process)


def test_windows_cleanup_failure_is_not_hidden(monkeypatch):
    process = Mock(pid=123)
    process.poll.return_value = 0
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr(
        "fettle.mutation_test._close_windows_kill_job",
        Mock(side_effect=PermissionError("denied")),
    )

    with pytest.raises(OSError, match="process tree termination failed: denied"):
        _terminate_process_tree(process)


def test_windows_job_attachment_failure_stops_worker_before_restoration(monkeypatch, tmp_path):
    process = Mock()
    process._fettle_job_handle = None
    process.communicate.return_value = ("", "")
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr("fettle.mutation_test.subprocess.CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", Mock(return_value=process))
    monkeypatch.setattr(
        "fettle.mutation_test._attach_windows_kill_job",
        Mock(side_effect=PermissionError("denied")),
    )

    with pytest.raises(PermissionError, match="denied"):
        _run_mutmut_process([sys.executable, "-c", "pass"], str(tmp_path), 5)

    process.kill.assert_called_once_with()
    process.wait.assert_called_once_with(timeout=10)


@pytest.mark.parametrize("failure", [OSError("kill failed"), KeyboardInterrupt()])
def test_windows_attachment_cleanup_failure_blocks_restoration(monkeypatch, tmp_path, failure):
    source = tmp_path / "source.py"
    source.write_text("VALUE = 'original'\n")
    process = Mock()
    process._fettle_job_handle = None
    process.kill.side_effect = failure
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr("fettle.mutation_test.subprocess.CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", Mock(return_value=process))

    def fail_attachment(_process):
        source.write_text("VALUE = 'mutated'\n")
        raise OSError("attach failed")

    monkeypatch.setattr("fettle.mutation_test._attach_windows_kill_job", fail_attachment)

    with pytest.raises(OSError, match="cannot confirm unattached Windows mutation process stopped"):
        _run_mutmut_process([sys.executable, "-c", "pass"], str(tmp_path), 5)

    assert source.read_text() == "VALUE = 'mutated'\n"


def test_windows_worker_is_attached_before_it_is_resumed(monkeypatch, tmp_path):
    events = []
    process = Mock(returncode=0)
    process._fettle_job_handle = None
    process.communicate.return_value = ("", "")
    process.poll.return_value = 0
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr("fettle.mutation_test.subprocess.CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    popen = Mock(return_value=process)
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", popen)
    monkeypatch.setattr(
        "fettle.mutation_test._attach_windows_kill_job", lambda child: events.append(("attach", child)),
    )
    monkeypatch.setattr(
        "fettle.mutation_test._resume_windows_process", lambda child: events.append(("resume", child)),
    )
    monkeypatch.setattr(
        "fettle.mutation_test._terminate_process_tree", lambda child: events.append(("terminate", child)),
    )

    _run_mutmut_process([sys.executable, "-c", "pass"], str(tmp_path), 5)

    assert popen.call_args.kwargs["creationflags"] == 516
    assert events == [("attach", process), ("resume", process), ("terminate", process)]


def test_windows_resume_failure_closes_attached_job(monkeypatch, tmp_path):
    events = []
    process = Mock()
    process._fettle_job_handle = None
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr("fettle.mutation_test.subprocess.CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", Mock(return_value=process))
    def attach(child):
        child._fettle_job_handle = 1
        events.append(("attach", child))

    monkeypatch.setattr("fettle.mutation_test._attach_windows_kill_job", attach)
    monkeypatch.setattr(
        "fettle.mutation_test._resume_windows_process",
        Mock(side_effect=OSError("resume failed")),
    )
    monkeypatch.setattr(
        "fettle.mutation_test._close_windows_kill_job", lambda child: events.append(("close", child)),
    )

    with pytest.raises(OSError, match="resume failed"):
        _run_mutmut_process([sys.executable, "-c", "pass"], str(tmp_path), 5)

    assert events == [("attach", process), ("close", process)]
    process.kill.assert_not_called()


def test_windows_resume_cleanup_failure_does_not_restore_source(monkeypatch, tmp_path):
    source = tmp_path / "source.py"
    source.write_text("VALUE = 'original'\n")
    process = Mock()
    process._fettle_job_handle = None
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr("fettle.mutation_test.subprocess.CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", Mock(return_value=process))

    def attach(_process):
        _process._fettle_job_handle = 1
        source.write_text("VALUE = 'mutated'\n")

    monkeypatch.setattr("fettle.mutation_test._attach_windows_kill_job", attach)
    monkeypatch.setattr(
        "fettle.mutation_test._resume_windows_process", Mock(side_effect=OSError("resume failed")),
    )
    monkeypatch.setattr(
        "fettle.mutation_test._close_windows_kill_job",
        Mock(side_effect=_MutationProcessTerminationError("unconfirmed", tree_stopped=False)),
    )

    with pytest.raises(OSError, match="unconfirmed"):
        _run_mutmut_process([sys.executable, "-c", "pass"], str(tmp_path), 5)

    assert source.read_text() == "VALUE = 'mutated'\n"


def test_windows_interrupt_after_resume_stops_job_before_restoration(monkeypatch, tmp_path):
    events = []
    process = Mock()
    process._fettle_job_handle = None
    _use_mutation_os(monkeypatch, "nt")
    monkeypatch.setattr("fettle.mutation_test.subprocess.CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", Mock(return_value=process))
    def attach(child):
        child._fettle_job_handle = 1
        events.append(("attach", child))

    monkeypatch.setattr("fettle.mutation_test._attach_windows_kill_job", attach)

    def interrupt_after_resume(child):
        events.append(("resume", child))
        raise KeyboardInterrupt

    monkeypatch.setattr("fettle.mutation_test._resume_windows_process", interrupt_after_resume)
    monkeypatch.setattr(
        "fettle.mutation_test._close_windows_kill_job", lambda child: events.append(("close", child)),
    )
    monkeypatch.setattr(
        "fettle.mutation_test._restore_mutation_source_state",
        lambda *_args: (events.append(("restore", process)) or ("", [])),
    )

    with pytest.raises(KeyboardInterrupt):
        _run_mutmut_process([sys.executable, "-c", "pass"], str(tmp_path), 5)

    assert events == [
        ("attach", process), ("resume", process), ("close", process), ("restore", process),
    ]


def test_unconfirmed_tree_termination_does_not_restore_source(monkeypatch, tmp_path):
    source = tmp_path / "source.py"
    source.write_text("VALUE = 'original'\n")

    class FailedProcess:
        pid = 123
        returncode = 1

        def communicate(self, timeout=None):
            if timeout is not None:
                source.write_text("VALUE = 'mutated'\n")
                raise subprocess.TimeoutExpired([], timeout)
            return "", ""

        def poll(self):
            return self.returncode

    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", lambda *args, **kwargs: FailedProcess())
    monkeypatch.setattr("fettle.mutation_test._attach_windows_kill_job", lambda _process: None)
    monkeypatch.setattr("fettle.mutation_test._resume_windows_process", lambda _process: None)
    monkeypatch.setattr(
        "fettle.mutation_test._terminate_process_tree",
        Mock(side_effect=_MutationProcessTerminationError("unconfirmed", tree_stopped=False)),
    )

    with pytest.raises(OSError, match="unconfirmed"):
        _run_mutmut_process([sys.executable, "-c", "pass"], str(tmp_path), 5)

    assert source.read_text() == "VALUE = 'mutated'\n"


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group contract")
def test_mutmut_process_fails_closed_when_descendant_termination_fails(
    monkeypatch, tmp_path,
):
    source = tmp_path / "fettle" / "quality_scan.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    child = (
        "import time; from pathlib import Path; "
        "time.sleep(0.15); Path('fettle/quality_scan.py').write_text(\"VALUE = 'late-mutant'\\n\")"
    )
    parent = (
        "import subprocess,sys; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}], "
        "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
    )
    monkeypatch.setattr(
        "fettle.mutation_test.os.killpg",
        lambda *_args: (_ for _ in ()).throw(PermissionError("denied")),
    )

    with pytest.raises(OSError, match="process tree termination failed"):
        _run_mutmut_process([sys.executable, "-c", parent], str(tmp_path), 5)
    __import__("time").sleep(0.35)

    assert source.read_text() == "VALUE = 'late-mutant'\n"


def test_mutmut_process_keyboard_interrupt_restores_source(monkeypatch, tmp_path):
    source = tmp_path / "src" / "nested.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)

    class InterruptedProcess:
        pid = 123
        returncode = -2

        def communicate(self, timeout=None):
            if timeout is not None:
                (tmp_path / "src/nested.py.bak").write_text("VALUE = 'original'\n")
                source.write_text("VALUE = 'mutated'\n")
                raise KeyboardInterrupt
            return "", ""

        def poll(self):
            return None

        def wait(self):
            return self.returncode

    process = InterruptedProcess()
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr("fettle.mutation_test._terminate_process_tree", lambda child: None)

    with pytest.raises(KeyboardInterrupt):
        _run_mutmut_process(
            ["mutmut", "run", "1", "--paths-to-mutate=src/nested.py"],
            str(tmp_path),
            10,
        )

    assert source.read_text() == "VALUE = 'original'\n"
    assert source.stat().st_mode & 0o777 == 0o755
    assert not (tmp_path / "src/nested.py.bak").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal contract")
def test_mutmut_process_sigterm_restores_source(tmp_path):
    source = tmp_path / "src" / "nested.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o744)
    original_mode = source.stat().st_mode & 0o777
    unrelated_backup = tmp_path / "src/user-notes.py.bak"
    unrelated_backup.write_text("user backup\n")
    unrelated_file = tmp_path / "notes.txt"
    unrelated_file.write_text("leave me alone\n")
    child = (
        "from pathlib import Path; import os,time; "
        "p=Path('src/nested.py'); Path('src/nested.py.bak').write_bytes(p.read_bytes()); "
        "p.write_text(\"VALUE = 'mutated'\\n\"); p.chmod(0o600); "
        "ready=Path('fixture-ready.tmp'); ready.write_text(str(os.getpid())); "
        "os.replace(ready, 'fixture-ready'); time.sleep(30)"
    )
    wrapper = (
        "import sys; from fettle.mutation_test import _run_mutmut_process; "
        f"_run_mutmut_process([sys.executable, '-c', {child!r}], '.', 60)"
    )
    environment = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    process = subprocess.Popen(
        [sys.executable, "-c", wrapper], cwd=tmp_path, env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        deadline = __import__("time").monotonic() + 5
        ready = tmp_path / "fixture-ready"
        while not ready.exists():
            assert process.poll() is None
            if __import__("time").monotonic() >= deadline:
                pytest.fail("mutation child did not apply its fixture mutation")
            __import__("time").sleep(0.01)
        child_pid = int(ready.read_text())
        ready.unlink()
        assert source.read_text() == "VALUE = 'mutated'\n"
        assert source.stat().st_mode & 0o777 == 0o600
        assert source.with_name(source.name + ".bak").read_text() == "VALUE = 'original'\n"
        process.terminate()
        process.communicate(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode != 0
    assert source.read_text() == "VALUE = 'original'\n"
    assert source.stat().st_mode & 0o777 == original_mode
    assert not (tmp_path / "src/nested.py.bak").exists()
    with pytest.raises(ProcessLookupError):
        os.killpg(child_pid, 0)
    assert unrelated_backup.read_text() == "user backup\n"
    assert unrelated_file.read_text() == "leave me alone\n"


def test_mutmut_process_rejects_unexplained_source_drift_and_residue(tmp_path):
    source = tmp_path / "src" / "nested.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    script = (
        "from pathlib import Path; "
        "p=Path('src/nested.py'); p.write_text(\"VALUE = 'mutated'\\n\"); "
        "Path('src/unrelated.orig').write_text('residue')"
    )

    with pytest.raises(OSError, match="source integrity"):
        _run_mutmut_process([sys.executable, "-c", script], str(tmp_path), 10)

    assert source.read_text() == "VALUE = 'mutated'\n"
    assert (tmp_path / "src/unrelated.orig").is_file()


def test_mutmut_process_repairs_but_rejects_unrestored_success(tmp_path):
    source = tmp_path / "src" / "nested.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    script = (
        "from pathlib import Path; "
        "p=Path('src/nested.py'); Path('src/nested.py.bak').write_bytes(p.read_bytes()); "
        "p.write_text(\"VALUE = 'mutated'\\n\")"
    )

    with pytest.raises(OSError, match="returned without restoring"):
        _run_mutmut_process([sys.executable, "-c", script], str(tmp_path), 10)

    assert source.read_text() == "VALUE = 'original'\n"
    assert not (tmp_path / "src/nested.py.bak").exists()


def test_mutmut_process_rejects_unexplained_mode_drift(tmp_path):
    source = tmp_path / "src" / "command.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)
    script = "from pathlib import Path; Path('src/command.py').chmod(0o644)"

    with pytest.raises(OSError, match="source integrity"):
        _run_mutmut_process([sys.executable, "-c", script], str(tmp_path), 10)

    assert source.stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize("exit_code", [0, 1, 2])
def test_mutmut_process_restores_in_scope_mode_after_engine_consumes_backup(tmp_path, exit_code):
    source = tmp_path / "src" / "command.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)
    script = (
        "from pathlib import Path; import shutil,sys; "
        "p=Path('src/command.py'); b=Path('src/command.py.bak'); "
        "b.write_bytes(p.read_bytes()); p.write_text(\"VALUE = 'mutated'\\n\"); "
        f"shutil.move(b, p); sys.exit({exit_code})"
    )

    result = _run_mutmut_process(
        [
            sys.executable, "-c", script,
            "--paths-to-mutate=src/command.py",
        ],
        str(tmp_path),
        10,
    )

    assert result.returncode == exit_code
    assert source.read_text() == "VALUE = 'original'\n"
    assert source.stat().st_mode & 0o777 == 0o755
    assert not source.with_name(source.name + ".bak").exists()


def test_mutmut_process_rejects_out_of_scope_mode_only_drift(tmp_path):
    source = tmp_path / "src" / "command.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)
    script = "from pathlib import Path; Path('src/command.py').chmod(0o644)"

    with pytest.raises(OSError, match="source integrity"):
        _run_mutmut_process(
            [
                sys.executable, "-c", script,
                "--paths-to-mutate=src/other.py",
            ],
            str(tmp_path),
            10,
        )

    assert source.stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize(
    "scope_argument",
    [
        None,
        "--paths-to-mutate=",
        "--paths-to-mutate=/src/command.py",
        "--paths-to-mutate=../src/command.py",
    ],
)
def test_mutmut_process_malformed_scope_fails_closed(scope_argument, tmp_path):
    source = tmp_path / "src" / "command.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)
    script = "from pathlib import Path; Path('src/command.py').chmod(0o644)"
    argv = [sys.executable, "-c", script]
    if scope_argument is not None:
        argv.append(scope_argument)

    with pytest.raises(OSError, match="source integrity"):
        _run_mutmut_process(argv, str(tmp_path), 10)

    assert source.stat().st_mode & 0o777 == 0o644
    assert not source.with_name(source.name + ".bak").exists()


def test_mutmut_process_does_not_hide_in_scope_content_and_mode_drift(tmp_path):
    source = tmp_path / "src" / "command.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)
    script = (
        "from pathlib import Path; p=Path('src/command.py'); "
        "p.write_text(\"VALUE = 'changed'\\n\"); p.chmod(0o644)"
    )

    with pytest.raises(OSError, match="source integrity"):
        _run_mutmut_process(
            [sys.executable, "-c", script, "--paths-to-mutate=src/command.py"],
            str(tmp_path),
            10,
        )

    assert source.read_text() == "VALUE = 'changed'\n"
    assert source.stat().st_mode & 0o777 == 0o644


def test_mutmut_process_timeout_restores_in_scope_mode_only_drift(tmp_path):
    source = tmp_path / "src" / "command.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)
    original_mode = source.stat().st_mode & 0o777
    script = (
        "import time; from pathlib import Path; "
        "Path('src/command.py').chmod(0o644); time.sleep(30)"
    )

    with pytest.raises(subprocess.TimeoutExpired):
        _run_mutmut_process(
            [
                sys.executable, "-c", script,
                "--paths-to-mutate=src/command.py",
            ],
            str(tmp_path),
            1,
        )

    assert source.read_text() == "VALUE = 'original'\n"
    assert source.stat().st_mode & 0o777 == original_mode


def test_mutmut_process_keyboard_interrupt_restores_in_scope_mode_only_drift(
    monkeypatch, tmp_path,
):
    source = tmp_path / "src" / "command.py"
    source.parent.mkdir()
    source.write_text("VALUE = 'original'\n")
    source.chmod(0o755)

    class InterruptedProcess:
        pid = 123
        returncode = -2

        def communicate(self, timeout=None):
            if timeout is not None:
                source.chmod(0o644)
                raise KeyboardInterrupt
            return "", ""

        def poll(self):
            return self.returncode

    process = InterruptedProcess()
    monkeypatch.setattr("fettle.mutation_test.subprocess.Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr("fettle.mutation_test._terminate_process_tree", lambda child: None)

    with pytest.raises(KeyboardInterrupt):
        _run_mutmut_process(
            ["mutmut", "run", "--paths-to-mutate=src/command.py"], str(tmp_path), 10,
        )

    assert source.read_text() == "VALUE = 'original'\n"
    assert source.stat().st_mode & 0o777 == 0o755


def test_mutmut_process_does_not_start_without_complete_source_manifest(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "fettle.mutation_test._mutation_source_state",
        lambda root: (_ for _ in ()).throw(OSError("unreadable source")),
    )
    monkeypatch.setattr(
        "fettle.mutation_test.subprocess.Popen",
        lambda *args, **kwargs: pytest.fail("mutation process started"),
    )

    with pytest.raises(OSError, match="pre-run mutation source manifest"):
        _run_mutmut_process(["mutmut", "run", "1"], str(tmp_path), 10)


def test_score_counts_every_non_skipped_outcome_and_rejects_zero():
    assert compute_score(6, 1, 1, 1, 1) == pytest.approx(85.7142857)
    assert compute_score(0, 0, 0, 0, 0) is None


@pytest.mark.parametrize(
    "mode,budget,count,passed,reason",
    [
        ("advisory", None, 1, True, "uncalibrated"),
        ("enforce", 0, 0, True, None),
        ("enforce", 2, 2, True, None),
        ("enforce", 2, 3, False, "timeout budget exceeded"),
    ],
)
def test_policy_timeout_budget_boundaries(mode, budget, count, passed, reason):
    cfg = {
        "mode": mode, "score_target": 70, "max_untested": 0,
        "max_mutant_timeouts": budget, "max_suspicious_mutants": 0,
    }
    result = evaluate_policy(
        {"killed": 8, "survived": 2, "timeout": count, "suspicious": 0, "untested": 0}, cfg
    )
    assert result["passed"] is passed
    assert (reason is None) == (not result["reasons"])
    if reason:
        assert reason in result["reasons"][0]


@pytest.mark.parametrize(
    "mode,budget,count,passed,reason",
    [
        ("advisory", None, 1, True, "uncalibrated"),
        ("enforce", 0, 0, True, None),
        ("enforce", 2, 2, True, None),
        ("enforce", 2, 3, False, "suspicious budget exceeded"),
    ],
)
def test_policy_suspicious_budget_boundaries(mode, budget, count, passed, reason):
    cfg = {
        "mode": mode, "score_target": 70, "max_untested": 0,
        "max_mutant_timeouts": 0, "max_suspicious_mutants": budget,
    }
    result = evaluate_policy(
        {"killed": 8, "survived": 2, "timeout": 0, "suspicious": count, "untested": 0}, cfg
    )
    assert result["passed"] is passed
    assert (reason is None) == (not result["reasons"])
    if reason:
        assert reason in result["reasons"][0]


@pytest.mark.parametrize("mode", ["advisory", "enforce"])
def test_required_skipped_outcome_is_always_incomplete(mode):
    result = evaluate_policy(
        {
            "killed": 9, "survived": 1, "timeout": 0,
            "suspicious": 0, "untested": 0, "skipped": 1,
        },
        {"mode": mode, "score_target": 70, "max_untested": 0},
    )

    assert result["passed"] is False
    assert result["eligible"] is False
    assert result["score"] is None
    assert result["score_eligible"] is False
    assert "required skipped" in result["reasons"][0]


def test_policy_suppresses_only_tiny_scope_score_decision():
    result = evaluate_policy(
        {"killed": 1, "survived": 1, "timeout": 0, "suspicious": 0, "untested": 0},
        {
            "mode": "enforce", "score_target": 80, "minimum_scored_mutants": 3,
            "max_untested": 0, "max_mutant_timeouts": 0, "max_suspicious_mutants": 0,
        },
    )

    assert result["score"] == 50.0
    assert result["score_eligible"] is False
    assert result["passed"] is True
    assert "minimum" in result["reasons"][0]


@pytest.mark.parametrize("decided,score_eligible,passed", [(3, True, False), (4, True, False)])
def test_policy_applies_score_at_and_above_minimum_scope(decided, score_eligible, passed):
    result = evaluate_policy(
        {
            "killed": 1, "survived": decided - 1, "timeout": 0,
            "suspicious": 0, "untested": 0,
        },
        {
            "mode": "enforce", "score_target": 80, "minimum_scored_mutants": 3,
            "max_untested": 0, "max_mutant_timeouts": 0, "max_suspicious_mutants": 0,
        },
    )

    assert result["score_eligible"] is score_eligible
    assert result["passed"] is passed
    assert "below target" in result["reasons"][0]


@pytest.mark.parametrize("bad", ["12,45", "mutant-12", "12\n45", "12  45 extra"])
def test_result_id_parser_is_strict(bad):
    with pytest.raises(ValueError):
        _parse_result_ids(bad)
    assert _parse_result_ids("12 45\n") == ["12", "45"]


def test_canonical_identity_ignores_engine_id_and_unrelated_line_movement(tmp_path):
    source = "def eligible_for_discount(total: int) -> bool:\n    return total >= 100\n"
    moved = "def eligible_for_discount(total: int) -> bool:\n    notice = 'unrelated'\n    return total >= 100\n"
    original_path = tmp_path / "original.py"
    moved_path = tmp_path / "moved.py"
    original_path.write_text(source)
    moved_path.write_text(moved)
    diff = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"][0]["diff"]

    first = _canonical_mutant(str(tmp_path), "src/calculator.py", source, diff, "41", "survived", [])
    second = _canonical_mutant(str(tmp_path), "src/calculator.py", moved, diff, "999", "survived", [])

    assert first["fingerprint"] == second["fingerprint"]
    assert first["engine_id"] != second["engine_id"]
    assert first["source_context_digest"] != second["source_context_digest"]
    assert first["line"] == 2
    assert second["line"] == 3


def test_canonical_identity_distinguishes_transformations_on_one_line(tmp_path):
    source = "def eligible_for_discount(total: int) -> bool:\n    return total >= 100\n"
    records = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"]

    mutants = [
        _canonical_mutant(str(tmp_path), "src/calculator.py", source, item["diff"], item["engine_id"], item["state"], [])
        for item in records
    ]

    assert mutants[0]["fingerprint"] != mutants[1]["fingerprint"]
    assert mutants[0]["before"] == "total >= 100"
    assert mutants[0]["after"] == "total > 100"
    assert mutants[1]["after"] == "101"


def test_canonical_identity_distinguishes_same_method_name_in_different_classes(tmp_path):
    source = (
        "class First:\n"
        "    def create(self):\n"
        "        return {'schema_version': 1}\n\n"
        "class Second:\n"
        "    def create(self):\n"
        "        return {'schema_version': 1}\n"
    )
    first_diff = (
        "--- src/models.py\n+++ src/models.py\n@@ -2,2 +2,2 @@\n"
        "     def create(self):\n"
        "-        return {'schema_version': 1}\n"
        "+        return {'XXschema_versionXX': 1}\n"
    )
    second_diff = first_diff.replace("@@ -2,2 +2,2 @@", "@@ -6,2 +6,2 @@")

    first = _canonical_mutant(
        str(tmp_path), "src/models.py", source, first_diff, "1", "survived", [],
    )
    second = _canonical_mutant(
        str(tmp_path), "src/models.py", source, second_diff, "2", "survived", [],
    )

    assert first["symbol"] == "First.create"
    assert second["symbol"] == "Second.create"
    assert first["fingerprint_version"] == second["fingerprint_version"] == "2"
    assert first["fingerprint"] != second["fingerprint"]


def test_canonical_identity_handles_mutmut_diff_that_is_not_parseable_python(tmp_path):
    source = 'def translate(payload):\n    payload = {**payload, "tool_name": "Bash"}\n    return payload\n'
    diff = (
        "--- src/adapter.py\n+++ src/adapter.py\n@@ -1,3 +1,3 @@\n"
        " def translate(payload):\n"
        '-    payload = {**payload, "tool_name": "Bash"}\n'
        '+    payload = {*payload, "tool_name": "Bash"}\n'
        "     return payload\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/adapter.py", source, diff, "15", "survived", []
    )

    assert mutant["symbol"] == "translate"
    assert mutant["operator"] == "textual"
    assert mutant["before"] == 'payload = {**payload, "tool_name": "Bash"}'
    assert mutant["after"] == 'payload = {*payload, "tool_name": "Bash"}'


def test_canonical_identity_handles_multiline_mapping_unpack_display(tmp_path):
    source = "def merge(finding):\n    return {\n        **finding,\n        'status': 'new',\n    }\n"
    diff = (
        "--- src/adapter.py\n+++ src/adapter.py\n@@ -1,5 +1,5 @@\n"
        " def merge(finding):\n"
        "     return {\n"
        "-        **finding,\n"
        "+        *finding,\n"
        "         'status': 'new',\n"
        "     }\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/adapter.py", source, diff, "15", "survived", []
    )

    assert mutant["operator"] == "textual"
    assert mutant["before"] == "**finding,"
    assert mutant["after"] == "*finding,"


def test_canonical_identity_handles_one_mutation_spanning_multiple_hunks(tmp_path):
    source = '''def render(rule_id):
    yaml_content = f"""rules:
  - id: {rule_id}
    generated: now
"""
    return yaml_content
'''
    diff = '''--- src/render.py
+++ src/render.py
@@ -1,4 +1,4 @@
 def render(rule_id):
-    yaml_content = f"""rules:
+    yaml_content = f"""XXrules:
   - id: {rule_id}
     generated: now
@@ -3,4 +3,4 @@
   - id: {rule_id}
     generated: now
-"""
+XX"""
     return yaml_content
'''

    mutant = _canonical_mutant(
        str(tmp_path), "src/render.py", source, diff, "89", "survived", [],
    )

    assert mutant["operator"] == "JoinedStr"
    assert mutant["before"].startswith("f'rules:")
    assert mutant["after"].startswith("f'XXrules:")


def test_canonical_identity_rejects_multi_hunk_context_that_does_not_match_source(tmp_path):
    source = "first = 1\nsecond = 2\n"
    diff = (
        "--- src/a.py\n+++ src/a.py\n@@ -1 +1 @@\n-first = 1\n+first = 0\n"
        "@@ -2 +2 @@\n-wrong = 2\n+second = 3\n"
    )

    with pytest.raises(ValueError, match="does not match source"):
        _canonical_mutant(str(tmp_path), "src/a.py", source, diff, "1", "survived", [])


def test_canonical_identity_rejects_multi_hunk_header_count_mismatch(tmp_path):
    diff = (
        "--- src/a.py\n+++ src/a.py\n@@ -1,2 +1 @@\n-x = 1\n+x = 2\n"
        "@@ -2 +2 @@\n-y = 1\n+y = 2\n"
    )

    with pytest.raises(ValueError, match="hunk size"):
        _canonical_mutant(str(tmp_path), "src/a.py", "x = 1\ny = 1\n", diff, "1", "survived", [])


@pytest.mark.parametrize(
    "diff,message",
    [
        (
            "--- src/a.py\n+++ src/a.py\n@@ -0 +0 @@\n-x = 1\n+x = 2\n"
            "@@ -1 +1 @@\n-x = 1\n+x = 3\n",
            "start is invalid",
        ),
        (
            "--- src/a.py\n+++ src/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
            "@@ -1 +1 @@\n-x = 1\n+x = 2\n",
            "duplicate edits",
        ),
        (
            "--- src/a.py\n+++ src/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
            "@@ -3,0 +3 @@\n+y = 1\n",
            "outside source",
        ),
    ],
)
def test_canonical_identity_rejects_invalid_multi_hunk_positions(tmp_path, diff, message):
    with pytest.raises(ValueError, match=message):
        _canonical_mutant(str(tmp_path), "src/a.py", "x = 1\n", diff, "1", "survived", [])


def test_canonical_identity_normalizes_multi_hunk_unicode(tmp_path):
    source = "first = 'é'\nsecond = 'é'\n"
    diff = (
        "--- src/a.py\n+++ src/a.py\n@@ -1 +1 @@\n-first = 'e\u0301'\n+first = 'a'\n"
        "@@ -2 +2 @@\n-second = 'e\u0301'\n+second = 'a'\n"
    )

    mutant = _canonical_mutant(str(tmp_path), "src/a.py", source, diff, "1", "survived", [])

    assert mutant["operator"] == "Module"
    assert "e\u0301" not in mutant["before"]
    assert mutant["before"] == "first = 'é'\nsecond = 'é'"


def test_canonical_identity_handles_deletion_only_diff(tmp_path):
    source = "def normalize(value):\n    value = value.strip()\n    return value\n"
    diff = (
        "--- src/normalize.py\n+++ src/normalize.py\n@@ -1,3 +1,2 @@\n"
        " def normalize(value):\n"
        "-    value = value.strip()\n"
        "     return value\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/normalize.py", source, diff, "46", "survived", []
    )

    assert mutant["symbol"] == "normalize"
    assert mutant["before"] == "value = value.strip()"
    assert mutant["after"] == ""


def test_canonical_identity_handles_context_anchored_insertion_only_diff(tmp_path):
    source = "def normalize(value):\n    return value\n"
    diff = (
        "--- src/normalize.py\n+++ src/normalize.py\n@@ -1,2 +1,3 @@\n"
        " def normalize(value):\n"
        "+    value = value.strip()\n"
        "     return value\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/normalize.py", source, diff, "62", "survived", []
    )

    assert mutant["symbol"] == "normalize"
    assert mutant["before"] == ""
    assert mutant["after"] == "value = value.strip()"


def test_canonical_identity_uses_textual_fallback_for_arbitrary_invalid_python(tmp_path):
    source = "def enabled(value):\n    return value is not None\n"
    diff = (
        "--- src/policy.py\n+++ src/policy.py\n@@ -1,2 +1,2 @@\n"
        " def enabled(value):\n"
        "-    return value is not None\n"
        "+    return value is not\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/policy.py", source, diff, "63", "survived", []
    )

    assert mutant["operator"] == "textual"
    assert mutant["before"] == "return value is not None"
    assert mutant["after"] == "return value is not"


def test_canonical_identity_rejects_unanchored_insertion(tmp_path):
    diff = "--- src/a.py\n+++ src/a.py\n@@ -1,0 +1 @@\n+x = 1\n"

    with pytest.raises(ValueError, match="anchored uniquely"):
        _canonical_mutant(str(tmp_path), "src/a.py", "", diff, "1", "survived", [])


@pytest.mark.parametrize(
    "diff",
    [
        "",
        "not a diff",
        "--- /tmp/outside.py\n+++ /tmp/outside.py\n@@ -1 +1 @@\n-x\n+y\n",
        "--- src/a.py\n+++ src/b.py\n@@ -1 +1 @@\n-x\n+y\n",
        "--- src/a.py\n+++ src/a.py\n@@ -1 +1 @@\n x\n",
    ],
)
def test_malformed_mutation_details_fail_closed(tmp_path, diff):
    with pytest.raises(ValueError):
        _canonical_mutant(str(tmp_path), "src/a.py", "x\n", diff, "1", "survived", [])


def test_show_all_parser_selects_expected_records_and_rejects_incomplete_output():
    diff = "--- src/a.py\n+++ src/a.py\n@@ -1 +1 @@\n-x\n+y\n"
    with pytest.raises(ValueError, match="duplicate"):
        _parse_show_all(f"# mutant 1\n{diff}# mutant 1\n{diff}", {"1"})
    with pytest.raises(ValueError, match="missing"):
        _parse_show_all(f"# mutant 1\n{diff}", {"1", "2"})
    with pytest.raises(ValueError, match="large"):
        _parse_show_all("x" * 100, set(), max_bytes=10)

    assert _parse_show_all(f"# mutant 1\n{diff}# mutant 2\n{diff}", {"2"}) == {"2": diff}


def test_show_all_parser_excludes_mutmut_summary_trailer():
    diff = "--- src/a.py\n+++ src/a.py\n@@ -1 +1 @@\n-x\n+y\n"
    output = f"# mutant 1\n{diff}\nUntested/skipped (1)\n\n---- src/a.py (1) ----\n\n# mutant 2\n\n"

    assert _parse_show_all(output, {"1", "2"}) == {"1": diff, "2": "\n"}


def test_show_all_parser_preserves_diff_context_resembling_summary_heading():
    diff = (
        "--- src/a.py\n+++ src/a.py\n@@ -1,2 +1,2 @@\n"
        " Untested/skipped (1)\n-x\n+y\n"
    )

    assert _parse_show_all(f"# mutant 1\n{diff}", {"1"}) == {"1": diff}


def test_collect_records_is_complete_and_rejects_fingerprint_collision(tmp_path):
    (tmp_path / "src").mkdir()
    source = "def eligible_for_discount(total: int) -> bool:\n    return total >= 100\n"
    (tmp_path / "src/calculator.py").write_text(source)
    fixtures = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"]
    output = "".join(f"# mutant {item['engine_id']}\n{item['diff']}" for item in fixtures)
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["survived"] = ["41"]
    ids["suspicious"] = ["42"]

    with patch("fettle.mutation_test._run", return_value=_proc(out=output)):
        records, error = _collect_mutant_records(str(tmp_path), ids, ["tests/test_calculator.py"])
    assert error is None
    assert records is not None and [record["engine_id"] for record in records] == ["41", "42"]
    assert all(record["rerun_command"] for record in records)

    with (
        patch("fettle.mutation_test._run", return_value=_proc(out=output)),
        patch("fettle.mutation_test._fingerprint_digest", return_value="same"),
    ):
        records, error = _collect_mutant_records(str(tmp_path), ids, ["tests/test_calculator.py"])
    assert records is None and error["status"] == "unknown"
    assert "fingerprint" in error["message"]


def test_collect_records_includes_killed_mutants_with_module_local_locator(tmp_path):
    (tmp_path / "src").mkdir()
    source = "def eligible_for_discount(total: int) -> bool:\n    return total >= 100\n"
    (tmp_path / "src/calculator.py").write_text(source)
    fixture = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"][0]
    output = f"# mutant {fixture['engine_id']}\n{fixture['diff']}"
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["killed"] = [fixture["engine_id"]]

    with patch("fettle.mutation_test._run", return_value=_proc(out=output)):
        records, error = _collect_mutant_records(
            str(tmp_path), ids, {"src/calculator.py": ["tests/test_calculator.py"]},
            ["src/calculator.py"],
        )

    assert error is None
    assert records is not None and records[0]["state"] == "killed"
    assert records[0]["locator"] == {
        "file": "src/calculator.py", "engine_id": fixture["engine_id"],
    }


def test_collect_records_falls_back_when_mutmut_show_all_is_empty(tmp_path):
    (tmp_path / "src").mkdir()
    source = "def eligible_for_discount(total: int) -> bool:\n    return total >= 100\n"
    (tmp_path / "src/calculator.py").write_text(source)
    fixture = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"][0]
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["survived"] = [fixture["engine_id"]]

    with patch("fettle.mutation_test._run", side_effect=[
        _proc(out="To show a mutant: mutmut show <id>\n"),
        _proc(out=fixture["diff"]),
    ]) as run:
        records, error = _collect_mutant_records(
            str(tmp_path), ids, {"src/calculator.py": ["tests/test_calculator.py"]},
            ["src/calculator.py"],
        )

    assert error is None
    assert records is not None and records[0]["engine_id"] == fixture["engine_id"]
    assert run.call_args_list[1].args[0] == ["mutmut", "show", fixture["engine_id"]]


def test_collect_records_includes_skipped_mutants(tmp_path):
    (tmp_path / "src").mkdir()
    source = "def eligible_for_discount(total: int) -> bool:\n    return total >= 100\n"
    (tmp_path / "src/calculator.py").write_text(source)
    fixture = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"][0]
    output = f"# mutant {fixture['engine_id']}\n{fixture['diff']}"
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["skipped"] = [fixture["engine_id"]]

    with patch("fettle.mutation_test._run", return_value=_proc(out=output)):
        records, error = _collect_mutant_records(str(tmp_path), ids, ["tests/test_calculator.py"])

    assert error is None
    assert records is not None and records[0]["state"] == "skipped"


@pytest.mark.parametrize("state", ["untested", "skipped"])
def test_collect_records_excludes_empty_unreproducible_engine_mutant(tmp_path, state):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("x = 1\n")
    ids = {name: [] for name in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids[state] = ["1"]

    with patch("fettle.mutation_test._run", return_value=_proc(out="# mutant 1\n\n")):
        records, error = _collect_mutant_records(
            str(tmp_path), ids, {"src/a.py": ["tests/test_a.py"]}, ["src/a.py"]
        )

    assert error is None
    assert records == []
    assert ids[state] == []


def test_collect_records_rejects_empty_scored_engine_mutant(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("x = 1\n")
    ids = {name: [] for name in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["survived"] = ["1"]

    with patch("fettle.mutation_test._run", return_value=_proc(out="# mutant 1\n\n")):
        records, error = _collect_mutant_records(
            str(tmp_path), ids, {"src/a.py": ["tests/test_a.py"]}, ["src/a.py"]
        )

    assert records is None
    assert error["status"] == "unknown"


def test_collect_records_rejects_detail_outside_selected_scope(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/calculator.py").write_text(
        "def eligible_for_discount(total: int) -> bool:\n    return total >= 100\n"
    )
    fixture = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"][0]
    output = f"# mutant {fixture['engine_id']}\n{fixture['diff']}"
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["survived"] = [fixture["engine_id"]]

    with patch("fettle.mutation_test._run", return_value=_proc(out=output)):
        records, error = _collect_mutant_records(
            str(tmp_path), ids, ["tests/test_calculator.py"], ["src/other.py"]
        )

    assert records is None and error["status"] == "unknown"
    assert "selected scope" in error["message"]


def test_collect_records_retains_bounded_canonicalization_diagnostic(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/calculator.py").write_text("def calculate():\n    return 2\n")
    fixture = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"][0]
    output = f"# mutant {fixture['engine_id']}\n{fixture['diff']}"
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["survived"] = [fixture["engine_id"]]

    with patch("fettle.mutation_test._run", return_value=_proc(out=output)):
        records, error = _collect_mutant_records(
            str(tmp_path), ids, ["tests/test_calculator.py"]
        )

    assert records is None
    assert error["diagnostics"] == [{
        "engine_id": fixture["engine_id"],
        "file": "src/calculator.py",
        "stage": "canonicalization",
        "reason": "mutation replacement cannot be located uniquely",
        "raw_diff": fixture["diff"].strip(),
    }]
    assert str(tmp_path) not in json.dumps(error)


def test_canonical_identity_rejects_missing_source_match(tmp_path):
    diff = json.loads((FIXTURES / "mutmut-show.json").read_text())["records"][0]["diff"]

    with pytest.raises(ValueError, match="located uniquely"):
        _canonical_mutant(
            str(tmp_path), "src/calculator.py",
            "def eligible_for_discount(total):\n    return total > 100\n",
            diff, "1", "survived", [],
        )


def test_replacement_rejects_ambiguous_matches_after_hunk_disambiguation():
    with pytest.raises(ValueError, match="located uniquely"):
        _find_replacement("value\nother\nvalue\n", ["value"], ["changed"], preferred_line=2)


def test_canonical_identity_uses_hunk_location_to_disambiguate_repeated_text(tmp_path):
    source = "def first():\n    return None\n\ndef second():\n    return None\n"
    diff = (
        "--- src/repeated.py\n+++ src/repeated.py\n@@ -4,2 +4,2 @@\n"
        " def second():\n-    return None\n+    return 1\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/repeated.py", source, diff, "1", "survived", []
    )

    assert mutant["symbol"] == "second"
    assert mutant["line"] == 5


def test_canonical_identity_ignores_paired_synthetic_eof_blank(tmp_path):
    source = "def apply(schema, hi):\n    schema[\"maximum\"] = hi\n"
    diff = (
        "--- src/schema.py\n+++ src/schema.py\n@@ -1,2 +1,2 @@\n"
        " def apply(schema, hi):\n-    schema[\"maximum\"] = hi\n-\n"
        "+    schema[\"XXmaximumXX\"] = hi\n+\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/schema.py", source, diff, "1", "survived", ["tests/test_schema.py"],
    )

    assert mutant["before"] == "'maximum'"
    assert mutant["after"] == "'XXmaximumXX'"


def test_canonical_identity_accounts_for_context_before_repeated_change(tmp_path):
    source = (
        "def values(items):\n"
        "    first = [item for item in items if item > 0]\n"
        "    padding = None\n"
        "    second = [item for item in items if item > 0]\n"
        "    return first, second\n"
    )
    diff = (
        "--- src/repeated.py\n+++ src/repeated.py\n@@ -3,3 +3,3 @@\n"
        "     padding = None\n"
        "-    second = [item for item in items if item > 0]\n"
        "+    second = [item for item in items if item >= 0]\n"
        "     return first, second\n"
    )

    mutant = _canonical_mutant(
        str(tmp_path), "src/repeated.py", source, diff, "1", "survived", []
    )

    assert mutant["line"] == 4


def test_canonical_identity_distinguishes_repeated_identical_ast_nodes(tmp_path):
    source = 'def values():\n    return {"first", "second", "third"}\n'
    first_diff = (
        "--- src/repeated.py\n+++ src/repeated.py\n@@ -1,2 +1,2 @@\n"
        " def values():\n-    return {\"first\", \"second\", \"third\"}\n"
        "+    return {\"XXfirstXX\", \"second\", \"third\"}\n"
    )
    second_diff = (
        "--- src/repeated.py\n+++ src/repeated.py\n@@ -1,2 +1,2 @@\n"
        " def values():\n-    return {\"first\", \"second\", \"third\"}\n"
        "+    return {\"first\", \"XXsecondXX\", \"third\"}\n"
    )

    first = _canonical_mutant(
        str(tmp_path), "src/repeated.py", source, first_diff, "1", "survived", []
    )
    second = _canonical_mutant(
        str(tmp_path), "src/repeated.py", source, second_diff, "2", "survived", []
    )

    assert first["fingerprint"] != second["fingerprint"]


def test_canonical_identity_normalizes_path_and_unicode(tmp_path):
    source = "def café(value):\n    return value == 'é'\n"
    decomposed = "def cafe\u0301(value):\n    return value == 'e\u0301'\n"
    diff = "--- src/café.py\n+++ src/café.py\n@@ -1,2 +1,2 @@\n def café(value):\n-    return value == 'é'\n+    return value != 'é'\n"
    moved_diff = diff.replace("café", "cafe\u0301").replace("é", "e\u0301")

    first = _canonical_mutant(str(tmp_path), "src/café.py", source, diff, "1", "survived", [])
    second = _canonical_mutant(str(tmp_path), "src\\cafe\u0301.py", decomposed, moved_diff, "2", "survived", [])

    assert first["fingerprint"] == second["fingerprint"]
    assert second["file"] == "src/café.py"


def test_schema_v2_requires_complete_unique_non_killed_records():
    report = _stable_report(schema_version="2", non_killed=[])
    report["survived"] = 1

    with pytest.raises(ValueError, match="complete"):
        _validate_report_schema(report)
    with pytest.raises(ValueError, match="schema version 1"):
        _validate_report_schema(_stable_report(schema_version="1"))
    malformed = _stable_report()
    malformed["non_killed"][0] = {**malformed["non_killed"][0], "line": 0}
    with pytest.raises(ValueError, match="malformed"):
        _validate_report_schema(malformed)
    with pytest.raises(ValueError, match="outcome counts"):
        _validate_report_schema(_stable_report(survived="1"))


def test_schema_v2_accepts_deletion_mutants():
    report = _stable_report()
    report["non_killed"][0] = {**report["non_killed"][0], "before": "@property", "after": ""}

    _validate_report_schema(report)

    report["non_killed"][0] = {**report["non_killed"][0], "before": ""}
    with pytest.raises(ValueError, match="malformed"):
        _validate_report_schema(report)


def test_mutation_artifact_references_complete_report_without_flattening_evidence():
    report = _stable_report(
        untested=0,
        non_killed=[_stable_report()["non_killed"][0]],
        passed=True,
        policy_digest="1" * 64,
        source_scope_digest="2" * 64,
        test_mapping_digest="3" * 64,
        line_range_digest="4" * 64,
        manifest_digests=["5" * 64, "6" * 64],
    )
    original = deepcopy(report)

    artifact = build_mutation_report_artifact(
        report,
        ".fettle/mutation-report.json",
        run_ids=["run-42"],
        calibration_ids=["calibration-a", "calibration-b"],
        observation_id="mutation-run-42",
        observed_at="2026-08-16T12:00:00Z",
    )

    payload = artifact.to_dict()["payload"]
    assert artifact.kind == "fettle.mutation.report"
    assert artifact.completeness == "complete"
    assert artifact.result_state == "pass"
    assert payload["report"]["schema_version"] == "2"
    assert payload["report"]["location"] == ".fettle/mutation-report.json"
    assert payload["report"]["digest"].startswith("sha256:")
    assert payload["identity_digests"] == {
        "line_range_digest": "4" * 64,
        "policy_digest": "1" * 64,
        "source_scope_digest": "2" * 64,
        "test_mapping_digest": "3" * 64,
    }
    assert payload["counts"] == {state: report[state] for state in (
        "killed", "survived", "timeout", "suspicious", "untested", "skipped",
    )}
    assert payload["run_ids"] == ["run-42"]
    assert payload["calibration_ids"] == ["calibration-a", "calibration-b"]
    assert "non_killed" not in payload
    assert "manifest_digests" not in payload
    assert report == original


def test_mutation_artifact_rejects_incomplete_tampered_or_misbound_report():
    report = _stable_report(
        untested=0,
        non_killed=[_stable_report()["non_killed"][0]],
        passed=False,
        policy_digest="1" * 64,
        source_scope_digest="2" * 64,
        test_mapping_digest="3" * 64,
        line_range_digest="4" * 64,
        calibration_id="calibration-a",
    )

    with pytest.raises(ValueError, match="completed"):
        build_mutation_report_artifact(
            {**report, "status": "tool_error"}, ".fettle/report.json", run_ids=["run-1"],
        )
    with pytest.raises(ValueError, match="digest"):
        build_mutation_report_artifact(
            report, ".fettle/report.json", run_ids=["run-1"],
            calibration_ids=["calibration-a"], expected_report_digest="sha256:" + "f" * 64,
        )
    with pytest.raises(ValueError, match="calibration"):
        build_mutation_report_artifact(
            report, ".fettle/report.json", run_ids=["run-1"],
            calibration_ids=["calibration-b"],
        )


def test_canonical_mutation_validation_rejects_wrong_source_and_policy(tmp_path):
    from fettle.mutation_test import validate_canonical_evidence

    source = tmp_path / "fettle" / "a.py"
    test = tmp_path / "tests" / "test_a.py"
    source.parent.mkdir()
    test.parent.mkdir()
    source.write_text("a = 1\n", encoding="utf-8")
    test.write_text("def test_a(): pass\n", encoding="utf-8")
    report = _stable_report(
        passed=True,
        policy_digest=_canonical_digest({
            "mode": "advisory", "score_target": 80.0,
            "minimum_scored_mutants": 0, "max_new_actionable_survivors": 0,
            "max_untested": 1, "max_mutant_timeouts": None,
            "max_suspicious_mutants": None,
        }),
        source_scope_digest=_canonical_digest({
            "fettle/a.py": __import__("hashlib").sha256(source.read_bytes()).hexdigest(),
        }),
        test_mapping_digest=_canonical_digest({"fettle/a.py": ["tests/test_a.py"]}),
        line_range_digest=_canonical_digest([{"file": "fettle/a.py", "start": 1, "end": 1}]),
    )
    config = {
        "mode": "advisory", "score_target": 80.0,
        "minimum_scored_mutants": 0, "max_new_actionable_survivors": 0,
        "max_untested": 1, "max_mutant_timeouts": None,
        "max_suspicious_mutants": None,
    }

    with patch("fettle.mutation_test._revision", return_value="a" * 40):
        assert validate_canonical_evidence(str(tmp_path), config, report).validity.value == "valid"
        report["policy_digest"] = "f" * 64
        assert validate_canonical_evidence(str(tmp_path), config, report).validity.value == "wrong_policy"
        report["policy_digest"] = _canonical_digest(config)
        source.write_text("a = 2\n", encoding="utf-8")
        assert validate_canonical_evidence(str(tmp_path), config, report).validity.value == "wrong_source"


def test_rerun_mutant_executes_exact_current_engine_id_and_rejects_stale_id():
    record = {"engine_id": "42", "state": "survived"}
    rerun_ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    rerun_ids["survived"] = ["42"]
    with (
        patch("fettle.mutation_test._run", return_value=_proc(2)) as run,
        patch("fettle.mutation_test._collect_results", return_value=(rerun_ids, None)),
    ):
        result = _rerun_mutant(".", record, {"survived": ["42"]}, 60)
    assert result["status"] == "completed"
    assert result["state"] == "survived"
    assert run.call_args.args[0] == ["mutmut", "run", "42"]

    with patch("fettle.mutation_test._run") as run:
        result = _rerun_mutant(".", record, {"survived": ["99"]}, 60)
    assert result["status"] == "unknown"
    assert result["passed"] is False
    run.assert_not_called()


def test_completed_report_includes_policy_and_scope_identity_digests(tmp_path):
    engine = {
        "status": "completed", "engine_version": "2.5.1", "test_runner": "runner",
        "tests_run": ["tests/test_app.py"], "line_ranges": [], "run_exit_code": 0,
        "results_exit_code": 0, "killed": 8, "survived": 2, "timeout": 0,
        "suspicious": 0, "untested": 0, "skipped": 0, "non_killed": [],
        "survivor_preview": [], "survivors": [], "stderr": "", "duration_ms": 1,
    }
    selection = {"status": "completed", "merge_base": "abc", "files": ["src/app.py"], "deleted": []}
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr("fettle.mutation_test._has_mutmut", lambda: True)
        monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: selection)
        monkeypatch.setattr("fettle.mutation_test._mapped_tests", lambda *args: {"src/app.py": ["tests/test_app.py"]})
        monkeypatch.setattr("fettle.mutation_test._runtime_cache_identity", lambda *args: None)
        monkeypatch.setattr("fettle.mutation_test._run_mutmut", lambda *args, **kwargs: engine)
        monkeypatch.setattr("fettle.mutation_test._run", lambda *args: _proc(out="a" * 40 + "\n"))
        monkeypatch.setattr(Path, "read_bytes", lambda self: b"source")
        monkeypatch.setattr(Path, "read_text", lambda self, **kwargs: "x = 1\n")
        result = run_mutation_test(str(tmp_path), {"paths": ["src/"]})
    assert all(len(result[field]) == 64 for field in (
        "policy_digest", "source_scope_digest", "test_mapping_digest", "line_range_digest"
    ))


def test_mutation_cache_identity_invalidates_source_test_mapping_config_and_fixture(tmp_path):
    for path, content in {
        "src/app.py": "value = 1\n",
        "tests/test_app.py": "import src.app\n",
        "tests/conftest.py": "TOKEN = 1\n",
        "tests/fixtures/input.json": "{}\n",
        "pyproject.toml": "[tool.pytest.ini_options]\n",
        "uv.lock": "version = 1\n",
    }.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    mapping = {"src/app.py": ["tests/test_app.py"]}
    config = {"mode": "advisory", "test_mappings": mapping}
    dependencies = [{"name": "pytest", "version": "9.1.1", "record_digest": "a" * 64}]

    original = build_mutation_cache_identity(
        str(tmp_path), ["src/app.py"], mapping, config, dependencies=dependencies,
        environment={"python": "3.12", "platform": "test"},
    )
    assert mutation_cache_reusable({"identity": original}, original) is True

    changes = [
        ("src/app.py", "value = 2\n", mapping, config),
        ("tests/test_app.py", "assert False\n", mapping, config),
        ("tests/fixtures/input.json", "{\"changed\": true}\n", mapping, config),
        ("uv.lock", "version = 2\n", mapping, config),
        (None, None, {"src/app.py": ["tests/test_app.py", "tests/conftest.py"]}, config),
        (None, None, mapping, {**config, "mode": "enforce"}),
    ]
    for path, content, changed_mapping, changed_config in changes:
        if path:
            target = tmp_path / path
            before = target.read_text()
            target.write_text(content)
        changed = build_mutation_cache_identity(
            str(tmp_path), ["src/app.py"], changed_mapping, changed_config,
            dependencies=dependencies, environment={"python": "3.12", "platform": "test"},
        )
        assert mutation_cache_reusable({"identity": original}, changed) is False
        if path:
            target.write_text(before)


def test_mutation_cache_identity_ignores_generated_fixture_state(tmp_path):
    for path, content in {
        "src/app.py": "value = 1\n",
        "tests/test_app.py": "import src.app\n",
        "tests/fixtures/input.json": "{}\n",
        "tests/fixtures/example/.venv/state": "generated\n",
        "tests/fixtures/example/__pycache__/module.pyc": "generated\n",
    }.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    mapping = {"src/app.py": ["tests/test_app.py"]}
    kwargs = {
        "dependencies": [{"name": "pytest", "version": "9.1.1", "record_digest": "a" * 64}],
        "environment": {"python": "3.12", "platform": "test"},
    }

    original = build_mutation_cache_identity(str(tmp_path), ["src/app.py"], mapping, {}, **kwargs)
    (tmp_path / "tests/fixtures/example/.venv/state").write_text("changed\n")
    (tmp_path / "tests/fixtures/example/__pycache__/module.pyc").write_text("changed\n")
    changed = build_mutation_cache_identity(str(tmp_path), ["src/app.py"], mapping, {}, **kwargs)

    assert changed == original


def test_mutation_cache_identity_invalidates_dependency_engine_python_and_platform(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/app.py").write_text("value = 1\n")
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    mapping = {"src/app.py": ["tests/test_app.py"]}
    dependencies = [{"name": "pytest", "version": "9.1.1", "record_digest": "a" * 64}]
    environment = {"python": "3.12", "platform": "linux-x86_64"}
    original = build_mutation_cache_identity(
        str(tmp_path), ["src/app.py"], mapping, {}, dependencies=dependencies,
        environment=environment,
    )

    variants = [
        {"dependencies": [{**dependencies[0], "version": "9.2.0"}]},
        {"dependencies": [{**dependencies[0], "record_digest": "b" * 64}]},
        {"dependencies": [{**dependencies[0], "direct_url_digest": "c" * 64}]},
        {"dependencies": [{
            "name": "pytest", "version": "9.1.1", "editable_source_digest": "d" * 64,
        }]},
        {"engine_version": "2.5.2"},
        {"environment": {**environment, "python": "3.13"}},
        {"environment": {**environment, "platform": "macos-arm64"}},
    ]
    for override in variants:
        kwargs = {
            "dependencies": dependencies,
            "environment": environment,
            **override,
        }
        changed = build_mutation_cache_identity(
            str(tmp_path), ["src/app.py"], mapping, {}, **kwargs,
        )
        assert mutation_cache_reusable({"identity": original}, changed) is False


def test_runtime_cache_identity_uses_stable_os_and_architecture(monkeypatch, tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/app.py").write_text("value = 1\n")
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    dependencies = [{"name": "pytest", "version": "9.1.1", "record_digest": "a" * 64}]
    monkeypatch.setattr(
        "fettle.mutation_test.collect_mutation_dependency_identities", lambda _: dependencies,
    )
    monkeypatch.setattr("fettle.mutation_test.platform.python_version", lambda: "3.12.13")
    monkeypatch.setattr("fettle.mutation_test.platform.system", lambda: "Linux")
    monkeypatch.setattr("fettle.mutation_test.platform.machine", lambda: "x86_64")
    monkeypatch.setattr(
        "fettle.mutation_test.platform.platform",
        lambda: "Linux-6.11.0-1018-azure-x86_64-with-glibc2.39",
    )

    identity = _runtime_cache_identity(
        str(tmp_path), ["src/app.py"], {"src/app.py": ["tests/test_app.py"]}, {},
    )

    assert identity is not None
    assert identity["inputs"]["environment"] == {
        "python": "3.12.13", "platform": "Linux-x86_64",
    }


def test_checkpoint_environment_identity_ignores_installation_records_but_not_versions():
    inputs = {
        "engine": {"name": "mutmut", "version": "2.5.1"},
        "environment": {"python": "3.12.13", "platform": "Linux-x86_64"},
        "dependencies": [
            {"name": "pytest", "version": "9.1.1", "record_digest": "a" * 64},
            {"name": "finefettle", "version": "1.9.0", "editable_source_digest": "b" * 64},
        ],
    }
    original = _checkpoint_environment_digest({"inputs": inputs})
    reinstalled = _checkpoint_environment_digest({"inputs": {
        **inputs,
        "dependencies": [
            {"name": "pytest", "version": "9.1.1", "record_digest": "c" * 64},
            {"name": "finefettle", "version": "1.9.0", "editable_source_digest": "d" * 64},
        ],
    }})
    upgraded = _checkpoint_environment_digest({"inputs": {
        **inputs,
        "dependencies": [{**inputs["dependencies"][0], "version": "9.2.0"}],
    }})

    assert reinstalled == original
    assert upgraded != original


def test_mutation_cache_identity_fails_closed_for_unknown_inputs(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/app.py").write_text("value = 1\n")
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    mapping = {"src/app.py": ["tests/test_app.py"]}

    with pytest.raises(ValueError, match="dependency identity"):
        build_mutation_cache_identity(
            str(tmp_path), ["src/app.py"], mapping, {},
            dependencies=[{"name": "pytest", "version": "9.1.1"}],
            environment={"python": "3.12", "platform": "test"},
        )
    with pytest.raises(ValueError, match="dependency identity"):
        build_mutation_cache_identity(
            str(tmp_path), ["src/app.py"], mapping, {},
            dependencies=[{
                "name": "pytest", "version": "9.1.1", "direct_url_digest": "a" * 64,
            }],
            environment={"python": "3.12", "platform": "test"},
        )
    with pytest.raises(ValueError, match="watched file"):
        build_mutation_cache_identity(
            str(tmp_path), ["src/app.py"], {"src/app.py": ["tests/missing.py"]}, {},
            dependencies=[{"name": "pytest", "version": "9.1.1", "record_digest": "a" * 64}],
            environment={"python": "3.12", "platform": "test"},
        )
    assert mutation_cache_reusable({}, {"schema_version": "1", "digest": "a" * 64}) is False
    assert mutation_cache_reusable({"identity": "malformed"}, {"schema_version": "1", "digest": "a" * 64}) is False


def _mutation_distribution(tmp_path, direct_url=None):
    site = tmp_path / "site"
    dist_info = site / "example-1.0.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text("Metadata-Version: 2.1\nName: example\nVersion: 1.0\n")
    (dist_info / "RECORD").write_text("example/__init__.py,sha256=abc,3\nexample-1.0.dist-info/RECORD,,\n")
    if direct_url is not None:
        (dist_info / "direct_url.json").write_text(json.dumps(direct_url))
    return importlib.metadata.Distribution.at(dist_info)


def test_dependency_identity_collects_wheel_record_and_direct_url(tmp_path):
    plain = collect_mutation_dependency_identities([_mutation_distribution(tmp_path / "plain")])
    direct = collect_mutation_dependency_identities([_mutation_distribution(
        tmp_path / "direct", {"url": "https://example.invalid/example.whl"},
    )])

    assert plain == [{
        "name": "example", "version": "1.0", "record_digest": plain[0]["record_digest"],
    }]
    assert len(plain[0]["record_digest"]) == 64
    assert direct[0]["record_digest"] == plain[0]["record_digest"]
    assert len(direct[0]["direct_url_digest"]) == 64


def test_dependency_identity_collects_editable_source_and_invalidates_changes(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "module.py").write_text("VALUE = 1\n")
    dist = _mutation_distribution(tmp_path / "editable", {
        "url": source.resolve().as_uri(), "dir_info": {"editable": True},
    })

    first = collect_mutation_dependency_identities([dist])
    (source / "module.py").write_text("VALUE = 2\n")
    second = collect_mutation_dependency_identities([dist])

    assert set(first[0]) == {"name", "version", "editable_source_digest", "direct_url_digest"}
    assert first[0]["editable_source_digest"] != second[0]["editable_source_digest"]


def test_source_tree_digest_ignores_downloaded_mutation_shards(tmp_path):
    (tmp_path / "module.py").write_text("VALUE = 1\n")
    before = _source_tree_digest(tmp_path)
    (tmp_path / "mutation-shards" / "shard-0").mkdir(parents=True)
    (tmp_path / "mutation-shards" / "shard-0" / "mutation-report.json").write_text("{}")

    assert _source_tree_digest(tmp_path) == before


def test_dependency_identity_collects_legacy_editable_egg_info_source(tmp_path):
    dist = _mutation_distribution(tmp_path / "legacy")
    metadata = Path(dist._path)
    source = metadata.parent
    (source / "module.py").write_text("VALUE = 1\n")
    egg_info = metadata.with_name("example.egg-info")
    metadata.rename(egg_info)
    Path(egg_info, "RECORD").unlink()
    dist = importlib.metadata.Distribution.at(egg_info)

    first = collect_mutation_dependency_identities([dist])
    (source / "module.py").write_text("VALUE = 2\n")
    second = collect_mutation_dependency_identities([dist])

    assert set(first[0]) == {"name", "version", "editable_source_digest"}
    assert first[0]["editable_source_digest"] != second[0]["editable_source_digest"]


def test_dependency_identity_rejects_missing_record_and_unreadable_editable_source(tmp_path):
    wheel = _mutation_distribution(tmp_path / "wheel")
    Path(wheel._path, "RECORD").unlink()
    with pytest.raises(ValueError, match="RECORD"):
        collect_mutation_dependency_identities([wheel])

    missing = tmp_path / "missing"
    editable = _mutation_distribution(tmp_path / "editable", {
        "url": missing.resolve().as_uri(), "dir_info": {"editable": True},
    })
    with pytest.raises(ValueError, match="editable source"):
        collect_mutation_dependency_identities([editable])

    remote = _mutation_distribution(tmp_path / "remote", {
        "url": "https://example.invalid/source", "dir_info": {"editable": True},
    })
    with pytest.raises(ValueError, match="editable source"):
        collect_mutation_dependency_identities([remote])


def test_native_cache_round_trip_requires_exact_identity(tmp_path):
    native = tmp_path / ".mutmut-cache"
    native.write_bytes(b"sqlite evidence")
    identity = {"schema_version": "1", "digest": "a" * 64, "inputs": {}}
    identity["digest"] = __import__("hashlib").sha256(b"{}").hexdigest()

    assert save_mutation_native_cache(str(tmp_path), identity) is True
    native.unlink()
    assert restore_mutation_native_cache(str(tmp_path), identity) is True
    assert native.read_bytes() == b"sqlite evidence"

    native.unlink()
    changed = {**identity, "digest": "b" * 64}
    assert restore_mutation_native_cache(str(tmp_path), changed) is False
    assert not native.exists()


def test_native_cache_rejects_malformed_or_symlinked_entries(tmp_path):
    identity = {"schema_version": "1", "digest": "a" * 64, "inputs": {}}
    identity["digest"] = __import__("hashlib").sha256(b"{}").hexdigest()
    cache_dir = tmp_path / ".fettle/mutation-cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "identity.json").write_text("not json")
    (cache_dir / "mutmut-cache.sqlite").write_bytes(b"bad")

    assert restore_mutation_native_cache(str(tmp_path), identity) is False
    assert not (tmp_path / ".mutmut-cache").exists()

    (cache_dir / "identity.json").write_text(json.dumps({"identity": identity}))
    (cache_dir / "mutmut-cache.sqlite").unlink()
    target = tmp_path / "outside"
    target.write_bytes(b"outside")
    (cache_dir / "mutmut-cache.sqlite").symlink_to(target)
    assert restore_mutation_native_cache(str(tmp_path), identity) is False


def test_native_cache_rejects_mixed_identity_and_sqlite_writes(tmp_path):
    identity = {"schema_version": "1", "digest": "a" * 64, "inputs": {}}
    identity["digest"] = __import__("hashlib").sha256(b"{}").hexdigest()
    native = tmp_path / ".mutmut-cache"
    native.write_bytes(b"first")
    assert save_mutation_native_cache(str(tmp_path), identity) is True
    cached_native = tmp_path / ".fettle/mutation-cache/mutmut-cache.sqlite"
    cached_native.write_bytes(b"interrupted replacement")

    native.unlink()
    assert restore_mutation_native_cache(str(tmp_path), identity) is False
    assert not native.exists()


def test_full_mutation_bypasses_and_removes_native_cache(monkeypatch, tmp_path):
    (tmp_path / ".mutmut-cache").write_bytes(b"stale")
    selection = {"status": "completed", "merge_base": None, "files": [] , "deleted": []}
    monkeypatch.setattr("fettle.mutation_test._has_mutmut", lambda: True)
    monkeypatch.setattr("fettle.mutation_test._run", lambda *args: _proc(out="a" * 40 + "\n"))
    monkeypatch.setattr("fettle.mutation_test._get_all_py_files", lambda *args: selection["files"])
    restore = monkeypatch.setattr("fettle.mutation_test.restore_mutation_native_cache", lambda *args: pytest.fail("restored"))

    result = run_mutation_test(str(tmp_path), {"paths": ["src/"], "all": True})

    assert restore is None
    assert not (tmp_path / ".mutmut-cache").exists()
    assert result["status"] == "not_applicable"


def test_changed_mutation_restores_and_refreshes_exact_native_cache(monkeypatch, tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/app.py").write_text("value = 1\n")
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    selection = {"status": "completed", "merge_base": "base", "files": ["src/app.py"], "deleted": []}
    identity = {"schema_version": "1", "digest": "a" * 64, "inputs": {}}
    engine = {
        "status": "completed", "engine_version": "2.5.1", "test_runner": "runner",
        "tests_run": ["tests/test_app.py"], "line_ranges": [], "run_exit_code": 0,
        "results_exit_code": 0, "killed": 1, "survived": 0, "timeout": 0,
        "suspicious": 0, "untested": 0, "skipped": 0, "non_killed": [],
        "survivor_preview": [], "survivors": [], "stderr": "", "duration_ms": 1,
    }
    monkeypatch.setattr("fettle.mutation_test._has_mutmut", lambda: True)
    monkeypatch.setattr("fettle.mutation_test._run", lambda *args: _proc(out="a" * 40 + "\n"))
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: selection)
    monkeypatch.setattr("fettle.mutation_test._runtime_cache_identity", lambda *args: identity)
    restore_calls = []
    save_calls = []
    monkeypatch.setattr(
        "fettle.mutation_test.restore_mutation_native_cache",
        lambda root, value: restore_calls.append((root, value)) or True,
    )
    monkeypatch.setattr(
        "fettle.mutation_test.save_mutation_native_cache",
        lambda root, value: save_calls.append((root, value)) or True,
    )
    monkeypatch.setattr("fettle.mutation_test._run_mutmut", lambda *args, **kwargs: engine)

    result = run_mutation_test(str(tmp_path), {"paths": ["src/"]})

    assert result["status"] == "completed"
    assert result["cache_reused"] is True
    assert restore_calls == [(str(tmp_path), identity)]
    assert save_calls == [(str(tmp_path), identity)]


def test_unknown_cache_identity_executes_without_restore_or_save(monkeypatch, tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/app.py").write_text("value = 1\n")
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    engine = {
        "status": "completed", "engine_version": "2.5.1", "test_runner": "runner",
        "tests_run": ["tests/test_app.py"], "line_ranges": [], "run_exit_code": 0,
        "results_exit_code": 0, "killed": 1, "survived": 0, "timeout": 0,
        "suspicious": 0, "untested": 0, "skipped": 0, "non_killed": [],
        "survivor_preview": [], "survivors": [], "stderr": "", "duration_ms": 1,
    }
    monkeypatch.setattr("fettle.mutation_test._has_mutmut", lambda: True)
    monkeypatch.setattr("fettle.mutation_test._run", lambda *args: _proc(out="a" * 40 + "\n"))
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "base", "files": ["src/app.py"], "deleted": [],
    })
    monkeypatch.setattr("fettle.mutation_test._runtime_cache_identity", lambda *args: None)
    monkeypatch.setattr(
        "fettle.mutation_test.restore_mutation_native_cache", lambda *args: pytest.fail("restored"),
    )
    monkeypatch.setattr("fettle.mutation_test.save_mutation_native_cache", lambda *args: pytest.fail("saved"))
    monkeypatch.setattr("fettle.mutation_test._run_mutmut", lambda *args, **kwargs: engine)

    result = run_mutation_test(str(tmp_path), {"paths": ["src/"]})

    assert result["status"] == "completed"
    assert result["cache_reused"] is False


def test_human_report_uses_bounded_survivor_preview():
    report = {
        **_stable_report(),
        "threshold": 70,
        "passed": False,
        "survivors": [f"fingerprint-{index}" for index in range(100)],
        "survivor_preview": [{
            "file": "src/a.py", "line": 3, "before": "a == b", "after": "a != b",
            "rerun_command": "mutmut run 9",
        }],
    }

    output = format_report(report)

    assert "src/a.py:3 a == b -> a != b" in output
    assert "fingerprint-99" not in output


def test_github_summary_includes_delta_new_survivors_and_artifact_link():
    report = {
        **_stable_report(),
        "comparison": {
            "baseline_score": 85.0,
            "score_delta": 3.9,
            "finding_preview": [{"file": "src/a.py", "line": 3}],
            "records": [
                {"disposition": "new"}, {"disposition": "existing"},
            ],
        },
    }

    summary = format_github_summary(
        report, "mutation-evidence-42", "https://github.test/acme/repo/actions/runs/42#artifacts",
    )

    assert "Status: **completed**" in summary
    assert "Delta: **+3.9**" in summary
    assert "New survivors: **1**" in summary
    assert "[mutation-evidence-42]" in summary


def test_github_summary_never_calls_tool_error_successful():
    summary = format_github_summary(
        {"status": "tool_error", "passed": True, "message": "worker timed out"},
        "evidence", "https://example.invalid/#artifacts",
    )

    assert "Evidence: **unusable**" in summary
    assert "successful" not in summary.lower()
    assert "worker timed out" in summary


def test_timeout_evidence_is_atomic_fail_closed_json(tmp_path):
    path = tmp_path / "mutation-report.json"

    write_timeout_evidence(path, 720)
    report = json.loads(path.read_text())

    assert report == {
        "status": "tool_error",
        "message": "Mutation execution exceeded its 720s deadline",
        "score": None,
        "passed": False,
        "partial": True,
    }
    assert not list(tmp_path.glob("*.tmp"))


def test_timeout_evidence_preserves_shard_identity(tmp_path):
    path = tmp_path / "mutation-report.json"
    manifest = {"revision": "a" * 40, "shard_index": 3, "shard_count": 8}

    write_timeout_evidence(path, 1800, manifest)

    report = json.loads(path.read_text())
    assert report["revision"] == "a" * 40
    assert report["shard_index"] == 3
    assert report["shard_count"] == 8


def test_changed_selection_uses_merge_base_and_handles_renames_and_deletes(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/new.py").write_text("")
    diff = "R100\tsrc/old.py\tsrc/new.py\nD\tsrc/gone.py\nM\ttests/test_app.py\n"
    with patch("fettle.mutation_test.subprocess.run", side_effect=[_proc(out="abc\n"), _proc(out=diff)]) as run:
        result = _get_changed_py_files(str(tmp_path), ["src/"], "origin/main")
    assert result["files"] == ["src/new.py"]
    assert result["deleted"] == ["src/gone.py"]
    assert result["pyproject_modified"] is False
    assert result["version_pair_modified"] is False
    assert run.call_args_list[0].args[0] == ["git", "merge-base", "origin/main", "HEAD"]


def test_merge_base_failure_is_unknown():
    with patch("fettle.mutation_test.subprocess.run", return_value=_proc(128, err="bad revision")):
        result = _get_changed_py_files(".", ["src/"], "missing")
    assert result["status"] == "unknown"
    assert result["passed"] is False


def _q22_scope_repository(tmp_path: Path, source: str) -> str:
    """Create a two-revision repository for changed-range contract tests."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"],
        cwd=tmp_path,
        check=True,
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text(source)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, check=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _q22_commit_head(tmp_path: Path, source: str) -> None:
    (tmp_path / "src/app.py").write_text(source)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "head"], cwd=tmp_path, check=True)


def test_q22_added_file_selects_only_its_definitions_and_module_lines(tmp_path):
    base = _q22_scope_repository(tmp_path, "def unchanged():\n    return 1\n")
    (tmp_path / "src/new.py").write_text(
        "FLAG = True\n\ndef added():\n    return 2\n",
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add production file"], cwd=tmp_path, check=True)

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/new.py"])

    assert result == {
        "status": "completed",
        "files": [{
            "file": "src/new.py",
            "mode": "changed_definitions",
            "ranges": [
                {"file": "src/new.py", "start": 1, "end": 1},
                {"file": "src/new.py", "start": 3, "end": 4},
            ],
            "import_time_ranges": [
                {"file": "src/new.py", "start": 3, "end": 4},
                {"file": "src/new.py", "start": 1, "end": 1},
            ],
            "fallback_reason": None,
        }],
        "deleted": [],
    }


@pytest.mark.parametrize("is_added", [False, None])
def test_q22_unproved_missing_base_blob_still_falls_back(tmp_path, is_added):
    base = _q22_scope_repository(tmp_path, "def value():\n    return 1\n")
    head_source = (tmp_path / "src/app.py").read_text()

    with (
        patch("fettle.mutation_test._git_blob_utf8", side_effect=[head_source, None]),
        patch(
            "fettle.mutation_test._git_path_is_added",
            return_value=is_added,
        ),
    ):
        result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["mode"] == "whole_file_fallback"
    assert result["files"][0]["fallback_reason"] == "missing_base_blob"


def test_q22_added_file_prepare_does_not_widen_unchanged_sibling(tmp_path):
    base = _q22_scope_repository(tmp_path, "def unchanged():\n    return 1\n")
    (tmp_path / "src/new.py").write_text(
        "FLAG = True\n\ndef added():\n    return 2\n",
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add production file"], cwd=tmp_path, check=True)
    output = tmp_path / "manifests"

    paths, changed = write_changed_partition_manifests(
        str(tmp_path),
        {
            "paths": ["src/"], "exclude": [], "advisory_exclude": [],
            "default_chunk_lines": 60, "full_shards": 2,
        },
        output,
        base,
    )
    scope = load_mutation_pr_scope(
        output / "mutation-pr-scope.json",
        [load_partition_manifest(path) for path in paths],
        root=str(tmp_path),
    )

    assert changed == ["src/new.py"]
    assert scope["partition_strategy"] == "selected_ranges"
    assert [entry["file"] for entry in scope["files"]] == ["src/new.py"]
    assert scope["files"][0]["fallback_reason"] is None


def test_q22_renamed_file_is_not_mistaken_for_pure_addition(tmp_path):
    base = _q22_scope_repository(tmp_path, "def value():\n    return 1\n")
    subprocess.run(
        ["git", "mv", "src/app.py", "src/renamed.py"], cwd=tmp_path, check=True,
    )
    subprocess.run(["git", "commit", "-qm", "rename production file"], cwd=tmp_path, check=True)

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/renamed.py"])

    assert result["files"][0]["mode"] == "whole_file_fallback"
    assert result["files"][0]["fallback_reason"] == "missing_base_blob"


@pytest.mark.parametrize("edit_copy", [False, True])
def test_q22_copied_file_is_not_mistaken_for_pure_addition(tmp_path, edit_copy):
    source = (
        "VALUE = 1\n\ndef value():\n    first = 1\n    second = 2\n"
        "    third = 3\n    fourth = 4\n    return first + second + third + fourth\n"
    )
    base = _q22_scope_repository(tmp_path, source)
    copied = source.replace("fourth = 4", "fourth = 5") if edit_copy else source
    (tmp_path / "src/copied.py").write_text(copied)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "copy production file"], cwd=tmp_path, check=True)

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/copied.py"])

    assert result["files"][0]["mode"] == "whole_file_fallback"
    assert result["files"][0]["fallback_reason"] == "missing_base_blob"


@pytest.mark.parametrize(
    "output",
    [
        b":000000 100644 " + b"0" * 40 + b" " + b"1" * 40 + b" A\0src/new.py",
        b":100644 100644 " + b"1" * 40 + b" " + b"2" * 40 + b" C100\0src/app.py\0",
        b":000000 100644 " + b"0" * 40 + b" " + b"1" * 40 + b" X\0src/new.py\0",
        (
            b":000000 100644 " + b"0" * 40 + b" " + b"1" * 40
            + b" A\0src/new.py\0:000000 100644 " + b"0" * 40 + b" "
            + b"2" * 40 + b" A\0src/new.py\0"
        ),
    ],
)
def test_q22_added_path_requires_one_complete_unambiguous_git_record(tmp_path, output):
    with patch(
        "fettle.mutation_test.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout=output, stderr=b""),
    ):
        result = _git_path_is_added(str(tmp_path), "a" * 40, "src/new.py")

    assert result is None


def test_q22_copy_detection_is_global_and_config_independent(tmp_path):
    added = (
        b":000000 100644 " + b"0" * 40 + b" " + b"1" * 40
        + b" A\0src/new.py\0"
    )
    with patch(
        "fettle.mutation_test.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout=added, stderr=b""),
    ) as run:
        assert _git_path_is_added(str(tmp_path), "a" * 40, "src/new.py") is True

    assert run.call_args.args[0] == [
        "git", "--no-replace-objects", "diff-tree", "-r", "--raw", "-z", "--no-abbrev",
        "-C50%", "--find-copies-harder", "-l0", "a" * 40, "HEAD", "--",
    ]


@pytest.mark.parametrize("mode", [b"120000", b"160000"])
def test_q22_added_path_requires_regular_file_mode(tmp_path, mode):
    added = (
        b":000000 " + mode + b" " + b"0" * 40 + b" " + b"1" * 40
        + b" A\0src/new.py\0"
    )
    with patch(
        "fettle.mutation_test.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout=added, stderr=b""),
    ):
        assert _git_path_is_added(str(tmp_path), "a" * 40, "src/new.py") is False


def test_q22_copy_source_outside_target_directory_is_detected(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"],
        cwd=tmp_path, check=True,
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "support").mkdir()
    (tmp_path / "src").mkdir()
    source = "VALUE = 1\n\ndef value():\n    return VALUE\n"
    (tmp_path / "support/template.py").write_text(source)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    (tmp_path / "src/copied.py").write_text(source)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "copy across directories"], cwd=tmp_path, check=True)

    assert _git_path_is_added(str(tmp_path), base, "src/copied.py") is False


@pytest.mark.parametrize(
    "side_effect",
    [
        subprocess.CompletedProcess([], 128, stdout=b"A\0src/new.py\0", stderr=b"bad"),
        subprocess.CompletedProcess([], 0, stdout=b"", stderr=b"rename limit reached"),
        subprocess.TimeoutExpired([], 10),
        OSError("git unavailable"),
    ],
)
def test_q22_added_path_git_failure_is_unprovable(tmp_path, side_effect):
    kwargs = (
        {"return_value": side_effect}
        if isinstance(side_effect, subprocess.CompletedProcess)
        else {"side_effect": side_effect}
    )
    with patch("fettle.mutation_test.subprocess.run", **kwargs):
        result = _git_path_is_added(str(tmp_path), "a" * 40, "src/new.py")

    assert result is None


def test_q22_dirty_worktree_head_mismatch_widens_file(tmp_path):
    base = _q22_scope_repository(tmp_path, "def value():\n    return 1\n")
    _q22_commit_head(tmp_path, "def value():\n    return 2\n")
    (tmp_path / "src/app.py").write_text("def value():\n    return 3\n")

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["mode"] == "whole_file_fallback"
    assert result["files"][0]["fallback_reason"] == "head_worktree_mismatch"


def test_q22_replacement_object_cannot_validate_different_worktree_blob(tmp_path):
    base = _q22_scope_repository(tmp_path, "def old():\n    return 1\n")
    (tmp_path / "src/new.py").write_text("def unique():\n    return 9\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add unique file"], cwd=tmp_path, check=True)
    new_blob = subprocess.run(
        ["git", "rev-parse", "HEAD:src/new.py"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    old_blob = subprocess.run(
        ["git", "rev-parse", "HEAD:src/app.py"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(["git", "replace", new_blob, old_blob], cwd=tmp_path, check=True)
    (tmp_path / "src/new.py").unlink()
    subprocess.run(["git", "checkout", "--", "src/new.py"], cwd=tmp_path, check=True)

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/new.py"])

    assert result["files"][0]["mode"] == "whole_file_fallback"
    assert result["files"][0]["fallback_reason"] == "head_worktree_mismatch"


def test_q22_replacement_selects_only_uniquely_paired_definition(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "VALUE = 1\n\ndef changed():\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    _q22_commit_head(
        tmp_path,
        "VALUE = 1\n\ndef changed():\n    return 3\n\ndef untouched():\n    return 2\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result == {
        "status": "completed",
        "files": [{
            "file": "src/app.py",
            "mode": "changed_definitions",
            "ranges": [{"file": "src/app.py", "start": 3, "end": 4}],
            "import_time_ranges": [],
            "fallback_reason": None,
        }],
        "deleted": [],
    }


def test_q22_deletion_only_hunk_widens_affected_file(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def changed():\n    marker = 1\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    _q22_commit_head(
        tmp_path,
        "def changed():\n    return 1\n\ndef untouched():\n    return 2\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"] == [{
        "file": "src/app.py",
        "mode": "whole_file_fallback",
        "ranges": [{"file": "src/app.py", "start": 1, "end": 5}],
        "import_time_ranges": [{"file": "src/app.py", "start": 1, "end": 5}],
        "fallback_reason": "deletion_only_hunk",
    }]


def test_q22_definition_rename_widens_affected_file(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def before():\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    _q22_commit_head(
        tmp_path,
        "def after():\n    return 1\n\ndef untouched():\n    return 2\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["mode"] == "whole_file_fallback"
    assert result["files"][0]["fallback_reason"] == "unmatched_definition"
    assert result["files"][0]["ranges"] == [
        {"file": "src/app.py", "start": 1, "end": 5},
    ]


def test_q22_unparseable_head_widens_instead_of_omitting_scope(tmp_path):
    base = _q22_scope_repository(tmp_path, "def changed():\n    return 1\n")
    _q22_commit_head(tmp_path, "def changed(:\n    return 2\n")

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["mode"] == "whole_file_fallback"
    assert result["files"][0]["fallback_reason"] == "unparseable_head"
    assert result["files"][0]["ranges"] == [
        {"file": "src/app.py", "start": 1, "end": 2},
    ]


def test_q22_symlinked_head_never_reads_outside_repository(tmp_path):
    base = _q22_scope_repository(tmp_path, "def changed():\n    return 1\n")
    outside = tmp_path.parent / f"{tmp_path.name}-outside.py"
    outside.write_text("def secret():\n    return 'outside'\n")
    (tmp_path / "src/app.py").unlink()
    (tmp_path / "src/app.py").symlink_to(outside)

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["status"] == "unknown"
    assert result["passed"] is False
    assert result["message"] == "Changed mutation path is unsafe: src/app.py"


def test_q22_path_escape_is_recorded_without_reading_target(tmp_path):
    base = _q22_scope_repository(tmp_path, "def changed():\n    return 1\n")

    result = _select_changed_mutation_scope(str(tmp_path), base, ["../outside.py"])

    assert result["status"] == "unknown"
    assert result["passed"] is False
    assert result["message"] == "Changed mutation path is unsafe: ../outside.py"


def test_q22_nested_definition_inside_control_flow_selects_innermost_range(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def outer():\n"
        "    if enabled:\n"
        "        async def inner():\n"
        "            return 1\n"
        "        return inner\n"
        "    return None\n",
    )
    _q22_commit_head(
        tmp_path,
        "def outer():\n"
        "    if enabled:\n"
        "        async def inner():\n"
        "            return 2\n"
        "        return inner\n"
        "    return None\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["ranges"] == [
        {"file": "src/app.py", "start": 3, "end": 4},
    ]


def test_q22_decorator_only_replacement_includes_stacked_decorators(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "@first\n@second(flag=False)\ndef changed():\n    return 1\n",
    )
    _q22_commit_head(
        tmp_path,
        "@first\n@second(flag=True)\ndef changed():\n    return 1\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["ranges"] == [
        {"file": "src/app.py", "start": 1, "end": 4},
    ]
    assert result["files"][0]["import_time_ranges"] == [
        {"file": "src/app.py", "start": 1, "end": 4},
    ]


def test_q22_multiline_default_replacement_is_import_time_scope(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def changed(\n    value=(1 + 2),\n):\n    return value\n",
    )
    _q22_commit_head(
        tmp_path,
        "def changed(\n    value=(1 + 3),\n):\n    return value\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["ranges"] == [
        {"file": "src/app.py", "start": 1, "end": 4},
    ]
    assert result["files"][0]["import_time_ranges"] == [
        {"file": "src/app.py", "start": 1, "end": 4},
    ]


def test_q22_module_replacement_selects_only_added_physical_line(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "VALUE = (\n    1 +\n    2\n)\n\ndef untouched():\n    return 3\n",
    )
    _q22_commit_head(
        tmp_path,
        "VALUE = (\n    1 +\n    4\n)\n\ndef untouched():\n    return 3\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["ranges"] == [
        {"file": "src/app.py", "start": 3, "end": 3},
    ]
    assert result["files"][0]["import_time_ranges"] == [
        {"file": "src/app.py", "start": 3, "end": 3},
    ]


def test_q22_added_definition_selects_complete_definition(tmp_path):
    base = _q22_scope_repository(tmp_path, "VALUE = 1\n")
    _q22_commit_head(
        tmp_path,
        "VALUE = 1\n\n@decorate\ndef added():\n    return 2\n",
    )

    result = _select_changed_mutation_scope(str(tmp_path), base, ["src/app.py"])

    assert result["files"][0]["ranges"] == [
        {"file": "src/app.py", "start": 3, "end": 5},
    ]
    assert result["files"][0]["import_time_ranges"] == [
        {"file": "src/app.py", "start": 3, "end": 5},
    ]


def test_changed_selection_records_root_pyproject_rename(tmp_path):
    diff = "R100\tpyproject.toml\tpyproject.old.toml\n"
    with patch("fettle.mutation_test.subprocess.run", side_effect=[_proc(out="abc\n"), _proc(out=diff)]):
        result = _get_changed_py_files(str(tmp_path), ["src/"], "origin/main")

    assert result["pyproject_changed"] is True
    assert result["pyproject_modified"] is False
    assert result["version_pair_modified"] is False


@pytest.mark.parametrize(
    ("diff", "expected"),
    [
        ("M\tpyproject.toml\nM\tfettle/__init__.py\n", True),
        ("M\tpyproject.toml\nR100\tfettle/version.py\tfettle/__init__.py\n", False),
        ("M\tpyproject.toml\nC100\tfettle/version.py\tfettle/__init__.py\n", False),
    ],
)
def test_changed_selection_requires_ordinary_modification_of_both_version_files(
    tmp_path, diff, expected,
):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "fettle/__init__.py").write_text('__version__ = "1.1"\n')
    with patch(
        "fettle.mutation_test.subprocess.run",
        side_effect=[_proc(out="abc\n"), _proc(out=diff)],
    ):
        result = _get_changed_py_files(str(tmp_path), ["fettle/"], "origin/main")

    assert result["version_pair_modified"] is expected


def test_changed_selection_records_ordinary_pyproject_modification(tmp_path):
    with patch(
        "fettle.mutation_test.subprocess.run",
        side_effect=[_proc(out="abc\n"), _proc(out="M\tpyproject.toml\n")],
    ):
        result = _get_changed_py_files(str(tmp_path), ["fettle/"], "origin/main")

    assert result["pyproject_changed"] is True
    assert result["pyproject_modified"] is True


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (
            '[project]\nname = "demo"\nversion = "1.0"\n',
            '[project]\nversion = "1.1"\nname = "demo"\n',
            False,
        ),
        (
            '[project]\nname = "demo"\nversion = "1.0"\ndependencies = ["a"]\n',
            '[project]\nname = "demo"\nversion = "1.1"\ndependencies = ["b"]\n',
            False,
        ),
        (
            '[project]\nname = "demo"\nversion = "1.0"\n\n[tool.pytest.ini_options]\naddopts = "-q"\n',
            '[project]\nname = "demo"\nversion = "1.1"\n\n[tool.pytest.ini_options]\naddopts = "-x"\n',
            False,
        ),
        (
            '[project]\nname = "demo"\nversion = "1.0"\n\n[build-system]\nrequires = ["setuptools"]\n',
            '[project]\nname = "demo"\nversion = "1.1"\n\n[build-system]\nrequires = ["hatchling"]\n',
            False,
        ),
        (
            '[project]\nname = "demo"\nversion = "1.0"\n',
            '[project]\nname = "demo"\nversion = "1.0"\n# reformatted\n',
            False,
        ),
        (
            '[project]\nname = "demo"\nversion = "1.0"\n',
            '[project]\nname = "demo"\nversion = "1.1"  # release\n',
            False,
        ),
        (
            '[project]\nname = "demo"\nversion = "1.0"\n',
            '[project]\nname = "demo"\nversion  =  "1.1"\n',
            False,
        ),
        (
            '[project]\nname = "demo"\nversion = "1.0"\n',
            '[project\nname = "demo"\nversion = "1.1"\n',
            False,
        ),
    ],
)
def test_version_only_pyproject_requires_one_parsed_semantic_difference(
    tmp_path, before, after, expected,
):
    (tmp_path / "pyproject.toml").write_text(after)
    with patch("fettle.mutation_test._git_blob_utf8", return_value=before) as read_blob:
        result = _is_version_only_pyproject_change(str(tmp_path), "a" * 40)

    assert result is expected
    assert read_blob.call_args.args == (str(tmp_path), "a" * 40, "pyproject.toml")


def test_version_only_pyproject_fails_closed_when_base_file_is_missing(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.1"\n')

    with patch("fettle.mutation_test._git_blob_utf8", return_value=None):
        assert _is_version_only_pyproject_change(str(tmp_path), "a" * 40) is False


def test_version_only_pyproject_fails_closed_for_symlinked_head(tmp_path):
    outside = tmp_path.parent / "outside-pyproject.toml"
    outside.write_text('[project]\nversion = "1.1"\n')
    (tmp_path / "pyproject.toml").symlink_to(outside)

    with patch("fettle.mutation_test._git_blob_utf8") as read_blob:
        assert _is_version_only_pyproject_change(str(tmp_path), "a" * 40) is False

    read_blob.assert_not_called()


def test_version_only_pyproject_replays_real_merge_base_change(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "demo"\nversion = "1.0"\n')
    subprocess.run(["git", "add", "pyproject.toml"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True, text=True, capture_output=True,
    ).stdout.strip()

    pyproject.write_text('[project]\nname = "demo"\nversion = "1.1"\n')
    assert _is_version_only_pyproject_change(str(tmp_path), base) is True

    pyproject.write_text(
        '[project]\nname = "demo"\nversion = "1.1"\ndependencies = ["new"]\n',
    )
    assert _is_version_only_pyproject_change(str(tmp_path), base) is False


def test_version_pair_rejects_crlf_to_lf_change_outside_literals(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "fettle").mkdir()
    (tmp_path / "pyproject.toml").write_bytes(b'[project]\r\nversion = "1.0"\r\n')
    (tmp_path / "fettle/__init__.py").write_bytes(b'__version__ = "1.0"\r\n')
    subprocess.run(
        ["git", "add", "pyproject.toml", "fettle/__init__.py"], cwd=tmp_path, check=True,
    )
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True, text=True, capture_output=True,
    ).stdout.strip()
    (tmp_path / "pyproject.toml").write_bytes(b'[project]\nversion = "1.1"\n')
    (tmp_path / "fettle/__init__.py").write_bytes(b'__version__ = "1.1"\n')

    result = _is_version_only_pyproject_change(
        str(tmp_path), base, ["fettle/__init__.py"],
    )

    assert result is False


@pytest.mark.parametrize(
    "head_init",
    [
        '__version__ = "1.1"  # release\n',
        '__version__ = other = "1.1"\n',
        '__version__: str = "1.1"\n',
        '__version__ = f"1.1"\n',
        '__version__ = "1.1"\nif enabled:\n    __version__ = "other"\n',
    ],
)
def test_version_pair_rejects_any_non_literal_source_change(tmp_path, head_init):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.1"\n')
    (tmp_path / "fettle").mkdir()
    (tmp_path / "fettle/__init__.py").write_text(head_init)
    with patch(
        "fettle.mutation_test._git_blob_utf8",
        side_effect=['[project]\nversion = "1.0"\n', '__version__ = "1.0"\n'],
    ):
        result = _is_version_only_pyproject_change(
            str(tmp_path), "a" * 40, ["fettle/__init__.py"],
        )

    assert result is False


def _version_scope_repository(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "fettle").mkdir()
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.0"\n')
    (tmp_path / "fettle/__init__.py").write_text('__version__ = "1.0"\n')
    (tmp_path / "fettle/product.py").write_text("\n".join(["VALUE = 1"] * 255) + "\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, check=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()


def _commit_fixture_head(root: Path, message: str) -> None:
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", message], cwd=root, check=True)


def test_synthetic_version_pair_is_the_only_python_zero_scope(tmp_path):
    base = _version_scope_repository(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.1"\n')
    (tmp_path / "fettle/__init__.py").write_text('__version__ = "1.1"\n')
    _commit_fixture_head(tmp_path, "version pair")
    config = {
        "paths": ["fettle/"], "exclude": [], "advisory_exclude": [],
        "default_chunk_lines": 60, "full_shards": 1,
    }

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "release-manifests", base,
    )

    assert paths == []
    assert changed == []

    with (tmp_path / "fettle/__init__.py").open("a") as stream:
        stream.write("\nREVIEW_RETURN_REGRESSION = True\n")
    _commit_fixture_head(tmp_path, "extra source")
    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "extra-line-manifests", base,
    )

    assert len(paths) == 1
    assert changed == ["fettle/__init__.py"]


def test_synthetic_code_change_job_count_uses_selected_line_budget(tmp_path):
    base = _version_scope_repository(tmp_path)
    (tmp_path / "fettle/product.py").write_text("\n".join(["VALUE = 2"] * 255) + "\n")
    _commit_fixture_head(tmp_path, "code change")
    config = {
        "paths": ["fettle/"], "exclude": [], "advisory_exclude": [],
        "default_chunk_lines": 1, "full_shards": 3,
    }

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "code-manifests", base,
    )

    assert len(paths) == 255
    assert all(
        sum(item["end"] - item["start"] + 1 for item in load_partition_manifest(path)["ranges"]) == 1
        for path in paths
    )
    assert changed == ["fettle/product.py"]


def test_synthetic_pyproject_only_literal_version_change_uses_zero_scope(tmp_path):
    base = _version_scope_repository(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.1"\n')
    _commit_fixture_head(tmp_path, "project version")
    config = {
        "paths": ["fettle/"], "exclude": [], "advisory_exclude": [],
        "default_chunk_lines": 1, "full_shards": 256,
    }

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "pyproject-only-manifests", base,
    )

    assert paths == []
    assert changed == []


def test_synthetic_module_only_literal_version_change_keeps_full_scope(tmp_path):
    base = _version_scope_repository(tmp_path)
    (tmp_path / "fettle/__init__.py").write_text('__version__ = "1.1"\n')
    _commit_fixture_head(tmp_path, "module version")
    config = {
        "paths": ["fettle/"], "exclude": [], "advisory_exclude": [],
        "default_chunk_lines": 1, "full_shards": 256,
    }

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "module-only-manifests", base,
    )

    assert len(paths) == 1
    assert changed == ["fettle/__init__.py"]


def test_full_selection_finds_python_only(tmp_path):
    (tmp_path / "src/nested").mkdir(parents=True)
    (tmp_path / "src/app.py").write_text("")
    (tmp_path / "src/nested/no.txt").write_text("")
    assert _get_all_py_files(str(tmp_path), ["src/"]) == ["src/app.py"]


def test_shards_are_deterministic_balanced_and_complete(tmp_path):
    files = ["src/a.py", "src/b.py", "src/c.py"]
    for path, size in zip(files, (100, 60, 20), strict=True):
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True)
        target.write_text("x" * size)

    shards = [_shard_files(str(tmp_path), files, index, 2) for index in range(2)]

    assert shards == [["src/a.py"], ["src/b.py", "src/c.py"]]
    assert sorted(path for shard in shards for path in shard) == files


def test_shards_reject_empty_scope(tmp_path):
    with pytest.raises(ValueError, match="empty"):
        _shard_files(str(tmp_path), [], 0, 1)


def test_line_ranges_split_large_files_and_cover_every_line_once(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("\n".join(["x = 1"] * 300))
    (tmp_path / "src/b.py").write_text("\n".join(["y = 1"] * 200))

    shards = [_shard_ranges(str(tmp_path), ["src/a.py", "src/b.py"], index, 2) for index in range(2)]
    covered = [(item["file"], line) for shard in shards for item in shard for line in range(item["start"], item["end"] + 1)]

    assert len(covered) == len(set(covered)) == 500
    assert {file for file, _ in covered} == {"src/a.py", "src/b.py"}


def test_line_ranges_use_smaller_chunks_for_measured_hot_module(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/quality_scan.py").write_text("\n".join(["x = 1"] * 61))
    (tmp_path / "tests/test_quality_scan.py").write_text("import fettle.quality_scan\n")

    ranges = [item for index in range(4) for item in _shard_ranges(
        str(tmp_path), ["fettle/quality_scan.py"], index, 4,
        chunk_lines={"fettle/quality_scan.py": 20},
    )]

    assert [(item["start"], item["end"]) for item in sorted(ranges, key=lambda item: item["start"])] == [
        (1, 20), (21, 40), (41, 60), (61, 61)
    ]


def test_line_ranges_use_supplied_chunk_configuration(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/slow.py").write_text("\n".join(["x = 1"] * 11))
    (tmp_path / "tests/test_slow.py").write_text("import src.slow\n")

    ranges = [item for index in range(3) for item in _shard_ranges(
        str(tmp_path), ["src/slow.py"], index, 3,
        default_chunk_lines=5, chunk_lines={"src/slow.py": 4},
    )]

    assert [(item["start"], item["end"]) for item in sorted(ranges, key=lambda item: item["start"])] == [
        (1, 4), (5, 8), (9, 11)
    ]


def test_line_ranges_distribute_same_file_chunks_before_reusing_shards(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/slow.py").write_text("\n".join(["x = 1"] * 50))
    (tmp_path / "tests/test_slow.py").write_text("import src.slow\n")

    shards = [_shard_ranges(
        str(tmp_path), ["src/slow.py"], index, 4,
        default_chunk_lines=10,
    ) for index in range(4)]

    assert sorted(len(shard) for shard in shards) == [1, 1, 1, 2]


def test_changed_manifests_keep_configured_topology_for_content_reuse(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/a.py").write_text("\n".join(["x = 1"] * 11))
    (tmp_path / "src/b.py").write_text("\n".join(["y = 1"] * 3))
    (tmp_path / "src/unchanged.py").write_text("z = 1\n")
    (tmp_path / "tests/test_a.py").write_text("import src.a\n")
    (tmp_path / "tests/test_b.py").write_text("import src.b\n")
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._git_commit_oid", lambda *args: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": ["src/a.py", "src/b.py"], "deleted": [],
    })

    paths, files = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "default_chunk_lines": 5, "full_shards": 4},
        tmp_path / "manifests", "origin/main",
    )
    manifests = [json.loads(path.read_text()) for path in paths]

    assert files == ["src/a.py", "src/b.py"]
    assert len(paths) == 4
    assert {item["file"] for manifest in manifests for item in manifest["ranges"]} == {
        "src/a.py", "src/b.py", "src/unchanged.py",
    }
    assert sum(item["end"] - item["start"] + 1 for manifest in manifests for item in manifest["ranges"]) == 15


def test_q22_changed_manifests_use_selected_ranges_and_keep_schema(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def changed():\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add mapped test"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    _q22_commit_head(
        tmp_path,
        "def changed():\n    return 3\n\ndef untouched():\n    return 2\n",
    )
    output = tmp_path / "manifests"

    paths, changed = write_changed_partition_manifests(
        str(tmp_path),
        {
            "paths": ["src/"],
            "exclude": [],
            "advisory_exclude": [],
            "default_chunk_lines": 60,
            "full_shards": 1,
        },
        output,
        base,
    )

    assert changed == ["src/app.py"]
    assert len(paths) == 1
    manifest = load_partition_manifest(paths[0])
    assert set(manifest) == {
        "schema_version", "revision", "shard_index", "shard_count", "files", "ranges", "digest",
    }
    assert manifest["ranges"] == [{"file": "src/app.py", "start": 1, "end": 2}]
    assert manifest["files"] == ["src/app.py"]


def test_q22_changed_manifests_pack_selected_lines_to_configured_per_file_budget(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def first():\n    return 1\n\ndef second():\n    return 2\n",
    )
    _q22_commit_head(
        tmp_path,
        "def first():\n    return 3\n\ndef second():\n    return 4\n",
    )

    paths, _ = write_changed_partition_manifests(
        str(tmp_path),
        {
            "paths": ["src/"], "exclude": [], "advisory_exclude": [],
            "default_chunk_lines": 3, "full_shards": 256,
        },
        tmp_path / "manifests", base,
    )
    manifests = [load_partition_manifest(path) for path in paths]

    assert len(manifests) == 2
    assert [manifest["shard_index"] for manifest in manifests] == [0, 1]
    assert {manifest["shard_count"] for manifest in manifests} == {2}
    assert [
        sum(item["end"] - item["start"] + 1 for item in manifest["ranges"])
        for manifest in manifests
    ] == [3, 1]
    assert [item for manifest in manifests for item in manifest["ranges"]] == [
        {"file": "src/app.py", "start": 1, "end": 2},
        {"file": "src/app.py", "start": 4, "end": 4},
        {"file": "src/app.py", "start": 5, "end": 5},
    ]


@pytest.mark.parametrize(("line_count", "expected_count"), [(256, 256), (257, 257), (512, 512)])
def test_q22_selected_manifest_capacity_includes_two_bounded_matrices(
    tmp_path, line_count, expected_count,
):
    base = _version_scope_repository(tmp_path)
    source = "\n".join(f"VALUE_{index} = {index}" for index in range(line_count)) + "\n"
    (tmp_path / "fettle/product.py").write_text(source)
    _commit_fixture_head(tmp_path, "large selected scope")
    output = tmp_path / "manifests"

    paths, _changed = write_changed_partition_manifests(
        str(tmp_path),
        {"paths": ["fettle/"], "exclude": [], "default_chunk_lines": 1, "full_shards": 256},
        output,
        base,
    )

    assert len(paths) == expected_count
    assert [load_partition_manifest(path)["shard_index"] for path in paths] == list(
        range(expected_count)
    )


def test_q22_selected_manifest_capacity_fails_before_writing_job_513(tmp_path):
    base = _version_scope_repository(tmp_path)
    source = "\n".join(f"VALUE_{index} = {index}" for index in range(513)) + "\n"
    (tmp_path / "fettle/product.py").write_text(source)
    _commit_fixture_head(tmp_path, "over capacity selected scope")
    output = tmp_path / "manifests"

    with pytest.raises(
        ValueError,
        match="Q22 selected scope requires 513 jobs; maximum bounded capacity is 512",
    ):
        write_changed_partition_manifests(
            str(tmp_path),
            {"paths": ["fettle/"], "exclude": [], "default_chunk_lines": 1, "full_shards": 256},
            output,
            base,
        )

    assert not output.exists()


def test_q22_changed_manifests_write_digest_bound_scope_record(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "VALUE = 1\n\ndef changed():\n    return 1\n",
    )
    _q22_commit_head(
        tmp_path,
        "VALUE = 2\n\ndef changed():\n    return 3\n",
    )
    output = tmp_path / "manifests"
    config = {
        "paths": ["src/"],
        "exclude": [],
        "advisory_exclude": [],
        "default_chunk_lines": 60,
        "full_shards": 2,
        "test_mappings": {},
    }

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, output, base,
    )

    scope = json.loads((output / "mutation-pr-scope.json").read_text())
    manifests = [load_partition_manifest(path) for path in paths]
    assert changed == ["src/app.py"]
    assert scope["schema_version"] == "1"
    assert scope["kind"] == "mutation_pr_scope"
    assert scope["base"] == base
    assert scope["head"] == subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    assert scope["merge_base"] == base
    assert scope["manifest_digests"] == [item["digest"] for item in manifests]
    assert scope["files"] == [{
        "file": "src/app.py",
        "mode": "changed_definitions",
        "ranges": [
            {"file": "src/app.py", "start": 1, "end": 1},
            {"file": "src/app.py", "start": 3, "end": 4},
        ],
        "import_time_ranges": [{"file": "src/app.py", "start": 1, "end": 1}],
        "fallback_reason": None,
    }]
    assert scope["deleted"] == []
    assert set(scope["source_digests"]["src/app.py"]) == {"base", "head"}
    assert len(scope["diff_digest"]) == 64
    assert len(scope["policy_digest"]) == 64
    assert scope["digest"] == _canonical_digest({
        key: value for key, value in scope.items() if key != "digest"
    })


def test_q22_scope_rejects_valid_manifest_from_another_scope(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def first():\n    return 1\n\ndef second():\n    return 2\n",
    )
    _q22_commit_head(
        tmp_path,
        "def first():\n    return 3\n\ndef second():\n    return 2\n",
    )
    first_output = tmp_path / "first"
    first_paths, _ = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 1},
        first_output, base,
    )
    first_scope = first_output / "mutation-pr-scope.json"

    (tmp_path / "src/app.py").write_text(
        "def first():\n    return 1\n\ndef second():\n    return 4\n",
    )
    subprocess.run(["git", "commit", "-qam", "other head"], cwd=tmp_path, check=True)
    second_output = tmp_path / "second"
    second_paths, _ = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 1},
        second_output, base,
    )

    with pytest.raises(ValueError, match="manifest digests do not match"):
        load_mutation_pr_scope(
            first_scope, [load_partition_manifest(second_paths[0])], root=str(tmp_path),
        )

    assert load_mutation_pr_scope(
        first_scope, [load_partition_manifest(first_paths[0])], root=str(tmp_path),
    )["kind"] == "mutation_pr_scope"


@pytest.mark.parametrize(
    ("ranges", "message"),
    [
        (
            [
                {"file": "src/app.py", "start": 1, "end": 2},
                {"file": "src/app.py", "start": 2, "end": 2},
            ],
            "overlap",
        ),
        ([{"file": "src/app.py", "start": 0, "end": 2}], "invalid bounds"),
        ([{"file": "src/app.py", "start": 1, "end": 99}], "outside head source"),
    ],
)
def test_q22_scope_rejects_overlapping_or_out_of_bounds_ranges(tmp_path, ranges, message):
    base = _q22_scope_repository(tmp_path, "def changed():\n    return 1\n")
    _q22_commit_head(tmp_path, "def changed():\n    return 2\n")
    output = tmp_path / "manifests"
    paths, _ = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 1},
        output, base,
    )
    manifest = load_partition_manifest(paths[0])
    manifest.update(ranges=ranges, files=["src/app.py"])
    manifest["digest"] = _canonical_digest({
        key: value for key, value in manifest.items() if key != "digest"
    })
    scope_path = output / "mutation-pr-scope.json"
    scope = json.loads(scope_path.read_text())
    scope["files"][0]["ranges"] = ranges
    scope["manifest_digests"] = [manifest["digest"]]
    scope["digest"] = _canonical_digest({
        key: value for key, value in scope.items() if key != "digest"
    })
    scope_path.write_text(json.dumps(scope))

    with pytest.raises(ValueError, match=message):
        load_mutation_pr_scope(scope_path, [manifest], root=str(tmp_path))


def test_q22_execution_requires_scope_for_selected_manifest(tmp_path, monkeypatch):
    base = _q22_scope_repository(
        tmp_path,
        "def changed():\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add mapped test"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    _q22_commit_head(
        tmp_path,
        "def changed():\n    return 3\n\ndef untouched():\n    return 2\n",
    )
    output = tmp_path / "manifests"
    paths, _ = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 1},
        output, base,
    )
    monkeypatch.setattr("fettle.mutation_test._has_mutmut", lambda: True)

    result = run_mutation_test(str(tmp_path), {
        "paths": ["src/"], "exclude": [], "full_shards": 1,
        "manifest": str(paths[0]),
    })

    assert result["status"] == "unknown"
    assert result["message"] == "Q22 mutation partition manifest requires a valid scope record"


def test_q22_deletion_fallback_writes_whole_scope_record(tmp_path):
    base = _q22_scope_repository(
        tmp_path,
        "def changed():\n    marker = 1\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add mapped test"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    _q22_commit_head(
        tmp_path,
        "def changed():\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    output = tmp_path / "manifests"

    paths, _ = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        output, base,
    )

    manifests = [load_partition_manifest(path) for path in paths]
    scope = load_mutation_pr_scope(
        output / "mutation-pr-scope.json", manifests, root=str(tmp_path),
    )
    assert scope["files"] == [{
        "file": "src/app.py",
        "mode": "whole_file_fallback",
        "ranges": [{"file": "src/app.py", "start": 1, "end": 5}],
        "import_time_ranges": [{"file": "src/app.py", "start": 1, "end": 5}],
        "fallback_reason": "deletion_only_hunk",
    }]


def _q22_test_mapping_repository(tmp_path: Path) -> str:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"],
        cwd=tmp_path, check=True,
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/a.py").write_text("def value():\n    return 1\n")
    (tmp_path / "src/b.py").write_text("def value():\n    return 2\n")
    (tmp_path / "tests/test_owner.py").write_text("from src.a import value\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, check=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()


def test_q22_import_only_test_change_keeps_old_and_new_mapped_files(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_owner.py").write_text("from src.b import value\n")
    subprocess.run(["git", "commit", "-qam", "remap test"], cwd=tmp_path, check=True)
    output = tmp_path / "manifests"

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        output, base,
    )

    manifests = [load_partition_manifest(path) for path in paths]
    scope = load_mutation_pr_scope(
        output / "mutation-pr-scope.json", manifests, root=str(tmp_path),
    )
    assert changed == ["src/a.py", "src/b.py"]
    assert {entry["file"] for entry in scope["files"]} == {"src/a.py", "src/b.py"}
    assert {entry["mode"] for entry in scope["files"]} == {"mapped_test_whole_file"}


def test_q22_purely_added_test_keeps_head_mapped_file_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_added.py").write_text(
        "from src.b import value\n\ndef test_added():\n    assert value() == 2\n",
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add test"], cwd=tmp_path, check=True)

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 256},
        tmp_path / "manifests", base,
    )

    assert changed == ["src/b.py"]
    assert len(paths) == 1
    assert load_partition_manifest(paths[0])["files"] == ["src/b.py"]


def test_q22_deleted_test_keeps_base_mapped_file_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_owner.py").unlink()
    subprocess.run(["git", "commit", "-qam", "delete test"], cwd=tmp_path, check=True)

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 256},
        tmp_path / "manifests", base,
    )

    assert changed == ["src/a.py"]
    assert len(paths) == 1
    assert load_partition_manifest(paths[0])["files"] == ["src/a.py"]


def test_q22_added_assertion_to_existing_test_widens_mapped_file(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_owner.py").write_text(
        "from src.a import value\n\ndef test_value():\n    value()\n",
    )
    subprocess.run(["git", "commit", "-qam", "add existing test"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    (tmp_path / "tests/test_owner.py").write_text(
        "from src.a import value\n\ndef test_value():\n    assert value() == 1\n",
    )
    subprocess.run(["git", "commit", "-qam", "add assertion to existing test"], cwd=tmp_path, check=True)

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 256},
        tmp_path / "manifests", base,
    )

    assert changed == ["src/a.py"]
    assert len(paths) == 1
    assert load_partition_manifest(paths[0])["files"] == ["src/a.py"]


def test_q22_unparseable_changed_test_uses_configured_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_owner.py").write_text("from src.a import (\n")
    subprocess.run(["git", "commit", "-qam", "break test"], cwd=tmp_path, check=True)
    output = tmp_path / "manifests"

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        output, base,
    )

    assert len(paths) == 2
    assert changed == []
    assert {
        file for path in paths for file in load_partition_manifest(path)["files"]
    } == {"src/a.py", "src/b.py"}


def test_q22_removed_mapping_keeps_base_mapped_file_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_owner.py").write_text("def test_value():\n    assert True\n")
    subprocess.run(["git", "commit", "-qam", "remove mapping"], cwd=tmp_path, check=True)

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        tmp_path / "manifests", base,
    )

    assert len(paths) == 1
    assert changed == ["src/a.py"]
    assert load_partition_manifest(paths[0])["files"] == ["src/a.py"]


def test_q22_test_unmapped_on_both_sides_uses_configured_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_owner.py").write_text("def test_value():\n    assert True\n")
    subprocess.run(["git", "commit", "-qam", "unmap test"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    (tmp_path / "tests/test_owner.py").write_text("def test_value():\n    assert 1 == 1\n")
    subprocess.run(["git", "commit", "-qam", "change unmapped test"], cwd=tmp_path, check=True)

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        tmp_path / "manifests", base,
    )

    assert len(paths) == 2
    assert changed == []


def test_q22_uncertain_test_mapping_rejects_empty_configured_scope(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_owner.py").write_text("def test_value():\n    assert True\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    (tmp_path / "tests/test_owner.py").write_text("def test_value():\n    assert 1 == 1\n")
    subprocess.run(["git", "commit", "-qam", "change test"], cwd=tmp_path, check=True)

    with pytest.raises(ValueError, match="configured mutation scope is empty"):
        write_changed_partition_manifests(
            str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
            tmp_path / "manifests", base,
        )


def test_q22_shared_test_support_uses_configured_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/conftest.py").write_text("VALUE = 1\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add shared support"], cwd=tmp_path, check=True)
    output = tmp_path / "manifests"

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        output, base,
    )

    assert len(paths) == 2
    assert changed == []
    assert not (output / "mutation-pr-notes.json").exists()


def test_q22_malformed_base_test_uses_configured_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "tests/test_owner.py").write_text("from src.a import (\n")
    subprocess.run(["git", "commit", "-qam", "malformed base"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    (tmp_path / "tests/test_owner.py").write_text("from src.b import value\n")
    subprocess.run(["git", "commit", "-qam", "repair and remap"], cwd=tmp_path, check=True)

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        tmp_path / "manifests", base,
    )

    assert len(paths) == 2
    assert changed == []


def test_q22_renamed_test_keeps_base_and_head_mapped_files(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    subprocess.run(
        ["git", "mv", "tests/test_owner.py", "tests/test_renamed.py"],
        cwd=tmp_path, check=True,
    )
    (tmp_path / "tests/test_renamed.py").write_text("from src.b import value\n")
    subprocess.run(["git", "commit", "-qam", "rename and remap"], cwd=tmp_path, check=True)

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        tmp_path / "manifests", base,
    )

    manifests = [load_partition_manifest(path) for path in paths]
    scope = load_mutation_pr_scope(
        tmp_path / "manifests/mutation-pr-scope.json", manifests, root=str(tmp_path),
    )
    assert changed == ["src/a.py", "src/b.py"]
    assert {entry["file"] for entry in scope["files"]} == {"src/a.py", "src/b.py"}


def test_q22_mapping_configuration_change_uses_main_equivalent_scope(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / ".fettle.toml").write_text("[mutation]\npaths = [\"src/\"]\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "change mapping policy"], cwd=tmp_path, check=True)
    output = tmp_path / "manifests"

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        output, base,
    )

    assert changed == []
    assert len(paths) == 2
    assert {
        file for path in paths for file in load_partition_manifest(path)["files"]
    } == {"src/a.py", "src/b.py"}


def test_q22_production_and_import_only_test_change_keeps_mapped_files_whole(tmp_path):
    base = _q22_test_mapping_repository(tmp_path)
    (tmp_path / "src/c.py").write_text(
        "def changed():\n    return 1\n\ndef untouched():\n    return 2\n",
    )
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "add independent source"], cwd=tmp_path, check=True)
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    (tmp_path / "src/c.py").write_text(
        "def changed():\n    return 3\n\ndef untouched():\n    return 2\n",
    )
    (tmp_path / "tests/test_owner.py").write_text("from src.b import value\n")
    subprocess.run(["git", "commit", "-qam", "source and test"], cwd=tmp_path, check=True)
    output = tmp_path / "manifests"

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), {"paths": ["src/"], "exclude": [], "full_shards": 2},
        output, base,
    )

    manifests = [load_partition_manifest(path) for path in paths]
    scope = load_mutation_pr_scope(
        output / "mutation-pr-scope.json", manifests, root=str(tmp_path),
    )
    by_file = {entry["file"]: entry for entry in scope["files"]}
    assert changed == ["src/a.py", "src/b.py", "src/c.py"]
    assert set(by_file) == {"src/a.py", "src/b.py", "src/c.py"}
    assert by_file["src/a.py"]["mode"] == "mapped_test_whole_file"
    assert by_file["src/b.py"]["mode"] == "mapped_test_whole_file"
    assert by_file["src/c.py"]["mode"] == "changed_definitions"
    assert by_file["src/c.py"]["ranges"] == [
        {"file": "src/c.py", "start": 1, "end": 2},
    ]
_PINNED_MUTATION_TOOLS = "mutmut==2.5.1 \\\npytest==9.1.1 \\\n"


def _advisory_scope_fixture(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    for name in ("mutation_test", "staged_preflight", "product"):
        (tmp_path / f"fettle/{name}.py").write_text(f"{name.upper()} = 1\n")
        (tmp_path / f"tests/test_{name}.py").write_text(f"import fettle.{name}\n")
    (tmp_path / "requirements-mutation.txt").write_text(_PINNED_MUTATION_TOOLS)
    return {
        "paths": ["fettle/"],
        "exclude": [],
        "advisory_exclude": ["fettle/mutation_test.py", "fettle/staged_preflight.py"],
        "default_chunk_lines": 60,
        "full_shards": 2,
    }


def test_changed_manifests_engine_only_change_uses_zero_scope(tmp_path, monkeypatch):
    config = _advisory_scope_fixture(tmp_path)
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._git_commit_oid", lambda *args: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": ["fettle/mutation_test.py", "fettle/staged_preflight.py"], "deleted": [],
    })

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )

    assert paths == []
    assert changed == []


@pytest.mark.parametrize("version_only", [False, None])
def test_changed_manifests_consequential_or_unreadable_pyproject_uses_full_scope(
    tmp_path, monkeypatch, version_only,
):
    config = _advisory_scope_fixture(tmp_path)
    config["full_shards"] = 1
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._git_commit_oid", lambda *args: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": [], "deleted": [], "pyproject_changed": True,
    })
    monkeypatch.setattr(
        "fettle.mutation_test._is_version_only_pyproject_change",
        lambda *args: version_only,
    )

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )

    assert changed == []
    assert len(paths) == 1
    assert {file for path in paths for file in json.loads(path.read_text())["files"]} == {
        "fettle/product.py",
    }


def test_changed_manifests_version_only_release_metadata_uses_zero_scope(
    tmp_path, monkeypatch,
):
    config = _advisory_scope_fixture(tmp_path)
    config["full_shards"] = 1
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": ["fettle/__init__.py"], "deleted": [], "pyproject_changed": True,
        "pyproject_modified": True, "version_pair_modified": True,
    })
    monkeypatch.setattr(
        "fettle.mutation_test._is_version_only_pyproject_change",
        lambda *args: True,
    )

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )

    assert paths == []
    assert changed == []


def test_changed_manifests_python_change_stays_applicable_with_version_only_pyproject(
    tmp_path, monkeypatch,
):
    config = _advisory_scope_fixture(tmp_path)
    config["full_shards"] = 1
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": ["fettle/product.py"], "deleted": [], "pyproject_changed": True,
        "version_pair_modified": True,
    })
    monkeypatch.setattr(
        "fettle.mutation_test._is_version_only_pyproject_change",
        lambda *args: True,
    )

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )

    assert changed == ["fettle/product.py"]
    assert len(paths) == 1


@pytest.mark.parametrize(
    ("files", "deleted"),
    [
        (["fettle/mutation_test.py"], []),
        ([], []),
        ([], ["fettle/__init__.py"]),
    ],
)
def test_changed_manifests_extra_or_deleted_python_never_uses_release_exception(
    tmp_path, monkeypatch, files, deleted,
):
    config = _advisory_scope_fixture(tmp_path)
    config["full_shards"] = 1
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": files, "deleted": deleted, "pyproject_changed": True,
        "version_pair_modified": True,
    })
    monkeypatch.setattr(
        "fettle.mutation_test._is_version_only_pyproject_change",
        lambda *args: pytest.fail("anything but the exact version pair must not enter the exception"),
    )

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )

    assert len(paths) == 1
    assert changed == []


def test_changed_manifests_mixed_change_omits_advisory_exclusions(tmp_path, monkeypatch):
    config = _advisory_scope_fixture(tmp_path)
    config["full_shards"] = 1
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._git_commit_oid", lambda *args: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": ["fettle/mutation_test.py", "fettle/product.py"], "deleted": [],
    })

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )
    manifests = [json.loads(path.read_text()) for path in paths]

    assert changed == ["fettle/product.py"]
    assert len(paths) == 1
    assert {file for manifest in manifests for file in manifest["files"]} == {"fettle/product.py"}


def test_advisory_exclude_does_not_change_full_corpus_manifests(tmp_path, monkeypatch):
    config = _advisory_scope_fixture(tmp_path)
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)

    without_key = write_partition_manifests(
        str(tmp_path), {key: value for key, value in config.items() if key != "advisory_exclude"},
        tmp_path / "without-key",
    )
    with_key = write_partition_manifests(str(tmp_path), config, tmp_path / "with-key")

    assert [path.read_bytes() for path in with_key] == [path.read_bytes() for path in without_key]
    assert [json.loads(path.read_text())["digest"] for path in with_key] == [
        json.loads(path.read_text())["digest"] for path in without_key
    ]


def test_empty_advisory_exclude_preserves_changed_scope(tmp_path, monkeypatch):
    config = _advisory_scope_fixture(tmp_path)
    config["advisory_exclude"] = []
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._git_commit_oid", lambda *args: "a" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": ["fettle/mutation_test.py"], "deleted": [],
    })

    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )

    assert changed == ["fettle/mutation_test.py"]
    assert {file for path in paths for file in json.loads(path.read_text())["files"]} == {
        "fettle/mutation_test.py", "fettle/product.py", "fettle/staged_preflight.py",
    }


def test_reduced_advisory_scope_flows_through_reuse_projection_selection_and_aggregate(
    tmp_path, monkeypatch,
):
    config = {
        **_advisory_scope_fixture(tmp_path),
        "full_shards": 1,
        "mode": "advisory",
        "score_target": 70,
        "test_mappings": {"fettle/product.py": ["tests/test_product.py"]},
    }
    monkeypatch.setattr("fettle.mutation_test._revision", lambda root: "b" * 40)
    monkeypatch.setattr("fettle.mutation_test._git_commit_oid", lambda *args: "b" * 40)
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "a" * 40,
        "files": ["fettle/mutation_test.py", "fettle/product.py"], "deleted": [],
    })
    paths, changed = write_changed_partition_manifests(
        str(tmp_path), config, tmp_path / "manifests", "origin/main",
    )
    manifests = [json.loads(path.read_text()) for path in paths]
    reports = [
        _shard_report(
            manifest["shard_index"], manifest["files"], shard_count=len(manifests),
            revision="a" * 40, manifest_digest="f" * 64,
            advisory_reuse_identity=build_advisory_reuse_identity(
                str(tmp_path), manifest, config,
            ),
        )
        for manifest in manifests
    ]

    reused = prepare_advisory_reuse(
        str(tmp_path), config, manifests, reports,
        source_run_id="700", source_run_attempt="1",
    )
    projection = evaluate_advisory_projection(
        manifests, reused["matrix"], _projection_ledger(manifests),
        engine_budget_seconds=200,
    )
    selected, selection = select_bounded_shard_attempts(
        reused["reports"], len(manifests), run_id="701", allow_successful_reuse=True,
    )
    with patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")):
        aggregate = aggregate_shards(
            str(tmp_path), selected, config["paths"],
            [*config["exclude"], *config["advisory_exclude"]], len(manifests), 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert changed == ["fettle/product.py"]
    assert reused["reused_shards"] == [0]
    assert projection["dispatch_shards"] == []
    assert len(selection["selections"]) == 1
    assert aggregate["status"] == "completed", aggregate
    assert aggregate["advisory_exclude"] == config["advisory_exclude"]


def test_changed_manifest_preparation_preserves_selection_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "unknown", "message": "Cannot resolve merge base", "passed": False,
    })

    with pytest.raises(ValueError, match="merge base"):
        write_changed_partition_manifests(str(tmp_path), {}, tmp_path / "manifests", "missing")


def test_aggregate_scope_rejects_incomplete_or_tampered_manifests(tmp_path, monkeypatch, capsys):
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    payload = {
        "schema_version": "1", "revision": "a" * 40, "shard_index": 0,
        "shard_count": 2, "files": ["src/a.py"],
        "ranges": [{"file": "src/a.py", "start": 1, "end": 1}],
    }
    (manifests / "partition-0.json").write_text(json.dumps({
        **payload, "digest": "b" * 64,
    }))
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--aggregate", str(tmp_path / "reports"),
        "--aggregate-scope", str(manifests), "--shard-count", "2", "--json",
    ])

    assert main() == 2
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "unknown"
    assert "digest" in report["message"]


def test_aggregate_scope_rejects_manifest_files_outside_changed_selection(tmp_path, monkeypatch, capsys):
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    payload = {
        "schema_version": "1", "revision": "a" * 40, "shard_index": 0,
        "shard_count": 1, "files": ["src/a.py"],
        "ranges": [{"file": "src/a.py", "start": 1, "end": 1}],
    }
    digest = __import__("fettle.mutation_test", fromlist=["_canonical_digest"])._canonical_digest(payload)
    (manifests / "partition-0.json").write_text(json.dumps({**payload, "digest": digest}))
    monkeypatch.setattr("fettle.mutation_test._get_changed_py_files", lambda *args: {
        "status": "completed", "merge_base": "b" * 40,
        "files": ["src/b.py"], "deleted": [],
    })
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--aggregate", str(tmp_path / "reports"),
        "--aggregate-scope", str(manifests), "--shard-count", "1", "--json",
    ])

    assert main() == 2
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "unknown"
    assert "changed-file scope" in report["message"]


def test_qualification_aggregate_uses_full_configured_scope(tmp_path, monkeypatch, capsys):
    manifests = tmp_path / "manifests"
    reports = tmp_path / "reports"
    manifests.mkdir()
    reports.mkdir()
    (reports / "mutation-report.json").write_text(json.dumps(
        _shard_report(0, ["src/a.py"], shard_count=1)
    ))
    payload = {
        "schema_version": "1", "revision": "a" * 40, "shard_index": 0,
        "shard_count": 1, "files": ["src/a.py"],
        "ranges": [{"file": "src/a.py", "start": 1, "end": 1}],
    }
    digest = _canonical_digest(payload)
    (manifests / "partition-0.json").write_text(json.dumps({**payload, "digest": digest}))
    preflight = tmp_path / "preflight.json"
    preflight.write_text("{}")
    captured = {}
    monkeypatch.setattr("fettle.mutation_test._get_all_py_files", lambda *args: ["src/a.py"])
    monkeypatch.setattr(
        "fettle.mutation_test._get_changed_py_files",
        lambda *args: pytest.fail("qualification aggregation must not use changed scope"),
    )
    monkeypatch.setattr(
        "fettle.mutation_test.aggregate_shards",
        lambda *args, **kwargs: captured.update({"args": args, **kwargs})
        or {"status": "completed", "passed": True},
    )
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--aggregate", str(reports), "--aggregate-scope", str(manifests),
        "--aggregate-preflight-evidence", str(preflight), "--calibration-id", "calibration-a",
        "--shard-count", "1", "--json",
    ])

    assert main() == 0
    assert captured["args"][10] == "calibration-a"
    assert captured["args"][8][0]["digest"] == digest
    assert captured["args"][9] == {}


@pytest.mark.parametrize(
    "extra",
    [[], ["--aggregate-preflight-evidence", "preflight.json"], ["--calibration-id", "cal-a"]],
)
def test_advisory_aggregate_cli_requires_scope_without_qualification_inputs(
    tmp_path, monkeypatch, capsys, extra,
):
    reports = tmp_path / "reports"
    reports.mkdir()
    arguments = [
        "mutation_test", "--aggregate", str(reports), "--aggregate-advisory",
        "--shard-count", "1", "--json", *extra,
    ]
    if extra:
        arguments.extend(["--aggregate-scope", str(tmp_path / "manifests")])
    monkeypatch.setattr("sys.argv", arguments)

    assert main() == 2
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] is False
    assert "--aggregate-advisory requires --aggregate-scope and --aggregate-scope-record" in report["message"]


def test_manifest_scope_supplies_complete_changed_file_set(tmp_path, monkeypatch, capsys):
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    for index, file in enumerate(("src/a.py", "src/b.py")):
        payload = {
            "schema_version": "1", "revision": "a" * 40, "shard_index": index,
            "shard_count": 2, "files": [file],
            "ranges": [{"file": file, "start": 1, "end": 1}],
        }
        (manifests / f"partition-{index}.json").write_text(json.dumps({
            **payload, "digest": __import__("fettle.mutation_test", fromlist=["_canonical_digest"])._canonical_digest(payload),
        }))
    captured = {}
    monkeypatch.setattr("fettle.mutation_test.run_mutation_test", lambda root, cfg: captured.update(cfg) or {
        "status": "not_applicable", "passed": True,
    })
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--manifest", str(manifests / "partition-0.json"),
        "--manifest-scope", str(manifests), "--shard-count", "2", "--json",
    ])

    assert main() == 0
    capsys.readouterr()
    assert captured["paths"] == ["src/a.py", "src/b.py"]
    assert captured["full_shards"] == 2


def test_patch_for_ranges_marks_only_selected_lines_as_added(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("one\ntwo\nthree\n")

    patch_text = _patch_for_ranges(str(tmp_path), [{"file": "src/a.py", "start": 2, "end": 3}])

    assert patch_text == "--- a/src/a.py\n+++ b/src/a.py\n@@ -2,0 +2,2 @@\n+two\n+three\n"


@pytest.mark.parametrize(("start", "end", "expected"), [
    (1, 1, ["1"]),
    (10, 10, ["3"]),
    (10, 11, ["3", "4"]),
])
def test_range_results_exclude_mutants_outside_shard_lines(tmp_path, start, end, expected):
    connection = sqlite3.connect(tmp_path / ".mutmut-cache")
    connection.executescript(
        "CREATE TABLE SourceFile (id INTEGER PRIMARY KEY, filename TEXT, hash TEXT);"
        "CREATE TABLE Line (id INTEGER PRIMARY KEY, sourcefile INTEGER, line TEXT, line_number INTEGER);"
        "CREATE TABLE Mutant (id INTEGER PRIMARY KEY, line INTEGER, idx INTEGER, tested_against_hash TEXT, status TEXT);"
        "INSERT INTO SourceFile VALUES (1, 'src/app.py', 'hash');"
        "INSERT INTO Line VALUES (1, 1, 'first', 0), (2, 1, 'before', 8), "
        "(3, 1, 'start', 9), (4, 1, 'end', 10), (5, 1, 'after', 11);"
        "INSERT INTO Mutant VALUES (1, 1, 0, 'tests', 'ok_killed'), "
        "(2, 2, 0, 'tests', 'ok_killed'), (3, 3, 0, 'tests', 'ok_killed'), "
        "(4, 4, 0, 'tests', 'ok_killed'), (5, 5, 0, 'tests', 'ok_killed');"
    )
    connection.commit()
    connection.close()

    ids, error = _collect_range_results(
        str(tmp_path), [{"file": "src/app.py", "start": start, "end": end}], "2.5.1", 0
    )

    assert error is None
    assert ids == {"killed": expected, "survived": [], "timeout": [], "suspicious": [], "untested": [], "skipped": []}


def test_mapped_tests_combines_filename_and_direct_imports(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/widget.py").write_text("")
    (tmp_path / "tests/test_widget.py").write_text("from fettle.widget import run\n")
    (tmp_path / "tests/test_integration.py").write_text("from fettle import widget\n")
    (tmp_path / "tests/test_adversary.py").write_text("import fettle.widget\n")

    assert _mapped_tests(
        str(tmp_path), ["fettle/widget.py"],
        {"fettle/widget.py": ["tests/test_widget.py", "tests/test_integration.py"]},
    ) == {
        "fettle/widget.py": ["tests/test_widget.py", "tests/test_adversary.py", "tests/test_integration.py"]
    }


@pytest.mark.parametrize("flat_owner", [True, False])
def test_mapped_tests_prioritizes_nested_owner_without_dropping_importers(tmp_path, flat_owner):
    (tmp_path / "fettle/uat").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    source = "fettle/uat/widget.py"
    (tmp_path / source).write_text("")
    (tmp_path / "tests/test_uat_widget.py").write_text("from fettle.uat.widget import run\n")
    (tmp_path / "tests/test_adversary.py").write_text("import fettle.uat.widget\n")
    if flat_owner:
        (tmp_path / "tests/test_widget.py").write_text("")
    expected = (["tests/test_widget.py", "tests/test_adversary.py", "tests/test_uat_widget.py"]
                if flat_owner else ["tests/test_uat_widget.py", "tests/test_adversary.py"])
    assert _mapped_tests(str(tmp_path), [source]) == {source: expected}


def test_mapped_tests_leaves_unmapped_modules_visible(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/orphan.py").write_text("")
    (tmp_path / "script.py").write_text("")

    assert _mapped_tests(str(tmp_path), ["fettle/orphan.py", "script.py"]) == {
        "fettle/orphan.py": [], "script.py": []}


@pytest.mark.parametrize("stem", ["__init__", "__main__"])
def test_mapped_tests_entry_points_require_import_or_explicit_mapping(tmp_path, stem):
    (tmp_path / "fettle/uat").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    source = f"fettle/uat/{stem}.py"
    (tmp_path / source).write_text("")
    (tmp_path / f"tests/test_{stem}.py").write_text("")
    (tmp_path / "tests/test_uat.py").write_text("")
    assert _mapped_tests(str(tmp_path), [source]) == {source: []}


def test_mapped_tests_uses_supplied_project_mapping(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/shared.py").write_text("")
    (tmp_path / "tests/test_behavior.py").write_text("")

    assert _mapped_tests(
        str(tmp_path), ["src/shared.py"],
        {"src/shared.py": ["tests/test_behavior.py"]},
    ) == {"src/shared.py": ["tests/test_behavior.py"]}


def test_repository_owner_mappings_reject_cross_module_import_regressions():
    from fettle.config import load_config

    root = Path(__file__).resolve().parents[1]
    mappings = load_config(str(root))["mutation"]["test_mappings"]

    assert _mapped_tests(str(root), ["fettle/mutation_test.py"], mappings) == {
        "fettle/mutation_test.py": [
            "tests/test_mutation_test.py",
            "tests/test_mutation_capacity.py",
                "tests/test_mutation_corpus.py",
                "tests/test_mutation_manifests.py",
                "tests/test_real_history_replay.py",
            ],
    }
    assert _mapped_tests(str(root), ["fettle/staged_preflight.py"], mappings) == {
        "fettle/staged_preflight.py": [
            "tests/test_staged_preflight.py",
            "tests/test_mutation_capacity.py",
            "tests/test_staged_preflight_accounting.py",
        ],
    }


def test_every_production_module_has_targeted_tests():
    files = _get_all_py_files(".", ["fettle/"])
    mappings = {
        "fettle/__main__.py": ["tests/test_cli.py"],
        "fettle/agents/claude_code.py": ["tests/test_agents.py"],
        "fettle/agents/codex.py": ["tests/test_agents.py"],
        "fettle/agents/gemini.py": ["tests/test_agents.py"],
        "fettle/agents/opencode.py": ["tests/test_agents.py"],
        "fettle/agents/tools.py": ["tests/test_agents.py", "tests/test_trust_remediation_tr1.py"],
        "fettle/edit_journal.py": ["tests/test_installed_hooks_e2e.py"],
        "fettle/hook_cli.py": ["tests/test_bootstrap_gate.py"],
        "fettle/runners/_subprocess.py": ["tests/test_runners.py"],
        "fettle/test_evidence.py": [
            "tests/test_trust_remediation_tr3.py", "tests/test_verify_gate.py",
        ],
        "fettle/uat/__init__.py": ["tests/test_uat_surfaces.py"],
    }

    assert [file for file, tests in _mapped_tests(".", files, mappings).items() if not tests] == []


def test_engine_collects_all_states_and_exit_evidence():
    outputs = ["1 2", "3", "4", "5", "6", "7"]
    calls = [_proc(out="mutmut version 2.5.1\n"), _proc(14), _proc(), *[_proc(out=item) for item in outputs]]
    with (
        patch("fettle.mutation_test._run", side_effect=calls) as run,
        patch("fettle.mutation_test._collect_mutant_records", return_value=(
            [{"fingerprint": "survivor", "state": "survived"}], None,
        )),
        patch("fettle.mutation_test.time.monotonic", side_effect=[10.0, 12.5]),
    ):
        result = _run_mutmut(".", ["src/app.py"], ["tests/test_app.py"], 600)
    assert result["status"] == "completed"
    assert [result[state] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")] == [2, 1, 1, 1, 1, 1]
    assert result["run_exit_code"] == 14
    assert result["survivors"] == ["survivor"]
    assert result["duration_ms"] == 2500
    assert result["test_runner"] == "python -m pytest -x --assert=plain {mapped_tests}"
    assert result["tests_run"] == ["tests/test_app.py"]
    assert result["line_ranges"] == []
    assert run.call_args_list[1].args[0][0:2] == ["mutmut", "run"]


def test_engine_rejects_overlapping_outcome_ids():
    calls = [
        _proc(out="mutmut version 2.5.1\n"), _proc(), _proc(),
        _proc(out="1"), _proc(out="1"), *[_proc() for _ in range(4)],
    ]

    with patch("fettle.mutation_test._run", side_effect=calls):
        result = _run_mutmut(".", ["src/app.py"], ["tests/test_app.py"], 600)

    assert result["status"] == "unknown"
    assert "overlapping" in result["message"]


def test_engine_rejects_empty_tests_without_running_mutmut():
    with patch("fettle.mutation_test._run") as run:
        result = _run_mutmut(".", ["src/app.py"], [], 600)

    assert result["status"] == "unknown"
    run.assert_not_called()


def test_preflight_generates_and_canonicalizes_without_project_test_runner():
    ids = {
        "killed": [], "survived": ["1", "2"], "timeout": [],
        "suspicious": [], "untested": [], "skipped": [],
    }
    records = [
        {"engine_id": "1", "fingerprint": "a" * 64},
        {"engine_id": "2", "fingerprint": "b" * 64},
    ]
    with (
        patch("fettle.mutation_test._run", side_effect=[
            _proc(out="mutmut version 2.5.1\n"), _proc(2),
        ]) as run,
        patch("fettle.mutation_test._collect_results", return_value=(ids, None)),
        patch("fettle.mutation_test._collect_mutant_records", return_value=(records, None)),
        patch("fettle.mutation_test._reset_generated_mutants", return_value=None) as reset,
    ):
        result = _preflight_mutmut(
            ".", ["src/app.py"], ["tests/test_app.py"],
            {"src/app.py": ["tests/test_app.py"]}, 600,
        )

    assert result == {
        "status": "completed", "passed": True, "engine_version": "2.5.1",
        "generated": 2, "canonicalized": 2, "collisions": 0,
        "files": ["src/app.py"], "fingerprints": ["a" * 64, "b" * 64],
        "corpus": records,
    }
    command = run.call_args_list[1].args[0]
    assert command[:2] == ["mutmut", "run"]
    assert command[command.index("--runner") + 1] == "python -c pass"
    assert "pytest" not in command
    reset.assert_called_once_with(".", records)


def test_preflight_partition_uses_patch_and_range_results(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("x = 1\ny = 2\n")
    ranges = [{"file": "src/app.py", "start": 1, "end": 2}]
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ids["survived"] = ["1"]
    records = [{"engine_id": "1", "fingerprint": "a" * 64}]
    with (
        patch("fettle.mutation_test._run", side_effect=[_proc(out="mutmut version 2.5.1\n"), _proc(2)]) as run,
        patch("fettle.mutation_test._collect_range_results", return_value=(ids, None)) as collect,
        patch("fettle.mutation_test._collect_mutant_records", return_value=(records, None)),
        patch("fettle.mutation_test._reset_generated_mutants", return_value=None),
    ):
        result = _preflight_mutmut(
            str(tmp_path), ["src/app.py"], ["tests/test_app.py"],
            {"src/app.py": ["tests/test_app.py"]}, 600, ranges,
        )

    assert result["line_ranges"] == ranges
    assert "--use-patch-file" in run.call_args_list[1].args[0]
    collect.assert_called_once_with(str(tmp_path), ranges, "2.5.1", 2)


def test_preflight_reset_marks_exact_generated_mutants_untested(tmp_path):
    cache = tmp_path / ".mutmut-cache"
    connection = sqlite3.connect(cache)
    connection.executescript(
        "CREATE TABLE SourceFile (id INTEGER PRIMARY KEY, filename TEXT NOT NULL);"
        "CREATE TABLE Line (id INTEGER PRIMARY KEY, sourcefile INTEGER NOT NULL);"
        "CREATE TABLE Mutant (id INTEGER PRIMARY KEY, line INTEGER NOT NULL, "
        "tested_against_hash TEXT NOT NULL, status TEXT NOT NULL);"
        "CREATE TABLE MiscData (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
        "INSERT INTO MiscData VALUES ('baseline_time_elapsed', '0.01');"
        "INSERT INTO MiscData VALUES ('hash_of_tests', 'test-hash');"
        "INSERT INTO MiscData VALUES ('version', '4');"
        "INSERT INTO SourceFile VALUES (1, 'src/a.py');"
        "INSERT INTO Line VALUES (1, 1);"
        "INSERT INTO Mutant VALUES (1, 1, 'test-hash', 'bad_survived');"
        "INSERT INTO Mutant VALUES (2, 1, 'test-hash', 'bad_survived');"
    )
    connection.commit()
    connection.close()

    error = _reset_generated_mutants(str(tmp_path), [{
        "engine_id": "2", "file": "src/a.py",
    }])

    connection = sqlite3.connect(cache)
    rows = connection.execute("SELECT id, status, tested_against_hash FROM Mutant ORDER BY id").fetchall()
    metadata = connection.execute("SELECT key, value FROM MiscData ORDER BY key").fetchall()
    connection.close()
    assert error is None
    assert rows == [(1, "bad_survived", "test-hash"), (2, "untested", "test-hash")]
    assert metadata == [("version", "4")]


@pytest.mark.parametrize(
    "records",
    [
        [{"engine_id": "2", "file": "src/missing.py"}],
        [{"engine_id": "3", "file": "src/a.py"}],
        [{"engine_id": "2", "file": "src/a.py"}, {"engine_id": "2", "file": "src/a.py"}],
    ],
)
def test_preflight_reset_fails_closed_for_mismatched_cache(tmp_path, records):
    cache = tmp_path / ".mutmut-cache"
    connection = sqlite3.connect(cache)
    connection.executescript(
        "CREATE TABLE SourceFile (id INTEGER PRIMARY KEY, filename TEXT NOT NULL);"
        "CREATE TABLE Line (id INTEGER PRIMARY KEY, sourcefile INTEGER NOT NULL);"
        "CREATE TABLE Mutant (id INTEGER PRIMARY KEY, line INTEGER NOT NULL, "
        "tested_against_hash TEXT NOT NULL, status TEXT NOT NULL);"
        "CREATE TABLE MiscData (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
        "INSERT INTO MiscData VALUES ('baseline_time_elapsed', '0.01');"
        "INSERT INTO MiscData VALUES ('hash_of_tests', 'test-hash');"
        "INSERT INTO SourceFile VALUES (1, 'src/a.py');"
        "INSERT INTO Line VALUES (1, 1);"
        "INSERT INTO Mutant VALUES (2, 1, 'test-hash', 'bad_survived');"
    )
    connection.commit()
    connection.close()

    error = _reset_generated_mutants(str(tmp_path), records)

    assert error is not None
    assert error["status"] == "tool_error"
    connection = sqlite3.connect(cache)
    assert connection.execute("SELECT status FROM Mutant WHERE id = 2").fetchone() == ("bad_survived",)
    connection.close()


def test_preflight_shard_runs_modules_independently_and_preserves_local_ids(tmp_path):
    from fettle.mutation_test import _preflight_shard_modules

    ranges = [
        {"file": "src/a.py", "start": 1, "end": 1},
        {"file": "src/b.py", "start": 1, "end": 1},
    ]
    mapping = {
        "src/a.py": ["tests/test_a.py"],
        "src/b.py": ["tests/test_b.py"],
    }
    results = [
        {
            "status": "completed", "passed": True, "engine_version": "2.5.1",
            "generated": 1, "canonicalized": 1, "collisions": 0,
            "files": [file], "line_ranges": [ranges[index]],
            "fingerprints": [fingerprint * 64],
            "corpus": [{
                "fingerprint": fingerprint * 64, "engine_id": "1", "file": file,
                "locator": {"file": file, "engine_id": "1"},
            }],
        }
        for index, (file, fingerprint) in enumerate((("src/a.py", "a"), ("src/b.py", "b")))
    ]

    with patch("fettle.mutation_test._preflight_mutmut", side_effect=results) as preflight:
        result = _preflight_shard_modules(str(tmp_path), mapping, ranges, 600)

    assert result["status"] == "completed"
    assert [record["locator"] for record in result["corpus"]] == [
        {"file": "src/a.py", "engine_id": "1"},
        {"file": "src/b.py", "engine_id": "1"},
    ]
    assert preflight.call_count == 2


def test_preflight_aggregate_requires_exact_coverage_and_unique_fingerprints(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("x = 1\ny = 2\n")
    base = {
        "status": "completed", "passed": True, "engine_version": "2.5.1",
        "shard_count": 2, "generated": 1, "canonicalized": 1,
    }
    reports = [
        {**base, "shard_index": 0, "manifest_digest": "c" * 64, "line_ranges": [{"file": "src/app.py", "start": 1, "end": 1}], "fingerprints": ["a" * 64], "corpus": [{"fingerprint": "a" * 64, "locator": {"file": "src/app.py", "engine_id": "1"}}]},
        {**base, "shard_index": 1, "manifest_digest": "d" * 64, "line_ranges": [{"file": "src/app.py", "start": 2, "end": 2}], "fingerprints": ["b" * 64], "corpus": [{"fingerprint": "b" * 64, "locator": {"file": "src/app.py", "engine_id": "2"}}]},
    ]

    with patch("fettle.mutation_test._revision", return_value="a" * 40):
        result = aggregate_preflight_shards(str(tmp_path), reports, ["src/"], [], 2)
    assert result["status"] == "completed"
    assert result["revision"] == "a" * 40
    assert result["generated"] == result["canonicalized"] == 2
    assert len(result["corpus"]) == 2
    assert len(result["corpus_digest"]) == 64

    reports[1]["fingerprints"] = ["a" * 64]
    assert aggregate_preflight_shards(str(tmp_path), reports, ["src/"], [], 2)["status"] == "unknown"

    reports[1]["fingerprints"] = ["b" * 64]
    reports[1]["line_ranges"] = [{"file": "src/app.py", "start": 1, "end": 1}]
    result = aggregate_preflight_shards(str(tmp_path), reports, ["src/"], [], 2)
    assert result["status"] == "unknown"
    assert "exactly cover" in result["message"]


def _checkpoint(calibration_id="calibration-1", outcomes=None, attempts=None, **identity_changes):
    identity = {
        "revision": "a" * 40,
        "preflight_digest": "b" * 64,
        "manifest_digest": "c" * 64,
        "corpus_digest": "d" * 64,
        "environment_digest": "e" * 64,
        **identity_changes,
    }
    return {
        "schema_version": "1",
        "calibration_id": calibration_id,
        "identity": identity,
        "outcomes": outcomes or {},
        "attempts": attempts or [],
    }


def test_checkpoint_merge_is_idempotent_and_pending_selects_only_unfinished():
    first = _checkpoint(
        outcomes={"a" * 64: {"state": "killed", "duration_ms": 10}},
        attempts=[{"fingerprint": "a" * 64, "status": "completed"}],
    )
    second = _checkpoint(
        outcomes={"b" * 64: {"state": "survived", "duration_ms": 20}},
        attempts=[{"fingerprint": "b" * 64, "status": "completed"}],
    )

    merged = merge_mutation_checkpoints([first, second, first], {"a" * 64, "b" * 64, "c" * 64})
    corpus = [
        {"fingerprint": fingerprint, "locator": {"file": "src/a.py", "engine_id": str(index)}}
        for index, fingerprint in enumerate(("a" * 64, "b" * 64, "c" * 64), start=1)
    ]

    assert merged["status"] == "incomplete"
    assert merged["pending"] == 1
    assert [record["fingerprint"] for record in pending_mutation_records(corpus, merged)] == ["c" * 64]
    assert len(merged["attempts"]) == 2


def test_checkpoint_merge_preserves_execution_error_after_later_terminal_outcome():
    fingerprint = "a" * 64
    failed = _checkpoint(attempts=[{
        "fingerprint": fingerprint, "status": "execution_error",
        "message": "runner exited", "stdout": "partial", "stderr": "",
    }])
    completed = _checkpoint(
        outcomes={fingerprint: {"state": "killed", "duration_ms": 1}},
        attempts=[{"fingerprint": fingerprint, "status": "completed"}],
    )

    merged = merge_mutation_checkpoints([failed, completed], {fingerprint})

    assert merged["status"] == "completed"
    assert merged["pending"] == 0
    assert merged["outcomes"] == {fingerprint: {"state": "killed", "duration_ms": 1}}
    assert [attempt["status"] for attempt in merged["attempts"]] == [
        "execution_error", "completed",
    ]


@pytest.mark.parametrize(
    "checkpoints,message",
    [
        ([_checkpoint(), _checkpoint(calibration_id="calibration-2")], "calibration"),
        ([_checkpoint(), _checkpoint(revision="f" * 40)], "identity"),
        ([_checkpoint(outcomes={"f" * 64: {"state": "killed", "duration_ms": 1}})], "corpus"),
        ([_checkpoint(outcomes={"a" * 64: {"state": "killed", "duration_ms": 1}}),
          _checkpoint(outcomes={"a" * 64: {"state": "survived", "duration_ms": 1}})], "conflicting"),
    ],
)
def test_checkpoint_merge_rejects_cross_calibration_drift_extra_and_conflict(checkpoints, message):
    with pytest.raises(ValueError, match=message):
        merge_mutation_checkpoints(checkpoints, {"a" * 64})


def test_execution_error_attempt_leaves_mutant_pending_and_unscored():
    checkpoint = _checkpoint(attempts=[{
        "fingerprint": "a" * 64, "status": "execution_error", "message": "runner exited",
    }])

    merged = merge_mutation_checkpoints([checkpoint], {"a" * 64})

    assert merged["pending"] == 1
    assert merged["outcomes"] == {}


def test_skipped_checkpoint_outcome_remains_pending_and_unscored():
    checkpoint = _checkpoint(
        outcomes={"a" * 64: {"state": "skipped", "duration_ms": 1}},
        attempts=[{
            "fingerprint": "a" * 64, "status": "completed",
            "state": "skipped", "duration_ms": 1,
        }],
    )

    with pytest.raises(ValueError, match="outcome is malformed"):
        merge_mutation_checkpoints([checkpoint], {"a" * 64})


def test_pending_execution_uses_verified_current_id_and_does_not_rerun_terminal(tmp_path):
    corpus = [
        {
            "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
            "locator": {"file": "src/a.py", "engine_id": "1"},
        },
        {
            "fingerprint": "b" * 64, "file": "src/a.py", "state": "killed",
            "locator": {"file": "src/a.py", "engine_id": "2"},
        },
    ]
    checkpoint = _checkpoint(outcomes={"a" * 64: {"state": "killed", "duration_ms": 5}})
    regenerated = {
        "status": "completed", "corpus": [
            {**corpus[0], "engine_id": "41", "locator": {"file": "src/a.py", "engine_id": "41"}},
            {**corpus[1], "engine_id": "42", "locator": {"file": "src/a.py", "engine_id": "42"}},
        ],
    }
    observed = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    observed["survived"] = ["42"]

    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch("fettle.mutation_test._run", return_value=_proc(2)) as run,
        patch("fettle.mutation_test._collect_range_results", return_value=(observed, None)),
        patch("fettle.mutation_test.time.monotonic", return_value=1.0),
    ):
        result = execute_pending_mutations(
            str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
            [{"file": "src/a.py", "start": 1, "end": 2}], checkpoint, 60,
        )

    assert result["status"] == "completed"
    assert result["outcomes"]["a" * 64]["state"] == "killed"
    assert result["outcomes"]["b" * 64]["state"] == "survived"
    assert run.call_args.args[0] == [
        "mutmut", "run", "42", "--paths-to-mutate=src/a.py",
        "--test-time-base", "60", "--runner",
        "python -m pytest -x --assert=plain tests/test_a.py",
    ]


def test_pending_execution_rejects_conflicting_regenerated_locator(tmp_path):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    regenerated = {
        "status": "completed", "corpus": [{
            **corpus[0], "locator": {"file": "src/other.py", "engine_id": "42"},
        }],
    }

    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch("fettle.mutation_test._run") as run,
    ):
        with pytest.raises(ValueError, match="regenerated mutation locator differs"):
            execute_pending_mutations(
                str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
                [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(), 60,
            )

    run.assert_not_called()


@pytest.mark.parametrize("engine_id", ["", "0", "-1", "abc", "١"])
def test_pending_execution_rejects_invalid_regenerated_engine_id(tmp_path, engine_id):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    regenerated = {
        "status": "completed", "corpus": [{
            **corpus[0], "locator": {"file": "src/a.py", "engine_id": engine_id},
        }],
    }

    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch("fettle.mutation_test._run") as run,
    ):
        with pytest.raises(ValueError, match="regenerated mutation engine ID is invalid"):
            execute_pending_mutations(
                str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
                [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(), 60,
            )

    run.assert_not_called()


def test_pending_execution_process_failure_is_retryable_and_stops_before_next(tmp_path):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    regenerated = {"status": "completed", "corpus": corpus}
    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch("fettle.mutation_test._run", side_effect=OSError("runner unavailable")),
        patch("fettle.mutation_test.time.monotonic", return_value=1.0),
    ):
        result = execute_pending_mutations(
            str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
            [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(), 60,
        )

    assert result["status"] == "incomplete"
    assert result["incomplete_reason"] == "execution_error"
    assert result["pending"] == 1
    assert result["attempts"][-1]["status"] == "execution_error"
    assert result["outcomes"] == {}


def test_pending_execution_regeneration_deadline_is_explicitly_classified(tmp_path):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value={
            "status": "tool_error", "deadline_exhausted": True,
        }),
        patch("fettle.mutation_test.time.monotonic", return_value=1.0),
    ):
        result = execute_pending_mutations(
            str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
            [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(), 60,
        )

    assert result["status"] == "incomplete"
    assert result["incomplete_reason"] == "deadline_exhausted"
    assert result["attempts"] == []


def test_pending_execution_deadline_before_next_mutant_is_explicitly_classified(tmp_path):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    regenerated = {"status": "completed", "corpus": corpus}
    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch("fettle.mutation_test._run") as run,
        patch("fettle.mutation_test.time.monotonic", side_effect=[1.0, 1.0, 62.0]),
    ):
        result = execute_pending_mutations(
            str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
            [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(), 60,
        )

    assert result["status"] == "incomplete"
    assert result["incomplete_reason"] == "deadline_exhausted"
    run.assert_not_called()


def test_pending_execution_skipped_result_is_retryable_and_unscored(tmp_path):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    regenerated = {"status": "completed", "corpus": corpus}
    observed = {state: [] for state in (
        "killed", "survived", "timeout", "suspicious", "untested", "skipped",
    )}
    observed["skipped"] = ["1"]
    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch("fettle.mutation_test._run", return_value=_proc(0)),
        patch("fettle.mutation_test._collect_range_results", return_value=(observed, None)),
        patch("fettle.mutation_test.time.monotonic", return_value=1.0),
    ):
        result = execute_pending_mutations(
            str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
            [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(), 60,
        )

    assert result["status"] == "incomplete"
    assert result["incomplete_reason"] == "execution_error"
    assert result["pending"] == 1
    assert result["outcomes"] == {}
    assert result["attempts"][-1]["status"] == "execution_error"
    assert "skipped a required" in result["attempts"][-1]["message"]


def test_pending_execution_fatal_exit_retains_bounded_diagnostics_without_an_outcome(tmp_path):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    regenerated = {"status": "completed", "corpus": corpus}
    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch(
            "fettle.mutation_test._run",
            return_value=_proc(
                1, "x" * 2001,
                f"{tmp_path}/src/a.py token=synthetic-secret-value fatal stderr",
            ),
        ),
        patch("fettle.mutation_test.time.monotonic", return_value=1.0),
    ):
        result = execute_pending_mutations(
            str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
            [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(), 60,
        )

    assert result["status"] == "incomplete"
    assert result["incomplete_reason"] == "execution_error"
    assert result["pending"] == 1
    assert result["outcomes"] == {}
    assert result["attempts"][-1] == {
        "fingerprint": "a" * 64,
        "status": "execution_error",
        "message": "mutmut exited with 1",
        "stdout": "x" * 2000,
        "stderr": "<repo>/src/a.py ***REDACTED*** fatal stderr",
    }


@pytest.mark.parametrize("timeout_seconds", [4, 7, 10, 61, 80, 125, 159, 198])
def test_pending_execution_deadline_exhaustion_leaves_mutant_pending_without_tool_error(
    tmp_path, timeout_seconds,
):
    corpus = [{
        "fingerprint": "a" * 64, "file": "src/a.py", "state": "killed",
        "locator": {"file": "src/a.py", "engine_id": "1"},
    }]
    regenerated = {"status": "completed", "corpus": corpus}
    timeout = subprocess.TimeoutExpired(
        ["mutmut", "run", "1"], timeout_seconds,
        output="partial stdout", stderr="partial stderr",
    )
    checkpoint_path = tmp_path / "checkpoint.json"
    with (
        patch("fettle.mutation_test._preflight_mutmut", return_value=regenerated),
        patch("fettle.mutation_test._run", side_effect=timeout) as run,
        patch("fettle.mutation_test.time.monotonic", return_value=1.0),
    ):
        result = execute_pending_mutations(
            str(tmp_path), corpus, {"src/a.py": ["tests/test_a.py"]},
            [{"file": "src/a.py", "start": 1, "end": 1}], _checkpoint(),
            timeout_seconds, checkpoint_path,
        )

    assert result["status"] == "incomplete"
    assert result["incomplete_reason"] == "deadline_exhausted"
    assert result["pending"] == 1
    assert result["outcomes"] == {}
    assert result["attempts"] == []
    assert json.loads(checkpoint_path.read_text()) == result
    assert run.call_args.args[2] == timeout_seconds


@pytest.mark.parametrize(
    "diagnostic",
    [
        "x" * 2001,
        "/home/runner/work/repo/test.py:1",
        "/.ssh/id_rsa",
        "'/Users/Jane Doe/private/test.py:1'",
        "C:\\runner\\repo\\test.py:1",
        "'C:\\Users\\Jane Doe\\private\\test.py:1'",
        "\\\\server\\share\\private\\test.py:1",
        "file:///home/runner/private/test.py:1",
        "token=synthetic-secret-value",
    ],
)
def test_checkpoint_merge_rejects_unsafe_execution_diagnostics(diagnostic):
    checkpoint = _checkpoint(attempts=[{
        "fingerprint": "a" * 64, "status": "execution_error", "message": "runner exited",
        "stderr": diagnostic,
    }])

    with pytest.raises(ValueError, match="diagnostic is unsafe"):
        merge_mutation_checkpoints([checkpoint], {"a" * 64})


@pytest.mark.parametrize(
    "diagnostic",
    [
        "bounded stderr",
        "AssertionError: expected killed / survived",
        "ratio = killed / total",
        "retry 1 / 3 failed",
        "./tests/test_a.py and ../fixture.py",
        "https://example.invalid/diagnostic",
    ],
)
def test_checkpoint_merge_preserves_safe_bounded_execution_diagnostics(diagnostic):
    checkpoint = _checkpoint(attempts=[{
        "fingerprint": "a" * 64, "status": "execution_error", "message": "runner exited",
        "stdout": "bounded stdout", "stderr": diagnostic,
    }])

    merged = merge_mutation_checkpoints([checkpoint], {"a" * 64})

    assert merged["attempts"] == checkpoint["attempts"]


def test_checkpoint_report_requires_complete_corpus_and_preserves_public_schema():
    corpus = [
        {
            "fingerprint": "a" * 64, "file": "src/a.py", "engine_id": "1",
            "state": "killed", "line": 1, "operator": "Compare", "before": "a",
            "after": "b", "mapped_tests": ["tests/test_a.py"],
            "source_context_digest": "1" * 64, "rerun_command": "mutmut run 1",
            "locator": {"file": "src/a.py", "engine_id": "1"},
        },
        {
            "fingerprint": "b" * 64, "file": "src/a.py", "engine_id": "2",
            "state": "killed", "line": 2, "operator": "Compare", "before": "c",
            "after": "d", "mapped_tests": ["tests/test_a.py"],
            "source_context_digest": "2" * 64, "rerun_command": "mutmut run 2",
            "locator": {"file": "src/a.py", "engine_id": "2"},
        },
    ]
    incomplete = merge_mutation_checkpoints([
        _checkpoint(outcomes={"a" * 64: {"state": "killed", "duration_ms": 5}}),
    ], {"a" * 64, "b" * 64})
    with pytest.raises(ValueError, match="incomplete"):
        report_from_mutation_checkpoint(corpus, incomplete)

    complete = merge_mutation_checkpoints([
        _checkpoint(outcomes={
            "a" * 64: {"state": "killed", "duration_ms": 5},
            "b" * 64: {"state": "timeout", "duration_ms": 10},
        }),
    ], {"a" * 64, "b" * 64})
    report = report_from_mutation_checkpoint(corpus, complete)

    assert report["killed"] == 1 and report["timeout"] == 1
    assert [record["fingerprint"] for record in report["non_killed"]] == ["b" * 64]






@pytest.mark.parametrize(
    "recorded,actual",
    [
        (["tests/test_a.py", "tests/test_a.py"], ["tests/test_a.py"]),
        (["tests/test_a.py"], ["tests/test_a.py", "tests/test_a.py"]),
        (["tests/test_a.py"], ["tests/test_b.py"]),
    ],
)
def test_capacity_mapping_membership_rejects_duplicates_and_substitution(recorded, actual):
    from fettle.mutation_test import _validated_mapped_test_order

    with pytest.raises(ValueError, match="mapping"):
        _validated_mapped_test_order(recorded, actual)


def _capacity_recovery_fixture():
    source_sha = "65e63d953b45d3672c24df74d0a1364b83a0157b"
    corpus = {
        "kind": "capacity_validation_corpus",
        "revision": source_sha,
        "corpus_digest": "bec653555a4bdbd32159699f3c0bd3826403b326a287a5bf0cc97b157dee6ccf",
        "authorization_id": "AH-PREP-CONTAINMENT-20261019-C",
        "shard_count": 256,
        "manifest_digests": [f"{index:064x}" for index in range(256)],
        "fingerprints": [f"{index:064x}" for index in range(52609)],
        "corpus": [],
    }
    plan = {
        "kind": "capacity_validation_plan",
        "revision": source_sha,
        "authorization_id": "AH-PREP-CONTAINMENT-20261019-C",
        "preflight_corpus_digest": corpus["corpus_digest"],
        "manifest_digests": corpus["manifest_digests"],
        "units": [{"unit_index": index} for index in range(12)],
        "digest": "d" * 64,
    }
    artifacts = [{"artifacts": [{
        "name": f"capacity-validation-enumeration-39263581356-{index}",
        "digest": f"sha256:{index + 1000:064x}",
        "expired": False,
        "workflow_run": {"id": 39263581356, "head_sha": source_sha},
    } for index in range(256)]}]
    jobs = [{"jobs": [{
        "id": index + 1,
        "name": f"capacity-enumerate-18 ({index}) / capacity validation (enumerate {index})",
        "run_id": 39263581356,
        "run_attempt": 1,
        "status": "completed",
        "conclusion": "success",
    } for index in range(256)]}]
    accounting = {
        "billing_authority": False,
        "historical_operational_floor_minutes": {
            "workers": 475.89, "support": 10.27, "cancellation_uncertainty": 56.88,
        },
        "observed_operational_minutes": {
            "workers": 475.89, "support": 10.27, "cancellation_uncertainty": 56.88,
        },
    }
    historical = {
        "gate_18": {
            "artifact_sha256": "6215c9dd61fe67deaacee09958177115782de2acaf4b80dbd02b0c4928b616ca",
            "collection_sha256": "08092c3d8d3e293a769741ad69026736aefcb6c1582cbf0dc7ce932fee2d9b96",
            "jobs_sha256": "81696980bb48b8493928507db0260338b133bf902348dede279934061726c3a4",
            "observed_nonterminal_job_id": 118127166658,
            "observed_nonterminal_shard": 249,
            "observed_status": "in_progress",
            "observed_conclusion": None,
            "disposition": "failed_closed_non_pass",
        },
        "monitor": {
            "artifact_sha256": "cefe007d9ff958e4c7c504176544f439e8fb03d63d85b62b5b87391c5ae0f8f4",
            "final_decision_sha256": "be85db0399088309da689f8196dad1efd7efe8aacb775c64993ed66996c19a3a",
            "action": "stop_and_reconcile",
            "terminal_evidence": "unavailable",
            "next_permitted_action": "stop_and_reconcile",
        },
    }
    artifacts[0]["artifacts"].extend([
        {
            "name": "capacity-preparation-admission-39263581356-18",
            "digest": f"sha256:{historical['gate_18']['artifact_sha256']}",
            "expired": False,
            "workflow_run": {"id": 39263581356, "head_sha": source_sha},
        },
        {
            "name": "capacity-preparation-monitor-39263581356",
            "digest": f"sha256:{historical['monitor']['artifact_sha256']}",
            "expired": False,
            "workflow_run": {"id": 39263581356, "head_sha": source_sha},
        },
    ])
    return corpus, plan, artifacts, jobs, accounting, historical


def test_capacity_recovery_lineage_preserves_failed_source_and_separate_controller():
    corpus, plan, artifacts, jobs, accounting, historical = _capacity_recovery_fixture()
    controller = "b" * 40
    experiment = "capval-corpus-recovery-20261020-a"

    lineage = build_capacity_recovery_lineage(
        corpus, plan, artifacts, jobs, accounting, historical, controller_sha=controller,
        source_executor_sha256="e" * 64,
        recovery_experiment_id=experiment, plan_file_sha256="f" * 64,
        continuation_run_id="39391306615",
    )

    assert validate_capacity_recovery_lineage(
        lineage, corpus, plan, controller_sha=controller,
        recovery_experiment_id=experiment, plan_file_sha256="f" * 64,
    ) == lineage
    assert lineage["source"]["historical_disposition"] == "failed_closed_non_pass"
    assert lineage["source"]["historical_evidence"] == historical
    assert lineage["source"]["authorization_id"] == "AH-PREP-CONTAINMENT-20261019-C"
    assert lineage["recovery"]["authorization_id"] == "AH-CORPUS-RECOVERY-20261020-A"
    assert lineage["recovery"]["continuation"]["failed_admitted_run_id"] == "39391306615"
    assert lineage["source"]["candidate_sha"] != lineage["recovery"]["controller_sha"]
    assert lineage["source"]["executor_module_sha256"] == "e" * 64
    assert lineage["source"]["operational_floor_minutes"] == {
        "workers": 475.89,
        "support": 10.27,
        "cancellation_uncertainty": 56.88,
    }
    assert lineage["enumeration_repeated"] is False
    assert lineage["qualification_eligible"] is False


@pytest.mark.parametrize("defect", ["missing", "foreign", "substituted", "nonterminal"])
def test_capacity_recovery_lineage_rejects_artifact_and_worker_defects(defect):
    corpus, plan, artifacts, jobs, accounting, historical = _capacity_recovery_fixture()
    if defect == "missing":
        artifacts[0]["artifacts"].pop()
    elif defect == "foreign":
        artifacts[0]["artifacts"][0]["workflow_run"]["head_sha"] = "c" * 40
    elif defect == "substituted":
        artifacts[0]["artifacts"][1]["digest"] = artifacts[0]["artifacts"][0]["digest"]
    else:
        jobs[0]["jobs"][0]["status"] = "in_progress"
        jobs[0]["jobs"][0]["conclusion"] = None

    with pytest.raises(ValueError, match="capacity recovery"):
        build_capacity_recovery_lineage(
            corpus, plan, artifacts, jobs, accounting, historical, controller_sha="b" * 40,
            source_executor_sha256="e" * 64,
            recovery_experiment_id="capval-corpus-recovery-20261020-a",
            plan_file_sha256="f" * 64,
            continuation_run_id="39391306615",
        )


def test_capacity_recovery_lineage_rejects_rewritten_historical_non_pass():
    corpus, plan, artifacts, jobs, accounting, historical = _capacity_recovery_fixture()
    historical["gate_18"]["observed_status"] = "completed"

    with pytest.raises(ValueError, match="historical non-pass"):
        build_capacity_recovery_lineage(
            corpus, plan, artifacts, jobs, accounting, historical,
            controller_sha="b" * 40,
            source_executor_sha256="e" * 64,
            recovery_experiment_id="capval-corpus-recovery-20261020-a",
            plan_file_sha256="f" * 64,
            continuation_run_id="39391306615",
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("run_id", "999"),
        ("run_attempt", "2"),
        ("gate_id", 17),
        ("authorization_id", "AH-FOREIGN"),
        ("historical_evidence", {}),
        ("operational_floor_minutes", {"workers": 0, "support": 0, "cancellation_uncertainty": 0}),
        ("artifact_zip_sha256", []),
        ("worker_job_ids", []),
        ("executor_module_sha256", "f" * 63),
    ],
)
def test_capacity_recovery_lineage_consumer_rejects_recomputed_source_substitution(field, value):
    corpus, plan, artifacts, jobs, accounting, historical = _capacity_recovery_fixture()
    lineage = build_capacity_recovery_lineage(
        corpus, plan, artifacts, jobs, accounting, historical,
        controller_sha="b" * 40, source_executor_sha256="e" * 64,
        recovery_experiment_id="capval-corpus-recovery-20261020-a",
        plan_file_sha256="f" * 64,
        continuation_run_id="39391306615",
    )
    lineage["source"][field] = value
    lineage["digest"] = _canonical_digest({
        key: item for key, item in lineage.items() if key != "digest"
    })

    with pytest.raises(ValueError, match="stale or conflicting"):
        validate_capacity_recovery_lineage(
            lineage, corpus, plan, controller_sha="b" * 40,
            recovery_experiment_id="capval-corpus-recovery-20261020-a",
            plan_file_sha256="f" * 64,
        )


def test_capacity_enumeration_is_non_authoritative_and_rejects_canonical_input(tmp_path):
    source = tmp_path / "src/a.py"
    source.parent.mkdir()
    source.write_text("x = 1\n")
    canonical = {
        "status": "completed", "passed": True, "engine_version": "2.5.1",
        "shard_index": 0, "shard_count": 1, "generated": 1, "canonicalized": 1,
        "manifest_digest": "d" * 64,
        "fingerprints": ["a" * 64],
        "corpus": [{"fingerprint": "a" * 64, "file": "src/a.py", "line": 1}],
        "line_ranges": [{"file": "src/a.py", "start": 1, "end": 1}],
    }
    isolated = {
        **canonical, "kind": "capacity_validation_enumeration_shard",
        "status": "enumerated", "passed": False, "qualification_eligible": False,
        "billing_authority": False, "authoritative_predecessor": False,
        "authorization_id": "AH-PREP-CONTAINMENT-20261019-C",
    }

    with patch("fettle.mutation_test._revision", return_value="a" * 40):
        result = aggregate_capacity_validation_shards(
            str(tmp_path), [isolated], ["src/a.py"], [], 1,
        )
    rejected = aggregate_capacity_validation_shards(
        str(tmp_path), [canonical], ["src/a.py"], [], 1,
    )

    assert result["kind"] == "capacity_validation_corpus"
    assert result["status"] == "enumerated" and result["passed"] is False
    assert result["qualification_eligible"] is False
    assert rejected["status"] == "unknown" and rejected["passed"] is False

    stale = {**isolated, "authorization_id": "AH-CAPACITY-BOUNDED-20261016-A"}
    with patch("fettle.mutation_test._revision", return_value="a" * 40):
        rejected = aggregate_capacity_validation_shards(
            str(tmp_path), [stale], ["src/a.py"], [], 1,
            candidate_sha="a" * 40, experiment_id="capval-local",
        )
    assert rejected["status"] == "unknown" and "authorization" in rejected["message"].lower()

    missing = {key: value for key, value in isolated.items() if key != "authorization_id"}
    rejected = aggregate_capacity_validation_shards(
        str(tmp_path), [missing], ["src/a.py"], [], 1,
    )
    assert rejected["status"] == "unknown" and "authorization" in rejected["message"].lower()












def test_capacity_result_validation_rejects_partial_conflicting_and_authoritative_evidence():
    base = {
        "schema_version": "1", "kind": "capacity_validation_unit_result",
        "status": "completed", "passed": False, "qualification_eligible": False,
        "billing_authority": False, "authoritative_predecessor": False,
        "authorization_id": "AH-PREP-CONTAINMENT-20261019-C",
        "authorization_contract": __import__("fettle.staged_preflight", fromlist=["capacity_authorization_contract"]).capacity_authorization_contract("AH-PREP-CONTAINMENT-20261019-C", "a" * 40, "capval-local"),
        "experiment_id": "capval-local", "revision": "a" * 40,
        "plan_digest": "p" * 64, "unit_index": 0,
        "unit": {"fingerprints": ["f" * 64]},
        "environment_digest": "e" * 64,
        "outcomes": {"f" * 64: {"state": "killed", "duration_ms": 1}},
        "attempts": [], "pending": 0, "elapsed_ms": 1,
        "source_restoration": {"before_sha256": "s" * 64, "after_sha256": "s" * 64, "restored": True},
    }
    base["digest"] = _canonical_digest(base)

    validate_capacity_validation_results(
        [base], [0], revision="a" * 40, experiment_id="capval-local", plan_digest="p" * 64,
        authorization_id="AH-PREP-CONTAINMENT-20261019-C",
        authorization_contract=base["authorization_contract"],
    )
    for mutation in (
        {"status": "incomplete", "pending": 1},
        {"revision": "b" * 40},
        {"qualification_eligible": True},
        {"authorization_id": "AH-CAPACITY-BOUNDED-20261016-A"},
        {"authorization_contract": {
            **base["authorization_contract"], "candidate_sha": "b" * 40,
        }},
        {"digest": "0" * 64},
    ):
        report = {**base, **mutation}
        if "digest" not in mutation:
            report["digest"] = _canonical_digest({key: value for key, value in report.items() if key != "digest"})
        with pytest.raises(ValueError):
            validate_capacity_validation_results(
                [report], [0], revision="a" * 40,
                experiment_id="capval-local", plan_digest="p" * 64,
                authorization_id="AH-PREP-CONTAINMENT-20261019-C",
                authorization_contract=base["authorization_contract"],
            )


def test_recovery_result_validation_requires_exact_captured_runtime_environment():
    digest = "e" * 64
    envelope = {
        "engine": {"name": "mutmut", "version": "2.5.1"},
        "environment": {"python": "3.12.13", "platform": "Linux-x86_64"},
        "dependencies": [{"name": "example", "version": "1"}],
    }
    digest = _canonical_digest(envelope)
    evidence = {
        "schema_version": "1",
        "kind": "capacity_validation_runtime_environment",
        "captured_before_mutation": True,
        "envelope": envelope,
        "digest": digest,
    }
    assert validate_captured_runtime_environment(evidence, digest) == evidence

    for altered in (
        None,
        {**evidence, "digest": "0" * 64},
        {**evidence, "captured_before_mutation": False},
        {key: value for key, value in evidence.items() if key != "envelope"},
        {**evidence, "envelope": {**envelope, "environment": {
            "python": "3.12.13", "platform": "Darwin-arm64",
        }}},
    ):
        with pytest.raises(ValueError, match="runtime environment"):
            validate_captured_runtime_environment(altered, digest)

    base = {
        "schema_version": "1", "kind": "capacity_validation_unit_result",
        "status": "completed", "passed": False, "qualification_eligible": False,
        "billing_authority": False, "authoritative_predecessor": False,
        "authorization_id": "AH-PREP-CONTAINMENT-20261019-C",
        "authorization_contract": __import__("fettle.staged_preflight", fromlist=["capacity_authorization_contract"]).capacity_authorization_contract("AH-PREP-CONTAINMENT-20261019-C", "a" * 40, "capval-local"),
        "experiment_id": "capval-local", "revision": "a" * 40,
        "plan_digest": "p" * 64, "unit_index": 0,
        "unit": {"fingerprints": ["f" * 64], "mapped_tests": ["tests/test_a.py"]},
        "environment_digest": digest,
        "outcomes": {"f" * 64: {"state": "killed", "duration_ms": 1}},
        "attempts": [], "pending": 0, "elapsed_ms": 1,
        "source_restoration": {"before_sha256": "s" * 64, "after_sha256": "s" * 64, "restored": True},
    }
    base["digest"] = _canonical_digest(base)
    provenance = {
        "schema_version": "1", "kind": "capacity_validation_recovery_execution_provenance",
        "authorization_id": "AH-LINUX-MEASUREMENT-20261021-A",
        "lineage_digest": "l" * 64, "controller_sha": "c" * 40,
        "source_candidate_sha": "a" * 40, "executor_module": "fettle/mutation_test.py",
        "executor_module_sha256": "x" * 64, "adapter_sha256": "y" * 64,
        "unit_index": 0, "interpreter": "/python", "python": "3.12.13",
        "platform": "Linux-x86_64", "sys_path": ["/source"],
        "ordered_tests": ["tests/test_a.py"], "dependencies": [["example", "1"]],
        "runtime_environment": evidence,
    }
    provenance["digest"] = _canonical_digest(provenance)
    validate_capacity_recovery_results(
        [base], [provenance], [0], revision="a" * 40, experiment_id="capval-local",
        plan_digest="p" * 64, authorization_id=base["authorization_id"],
        authorization_contract=base["authorization_contract"],
        recovery_authorization_id="AH-LINUX-MEASUREMENT-20261021-A",
        controller_sha="c" * 40, lineage_digest="l" * 64,
        source_executor_sha256="x" * 64, adapter_sha256="y" * 64,
        approved_environment_digest=digest,
    )
    provenance.pop("runtime_environment")
    provenance["digest"] = _canonical_digest(provenance)
    with pytest.raises(ValueError, match="provenance"):
        validate_capacity_recovery_results(
            [base], [provenance], [0], revision="a" * 40, experiment_id="capval-local",
            plan_digest="p" * 64, authorization_id=base["authorization_id"],
            authorization_contract=base["authorization_contract"],
            recovery_authorization_id="AH-LINUX-MEASUREMENT-20261021-A",
            controller_sha="c" * 40, lineage_digest="l" * 64,
            source_executor_sha256="x" * 64, adapter_sha256="y" * 64,
            approved_environment_digest=digest,
        )
    with pytest.raises(ValueError, match="provenance"):
        validate_capacity_recovery_results(
            [base], [provenance], [0], revision="a" * 40, experiment_id="capval-local",
            plan_digest="p" * 64, authorization_id=base["authorization_id"],
            authorization_contract=base["authorization_contract"],
            recovery_authorization_id="AH-LINUX-MEASUREMENT-20261021-A",
            controller_sha="c" * 40, lineage_digest="l" * 64,
            source_executor_sha256="x" * 64, adapter_sha256="y" * 64,
            approved_environment_digest=None,
        )
















def test_capacity_provider_accounting_rejects_foreign_failed_and_duplicate_jobs():
    run = {
        "id": 123, "run_attempt": 1, "head_sha": "a" * 40,
        "event": "workflow_dispatch", "status": "completed", "conclusion": "success",
        "path": ".github/workflows/mutation.yml",
    }
    source = {
        "kind": "capacity_validation_execution_source", "revision": "a" * 40,
        "run_id": "123", "run_attempt": "1", "experiment_id": "capval-local",
        "preparation_run_id": "100", "plan_file_sha256": "p" * 64,
        "authorization_id": "AH-PREP-CONTAINMENT-20261019-C",
        "authorization_contract": __import__("fettle.staged_preflight", fromlist=["capacity_authorization_contract"]).capacity_authorization_contract("AH-PREP-CONTAINMENT-20261019-C", "a" * 40, "capval-local"),
        "workflow_sha": "a" * 40,
        "workflow_ref": "owner/repo/.github/workflows/mutation.yml@refs/heads/audit",
    }
    def job(name, conclusion="success", *, job_id=None, started_at="2026-10-15T10:00:00Z",
            completed_at="2026-10-15T10:01:00Z"):
        return {
            "id": job_id, "name": name, "status": "completed", "conclusion": conclusion,
            "started_at": started_at, "completed_at": completed_at,
        }
    workers = [job(f"capacity validation unit {index}", job_id=index + 1) for index in range(12)]
    support = [job(name, job_id=index + 13) for index, name in enumerate((
        "capacity validation (execution admission)",
        "capacity validation (admit batch 2)",
        "capacity validation (admit batch 3)",
        "capacity validation (non-authoritative readback)",
    ))]
    controller = [job(
        "capacity-measurement-monitor / capacity validation (monitor measurement containment)",
        job_id=17,
        completed_at="2026-10-15T10:02:00Z",
    )]
    all_jobs = workers + support + controller
    pages = [{"total_count": len(all_jobs), "jobs": all_jobs}]

    valid = reconcile_capacity_provider_accounting(
        run, pages, source, repository="owner/repo",
        revision="a" * 40, experiment_id="capval-local", execution_run_id="123",
        preparation_run_id="100", plan_file_sha256="p" * 64,
        authorization_id="AH-PREP-CONTAINMENT-20261019-C",
        authorization_contract=source["authorization_contract"],
    )
    failed = reconcile_capacity_provider_accounting(
        {**run, "conclusion": "failure"}, [{"total_count": 17, "jobs": [
            {**workers[0], "conclusion": "failure"}, *workers[1:], *support, *controller,
        ]}],
        source, repository="owner/repo", revision="a" * 40,
        experiment_id="capval-local", execution_run_id="123",
        preparation_run_id="100", plan_file_sha256="p" * 64,
                authorization_id="AH-PREP-CONTAINMENT-20261019-C",
        authorization_contract=source["authorization_contract"],
    )
    assert valid["status"] == "completed" and valid["passed"] is False
    assert valid["authorization_id"] == "AH-PREP-CONTAINMENT-20261019-C"
    assert failed["status"] == "non_pass"
    assert failed["cancellation_controller"]["status"] == "completed"
    for invalid_source in (
        {key: value for key, value in source.items() if key != "authorization_id"},
        {**source, "authorization_id": "AH-CAPACITY-BOUNDED-20261016-A"},
        {**source, "authorization_id": "arbitrary"},
    ):
        with pytest.raises(ValueError, match="authorization"):
            reconcile_capacity_provider_accounting(
                run, pages, invalid_source, repository="owner/repo",
                revision="a" * 40, experiment_id="capval-local", execution_run_id="123",
                preparation_run_id="100", plan_file_sha256="p" * 64,
            authorization_id="AH-PREP-CONTAINMENT-20261019-C",
        authorization_contract=source["authorization_contract"],
            )
    with pytest.raises(ValueError, match="duplicated"):
        reconcile_capacity_provider_accounting(
            run, [{"total_count": 18, "jobs": [*workers, workers[0], *support, *controller]}],
            source, repository="owner/repo", revision="a" * 40,
            experiment_id="capval-local", execution_run_id="123",
            preparation_run_id="100", plan_file_sha256="p" * 64,
            authorization_id="AH-PREP-CONTAINMENT-20261019-C",
        authorization_contract=source["authorization_contract"],
        )
    missing_support = reconcile_capacity_provider_accounting(
        run, [{"total_count": 12, "jobs": workers}], source, repository="owner/repo",
        revision="a" * 40, experiment_id="capval-local", execution_run_id="123",
        preparation_run_id="100", plan_file_sha256="p" * 64,
        authorization_id="AH-PREP-CONTAINMENT-20261019-C",
        authorization_contract=source["authorization_contract"],
    )
    assert missing_support["status"] == "non_pass"
    assert valid["routine_support"]["ceiling_minutes"] == 25
    assert valid["terminal_readback_support"]["ceiling_minutes"] == 10
    assert valid["terminal_readback_support"]["charged_minutes"] == 10
    assert valid["terminal_readback_support"]["status"] == "conservative_ceiling_charged"
    assert valid["cancellation_controller"]["observed_minutes"] == 2
    cancelled = reconcile_capacity_provider_accounting(
        {**run, "conclusion": "cancelled"}, pages, source, repository="owner/repo",
        revision="a" * 40, experiment_id="capval-local", execution_run_id="123",
        preparation_run_id="100", plan_file_sha256="p" * 64,
        authorization_id="AH-PREP-CONTAINMENT-20261019-C",
        authorization_contract=source["authorization_contract"],
    )
    assert cancelled["status"] == "non_pass"
    with pytest.raises(ValueError, match="pagination"):
        reconcile_capacity_provider_accounting(
            run, [{"total_count": 18, "jobs": all_jobs}], source,
            repository="owner/repo", revision="a" * 40,
            experiment_id="capval-local", execution_run_id="123",
            preparation_run_id="100", plan_file_sha256="p" * 64,
            authorization_id="AH-PREP-CONTAINMENT-20261019-C",
            authorization_contract=source["authorization_contract"],
        )
    with pytest.raises(ValueError, match="pagination"):
        malformed_ids = [{**item} for item in all_jobs]
        malformed_ids[0]["id"] = True
        reconcile_capacity_provider_accounting(
            run, [{"total_count": 17, "jobs": malformed_ids}], source,
            repository="owner/repo", revision="a" * 40,
            experiment_id="capval-local", execution_run_id="123",
            preparation_run_id="100", plan_file_sha256="p" * 64,
            authorization_id="AH-PREP-CONTAINMENT-20261019-C",
            authorization_contract=source["authorization_contract"],
        )
    with pytest.raises(ValueError, match="contradictory"):
        contradictory = [{**item} for item in all_jobs]
        contradictory[0]["started_at"] = "2026-10-15T10:02:00Z"
        reconcile_capacity_provider_accounting(
            run, [{"total_count": 17, "jobs": contradictory}], source,
            repository="owner/repo", revision="a" * 40,
            experiment_id="capval-local", execution_run_id="123",
            preparation_run_id="100", plan_file_sha256="p" * 64,
            authorization_id="AH-PREP-CONTAINMENT-20261019-C",
            authorization_contract=source["authorization_contract"],
        )
    with pytest.raises(ValueError, match="identity"):
        reconcile_capacity_provider_accounting(
            run, pages, {**source, "experiment_id": "capval-foreign"},
            repository="owner/repo", revision="a" * 40,
            experiment_id="capval-local", execution_run_id="123",
            preparation_run_id="100", plan_file_sha256="p" * 64,
            authorization_id="AH-PREP-CONTAINMENT-20261019-C",
            authorization_contract=source["authorization_contract"],
        )




def test_resumable_shard_rejects_corpus_not_bound_to_manifest_before_execution(tmp_path):
    manifest = {
        "schema_version": "1", "revision": "a" * 40, "shard_index": 0,
        "shard_count": 1, "files": ["src/a.py"],
        "ranges": [{"file": "src/a.py", "start": 1, "end": 1}],
    }
    manifest["digest"] = __import__("hashlib").sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    preflight = {
        "status": "completed", "passed": True, "revision": "a" * 40,
        "shard_count": 1, "manifest_digests": ["f" * 64],
        "fingerprints": [], "corpus": [],
        "corpus_digest": __import__("hashlib").sha256(b"[]").hexdigest(),
    }
    preflight_path = tmp_path / "preflight.json"
    preflight_path.write_text(json.dumps(preflight))

    with patch("fettle.mutation_test.execute_pending_mutations") as execute:
        result = run_resumable_mutation_shard(
            str(tmp_path), {"test_mappings": {}}, manifest_path, preflight_path,
            "calibration-1", tmp_path / "checkpoint.json", 60,
        )

    assert result["status"] == "unknown"
    assert "manifest" in result["message"]
    execute.assert_not_called()


def test_resumable_shard_rejects_tampered_preflight_corpus_before_execution(tmp_path):
    manifest = {
        "schema_version": "1", "revision": "a" * 40, "shard_index": 0,
        "shard_count": 1, "files": ["src/a.py"],
        "ranges": [{"file": "src/a.py", "start": 1, "end": 1}],
    }
    manifest["digest"] = __import__("hashlib").sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    preflight = {
        "status": "completed", "passed": True, "revision": "a" * 40,
        "shard_count": 1, "manifest_digests": [manifest["digest"]],
        "fingerprints": ["a" * 64], "corpus": [], "corpus_digest": "e" * 64,
    }
    preflight_path = tmp_path / "preflight.json"
    preflight_path.write_text(json.dumps(preflight))

    with patch("fettle.mutation_test.execute_pending_mutations") as execute:
        result = run_resumable_mutation_shard(
            str(tmp_path), {"test_mappings": {}}, manifest_path, preflight_path,
            "calibration-1", tmp_path / "checkpoint.json", 60,
        )

    assert result["status"] == "unknown"
    assert "corpus digest" in result["message"]
    execute.assert_not_called()


def test_resumable_shard_rejects_unsafe_calibration_id_before_reading_evidence(tmp_path):
    result = run_resumable_mutation_shard(
        str(tmp_path), {}, tmp_path / "missing-manifest.json", tmp_path / "missing-preflight.json",
        "bad'; touch pwned; '", tmp_path / "checkpoint.json", 60,
    )

    assert result["status"] == "unknown"
    assert "calibration ID" in result["message"]
    assert not (tmp_path / "pwned").exists()


def test_preflight_rejects_empty_or_incomplete_corpus():
    with patch("fettle.mutation_test._run") as run:
        result = _preflight_mutmut(".", [], [], {}, 600)
    assert result["status"] == "unknown"
    run.assert_not_called()

    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    with (
        patch("fettle.mutation_test._run", side_effect=[
            _proc(out="mutmut version 2.5.1\n"), _proc(),
        ]),
        patch("fettle.mutation_test._collect_results", return_value=(ids, None)),
    ):
        result = _preflight_mutmut(
            ".", ["src/app.py"], ["tests/test_app.py"],
            {"src/app.py": ["tests/test_app.py"]}, 600,
        )
    assert result["status"] == "unknown"
    assert "no mutants" in result["message"]


def test_bounded_preflight_accepts_exactly_covered_range_without_mutants(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("VALUE = 1\n")
    ids = {state: [] for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")}
    ranges = [{"file": "src/app.py", "start": 1, "end": 1}]
    with (
        patch("fettle.mutation_test._run", side_effect=[
            _proc(out="mutmut version 2.5.1\n"), _proc(),
        ]),
        patch("fettle.mutation_test._collect_range_results", return_value=(ids, None)),
    ):
        result = _preflight_mutmut(
            str(tmp_path), ["src/app.py"], ["tests/test_app.py"],
            {"src/app.py": ["tests/test_app.py"]}, 600, ranges,
        )

    assert result["status"] == "completed"
    assert result["generated"] == result["canonicalized"] == 0
    assert result["fingerprints"] == []


def test_preflight_selects_complete_configured_scope(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/app.py").write_text("def value():\n    return 1\n")
    (tmp_path / "src/generated.py").write_text("VALUE = 1\n")
    (tmp_path / "tests/test_app.py").write_text("from src.app import value\n")
    config = {
        "paths": ["src/"], "exclude": ["src/generated.py"], "full_timeout_s": 90,
        "test_mappings": {"src/app.py": ["tests/test_app.py"]},
    }
    expected = {"status": "completed", "passed": True, "generated": 1}
    with (
        patch("fettle.mutation_test._has_mutmut", return_value=True),
        patch("fettle.mutation_test._preflight_mutmut", return_value=expected) as preflight,
    ):
        result = run_mutation_preflight(str(tmp_path), config)

    assert result == expected
    preflight.assert_called_once_with(
        str(tmp_path), ["src/app.py"], ["tests/test_app.py"],
        {"src/app.py": ["tests/test_app.py"]}, 90,
    )
    assert not (tmp_path / ".mutmut-cache").exists()


def test_preflight_clears_native_cache_before_generation(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/app.py").write_text("VALUE = 1\n")
    (tmp_path / "tests/test_app.py").write_text("import src.app\n")
    cache = tmp_path / ".mutmut-cache"
    cache.write_text("stale")
    with (
        patch("fettle.mutation_test._has_mutmut", return_value=True),
        patch("fettle.mutation_test._preflight_mutmut", return_value={
            "status": "completed", "passed": True,
        }) as preflight,
    ):
        result = run_mutation_preflight(str(tmp_path), {
            "paths": ["src/"], "test_mappings": {"src/app.py": ["tests/test_app.py"]},
        })

    assert result["status"] == "completed"
    assert not cache.exists()
    preflight.assert_called_once()


def test_shard_runs_each_module_with_only_its_mapped_tests(tmp_path):
    ranges = [
        {"file": "src/a.py", "start": 1, "end": 10},
        {"file": "src/b.py", "start": 1, "end": 5},
    ]
    engine = {
        "status": "completed", "engine_version": "2.5.1", "test_runner": "runner",
        "run_exit_code": 2, "results_exit_code": 0, "killed": 2, "survived": 1,
        "timeout": 0, "suspicious": 0, "untested": 0, "skipped": 0,
        "survivors": ["fingerprint"], "stderr": "", "duration_ms": 10,
        "non_killed": [{
            "engine_id": "3", "fingerprint": "fingerprint", "rerun_command": "mutmut run 3",
        }],
    }
    native = tmp_path / ".mutmut-cache"
    native.write_bytes(b"stale")

    def run_module(*_args):
        assert not native.exists()
        native.write_bytes(b"module state")
        return {**engine, "non_killed": [dict(record) for record in engine["non_killed"]]}

    with (
        patch("fettle.mutation_test._run_mutmut", side_effect=run_module) as run,
        patch(
            "fettle.mutation_test.time.monotonic",
            side_effect=[10.0, 11.0, 11.0, 11.5, 12.0, 12.0, 13.0, 14.0],
        ),
    ):
        result = _run_shard_modules(
            str(tmp_path), {"src/a.py": ["tests/test_a.py"], "src/b.py": ["tests/test_b.py"]}, ranges, 600
        )

    assert run.call_args_list[0].args == (
        str(tmp_path), ["src/a.py"], ["tests/test_a.py"], 599, [ranges[0]], {"src/a.py": ["tests/test_a.py"]},
    )
    assert run.call_args_list[1].args == (
        str(tmp_path), ["src/b.py"], ["tests/test_b.py"], 598, [ranges[1]], {"src/b.py": ["tests/test_b.py"]},
    )
    assert result["killed"] == 4
    assert result["survived"] == 2
    assert result["tests_run"] == ["tests/test_a.py", "tests/test_b.py"]
    assert [record["engine_id"] for record in result["non_killed"]] == ["1", "2"]
    assert [record["rerun_command"] for record in result["non_killed"]] == ["mutmut run 3"] * 2
    assert result["duration_ms"] == 4000
    assert result["module_runs"] == [
        {
            "file": "src/a.py", "line_ranges": [ranges[0]], "tests_run": ["tests/test_a.py"],
            "timeout_s": 599, "duration_ms": 500, "status": "completed", "mutants": 3,
        },
        {
            "file": "src/b.py", "line_ranges": [ranges[1]], "tests_run": ["tests/test_b.py"],
            "timeout_s": 598, "duration_ms": 1000, "status": "completed", "mutants": 3,
        },
    ]


def test_shard_failure_retains_completed_and_failed_module_timing(tmp_path):
    ranges = [
        {"file": "src/a.py", "start": 1, "end": 10},
        {"file": "src/b.py", "start": 1, "end": 5},
    ]
    completed = {
        "status": "completed", "duration_ms": 10,
        **{state: 0 for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")},
    }
    failed = {"status": "tool_error", "message": "Mutation run timed out after 598s"}

    with (
        patch("fettle.mutation_test._run_mutmut", side_effect=[completed, failed]),
        patch(
            "fettle.mutation_test.time.monotonic",
            side_effect=[10.0, 11.0, 11.0, 11.5, 12.0, 12.0, 610.0, 610.0],
        ),
    ):
        result = _run_shard_modules(
            str(tmp_path), {"src/a.py": ["tests/test_a.py"], "src/b.py": ["tests/test_b.py"]}, ranges, 600
        )

    assert result["status"] == "tool_error"
    assert result["duration_ms"] == 600000
    assert result["module_runs"][0]["status"] == "completed"
    assert result["module_runs"][1] == {
        "file": "src/b.py", "line_ranges": [ranges[1]], "tests_run": ["tests/test_b.py"],
        "timeout_s": 598, "duration_ms": 598000, "status": "tool_error",
        "message": "Mutation run timed out after 598s",
    }


def test_fatal_run_exit_is_bounded_tool_error():
    with patch("fettle.mutation_test.subprocess.run", side_effect=[_proc(out="mutmut version 2.5.1\n"), _proc(1, err="x" * 5000)]):
        result = _run_mutmut(".", ["src/app.py"], ["tests/test_app.py"], 600)
    assert result["status"] == "tool_error"
    assert len(result["stderr"]) == 2000


def test_wrong_version_and_parser_drift_cannot_pass():
    with patch("fettle.mutation_test.subprocess.run", return_value=_proc(out="mutmut version 3.0.0\n")):
        wrong = _run_mutmut(".", ["src/app.py"], ["tests/test_app.py"], 600)
    calls = [_proc(out="mutmut version 2.5.1\n"), _proc(), _proc(), _proc(out="bad")]
    with patch("fettle.mutation_test.subprocess.run", side_effect=calls):
        drift = _run_mutmut(".", ["src/app.py"], ["tests/test_app.py"], 600)
    assert wrong["status"] == "tool_error"
    assert drift["status"] == "unknown"
    assert drift["score"] is None


def test_timeout_is_tool_error():
    with patch("fettle.mutation_test.subprocess.run", side_effect=[_proc(out="mutmut version 2.5.1\n"), subprocess.TimeoutExpired([], 600)]):
        result = _run_mutmut(".", ["src/app.py"], ["tests/test_app.py"], 600)
    assert result["status"] == "tool_error"


def test_zero_mutants_is_unknown_not_perfect(tmp_path):
    engine = {"status": "completed", "engine_version": "2.5.1", "run_exit_code": 0, "results_exit_code": 0,
              "killed": 0, "survived": 0, "timeout": 0, "suspicious": 0, "untested": 0, "skipped": 0,
              "survivors": []}
    selection = {"status": "completed", "merge_base": "abc", "files": ["src/app.py"], "deleted": []}
    with patch("fettle.mutation_test._has_mutmut", return_value=True), patch("fettle.mutation_test._get_changed_py_files", return_value=selection), patch("fettle.mutation_test._run_mutmut", return_value=engine):
        result = run_mutation_test(str(tmp_path), {"paths": ["src/"]})
    assert result["status"] == "unknown"
    assert result["passed"] is False


def test_zero_mutant_line_shard_is_not_applicable_for_score(tmp_path):
    engine = {
        "status": "completed", "engine_version": "2.5.1", "run_exit_code": 0, "results_exit_code": 0,
        "test_runner": _TEST_RUNNER, "tests_run": ["tests/test_app.py"],
        "line_ranges": [{"file": "src/app.py", "start": 1, "end": 1}],
        "killed": 0, "survived": 0, "timeout": 0, "suspicious": 0, "untested": 0, "skipped": 0,
        "survivors": [], "duration_ms": 1,
    }
    selection = {"status": "completed", "merge_base": None, "files": ["src/app.py"], "deleted": []}
    with (
        patch("fettle.mutation_test._has_mutmut", return_value=True),
        patch("fettle.mutation_test._get_all_py_files", return_value=selection["files"]),
        patch("fettle.mutation_test._shard_ranges", return_value=engine["line_ranges"]),
        patch("fettle.mutation_test._mapped_tests", return_value={"src/app.py": engine["tests_run"]}),
        patch("fettle.mutation_test._run_mutmut", return_value=engine),
        patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40)),
        patch("pathlib.Path.read_bytes", return_value=b"source"),
        patch("pathlib.Path.read_text", return_value="x = 1\n"),
    ):
        result = run_mutation_test(
            str(tmp_path),
            {"paths": ["src/"], "all": True, "shard_index": 0, "shard_count": 1},
        )

    assert result["status"] == "not_applicable"
    assert result["message"] == "No mutants in range"
    assert result["score"] is None
    assert result["passed"] is True


@pytest.mark.parametrize(
    ("state", "expected_passed", "reason"),
    [
        ("timeout", True, "timeout outcome budget is uncalibrated (4 observed)"),
        ("suspicious", True, "suspicious outcome budget is uncalibrated (4 observed)"),
        ("untested", True, "untested budget exceeded: 4 > 0"),
        ("skipped", False, "required skipped outcomes are incomplete: 4 observed"),
    ],
)
def test_line_shard_with_only_undecided_mutants_is_completed(
    tmp_path, state, expected_passed, reason,
):
    engine = {
        "status": "completed", "engine_version": "2.5.1", "run_exit_code": 0,
        "results_exit_code": 0, "test_runner": _TEST_RUNNER,
        "tests_run": ["tests/test_app.py"],
        "line_ranges": [{"file": "src/app.py", "start": 1, "end": 1}],
        **{outcome: 4 if outcome == state else 0 for outcome in (
            "killed", "survived", "timeout", "suspicious", "untested", "skipped",
        )},
        "non_killed": [], "survivors": [], "duration_ms": 1,
    }
    selection = {
        "status": "completed", "merge_base": None,
        "files": ["src/app.py"], "deleted": [],
    }
    with (
        patch("fettle.mutation_test._has_mutmut", return_value=True),
        patch("fettle.mutation_test._get_all_py_files", return_value=selection["files"]),
        patch("fettle.mutation_test._shard_ranges", return_value=engine["line_ranges"]),
        patch("fettle.mutation_test._mapped_tests", return_value={
            "src/app.py": engine["tests_run"],
        }),
        patch("fettle.mutation_test._run_mutmut", return_value=engine),
        patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40)),
        patch("pathlib.Path.read_bytes", return_value=b"source"),
        patch("pathlib.Path.read_text", return_value="x = 1\n"),
    ):
        result = run_mutation_test(
            str(tmp_path),
            {"paths": ["src/"], "all": True, "shard_index": 0, "shard_count": 1},
        )

    assert result["status"] == "completed"
    assert "message" not in result
    assert result[state] == 4
    assert result["score"] is None
    assert result["passed"] is expected_passed
    assert reason in result["reasons"]
    assert "no decided mutants were reported" in result["reasons"]


def test_no_files_is_distinct_from_missing_tool(tmp_path):
    with patch("fettle.mutation_test._has_mutmut", return_value=False):
        assert run_mutation_test(str(tmp_path), {})["status"] == "tool_error"
    selection = {"status": "completed", "merge_base": "abc", "files": [], "deleted": []}
    with patch("fettle.mutation_test._has_mutmut", return_value=True), patch("fettle.mutation_test._get_changed_py_files", return_value=selection), patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40)):
        result = run_mutation_test(str(tmp_path), {})
    assert result["status"] == "not_applicable"
    assert result["passed"] is True


@pytest.mark.parametrize("failure", [OSError("git missing"), subprocess.TimeoutExpired([], 10)])
def test_revision_resolution_failure_is_tool_error(tmp_path, failure):
    with (
        patch("fettle.mutation_test._has_mutmut", return_value=True),
        patch("fettle.mutation_test._run", side_effect=failure),
    ):
        result = run_mutation_test(str(tmp_path), {})

    assert result["status"] == "tool_error"
    assert result["passed"] is False


def test_cli_returns_two_for_unknown(monkeypatch):
    monkeypatch.setattr("fettle.mutation_test.run_mutation_test", lambda root, cfg: {"status": "unknown", "score": None, "passed": False})
    monkeypatch.setattr("sys.argv", ["mutation_test", "--json"])
    assert main() == 2


def test_cli_returns_two_for_incomplete_resumable_checkpoint(monkeypatch, capsys):
    monkeypatch.setattr(
        "fettle.mutation_test.run_resumable_mutation_shard",
        lambda *args: {"status": "incomplete", "pending": 1, "outcomes": {}, "attempts": []},
    )
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--resume-manifest", "manifest.json",
        "--retained-preflight", "preflight.json", "--calibration-id", "calibration-1",
        "--checkpoint-output", "checkpoint.json", "--json",
    ])

    assert main() == 2
    assert json.loads(capsys.readouterr().out)["status"] == "incomplete"


def test_cli_loads_effective_mutation_config_and_allows_flag_overrides(monkeypatch, tmp_path):
    captured = {}
    mutation = {
        "paths": ["configured/"],
        "exclude": ["generated/"],
        "base": "configured-base",
        "timeout_s": 111,
        "full_timeout_s": 222,
        "score_target": 80.0,
        "default_chunk_lines": 12,
        "test_mappings": {"configured/a.py": ["tests/test_a.py"]},
        "chunk_lines": {"configured/a.py": 4},
    }

    def capture(root, cfg):
        captured.update(cfg)
        return {"status": "not_applicable", "score": None, "passed": True}

    monkeypatch.setattr("fettle.config.load_config", lambda root: {"mutation": mutation})
    monkeypatch.setattr("fettle.mutation_test.run_mutation_test", capture)
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--root", str(tmp_path), "--paths", "override/", "--all", "--json",
    ])

    assert main() == 0
    assert captured["paths"] == ["override/"]
    assert captured["exclude"] == ["generated/"]
    assert captured["timeout_s"] == 222
    assert captured["test_mappings"] == mutation["test_mappings"]
    assert captured["chunk_lines"] == mutation["chunk_lines"]


def _stable_report(**changes):
    report = {
        "schema_version": "2",
        "status": "completed",
        "engine_version": "2.5.1",
        "test_runner": _TEST_RUNNER,
        "tests_run": ["tests/test_a.py"],
        "line_ranges": [{"file": "fettle/a.py", "start": 1, "end": 1}],
        "revision": "a" * 40,
        "selection": "all",
        "files_tested": ["fettle/a.py"],
        "killed": 8,
        "survived": 1,
        "timeout": 0,
        "suspicious": 0,
        "untested": 1,
        "skipped": 0,
        "score": 88.9,
        "duration_ms": 1000,
        "non_killed": [
            {
                "fingerprint": "a" * 64,
                "engine_id": "9",
                "state": "survived",
                "file": "fettle/a.py",
                "line": 1,
                "operator": "Compare",
                "before": "a == b",
                "after": "a != b",
                "mapped_tests": ["tests/test_a.py"],
                "source_context_digest": "c" * 64,
                "rerun_command": "mutmut run 9",
            },
            {
                "fingerprint": "b" * 64,
                "engine_id": "10",
                "state": "untested",
                "file": "fettle/a.py",
                "line": 1,
                "operator": "Compare",
                "before": "a < b",
                "after": "a <= b",
                "mapped_tests": ["tests/test_a.py"],
                "source_context_digest": "d" * 64,
                "rerun_command": "mutmut run 10",
            },
        ],
    }
    report.update(changes)
    return report


def _shard_report(index, files, **changes):
    report = _stable_report(
        selection="shard",
        passed=True,
        shard_index=index,
        shard_count=2,
        files_tested=files,
        tests_run=sorted({f"tests/test_{file.rsplit('/', 1)[-1][:-3]}.py" for file in files}),
        line_ranges=[{"file": file, "start": 1, "end": 1} for file in files],
        duration_ms=1000 + index,
        calibration_id="calibration-a",
        preflight_digest="1" * 64,
        preflight_corpus_digest="2" * 64,
        manifest_digest=("3" if index == 0 else "4") * 64,
        corpus_digest=("5" if index == 0 else "6") * 64,
        environment_digest="7" * 64,
        non_killed=[
            {
                **record,
                "fingerprint": ("c" if record["state"] == "survived" else "d") * 63 + str(index),
                "engine_id": str(int(record["engine_id"]) + index * 10),
                "file": files[0] if files else record["file"],
                "mapped_tests": sorted({f"tests/test_{file.rsplit('/', 1)[-1][:-3]}.py" for file in files}),
            }
            for record in _stable_report()["non_killed"]
        ],
    )
    report.update(changes)
    return report


def _advisory_reuse_fixture(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    (tmp_path / "requirements-mutation.txt").write_text(_PINNED_MUTATION_TOOLS)
    config = {
        "mode": "advisory",
        "score_target": 70,
        "test_mappings": {
            "fettle/a.py": ["tests/test_a.py"],
            "fettle/b.py": ["tests/test_b.py"],
        },
    }
    manifests = []
    reports = []
    for index, file in enumerate(("fettle/a.py", "fettle/b.py")):
        manifest = {
            "schema_version": "1",
            "revision": "b" * 40,
            "shard_index": index,
            "shard_count": 2,
            "files": [file],
            "ranges": [{"file": file, "start": 1, "end": 1}],
        }
        manifest["digest"] = _canonical_digest(manifest)
        manifests.append(manifest)
        reports.append(
            _shard_report(
                index,
                [file],
                revision="a" * 40,
                manifest_digest="f" * 64,
                advisory_reuse_identity=build_advisory_reuse_identity(
                    str(tmp_path), manifest, config
                ),
            )
        )
    return config, manifests, reports


def _projection_ledger(manifests, durations=(100.0, 110.0, 120.0)):
    sources = [
        {"run_id": str(700 + index), "attempt": 1, "revision": hex(index + 1)[2:] * 40}
        for index in range(3)
    ]
    return {
        "schema_version": "1",
        "kind": "mutation_target_runner_observed_ledger",
        "runner": "ubuntu-latest",
        "engine": "mutmut 2.5.1",
        "shard_count": len(manifests),
        "p95_method": "nearest_rank",
        "minimum_observations": 3,
        "source_runs": sources,
        "shards": [
            {
                "shard_index": manifest["shard_index"],
                "observations": [
                    {
                        "source_run_id": source["run_id"],
                        "source_run_attempt": source["attempt"],
                        "revision": source["revision"],
                        "engine_seconds": duration + manifest["shard_index"],
                        "modules": [
                            {
                                "file": manifest["files"][0],
                                "engine_seconds": duration + manifest["shard_index"],
                                "mutants": 10,
                                "line_count": 30,
                            }
                        ],
                    }
                    for source, duration in zip(sources, durations, strict=True)
                ],
            }
            for manifest in manifests
        ],
    }


def test_advisory_projection_admits_only_selected_shards_with_target_runner_p95(tmp_path):
    _config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    result = evaluate_advisory_projection(
        manifests,
        {"shard": [1]},
        _projection_ledger(manifests),
        engine_budget_seconds=200,
    )

    assert result["passed"] is True
    assert result["dispatch_shards"] == [1]
    assert result["admission_threshold_seconds"] == 170.0
    assert result["projections"] == [
        {
            "shard_index": 1,
            "module": "fettle/b.py",
            "p95_engine_seconds": 121.0,
            "seconds_per_mutant": 12.1,
            "source_run_id": "702",
            "observation_count": 3,
        }
    ]
    assert result["qualification_eligible"] is False


@pytest.mark.parametrize("shard_count", [39, 252, 196, 7])
def test_q22_selected_projection_admits_c6_topologies_with_checked_in_ledger(shard_count):
    ledger = json.loads(
        (Path(__file__).parents[1] / ".github/mutation-observed-ledger.json").read_text()
    )
    manifests = [
        {
            "shard_index": index,
            "shard_count": shard_count,
            "files": ["fettle/quality_scan.py"],
            "ranges": [{"file": "fettle/quality_scan.py", "start": index + 1, "end": index + 1}],
        }
        for index in range(shard_count)
    ]

    result = evaluate_advisory_projection(
        manifests,
        {"shard": list(range(shard_count))},
        ledger,
        engine_budget_seconds=21300,
        partition_strategy="selected_ranges",
    )

    assert result["passed"] is True
    assert result["dispatch_shards"] == list(range(shard_count))


def test_checked_in_projection_ledger_line_counts_match_retained_manifest_ranges():
    root = Path(__file__).parents[1]
    ledger = json.loads((root / ".github/mutation-observed-ledger.json").read_text())
    derivation = json.loads(
        (root / "tests/fixtures/mutation_observed_ledger_derivation.json").read_text()
    )
    source_runs = {item["run_id"]: item for item in ledger["source_runs"]}
    derived_runs = {item["run_id"]: item for item in derivation["source_runs"]}

    assert set(derived_runs) == set(source_runs)
    for run_id, source in source_runs.items():
        derived = derived_runs[run_id]
        assert {key: derived[key] for key in ("run_id", "attempt", "revision")} == source
    rows = sorted(
        (
            {
                "run_id": observation["source_run_id"],
                "shard_index": shard["shard_index"],
                "file": module["file"],
                "line_count": module["line_count"],
            }
            for shard in ledger["shards"]
            for observation in shard["observations"]
            for module in observation["modules"]
        ),
        key=lambda item: (item["run_id"], item["shard_index"], item["file"]),
    )
    assert len(rows) == derivation["derived_line_count_row_count"]
    assert _canonical_digest(rows) == derivation["derived_line_count_rows_sha256"]
    assert [rows[0], rows[len(rows) // 2], rows[-1]] == derivation["representative_rows"]


@pytest.mark.parametrize("file", ["fettle/new_module.py", "fettle/renamed_module.py"])
def test_q22_selected_projection_uses_ledger_wide_rate_for_unseen_paths(file):
    ledger = json.loads(
        (Path(__file__).parents[1] / ".github/mutation-observed-ledger.json").read_text()
    )
    manifests = [{
        "shard_index": 0,
        "shard_count": 1,
        "files": [file],
        "ranges": [{"file": file, "start": 1, "end": 10}],
    }]

    result = evaluate_advisory_projection(
        manifests,
        {"shard": [0]},
        ledger,
        engine_budget_seconds=21300,
        partition_strategy="selected_ranges",
    )

    assert result["passed"] is True
    assert result["projections"][0]["files"][0]["rate_source"] == "ledger_wide_shard_fallback"
    expected_seconds = max(
        observation["engine_seconds"]
        for shard in ledger["shards"]
        for observation in shard["observations"]
    )
    assert result["projections"][0]["files"][0]["estimated_engine_seconds"] == round(
        expected_seconds, 6
    )


def test_q22_selected_projection_charges_fallback_once_per_unseen_file(tmp_path):
    _config, fixture_manifests, _reports = _advisory_reuse_fixture(tmp_path)
    historical = [
        {
            **deepcopy(fixture_manifests[0]),
            "shard_index": index,
            "shard_count": 256,
        }
        for index in range(256)
    ]
    ledger = _projection_ledger(historical)
    manifests = [{
        "shard_index": 0,
        "shard_count": 1,
        "files": ["fettle/one.py", "fettle/two.py"],
        "ranges": [
            {"file": "fettle/one.py", "start": 1, "end": 60},
            {"file": "fettle/two.py", "start": 1, "end": 60},
        ],
    }]

    result = evaluate_advisory_projection(
        manifests, {"shard": [0]}, ledger,
        engine_budget_seconds=200, partition_strategy="selected_ranges",
    )

    assert result["passed"] is False
    expected_fallback = max(
        observation["engine_seconds"]
        for shard in ledger["shards"]
        for observation in shard["observations"]
    )
    assert result["projections"][0]["estimated_engine_seconds"] == 2 * expected_fallback


def test_q22_selected_projection_rejects_ranges_overlapping_across_manifests(tmp_path):
    _config, historical, _reports = _advisory_reuse_fixture(tmp_path)
    ledger = _projection_ledger(historical)
    manifests = [
        {
            "shard_index": index,
            "shard_count": 2,
            "files": ["fettle/a.py"],
            "ranges": [{"file": "fettle/a.py", "start": 1, "end": 1}],
        }
        for index in range(2)
    ]

    with pytest.raises(ValueError, match="ranges overlap across manifests"):
        evaluate_advisory_projection(
            manifests, {"shard": [0, 1]}, ledger,
            engine_budget_seconds=200, partition_strategy="selected_ranges",
        )


def test_q22_selected_projection_rejects_noncanonical_paths(tmp_path):
    _config, historical, _reports = _advisory_reuse_fixture(tmp_path)
    ledger = _projection_ledger(historical)
    manifests = [{
        "shard_index": 0,
        "shard_count": 1,
        "files": ["fettle/../a.py"],
        "ranges": [{"file": "fettle/../a.py", "start": 1, "end": 1}],
    }]

    with pytest.raises(ValueError, match="path is not canonical"):
        evaluate_advisory_projection(
            manifests, {"shard": [0]}, ledger,
            engine_budget_seconds=200, partition_strategy="selected_ranges",
        )


@pytest.mark.parametrize(("selected_lines", "passed"), [(100, True), (101, False)])
def test_q22_selected_projection_applies_exact_85_percent_boundary(
    selected_lines, passed,
):
    ledger_manifests = [
        {"shard_index": index, "files": ["fettle/measured.py"]}
        for index in range(256)
    ]
    ledger = _projection_ledger(ledger_manifests, durations=(51.0, 51.0, 51.0))
    for shard in ledger["shards"]:
        for observation in shard["observations"]:
            observation["engine_seconds"] = 51.0
            observation["modules"][0]["engine_seconds"] = 51.0
    manifests = [{
        "shard_index": 0,
        "shard_count": 1,
        "files": ["fettle/measured.py"],
        "ranges": [{"file": "fettle/measured.py", "start": 1, "end": selected_lines}],
    }]

    result = evaluate_advisory_projection(
        manifests,
        {"shard": [0]},
        ledger,
        engine_budget_seconds=200,
        partition_strategy="selected_ranges",
    )

    assert result["passed"] is passed
    assert result["projections"][0]["estimated_engine_seconds"] == 1.7 * selected_lines
    assert bool(result["blockers"]) is not passed


@pytest.mark.parametrize("line_count", [None, 0, -1, True, float("nan")])
def test_q22_selected_projection_rejects_malformed_line_denominator(line_count):
    ledger_manifests = [
        {"shard_index": index, "files": ["fettle/measured.py"]}
        for index in range(256)
    ]
    ledger = _projection_ledger(ledger_manifests)
    ledger["shards"][0]["observations"][0]["modules"][0]["line_count"] = line_count
    manifests = [{
        "shard_index": 0,
        "shard_count": 1,
        "files": ["fettle/measured.py"],
        "ranges": [{"file": "fettle/measured.py", "start": 1, "end": 1}],
    }]

    with pytest.raises(ValueError, match="module observation is malformed"):
        evaluate_advisory_projection(
            manifests,
            {"shard": [0]},
            ledger,
            engine_budget_seconds=200,
            partition_strategy="selected_ranges",
        )


def test_q22_advisory_projection_rejects_malformed_scope_identity(tmp_path):
    _config, manifests, _reports = _advisory_reuse_fixture(tmp_path)

    with pytest.raises(ValueError, match="scope digest is malformed"):
        evaluate_advisory_projection(
            manifests,
            {"shard": [1]},
            _projection_ledger(manifests),
            engine_budget_seconds=200,
            scope_digest="not-a-digest",
        )


def test_q22_advisory_projection_retains_validated_scope_digest(tmp_path):
    _config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    scope_digest = "8" * 64

    result = evaluate_advisory_projection(
        manifests,
        {"shard": [1], "scope_digest": scope_digest},
        _projection_ledger(manifests),
        engine_budget_seconds=200,
        scope_digest=scope_digest,
    )

    assert result["scope_digest"] == scope_digest


def test_advisory_projection_blocks_above_85_percent_and_names_bottleneck(tmp_path):
    _config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    ledger = _projection_ledger(manifests, durations=(160.0, 180.0, 190.0))
    ledger["shards"][0]["observations"][2]["modules"].append(
        {"file": "fettle/slow.py", "engine_seconds": 90.0, "mutants": 3, "line_count": 30}
    )
    ledger["shards"][0]["observations"][2]["engine_seconds"] += 90.0

    result = evaluate_advisory_projection(
        manifests, {"shard": [0]}, ledger, engine_budget_seconds=200
    )

    assert result["passed"] is False
    assert result["blockers"] == [
        {
            "shard_index": 0,
            "module": "fettle/slow.py",
                "p95_engine_seconds": 280.0,
            "seconds_per_mutant": 30.0,
            "source_run_id": "702",
            "observation_count": 3,
        }
    ]


def test_advisory_projection_admits_exactly_at_85_percent(tmp_path):
    _config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    ledger = _projection_ledger(manifests, durations=(150.0, 160.0, 170.0))

    result = evaluate_advisory_projection(
        manifests, {"shard": [0]}, ledger, engine_budget_seconds=200
    )

    assert result["passed"] is True
    assert result["projections"][0]["p95_engine_seconds"] == 170.0
    assert result["admission_threshold_seconds"] == 170.0


def test_configured_projection_uses_module_sum_when_rounding_exceeds_reported_total(tmp_path):
    _config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    ledger = _projection_ledger(manifests, durations=(150.0, 160.0, 170.0))
    observation = ledger["shards"][0]["observations"][2]
    observation["engine_seconds"] = 170.0
    observation["modules"][0]["engine_seconds"] = 170.1

    result = evaluate_advisory_projection(
        manifests, {"shard": [0]}, ledger, engine_budget_seconds=200
    )

    assert result["passed"] is False
    assert result["projections"][0]["p95_engine_seconds"] == 170.1


@pytest.mark.parametrize(
    "mutate,match",
    [
        (lambda ledger: ledger.update(unexpected=True), "identity is malformed"),
        (
            lambda ledger: (
                ledger["source_runs"][0].update(run_id=39946934259),
                ledger["shards"][0]["observations"][0].update(
                    source_run_id=39946934259
                ),
            ),
            "source provenance is malformed",
        ),
        (
            lambda ledger: (
                ledger["source_runs"][0].update(revision=1111111111111111111111111111111111111111),
                ledger["shards"][0]["observations"][0].update(
                    revision=1111111111111111111111111111111111111111
                ),
            ),
            "source provenance is malformed",
        ),
        (lambda ledger: ledger["source_runs"].pop(), "insufficient distinct"),
        (
            lambda ledger: ledger["source_runs"][0].update(attempt=999),
            "observation is malformed",
        ),
        (
            lambda ledger: ledger["shards"][0]["observations"].__setitem__(
                1, deepcopy(ledger["shards"][0]["observations"][0])
            ),
            "duplicated",
        ),
        (
            lambda ledger: ledger["shards"][0]["observations"][0].pop("modules"),
            "malformed",
        ),
        (
            lambda ledger: ledger["shards"][0]["observations"][0].update(
                engine_seconds=0, modules=[]
            ),
            "observation is malformed",
        ),
        (
            lambda ledger: ledger["shards"][0]["observations"][0].update(unexpected=True),
            "observation is malformed",
        ),
        (
            lambda ledger: ledger["shards"][0]["observations"][0].update(
                engine_seconds=0
            ),
            "totals conflict",
        ),
        (lambda ledger: ledger["shards"].pop(), "incomplete"),
    ],
)
def test_advisory_projection_rejects_missing_malformed_or_conflicting_evidence(
    tmp_path, mutate, match,
):
    _config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    ledger = _projection_ledger(manifests)
    mutate(ledger)

    with pytest.raises(ValueError, match=match):
        evaluate_advisory_projection(
            manifests, {"shard": [0]}, ledger, engine_budget_seconds=200
        )


def test_advisory_reuse_accepts_exact_inputs_and_records_provenance(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    for report in reports:
        report["passed"] = True

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse(
            str(tmp_path),
            config,
            manifests,
            reports,
            source_run_id="700",
            source_run_attempt="2",
        )

    assert result["reused_shards"] == [0, 1]
    assert result["matrix"] == {"shard": []}
    assert [report["revision"] for report in result["reports"]] == ["b" * 40] * 2
    assert result["reports"][0]["manifest_digest"] == manifests[0]["digest"]
    assert result["reports"][0]["reuse_provenance"] == {
        "source_run_id": "700",
        "source_run_attempt": "2",
        "original_revision": "a" * 40,
        "original_manifest_digest": "f" * 64,
        "original_report_digest": _canonical_digest(reports[0]),
    }


def test_advisory_reuse_rejects_duplicate_candidate_reports(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    for report in reports:
        report["passed"] = True

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse(
            str(tmp_path), config, manifests, [*reports, deepcopy(reports[0])],
            source_run_id="700", source_run_attempt="1",
        )

    assert result["reused_shards"] == [1]
    assert result["matrix"] == {"shard": [0]}


def test_q22_single_source_reuse_rejects_wrong_scope_digest(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    reports = deepcopy(reports)
    reports[0]["scope_digest"] = "7" * 64
    reports[1]["scope_digest"] = "8" * 64

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse(
            str(tmp_path), config, manifests, reports,
            source_run_id="700", source_run_attempt="1",
            source_scope_digest="8" * 64, scope_digest="9" * 64,
        )

    assert result["reused_shards"] == [1]
    assert result["scope_digest"] == "9" * 64
    assert result["reports"][0]["scope_digest"] == "9" * 64


@pytest.mark.parametrize(
    ("change", "expected_reused"),
    [
        (lambda reports: reports[0].update(passed=False), [1]),
        (lambda reports: reports[0].pop("passed"), [1]),
        (lambda reports: reports[0].update(status="tool_error", passed=False), [1]),
    ],
)
def test_advisory_reuse_requires_completed_passing_shard(
    tmp_path, change, expected_reused,
):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    for report in reports:
        report["passed"] = True
    change(reports)

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse(
            str(tmp_path), config, manifests, reports,
            source_run_id="700", source_run_attempt="1",
        )

    assert result["reused_shards"] == expected_reused


@pytest.mark.parametrize(
    ("change", "expected_reused"),
    [
        (lambda root, config, manifests: (root / "fettle/a.py").write_text("changed"), [1]),
        (lambda root, config, manifests: (root / "tests/test_a.py").write_text("changed"), [1]),
        (lambda root, config, manifests: (root / "requirements-mutation.txt").write_text("changed"), []),
        (lambda root, config, manifests: config.update(score_target=71), []),
        (lambda root, config, manifests: manifests[0]["ranges"][0].update(end=2), [1]),
    ],
)
def test_advisory_reuse_reexecutes_only_identity_mismatches(
    tmp_path, change, expected_reused,
):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    change(tmp_path, config, manifests)

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse(
            str(tmp_path),
            config,
            manifests,
            reports,
            source_run_id="700",
            source_run_attempt="1",
        )

    assert result["reused_shards"] == expected_reused
    assert result["matrix"] == {
        "shard": [index for index in range(2) if index not in expected_reused]
    }


def test_advisory_reuse_candidates_prefers_newest_content_match(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2,
    }
    candidates = [
        {
            "run_id": "701", "run_attempt": "1", "run_started_at": "2026-10-02T00:00:00Z",
            "pull_request_number": None, "run_conclusion": "success",
            "identity": identity, "reports": reports,
        },
        {
            "run_id": "700", "run_attempt": "1", "run_started_at": "2026-10-01T00:00:00Z",
            "pull_request_number": None, "run_conclusion": "success",
            "identity": identity, "reports": reports,
        },
    ]

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, candidates,
            current_pull_request_number=42,
        )

    assert result["reused_shards"] == [0, 1]
    assert result["matrix"] == {"shard": []}
    assert {item["reuse_provenance"]["source_run_id"] for item in result["reports"]} == {"701"}


def test_q22_advisory_reuse_rejects_source_report_with_wrong_scope_digest(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    reports = deepcopy(reports)
    reports[0]["scope_digest"] = "7" * 64
    reports[1]["scope_digest"] = "8" * 64
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "scope_digest": "8" * 64,
        "shard_count": 2,
    }

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "701", "run_attempt": "1",
                "run_started_at": "2026-10-02T00:00:00Z",
                "pull_request_number": None, "run_conclusion": "success",
                "identity": identity, "reports": reports,
            }], scope_digest="9" * 64, current_pull_request_number=42,
        )

    assert result["reused_shards"] == []
    assert result["scope_digest"] == "9" * 64
    assert result["reports"] == []


def test_advisory_reuse_candidates_accepts_passing_shard_from_failed_same_pr_run(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    for report in reports:
        report.update(run_id="700", run_attempt="1", fresh_execution=True)
    reports[1].update(status="tool_error", passed=False)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 42,
    }

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": 42, "run_conclusion": "failure",
                "identity": identity, "reports": reports,
            }], current_pull_request_number=42,
        )

    assert result["reused_shards"] == [0]
    assert result["matrix"] == {"shard": [1]}
    assert result["reports"][0]["reuse_provenance"]["source_run_id"] == "700"


def test_advisory_reuse_candidates_preserves_successful_cross_pull_request_reuse(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 41,
    }

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": 41, "run_conclusion": "success",
                "identity": identity, "reports": reports,
            }], current_pull_request_number=42,
        )

    assert result["reused_shards"] == [0, 1]
    assert result["matrix"] == {"shard": []}


def test_advisory_reuse_candidates_rejects_failed_other_pull_request(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    for report in reports:
        report.update(run_id="700", run_attempt="1", fresh_execution=True)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 41,
    }

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": 41, "run_conclusion": "failure",
                "identity": identity, "reports": reports,
            }], current_pull_request_number=42,
        )

    assert result["reused_shards"] == []
    assert result["matrix"] == {"shard": [0, 1]}


@pytest.mark.parametrize(
    "change",
    [
        lambda report: report.update(run_id="701"),
        lambda report: report.update(run_attempt="2"),
        lambda report: report.update(fresh_execution=False),
    ],
)
def test_advisory_reuse_candidates_rejects_unbound_failed_run_raw_report(tmp_path, change):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    for report in reports:
        report.update(run_id="700", run_attempt="1", fresh_execution=True)
    change(reports[0])
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 42,
    }

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": 42, "run_conclusion": "failure",
                "identity": identity, "reports": reports,
            }], current_pull_request_number=42,
        )

    assert result["reused_shards"] == [1]
    assert result["matrix"] == {"shard": [0]}


@pytest.mark.parametrize("provenance", [None, {}, "malformed"])
def test_advisory_reuse_candidates_rejects_provenance_field_from_failed_run(
    tmp_path, provenance,
):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    for report in reports:
        report.update(
            run_id="700", run_attempt="1", fresh_execution=True,
            reuse_provenance=provenance,
        )
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 42,
    }

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-02T00:00:00Z",
                "pull_request_number": 42, "run_conclusion": "failure",
                "identity": identity, "reports": reports,
            }], current_pull_request_number=42,
        )

    assert result["reused_shards"] == []
    assert result["matrix"] == {"shard": [0, 1]}


def test_advisory_reuse_candidates_rejects_chained_report_from_failed_run(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    source_identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 41,
    }
    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        chained = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "699", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": 41, "run_conclusion": "success",
                "identity": source_identity, "reports": reports,
            }], current_pull_request_number=42,
        )["reports"]
    failed_identity = {
        **source_identity, "head_sha": "b" * 40, "pull_request_number": 42,
    }

    with patch("fettle.mutation_test._revision", return_value="c" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-02T00:00:00Z",
                "pull_request_number": 42, "run_conclusion": "failure",
                "identity": failed_identity, "reports": chained,
            }], current_pull_request_number=42,
        )

    assert result["reused_shards"] == []
    assert result["matrix"] == {"shard": [0, 1]}


def test_advisory_reuse_candidates_binds_conclusion_to_each_sorted_candidate(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 42,
    }
    reports[0].update(run_id="wrong", run_attempt="1", fresh_execution=True)

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [
                {
                    "run_id": "700", "run_attempt": "1",
                    "run_started_at": "2026-10-02T00:00:00Z",
                    "pull_request_number": 42, "run_conclusion": "failure",
                    "identity": identity, "reports": reports,
                },
                {
                    "run_id": "699", "run_attempt": "1",
                    "run_started_at": "2026-10-01T00:00:00Z",
                    "pull_request_number": None, "run_conclusion": "success",
                    "identity": {**identity, "pull_request_number": 41}, "reports": [],
                },
            ], current_pull_request_number=42,
        )

    assert result["reused_shards"] == []
    assert result["matrix"] == {"shard": [0, 1]}


def test_advisory_reuse_candidates_rejects_malformed_extra_report(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2,
    }

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": None, "run_conclusion": "success",
                "identity": identity, "reports": [*reports, {"shard_index": "0"}],
            }], current_pull_request_number=42,
        )

    assert result["reused_shards"] == []
    assert result["matrix"] == {"shard": [0, 1]}


def test_advisory_reuse_candidates_chain_carries_original_provenance(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity_a = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "0" * 40,
        "merge_base": "0" * 40, "shard_count": 2, "pull_request_number": 42,
    }
    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        reused_a = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": 42, "run_conclusion": "success",
                "identity": identity_a, "reports": reports,
            }], current_pull_request_number=42,
        )["reports"]

    identity_b = {**identity_a, "head_sha": "b" * 40}
    manifests_b = deepcopy(manifests)
    for manifest in manifests_b:
        manifest["revision"] = "c" * 40
        manifest["digest"] = _canonical_digest({
            key: value for key, value in manifest.items() if key != "digest"
        })
    with patch("fettle.mutation_test._revision", return_value="c" * 40):
        reused_b = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests_b, [{
                "run_id": "701", "run_attempt": "1",
                "run_started_at": "2026-10-02T00:00:00Z",
                "pull_request_number": 42, "run_conclusion": "success",
                "identity": identity_b, "reports": reused_a,
            }], current_pull_request_number=42,
        )["reports"]

    assert [report["reuse_provenance"] for report in reused_b] == [
        report["reuse_provenance"] for report in reused_a
    ]
    with (
        patch("fettle.mutation_test._revision", return_value="c" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="c" * 40 + "\n")),
    ):
        aggregate = aggregate_shards(
            str(tmp_path), reused_b, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests_b, advisory=True,
        )

    assert aggregate["status"] == "completed"
    assert aggregate["passed"] is True


def test_advisory_reuse_candidates_skip_chained_report_that_does_not_bind(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity_a = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "0" * 40,
        "merge_base": "0" * 40, "shard_count": 2, "pull_request_number": 42,
    }
    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        reused_a = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests, [{
                "run_id": "700", "run_attempt": "1",
                "run_started_at": "2026-10-01T00:00:00Z",
                "pull_request_number": 42, "run_conclusion": "success",
                "identity": identity_a, "reports": reports,
            }], current_pull_request_number=42,
        )["reports"]
    reused_a[0]["duration_ms"] += 1
    identity_b = {**identity_a, "head_sha": "b" * 40}
    manifests_b = deepcopy(manifests)
    for manifest in manifests_b:
        manifest["revision"] = "c" * 40
        manifest["digest"] = _canonical_digest({
            key: value for key, value in manifest.items() if key != "digest"
        })

    with patch("fettle.mutation_test._revision", return_value="c" * 40):
        result = prepare_advisory_reuse_candidates(
            str(tmp_path), config, manifests_b, [
                {
                    "run_id": "701", "run_attempt": "1",
                    "run_started_at": "2026-10-02T00:00:00Z",
                    "pull_request_number": 42, "run_conclusion": "success",
                    "identity": identity_b, "reports": reused_a,
                },
                {
                    "run_id": "700", "run_attempt": "1",
                    "run_started_at": "2026-10-01T00:00:00Z",
                    "pull_request_number": 42, "run_conclusion": "success",
                    "identity": identity_a, "reports": reports,
                },
            ], current_pull_request_number=42,
        )

    selected = next(report for report in result["reports"] if report["shard_index"] == 0)
    assert selected["reuse_provenance"]["source_run_id"] == "700"


def test_advisory_aggregate_rejects_rehashed_chained_provenance(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        reused_a = prepare_advisory_reuse(
            str(tmp_path), config, manifests, reports,
            source_run_id="700", source_run_attempt="1",
        )["reports"]
    broken = deepcopy(reused_a)
    manifests_b = deepcopy(manifests)
    for manifest in manifests_b:
        manifest["revision"] = "c" * 40
        manifest["digest"] = _canonical_digest({
            key: value for key, value in manifest.items() if key != "digest"
        })
    for report, manifest in zip(broken, manifests_b, strict=True):
        old_revision = report["revision"]
        old_manifest_digest = report["manifest_digest"]
        old_report_digest = _canonical_digest(report)
        report.update(
            revision="c" * 40,
            manifest_digest=manifest["digest"],
            reuse_provenance={
                "source_run_id": "701",
                "source_run_attempt": "1",
                "original_revision": old_revision,
                "original_manifest_digest": old_manifest_digest,
                "original_report_digest": old_report_digest,
            },
        )

    with patch("fettle.mutation_test._revision", return_value="c" * 40):
        result = aggregate_shards(
            str(tmp_path), broken, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests_b, advisory=True,
        )

    assert result["status"] == "unknown"
    assert "does not bind its source report" in result["message"]


@pytest.mark.parametrize(
    ("change", "expected_field"),
    [
        (lambda root, config, manifests: manifests[0]["ranges"][0].update(end=2), "manifest_digest"),
        (lambda root, config, manifests: (root / "fettle/a.py").write_text("changed"), "source_digests"),
        (lambda root, config, manifests: (root / "tests/test_a.py").write_text("changed"), "mapped_test_digests"),
        (
            lambda root, config, manifests: (root / "requirements-mutation.txt").write_text(
                _PINNED_MUTATION_TOOLS + "# changed bytes\n"
            ),
            "requirements_mutation_digest",
        ),
        (lambda root, config, manifests: config.update(score_target=71), "policy_digest"),
    ],
)
def test_advisory_reuse_candidates_names_each_digest_mismatch(
    tmp_path, change, expected_field,
):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 42,
    }
    change(tmp_path, config, manifests)

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(str(tmp_path), config, manifests, [{
            "run_id": "700", "run_attempt": "1", "run_started_at": "2026-10-01T00:00:00Z",
            "pull_request_number": 42, "run_conclusion": "success",
            "identity": identity, "reports": reports,
        }], current_pull_request_number=42)

    reason = next(item for item in result["reexecution_reasons"] if item["shard_index"] == 0)
    assert expected_field in reason["differing_digests"]


def test_advisory_reuse_candidates_names_tool_version_mismatch(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2, "pull_request_number": 42,
    }
    reports[0]["advisory_reuse_identity"]["tool_versions_digest"] = "0" * 64

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(str(tmp_path), config, manifests, [{
            "run_id": "700", "run_attempt": "1", "run_started_at": "2026-10-01T00:00:00Z",
            "pull_request_number": 42, "run_conclusion": "success",
            "identity": identity, "reports": reports,
        }], current_pull_request_number=42)

    reason = next(item for item in result["reexecution_reasons"] if item["shard_index"] == 0)
    assert "tool_versions_digest" in reason["differing_digests"]


def test_advisory_reuse_identity_uses_digest_bound_pins_not_installed_metadata(tmp_path):
    config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    (tmp_path / "requirements-mutation.txt").write_text(
        "mutmut==2.5.1 \\\n    --hash=sha256:" + "a" * 64 + "\n"
        "pytest==9.1.1 \\\n    --hash=sha256:" + "b" * 64 + "\n"
    )

    with patch("fettle.mutation_test.importlib.metadata.version", side_effect=AssertionError):
        identity = build_advisory_reuse_identity(str(tmp_path), manifests[0], config)

    assert identity["tool_versions_digest"] == _canonical_digest({
        "python": platform.python_version(),
        "mutmut": "2.5.1", "pytest": "9.1.1",
        "test_runner": _TEST_RUNNER,
    })


@pytest.mark.parametrize(
    "requirements",
    [
        "mutmut==2.5.1 \\\n",  # missing pytest
        "mutmut==2.5.1 \\\nmutmut==2.5.1 \\\npytest==9.1.1 \\\n",  # duplicate
        "mutmut>=2.5.1\npytest==9.1.1 \\\n",  # unpinned
    ],
)
def test_advisory_reuse_identity_rejects_incomplete_duplicate_or_unpinned_tools(
    tmp_path, requirements,
):
    config, manifests, _reports = _advisory_reuse_fixture(tmp_path)
    (tmp_path / "requirements-mutation.txt").write_text(requirements)

    with pytest.raises(ValueError, match="pinned .*versions|pinned mutmut version"):
        build_advisory_reuse_identity(str(tmp_path), manifests[0], config)


def test_advisory_reuse_candidates_reexecutes_pre_tool_identity(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    identity = {
        "kind": "mutation_pr_advisory_identity", "scope": "changed",
        "head_sha": "a" * 40, "base_sha": "b" * 40,
        "merge_base": "b" * 40, "shard_count": 2,
    }
    legacy = deepcopy(reports[0]["advisory_reuse_identity"])
    legacy.pop("tool_versions_digest")
    legacy["digest"] = _canonical_digest({
        key: value for key, value in legacy.items()
        if key not in {"schema_version", "digest"}
    })
    reports[0]["advisory_reuse_identity"] = legacy

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = prepare_advisory_reuse_candidates(str(tmp_path), config, manifests, [{
            "run_id": "700", "run_attempt": "1", "run_started_at": "2026-10-01T00:00:00Z",
            "pull_request_number": None, "run_conclusion": "success",
            "identity": identity, "reports": reports,
        }], current_pull_request_number=42)

    assert result["reused_shards"] == [1]
    reason = next(item for item in result["reexecution_reasons"] if item["shard_index"] == 0)
    assert "tool_versions_digest" in reason["differing_digests"]


def test_advisory_aggregate_retains_reuse_provenance_and_stays_ineligible(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    with (
        patch("fettle.mutation_test._revision", return_value="b" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")),
    ):
        reused = prepare_advisory_reuse(
            str(tmp_path), config, manifests, reports,
            source_run_id="700", source_run_attempt="1",
        )["reports"]
        result = aggregate_shards(
            str(tmp_path), reused, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "completed"
    assert result["aggregation_mode"] == "advisory"
    assert result["qualification_eligible"] is False
    assert result["reused_shards"] == [0, 1]
    assert [item["shard_index"] for item in result["reuse_provenance"]] == [0, 1]


def test_advisory_aggregate_excludes_zero_mutant_range_from_score(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    reports = deepcopy(reports)
    for index, report in enumerate(reports):
        report.update(revision="b" * 40, manifest_digest=manifests[index]["digest"])
    reports[0].update({
        "status": "not_applicable", "message": "No mutants in range",
        "score": None, "passed": True, "non_killed": [], "survivors": [],
        **{state: 0 for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")},
    })

    with (
        patch("fettle.mutation_test._revision", return_value="b" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")),
    ):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "completed"
    assert result["score"] == reports[1]["score"]
    assert result["not_applicable_ranges"] == manifests[0]["ranges"]


def test_advisory_aggregate_all_zero_mutant_ranges_is_not_applicable(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    reports = deepcopy(reports)
    for index, report in enumerate(reports):
        report.update(revision="b" * 40, manifest_digest=manifests[index]["digest"])
        report.update({
            "status": "not_applicable", "message": "No mutants in range",
            "score": None, "passed": True, "non_killed": [], "survivors": [],
            **{state: 0 for state in ("killed", "survived", "timeout", "suspicious", "untested", "skipped")},
        })

    with (
        patch("fettle.mutation_test._revision", return_value="b" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")),
    ):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "not_applicable"
    assert result["message"] == "No mutants in selected ranges"
    assert result["score"] is None
    assert result["passed"] is True
    assert result["aggregation_mode"] == "advisory"
    assert result["qualification_eligible"] is False
    assert len(result["source_scope_digest"]) == 64
    assert result["not_applicable_ranges"] == [
        item for manifest in manifests for item in manifest["ranges"]
    ]


def test_advisory_aggregate_multiline_empty_range_is_not_applicable(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    manifests = deepcopy(manifests[:1])
    reports = deepcopy(reports[:1])
    manifests[0]["shard_count"] = 1
    manifests[0]["ranges"][0]["end"] = 20
    manifests[0]["digest"] = _canonical_digest({
        key: value for key, value in manifests[0].items() if key != "digest"
    })
    reports[0].update({
        "status": "not_applicable", "message": "No mutants in range",
        "revision": "b" * 40, "shard_count": 1,
        "line_ranges": manifests[0]["ranges"],
        "manifest_digest": manifests[0]["digest"],
        "score": None, "passed": True, "non_killed": [], "survivors": [],
        **{state: 0 for state in (
            "killed", "survived", "timeout", "suspicious", "untested", "skipped",
        )},
    })

    with (
        patch("fettle.mutation_test._revision", return_value="b" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")),
        patch("fettle.mutation_test._get_all_py_files", return_value=["fettle/a.py"]),
    ):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 1, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "not_applicable"
    assert result["message"] == "No mutants in selected ranges"
    assert result["not_applicable_ranges"] == manifests[0]["ranges"]


def test_advisory_aggregate_keeps_all_timeout_range_distinct_from_empty_range(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    reports = deepcopy(reports)
    for index, report in enumerate(reports):
        report.update(revision="b" * 40, manifest_digest=manifests[index]["digest"])
    reports[0].update({
        "status": "not_applicable", "message": "No mutants in range",
        "score": None, "passed": True, "non_killed": [], "survivors": [],
        **{state: 0 for state in (
            "killed", "survived", "timeout", "suspicious", "untested", "skipped",
        )},
    })
    reports[1].update({
        "status": "completed", "score": None, "passed": True,
        "non_killed": [
            {
                **deepcopy(reports[1]["non_killed"][0]),
                "fingerprint": hex(index + 1)[2:] * 64,
                "engine_id": str(index + 1),
                "state": "timeout",
            }
            for index in range(4)
        ],
        "survivors": [], "killed": 0, "survived": 0,
        "timeout": 4, "suspicious": 0, "untested": 0, "skipped": 0,
    })

    with (
        patch("fettle.mutation_test._revision", return_value="b" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")),
    ):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "completed"
    assert result["timeout"] == 4
    assert result["score"] is None
    assert result["not_applicable_ranges"] == manifests[0]["ranges"]
    assert "timeout outcome budget is uncalibrated (4 observed)" in result["reasons"]
    assert "no decided mutants were reported" in result["reasons"]


def test_advisory_aggregate_rejects_not_applicable_shard_with_mutant_outcomes(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    reports = deepcopy(reports)
    for index, report in enumerate(reports):
        report.update(revision="b" * 40, manifest_digest=manifests[index]["digest"])
    reports[0].update({
        "status": "not_applicable", "message": "No mutants in range",
        "killed": 0, "survived": 0, "timeout": 1,
        "suspicious": 0, "untested": 0, "skipped": 0,
        "non_killed": [{**reports[0]["non_killed"][0], "state": "timeout"}],
        "survivors": [],
    })

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "unknown"
    assert result["message"] == "Shard 0 is not applicable but reports mutant outcomes"


def test_stamped_advisory_reports_reuse_through_selection_and_aggregation(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    stamped = [
        {
            **report,
            "run_id": "900",
            "run_attempt": "1",
            "fresh_execution": True,
        }
        for report in reports
    ]

    with (
        patch("fettle.mutation_test._revision", return_value="b" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")),
    ):
        reused = prepare_advisory_reuse(
            str(tmp_path), config, manifests, stamped,
            source_run_id="900", source_run_attempt="1",
        )["reports"]
        selected, selection = select_bounded_shard_attempts(
            reused, 2, run_id="901", allow_successful_reuse=True,
        )
        result = aggregate_shards(
            str(tmp_path), selected, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert [item["reason"] for item in selection["selections"]] == [
        "validated_successful_run_reuse",
        "validated_successful_run_reuse",
    ]
    assert result["status"] == "completed"
    assert result["reused_shards"] == [0, 1]


def test_bounded_attempt_selection_rejects_incomplete_stamped_reuse():
    reused = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "status": "tool_error",
        "run_id": "900",
        "run_attempt": "1",
        "fresh_execution": True,
        "reuse_provenance": {"source_run_id": "900", "source_run_attempt": "1"},
    }

    with pytest.raises(ValueError, match="malformed successful-run reuse"):
        select_bounded_shard_attempts(
            [reused], 1, run_id="901", allow_successful_reuse=True,
        )


@pytest.mark.parametrize(
    "provenance",
    [
        {},
        {
            "source_run_id": "700",
            "source_run_attempt": "1",
            "original_revision": "b" * 40,
            "original_manifest_digest": "f" * 64,
            "original_report_digest": "a" * 64,
        },
    ],
)
def test_advisory_aggregate_rejects_missing_or_stale_reuse_provenance(
    tmp_path, provenance,
):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    reports[0].update(
        revision="b" * 40,
        manifest_digest=manifests[0]["digest"],
        reuse_provenance=provenance,
    )
    reports[1].update(revision="b" * 40, manifest_digest=manifests[1]["digest"])

    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "unknown"
    assert "reuse provenance" in result["message"]


def test_advisory_aggregate_rejects_tampered_reused_report(tmp_path):
    config, manifests, reports = _advisory_reuse_fixture(tmp_path)
    with patch("fettle.mutation_test._revision", return_value="b" * 40):
        reused = prepare_advisory_reuse(
            str(tmp_path), config, manifests, reports,
            source_run_id="700", source_run_attempt="1",
        )["reports"]
    reused[0]["duration_ms"] += 1

    with (
        patch("fettle.mutation_test._revision", return_value="b" * 40),
        patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")),
    ):
        result = aggregate_shards(
            str(tmp_path), reused, ["fettle/"], [], 2, 70,
            test_mappings=config["test_mappings"], policy_config=config,
            manifests=manifests, advisory=True,
        )

    assert result["status"] == "unknown"
    assert "does not bind its source report" in result["message"]


def test_aggregate_shards_proves_complete_non_overlapping_scope(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")

    with patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40 + "\n")):
        result = aggregate_shards(
            str(tmp_path),
            [_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/b.py"])],
            ["fettle/"],
            [],
            2,
            70,
        )

    assert result["status"] == "completed"
    assert result["selection"] == "all"
    assert result["files_tested"] == ["fettle/a.py", "fettle/b.py"]
    assert result["killed"] == 16
    assert result["score"] == 88.9
    assert result["duration_ms"] == 1001
    assert result["total_duration_ms"] == 2001
    assert all(re.fullmatch(r"[0-9a-f]{64}", result[field]) for field in (
        "policy_digest", "source_scope_digest", "test_mapping_digest", "line_range_digest",
        "preflight_digest", "corpus_digest", "execution_identity_digest",
    ))
    assert result["calibration_id"] == "calibration-a"
    assert [record["engine_id"] for record in result["non_killed"]] == ["1", "2", "3", "4"]
    _validate_report_schema(result)


def test_aggregate_shards_produces_baseline_compatible_identity(tmp_path):
    from fettle.mutation_baseline import establish_baseline

    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    reports = [
        _shard_report(0, ["fettle/a.py"], untested=0, non_killed=[_shard_report(0, ["fettle/a.py"])["non_killed"][0]]),
        _shard_report(1, ["fettle/b.py"], untested=0, non_killed=[_shard_report(1, ["fettle/b.py"])["non_killed"][0]]),
    ]
    reports[1]["non_killed"][0]["engine_id"] = reports[0]["non_killed"][0]["engine_id"]
    policy = {"mode": "advisory", "score_target": 70, "max_untested": 0}

    with patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40 + "\n")):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70, policy_config=policy,
        )

    baseline = establish_baseline([result, {**result, "duration_ms": 1002}], ["run-1", "run-2"], floor=70)
    assert baseline["policy_digest"] == result["policy_digest"]
    assert baseline["survived"] == 2
    assert [record["engine_id"] for record in result["non_killed"]] == ["1", "2"]


def test_aggregate_shards_honors_advisory_policy(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    reports = [_shard_report(index, [file]) for index, file in enumerate(("fettle/a.py", "fettle/b.py"))]
    for report in reports:
        report.update(killed=0, survived=1, untested=0)
        report["non_killed"] = [record for record in report["non_killed"] if record["state"] == "survived"]

    with patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40 + "\n")):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 80,
            policy_config={"mode": "advisory", "score_target": 80},
        )

    assert result["score"] == 0.0
    assert result["passed"] is True
    assert result["eligible"] is False
    assert result["reasons"] == ["mutation score below target: 0.0 < 80.0"]


def test_aggregate_shards_uses_configured_test_mappings(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/a.py").write_text("a")
    (tmp_path / "src/b.py").write_text("b")
    (tmp_path / "tests/test_behavior.py").write_text("")
    reports = [
        _shard_report(0, ["src/a.py"], tests_run=["tests/test_behavior.py"]),
        _shard_report(1, ["src/b.py"], tests_run=["tests/test_behavior.py"]),
    ]

    with patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40 + "\n")):
        result = aggregate_shards(
            str(tmp_path), reports, ["src/"], [], 2, 70,
            {
                "src/a.py": ["tests/test_behavior.py"],
                "src/b.py": ["tests/test_behavior.py"],
            },
        )

    assert result["status"] == "completed"


@pytest.mark.parametrize(
    "reports,message",
    [
        ([_shard_report(0, ["fettle/a.py"])], "exactly 2"),
        ([_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/a.py"])], "file scope"),
        ([_shard_report(0, ["fettle/a.py"]), _shard_report(1, [])], "no tested files"),
        ([_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/b.py"], status="tool_error")], "not completed"),
    ],
)
def test_aggregate_shards_rejects_incomplete_evidence(tmp_path, reports, message):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")

    result = aggregate_shards(str(tmp_path), reports, ["fettle/"], [], 2, 70)

    assert result["status"] in {"unknown", "tool_error"}
    assert message in result["message"]


@pytest.mark.parametrize("field", [
    "calibration_id", "preflight_digest", "preflight_corpus_digest",
    "manifest_digest", "corpus_digest", "environment_digest",
])
def test_aggregate_shards_rejects_missing_qualification_identity(tmp_path, field):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    reports = [_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/b.py"])]
    reports[0].pop(field)

    result = aggregate_shards(str(tmp_path), reports, ["fettle/"], [], 2, 70)

    assert result["status"] == "unknown"
    assert "qualification identity" in result["message"]


def test_aggregate_shards_rejects_mixed_qualification_identity(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    reports = [_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/b.py"])]
    reports[1]["preflight_digest"] = "8" * 64

    result = aggregate_shards(str(tmp_path), reports, ["fettle/"], [], 2, 70)

    assert result["status"] == "unknown"
    assert "qualification identities differ" in result["message"]


def test_aggregate_shards_rejects_valid_looking_unrelated_qualification(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    reports = [_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/b.py"])]
    manifests = [
        {
            "shard_index": index, "shard_count": 2, "revision": "a" * 40,
            "digest": report["manifest_digest"],
            "files": report["files_tested"],
            "ranges": report["line_ranges"],
        }
        for index, report in enumerate(reports)
    ]
    corpus = [
        {"fingerprint": "a" * 64, "shard_index": 0},
        {"fingerprint": "b" * 64, "shard_index": 1},
    ]
    preflight = {
        "status": "completed", "passed": True, "revision": "a" * 40,
        "shard_count": 2, "corpus": corpus,
        "corpus_digest": _canonical_digest(corpus),
        "manifest_digests": [manifest["digest"] for manifest in manifests],
    }

    with patch("fettle.mutation_test._revision", return_value="a" * 40):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70,
            manifests=manifests, preflight=preflight, calibration_id="calibration-a",
        )

    assert result["status"] == "unknown"
    assert "stale or unrelated" in result["message"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"revision": "b" * 40}, "revision or topology"),
        ({"shard_count": 3}, "revision or topology"),
        ({"ranges": [{"file": "fettle/a.py", "start": 1, "end": 2}]}, "scope differs"),
    ],
)
def test_aggregate_shards_rejects_manifest_linkage_mismatch(tmp_path, change, message):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    reports = [_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/b.py"])]
    manifests = [
        {
            "shard_index": index, "shard_count": 2, "revision": "a" * 40,
            "digest": report["manifest_digest"], "files": report["files_tested"],
            "ranges": report["line_ranges"],
        }
        for index, report in enumerate(reports)
    ]
    manifests[0].update(change)
    corpus = [
        {"fingerprint": "a" * 64, "shard_index": 0},
        {"fingerprint": "b" * 64, "shard_index": 1},
    ]
    preflight = {
        "status": "completed", "passed": True, "revision": "a" * 40,
        "shard_count": 2, "corpus": corpus,
        "corpus_digest": _canonical_digest(corpus),
        "manifest_digests": [manifest["digest"] for manifest in manifests],
    }

    with patch("fettle.mutation_test._revision", return_value="a" * 40):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/"], [], 2, 70,
            manifests=manifests, preflight=preflight, calibration_id="calibration-a",
        )

    assert result["status"] == "unknown"
    assert message in result["message"]


def test_q22_advisory_aggregate_rejects_report_scope_digest_mismatch(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    scope_digest = "8" * 64
    reports = [
        _shard_report(0, ["fettle/a.py"], scope_digest=scope_digest),
        _shard_report(1, ["fettle/b.py"], scope_digest="9" * 64),
    ]
    manifests = [
        {
            "shard_index": index, "shard_count": 2, "revision": "a" * 40,
            "digest": report["manifest_digest"], "files": report["files_tested"],
            "ranges": report["line_ranges"],
        }
        for index, report in enumerate(reports)
    ]

    with patch("fettle.mutation_test._revision", return_value="a" * 40):
        result = aggregate_shards(
            str(tmp_path), reports, ["fettle/a.py", "fettle/b.py"], [], 2, 70,
            manifests=manifests, advisory=True, scope_digest=scope_digest,
        )

    assert result["status"] == "unknown"
    assert result["message"] == "Shard 1 scope digest differs from advisory scope"


def test_shard_attempt_selection_replaces_timeout_with_completed_replay():
    timeout = {
        "status": "tool_error", "shard_index": 0, "shard_count": 2,
        "revision": "a" * 40, "message": "Mutation run timed out", "run_attempt": 1,
    }
    completed = {**_shard_report(0, ["fettle/a.py"]), "run_attempt": 2}
    other = _shard_report(1, ["fettle/b.py"])

    selected = select_shard_attempts([timeout, completed, other], 2)

    assert selected == [completed, other]


def test_shard_attempt_selection_rejects_conflicting_completed_replays():
    first = _shard_report(0, ["fettle/a.py"], shard_count=1)
    conflicting = _shard_report(0, ["fettle/a.py"], shard_count=1, killed=7, survived=2)

    with pytest.raises(ValueError, match="conflicting completed attempts"):
        select_shard_attempts([first, conflicting], 1)


def test_shard_attempt_selection_requires_one_completed_attempt_per_index():
    timeout = {
        "status": "tool_error", "shard_index": 0, "shard_count": 1,
        "revision": "a" * 40, "message": "Mutation run timed out",
    }

    with pytest.raises(ValueError, match="no completed attempt"):
        select_shard_attempts([timeout], 1)


def test_bounded_attempt_selection_records_timeout_supersession():
    first = {
        "status": "tool_error", "partial": True, "revision": "a" * 40,
        "shard_index": 0, "shard_count": 1, "run_id": "900", "run_attempt": "1",
        "fresh_execution": True,
    }
    second = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "revision": "a" * 40, "run_id": "900", "run_attempt": "2",
        "fresh_execution": True,
    }

    selected, record = select_bounded_shard_attempts([second, first], 1, run_id="900")

    assert selected == [second]
    assert record["status"] == "completed"
    assert record["selections"][0]["selected_attempt"] == "2"
    assert record["selections"][0]["superseded_attempt"] == "1"
    assert record["selections"][0]["reason"] == "completed_attempt_2_supersedes_non_completed_attempt_1"
    assert record["selections"][0]["selected_digest"] == _canonical_digest(second)
    assert record["selections"][0]["superseded_digest"] == _canonical_digest(first)


def test_bounded_attempt_selection_uses_validated_artifact_lineage_for_partial_report():
    first = {
        "status": "tool_error", "partial": True, "revision": "a" * 40,
        "shard_index": 0, "shard_count": 1,
    }
    second = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "revision": "a" * 40, "run_id": "900", "run_attempt": "2",
        "fresh_execution": True,
    }

    selected, record = select_bounded_shard_attempts(
        [first, second], 1, run_id="900",
        report_sources=[
            "d4-shard-report-900-1-0/mutation-report.json",
            "d4-shard-report-900-2-0/mutation-report.json",
        ],
    )

    assert selected == [second]
    assert record["selections"][0]["selected_attempt"] == "2"
    assert record["selections"][0]["superseded_attempt"] == "1"
    assert record["selections"][0]["superseded_digest"] == _canonical_digest(first)


def test_bounded_attempt_selection_accepts_provider_retained_attempt_2_only():
    second = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "run_id": "900", "run_attempt": "2", "fresh_execution": True,
    }

    selected, record = select_bounded_shard_attempts(
        [second], 1, run_id="900",
        report_sources=["d4-shard-report-900-2-0/mutation-report.json"],
    )

    assert selected == [second]
    assert record["selections"][0]["selected_attempt"] == "2"
    assert record["selections"][0]["superseded_attempt"] == "1"
    assert record["selections"][0]["superseded_digest"] is None
    assert record["selections"][0]["reason"] == "provider_retained_attempt_2"


def test_bounded_attempt_selection_accepts_pr_advisory_artifact_lineage():
    report = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "run_id": "900", "run_attempt": "1", "fresh_execution": True,
    }

    selected, _ = select_bounded_shard_attempts(
        [report], 1, run_id="900",
        report_sources=["mutation-pr-shard-900-1-0/mutation-report.json"],
    )

    assert selected == [report]


@pytest.mark.parametrize(
    ("shard_count", "provider_nests_artifacts"),
    [(1, False), (2, True)],
)
def test_pr_advisory_selection_accepts_single_and_multi_artifact_download_layouts(
    tmp_path, shard_count, provider_nests_artifacts,
):
    """The report-owned lineage directory survives either provider layout."""
    reports = []
    for index in range(shard_count):
        artifact = f"mutation-pr-shard-900-1-{index}"
        lineage = tmp_path / artifact
        if provider_nests_artifacts:
            lineage /= artifact
        lineage.mkdir(parents=True)
        report = {
            **_shard_report(index, [f"fettle/{index}.py"], shard_count=shard_count),
            "run_id": "900", "run_attempt": "1", "fresh_execution": True,
        }
        (lineage / "mutation-report.json").write_text(
            json.dumps(report), encoding="utf-8",
        )
        reports.append(report)

    report_paths = sorted(tmp_path.rglob("mutation-report.json"))
    selected, _ = select_bounded_shard_attempts(
        [json.loads(path.read_text(encoding="utf-8")) for path in report_paths],
        shard_count,
        run_id="900",
        report_sources=[str(path) for path in report_paths],
    )

    assert selected == reports


def test_pr_advisory_nested_layout_selects_attempt_2_and_reused_report(tmp_path):
    """A provider directory may wrap fresh lineage while reused reports stay numeric."""
    fresh = {
        **_shard_report(0, ["fettle/a.py"], shard_count=2),
        "run_id": "900", "run_attempt": "2", "fresh_execution": True,
    }
    artifact = "mutation-pr-shard-900-2-0"
    fresh_path = tmp_path / artifact / artifact / "mutation-report.json"
    fresh_path.parent.mkdir(parents=True)
    fresh_path.write_text(json.dumps(fresh), encoding="utf-8")
    reused = {
        **_shard_report(1, ["fettle/b.py"], shard_count=2),
        "reuse_provenance": {"source_run_id": "899", "source_run_attempt": "1"},
    }
    reused_path = tmp_path / "1" / "mutation-report.json"
    reused_path.parent.mkdir()
    reused_path.write_text(json.dumps(reused), encoding="utf-8")
    report_paths = sorted(tmp_path.rglob("mutation-report.json"))

    selected, record = select_bounded_shard_attempts(
        [json.loads(path.read_text(encoding="utf-8")) for path in report_paths],
        2,
        run_id="900",
        allow_successful_reuse=True,
        report_sources=[str(path) for path in report_paths],
    )

    assert selected == [fresh, reused]
    assert record["selections"][0]["reason"] == "provider_retained_attempt_2"
    assert record["selections"][1]["reason"] == "validated_successful_run_reuse"


def test_pr_advisory_single_retained_artifact_cannot_complete_multi_shard_run(tmp_path):
    """Preserved lineage does not let one retained report satisfy two shards."""
    report = {
        **_shard_report(0, ["fettle/a.py"], shard_count=2),
        "run_id": "900", "run_attempt": "1", "fresh_execution": True,
    }
    report_path = tmp_path / "mutation-pr-shard-900-1-0" / "mutation-report.json"
    report_path.parent.mkdir()
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(ValueError, match="shard 1 has no attempt report"):
        select_bounded_shard_attempts(
            [report],
            2,
            run_id="900",
            report_sources=[str(report_path)],
        )


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("unexpected/mutation-report.json", "artifact lineage is malformed"),
        ("d4-shard-report-901-1-0/mutation-report.json", "conflicting run lineage"),
        ("d4-shard-report-900-2-0/mutation-report.json", "conflicting attempt lineage"),
        ("d4-shard-report-900-1-1/mutation-report.json", "conflicting shard lineage"),
    ],
)
def test_bounded_attempt_selection_rejects_artifact_lineage_conflicts(source, message):
    report = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "run_id": "900", "run_attempt": "1", "fresh_execution": True,
    }

    with pytest.raises(ValueError, match=message):
        select_bounded_shard_attempts(
            [report], 1, run_id="900", report_sources=[source],
        )


@pytest.mark.parametrize(
    ("reports", "message"),
    [
        ([{"status": "completed", "shard_index": 0, "shard_count": 1,
           "revision": "a" * 40, "run_id": "900", "run_attempt": "3",
           "fresh_execution": True}], "attempt 3 is outside the bounded policy"),
        ([{"status": "completed", "shard_index": 0, "shard_count": 1,
           "revision": "a" * 40, "run_id": "900", "run_attempt": "2",
           "fresh_execution": True}], "attempt 2 has no attempt 1 to supersede"),
    ],
)
def test_bounded_attempt_selection_rejects_unbounded_or_orphan_replay(reports, message):
    with pytest.raises(ValueError, match=message):
        select_bounded_shard_attempts(reports, 1, run_id="900")


def test_bounded_attempt_selection_rejects_two_completed_reports():
    first = {**_shard_report(0, ["fettle/a.py"], shard_count=1),
             "run_id": "900", "run_attempt": "1", "fresh_execution": True}
    second = {**first, "run_attempt": "2"}

    with pytest.raises(ValueError, match="two completed reports"):
        select_bounded_shard_attempts([first, second], 1, run_id="900")


def test_bounded_attempt_selection_keeps_completed_attempt_1_over_failed_attempt_2():
    first = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "run_id": "900", "run_attempt": "1", "fresh_execution": True,
    }
    second = {
        "status": "tool_error", "partial": True, "revision": "a" * 40,
        "shard_index": 0, "shard_count": 1, "run_id": "900", "run_attempt": "2",
        "fresh_execution": True,
    }

    selected, record = select_bounded_shard_attempts([first, second], 1, run_id="900")

    assert selected == [first]
    assert record["selections"][0]["selected_attempt"] == "1"
    assert record["selections"][0]["superseded_attempt"] is None
    assert record["selections"][0]["reason"] == (
        "completed_attempt_1_retained_over_non_completed_attempt_2"
    )


def test_bounded_attempt_selection_rejects_lineage_mismatch():
    first = {"status": "tool_error", "revision": "a" * 40, "shard_index": 0,
             "shard_count": 1, "run_id": "900", "run_attempt": "1",
             "fresh_execution": True}
    second = {**_shard_report(0, ["fettle/a.py"], shard_count=1),
              "revision": "b" * 40, "run_id": "900", "run_attempt": "2",
              "fresh_execution": True}

    with pytest.raises(ValueError, match="conflicting revision"):
        select_bounded_shard_attempts([first, second], 1, run_id="900")


def test_bounded_attempt_selection_accepts_validated_successful_run_reuse():
    reused = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "reuse_provenance": {"source_run_id": "899", "source_run_attempt": "1"},
    }

    selected, record = select_bounded_shard_attempts(
        [reused], 1, run_id="900", allow_successful_reuse=True,
    )

    assert selected == [reused]
    assert record["selections"][0]["reason"] == "validated_successful_run_reuse"


def test_bounded_attempt_selection_rejects_fresh_reuse_collision():
    reused = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "reuse_provenance": {"source_run_id": "899", "source_run_attempt": "1"},
    }
    fresh = {
        **_shard_report(0, ["fettle/a.py"], shard_count=1),
        "run_id": "900", "run_attempt": "1", "fresh_execution": True,
    }

    with pytest.raises(ValueError, match="conflicting fresh and reused reports"):
        select_bounded_shard_attempts(
            [reused, fresh], 1, run_id="900", allow_successful_reuse=True,
        )


def test_saved_257_report_gap_is_resolved_by_bounded_selection():
    gap = Path(__file__).parent / "fixtures/mutation_d4_rerun_gap.json"
    shape = json.loads(gap.read_text(encoding="utf-8"))
    target = shape["target_shard"]
    reports = []
    for index in range(256):
        report = {
            **_shard_report(index, ["fettle/a.py"], shard_count=256),
            "run_id": "900", "run_attempt": "1", "fresh_execution": True,
        }
        reports.append(report)
    reports[target] = {
        **reports[target], "status": "tool_error", "partial": True,
        "message": shape["target_reports"][1]["message"],
    }
    reports.append({
        **_shard_report(target, ["fettle/a.py"], shard_count=256),
        "run_id": "900", "run_attempt": "2", "fresh_execution": True,
    })

    selected, record = select_bounded_shard_attempts(reports, 256, run_id="900")

    assert len(reports) == shape["report_count"]
    assert len(selected) == 256
    assert selected[target]["run_attempt"] == "2"
    assert record["selections"][target]["superseded_attempt"] == "1"


def test_shard_subset_selection_accepts_only_explicit_stage_members():
    first = {"shard_index": 8, "shard_count": 256, "status": "completed"}
    second = {"shard_index": 27, "shard_count": 256, "status": "completed"}

    assert select_shard_subset_attempts([second, first], 256, [8, 27]) == [first, second]


def test_shard_subset_selection_rejects_missing_or_conflicting_stage_attempts():
    report = {"shard_index": 8, "shard_count": 256, "status": "completed", "killed": 1}

    with pytest.raises(ValueError, match="shard 27 has no completed attempt"):
        select_shard_subset_attempts([report], 256, [8, 27])
    with pytest.raises(ValueError, match="conflicting completed attempts"):
        select_shard_subset_attempts([report, {**report, "killed": 2}], 256, [8])


def test_replay_matrix_selects_only_incomplete_initial_shards():
    completed = _shard_report(0, ["fettle/a.py"])
    timeout = {
        "status": "tool_error", "shard_index": 1, "shard_count": 2,
        "revision": "a" * 40, "message": "Mutation run timed out",
    }

    result = prepare_shard_replay_matrix([completed, timeout], 2)

    assert result["matrix"] == {"shard": [1]}
    assert result["shard_count"] == 1


def test_replay_matrix_selects_missing_initial_shard_after_terminal_matrix():
    result = prepare_shard_replay_matrix([_shard_report(0, ["fettle/a.py"])], 2)

    assert result["matrix"] == {"shard": [1]}
    assert result["shard_count"] == 1


def test_replay_matrix_selects_all_shards_when_setup_retains_no_reports():
    result = prepare_shard_replay_matrix([], 2)

    assert result["matrix"] == {"shard": [0, 1]}
    assert result["shard_count"] == 2


def test_replay_matrix_rejects_duplicate_report_when_other_shards_are_missing():
    report = _shard_report(0, ["fettle/a.py"], shard_count=3)

    with pytest.raises(ValueError, match=r"shard report 0 has invalid or duplicated identity"):
        prepare_shard_replay_matrix([report, report], 3)


def test_aggregate_shards_rejects_overlapping_source_ranges(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a\nb\n")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    reports = [_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/a.py"])]
    reports[0]["line_ranges"] = [{"file": "fettle/a.py", "start": 1, "end": 2}]
    reports[1]["line_ranges"] = [{"file": "fettle/a.py", "start": 2, "end": 2}]

    result = aggregate_shards(str(tmp_path), reports, ["fettle/"], [], 2, 70)

    assert result["status"] == "unknown"
    assert "exactly cover" in result["message"]


def test_aggregate_shards_rejects_wrong_checkout_revision(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("a")
    (tmp_path / "fettle/b.py").write_text("b")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    (tmp_path / "tests/test_b.py").write_text("import fettle.b\n")
    reports = [_shard_report(0, ["fettle/a.py"]), _shard_report(1, ["fettle/b.py"])]

    with patch("fettle.mutation_test._run", return_value=_proc(out="b" * 40 + "\n")):
        result = aggregate_shards(str(tmp_path), reports, ["fettle/"], [], 2, 70)

    assert result["status"] == "unknown"
    assert "checkout" in result["message"]


def _d4_fixture(tmp_path):
    (tmp_path / "fettle").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "fettle/a.py").write_text("\n".join(f"VALUE_{index} = {index}" for index in range(256)) + "\n")
    (tmp_path / "tests/test_a.py").write_text("import fettle.a\n")
    reports = []
    manifests = []
    corpus = []
    for index in range(256):
        manifest = {
            "schema_version": "1", "revision": "a" * 40,
            "shard_index": index, "shard_count": 256, "files": ["fettle/a.py"],
            "ranges": [{"file": "fettle/a.py", "start": index + 1, "end": index + 1}],
        }
        manifest["digest"] = _canonical_digest(manifest)
        manifests.append(manifest)
        corpus.append({"fingerprint": f"{index:064x}", "shard_index": index})
        reports.append(_shard_report(
            index, ["fettle/a.py"], shard_count=256,
            tests_run=["tests/test_a.py"], line_ranges=manifest["ranges"],
            manifest_digest=manifest["digest"], calibration_id="d4-fixture",
            run_id="900", run_attempt="1", job_id=str(10_000 + index),
            container_digest="sha256:" + "f" * 64,
            runner_image_version="20261001.1", fresh_execution=True,
            non_killed=[], survived=0, timeout=0, suspicious=0, untested=0,
        ))
    preflight = {
        "status": "completed", "passed": True, "revision": "a" * 40,
        "shard_count": 256, "generated": 256, "canonicalized": 256, "collisions": 0,
        "corpus": corpus, "fingerprints": [item["fingerprint"] for item in corpus],
        "corpus_digest": _canonical_digest(corpus),
        "manifest_digests": [manifest["digest"] for manifest in manifests],
    }
    digest = _canonical_digest(preflight)
    for report in reports:
        report["preflight_digest"] = digest
        report["preflight_corpus_digest"] = preflight["corpus_digest"]
        report["corpus_digest"] = _canonical_digest([
            item for item in corpus if item["shard_index"] == report["shard_index"]
        ])
    corpus_identity = {
        "schema_version": "1", "kind": "d4_corpus_identity",
        "container_digest": reports[0]["container_digest"],
    }
    corpus_identity["digest"] = _canonical_digest(corpus_identity)
    return reports, manifests, preflight, corpus_identity


@pytest.mark.parametrize(
    ("change", "category", "shard"),
    [
        (lambda reports: reports[4].update(run_id="901"), "lineage", 4),
        (lambda reports: reports[5].update(run_attempt="2"), "lineage", 5),
        (lambda reports: reports.pop(6), "missing", 6),
        (lambda reports: reports.append(deepcopy(reports[7])), "duplicates", 7),
        (lambda reports: reports[8].update(status="tool_error", checkpoint_only=True), "malformed", 8),
        (lambda reports: reports[9].update(reuse_provenance={"run_id": "899"}), "not_fresh", 9),
        (lambda reports: reports[10].update(fresh_execution=False), "not_fresh", 10),
    ],
)
def test_d4_aggregate_rejects_incomplete_or_unrelated_reports(tmp_path, change, category, shard):
    reports, manifests, preflight, corpus_identity = _d4_fixture(tmp_path)
    change(reports)

    result = aggregate_d4_shards(
        str(tmp_path), reports, ["fettle/"], [], 70,
        run_id="900", run_attempt="1", d4_id="d4-fixture",
        manifests=manifests, preflight=preflight, corpus_identity=corpus_identity,
        test_mappings={"fettle/a.py": ["tests/test_a.py"]},
    )

    assert result["status"] == "unknown"
    assert shard in result["offending_shards"][category]
    assert result["reused_shards"] == []


def test_d4_aggregate_accepts_exact_fresh_lineage_and_preserves_outcomes(tmp_path):
    reports, manifests, preflight, corpus_identity = _d4_fixture(tmp_path)

    with patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40 + "\n")):
        result = aggregate_d4_shards(
            str(tmp_path), reports, ["fettle/"], [], 70,
            run_id="900", run_attempt="1", d4_id="d4-fixture",
            manifests=manifests, preflight=preflight, corpus_identity=corpus_identity,
            test_mappings={"fettle/a.py": ["tests/test_a.py"]},
        )

    assert result["status"] == "completed"
    assert result["reused_shards"] == []
    assert len(result["fresh_execution"]) == 256
    assert result["killed"] == sum(report["killed"] for report in reports)
    assert result["non_killed"] == []


def test_d4_aggregate_accepts_one_bounded_failed_job_rerun(tmp_path):
    reports, manifests, preflight, corpus_identity = _d4_fixture(tmp_path)
    placeholders = []
    for index in (97, 99):
        placeholders.append({
            "status": "tool_error", "partial": True, "revision": "a" * 40,
            "shard_index": index, "shard_count": 256, "run_id": "900",
            "run_attempt": "1", "fresh_execution": True,
        })
        reports[index]["run_attempt"] = "2"
    reports.extend(placeholders)

    with patch("fettle.mutation_test._run", return_value=_proc(out="a" * 40 + "\n")):
        result = aggregate_d4_shards(
            str(tmp_path), reports, ["fettle/"], [], 70,
            run_id="900", run_attempt="2", d4_id="d4-fixture",
            manifests=manifests, preflight=preflight, corpus_identity=corpus_identity,
            test_mappings={"fettle/a.py": ["tests/test_a.py"]},
        )

    assert result["status"] == "completed"
    assert result["accepted_attempts"] == ["1", "2"]
    assert result["fresh_execution"][97]["run_attempt"] == "2"
    assert len(result["attempt_selection"]["selections"]) == 256
    assert result["attempt_selection"]["selections"][97]["superseded_attempt"] == "1"


def test_d4_aggregate_rejects_more_than_one_failed_job_rerun(tmp_path):
    reports, manifests, preflight, corpus_identity = _d4_fixture(tmp_path)

    result = aggregate_d4_shards(
        str(tmp_path), reports, ["fettle/"], [], 70,
        run_id="900", run_attempt="3", d4_id="d4-fixture",
        manifests=manifests, preflight=preflight, corpus_identity=corpus_identity,
        test_mappings={"fettle/a.py": ["tests/test_a.py"]},
    )

    assert result["status"] == "unknown"
    assert result["message"] == "D4 permits at most one bounded failed-job rerun"


@pytest.mark.parametrize("report_attempt", ["0", "x"])
def test_d4_aggregate_rejects_invalid_report_attempt(tmp_path, report_attempt):
    reports, manifests, preflight, corpus_identity = _d4_fixture(tmp_path)
    reports[11]["run_attempt"] = report_attempt

    result = aggregate_d4_shards(
        str(tmp_path), reports, ["fettle/"], [], 70,
        run_id="900", run_attempt="2", d4_id="d4-fixture",
        manifests=manifests, preflight=preflight, corpus_identity=corpus_identity,
        test_mappings={"fettle/a.py": ["tests/test_a.py"]},
    )

    assert result["offending_shards"]["lineage"] == [11]


def test_d4_aggregate_rejects_duplicate_completed_attempts(tmp_path):
    reports, manifests, preflight, corpus_identity = _d4_fixture(tmp_path)
    rerun = deepcopy(reports[12])
    rerun["run_attempt"] = "2"
    reports.append(rerun)

    result = aggregate_d4_shards(
        str(tmp_path), reports, ["fettle/"], [], 70,
        run_id="900", run_attempt="2", d4_id="d4-fixture",
        manifests=manifests, preflight=preflight, corpus_identity=corpus_identity,
        test_mappings={"fettle/a.py": ["tests/test_a.py"]},
    )

    assert result["offending_shards"]["duplicates"] == [12]


def test_d4_aggregate_rejects_report_container_outside_sealed_identity(tmp_path):
    reports, manifests, preflight, corpus_identity = _d4_fixture(tmp_path)
    reports[12]["container_digest"] = "sha256:" + "e" * 64

    result = aggregate_d4_shards(
        str(tmp_path), reports, ["fettle/"], [], 70,
        run_id="900", run_attempt="1", d4_id="d4-fixture",
        manifests=manifests, preflight=preflight, corpus_identity=corpus_identity,
        test_mappings={"fettle/a.py": ["tests/test_a.py"]},
    )

    assert result["status"] == "unknown"
    assert result["offending_shards"]["identity"] == [12]


def test_d4_evidence_index_digests_round_trip(tmp_path):
    root = Path(__file__).parents[1]
    retained = tmp_path / "mutation-report.json"
    retained.write_bytes(b'{"status":"completed"}\n')

    index = build_d4_evidence_index(
        str(root), [("d4-aggregate-900-1", retained)],
        run_id="900", run_attempt="1",
        dispatch_timestamp="2026-11-03T00:00:00Z",
        complete_timestamp="2026-11-03T01:00:00Z",
        policy_digest="a" * 64, corpus_identity_digest="b" * 64,
    )

    entry = index["files"][0]
    assert entry["sha256"] == __import__("hashlib").sha256(retained.read_bytes()).hexdigest()
    assert entry["size"] == retained.stat().st_size
    content = {key: value for key, value in index.items() if key != "content_digest"}
    assert index["content_digest"] == _canonical_digest(content)


def _forbid_real_mutation_run(root, cfg):
    pytest.fail(f"CLI fell through to a real mutation run against {root}")


def test_write_d4_corpus_identity_cli_writes_canonical_identity(
    tmp_path, monkeypatch, capsys,
):
    root = Path(__file__).parents[1]
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True,
    ).stdout.strip()
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    manifests = []
    for index in range(256):
        manifest = {
            "schema_version": "1", "revision": revision,
            "shard_index": index, "shard_count": 256,
            "files": ["fettle/mutation_test.py"],
            "ranges": [{"file": "fettle/mutation_test.py", "start": 1, "end": 1}],
        }
        manifest["digest"] = _canonical_digest(manifest)
        manifests.append(manifest)
        (manifests_dir / f"partition-{index}.json").write_text(
            json.dumps(manifest) + "\n", encoding="utf-8",
        )
    preflight = {
        "status": "completed", "passed": True, "revision": revision,
        "shard_count": 256, "generated": 1, "canonicalized": 1, "collisions": 0,
        "fingerprints": ["a" * 64], "corpus_digest": "b" * 64,
        "manifest_digests": [manifest["digest"] for manifest in manifests],
    }
    preflight_path = tmp_path / "mutation-preflight.json"
    preflight_path.write_text(json.dumps(preflight) + "\n", encoding="utf-8")
    identity_path = tmp_path / "corpus-identity.json"

    from fettle.config import load_config

    mutation = load_config(str(root))["mutation"]
    expected = build_d4_corpus_identity(str(root), mutation, manifests, preflight)
    # Real-root CLI test: a routing mutant must fail fast, never mutate this checkout.
    monkeypatch.setattr("fettle.mutation_test.run_mutation_test", _forbid_real_mutation_run)
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--root", str(root),
        "--write-d4-corpus-identity", str(identity_path),
        "--aggregate-scope", str(manifests_dir),
        "--aggregate-preflight-evidence", str(preflight_path), "--json",
    ])

    assert main() == 0
    written = json.loads(identity_path.read_text(encoding="utf-8"))
    assert written == expected
    assert json.loads(capsys.readouterr().out) == expected
    assert written["kind"] == "d4_corpus_identity"
    content = {key: value for key, value in written.items() if key != "digest"}
    assert written["digest"] == _canonical_digest(content)


def test_capacity_plan_cli_returns_after_writing_non_status_output(
    tmp_path, monkeypatch, capsys,
):
    root = Path(__file__).parents[1]
    preflight = tmp_path / "preflight.json"
    history = tmp_path / "history.json"
    predictions = tmp_path / "predictions.json"
    manifests = tmp_path / "manifests"
    plan = tmp_path / "plan.json"
    manifests.mkdir()
    (manifests / "partition-0.json").write_text("{}\n", encoding="utf-8")
    preflight.write_text("{}\n", encoding="utf-8")
    history.write_text(
        json.dumps({"measured_files": [], "source": {}}) + "\n", encoding="utf-8",
    )
    predictions.write_text("{}\n", encoding="utf-8")
    expected = {"schema_version": "1", "kind": "capacity_validation_plan"}
    monkeypatch.setattr("fettle.mutation_test.load_partition_manifest", lambda path: {})
    monkeypatch.setattr(
        "fettle.mutation_test.build_capacity_validation_plan", lambda *args, **kwargs: expected,
    )
    monkeypatch.setattr("fettle.mutation_test.run_mutation_test", _forbid_real_mutation_run)
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--root", str(root), "--capacity-plan", str(plan),
        "--retained-preflight", str(preflight), "--capacity-experiment-id", "experiment-a",
        "--capacity-history", str(history), "--capacity-predictions", str(predictions),
        "--capacity-manifests", str(manifests), "--json",
    ])

    assert main() == 0
    assert json.loads(plan.read_text(encoding="utf-8")) == expected
    assert json.loads(capsys.readouterr().out) == expected


def test_capacity_unit_cli_returns_after_writing_non_status_output(
    tmp_path, monkeypatch, capsys,
):
    root = Path(__file__).parents[1]
    result_path = tmp_path / "result.json"
    expected = {"schema_version": "1", "kind": "capacity_validation_unit_result"}
    monkeypatch.setattr(
        "fettle.mutation_test.run_capacity_validation_unit", lambda *args, **kwargs: expected,
    )
    monkeypatch.setattr("fettle.mutation_test.run_mutation_test", _forbid_real_mutation_run)
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--root", str(root), "--capacity-unit", "0",
        "--capacity-plan", str(tmp_path / "plan.json"),
        "--retained-preflight", str(tmp_path / "preflight.json"),
        "--capacity-result", str(result_path), "--json",
    ])

    assert main() == 0
    assert json.loads(result_path.read_text(encoding="utf-8")) == expected
    assert json.loads(capsys.readouterr().out) == expected


def test_d4_evidence_index_cli_builds_appends_and_redigests(tmp_path, monkeypatch, capsys):
    root = Path(__file__).parents[1]
    retained = tmp_path / "retained"
    aggregate = retained / "aggregate"
    aggregate.mkdir(parents=True)
    (aggregate / "d4-mutation-report.json").write_text(
        json.dumps({"policy_digest": "a" * 64}) + "\n", encoding="utf-8"
    )
    gate = retained / "gate"
    gate.mkdir()
    (gate / "mutation-report.json").write_text("{}\n", encoding="utf-8")
    corpus = tmp_path / "corpus-identity.json"
    corpus.write_text(json.dumps({"digest": "b" * 64}) + "\n", encoding="utf-8")
    index_path = tmp_path / "d4-evidence-index.json"
    monkeypatch.setattr("fettle.mutation_test.run_mutation_test", _forbid_real_mutation_run)
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--root", str(root), "--d4-evidence-index", str(index_path),
        "--d4-retained-files", str(retained), "--d4-run-id", "900",
        "--d4-run-attempt", "1", "--d4-dispatch-timestamp", "2026-11-03T00:00:00Z",
        "--d4-complete-timestamp", "2026-11-03T01:00:00Z",
        "--d4-corpus-identity", str(corpus), "--json",
    ])
    assert main() == 0
    capsys.readouterr()

    pages = tmp_path / "provider-artifacts.json"
    pages.write_text(json.dumps([
        {"artifacts": [
            {"id": 2, "name": "unrelated"},
            {"id": 1, "name": "d4-gate-report-900-1"},
        ]},
    ]), encoding="utf-8")
    monkeypatch.setattr("sys.argv", [
        "mutation_test", "--root", str(root), "--d4-evidence-index", str(index_path),
        "--d4-retained-files", str(pages), "--json",
    ])
    assert main() == 0
    index = json.loads(index_path.read_text(encoding="utf-8"))
    assert index["provider_artifacts"] == [{"id": 1, "name": "d4-gate-report-900-1"}]
    content = {key: value for key, value in index.items() if key != "content_digest"}
    assert index["content_digest"] == _canonical_digest(content)


def test_d4_admission_requires_projected_p95_plus_reserve():
    manifests = [{"shard_index": index, "files": ["fettle/a.py"]} for index in range(256)]
    ledger = _projection_ledger(manifests, durations=(100.0, 110.0, 120.0))
    projected = sum(120.0 + index for index in range(256)) / 60

    below = evaluate_d4_admission(ledger, projected + 1199.99)
    exact = evaluate_d4_admission(ledger, projected + 1200)

    assert below["passed"] is False
    assert exact["passed"] is True
    assert exact["derivation"] == f"{projected:.6f} + 1200 = {projected + 1200:.6f} runner-minutes"


def test_stability_requires_three_identical_completed_full_reports():
    result = evaluate_stability(
        [_stable_report(duration_ms=value) for value in (900, 1000, 2_100_000)],
        run_ids=["1", "2", "3"],
    )

    assert result["status"] == "stable"
    assert result["baseline"]["score"] == 88.9
    assert result["baseline"]["run_ids"] == ["1", "2", "3"]
    assert result["baseline"]["max_duration_ms"] == 2_100_000


@pytest.mark.parametrize(
    "reports,error",
    [
        ([_stable_report()] * 2, "exactly three"),
        ([_stable_report(), _stable_report(status="tool_error"), _stable_report()], "not completed"),
        ([_stable_report(), _stable_report(killed=7, survived=2, score=77.8, non_killed=[
            {**_stable_report()["non_killed"][0], "fingerprint": "e" * 64},
            _stable_report()["non_killed"][1],
            {**_stable_report()["non_killed"][0], "fingerprint": "f" * 64, "engine_id": "11"},
        ]), _stable_report()], "outcomes differ"),
        ([_stable_report(), _stable_report(revision="b" * 40), _stable_report()], "revisions differ"),
        ([_stable_report(), _stable_report(test_runner="pytest"), _stable_report()], "unsupported test runner"),
        ([_stable_report(), _stable_report(tests_run=["tests/test_b.py"]), _stable_report()], "execution scopes differ"),
        ([_stable_report(), _stable_report(tests_run=[]), _stable_report()], "invalid targeted tests"),
        ([_stable_report(), _stable_report(line_ranges=[{"file": "fettle/a.py", "start": 2, "end": 2}]), _stable_report()], "execution scopes differ"),
        ([_stable_report(), _stable_report(duration_ms=2_100_001), _stable_report()], "runtime bound"),
    ],
)
def test_stability_rejects_incomplete_or_inconsistent_evidence(reports, error):
    result = evaluate_stability(reports, run_ids=["1", "2", "3"])

    assert result["status"] == "unstable"
    assert error in result["errors"][0]


def test_mutation_child_env_never_carries_credentials():
    """2026-08 audit: mutation/canary subprocesses inherited the full env."""
    from fettle.mutation_test import _ENV, _SENSITIVE_ENV

    for key in _ENV:
        assert not any(marker in key.upper() for marker in _SENSITIVE_ENV), key
    assert "PATH" in _ENV  # the curated key survives
