"""P34 mutation testing with bounded, fail-visible mutmut evidence."""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import signal
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unicodedata
import uuid
import math
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

from fettle import __version__
from fettle.evidence import (
    EvidenceArtifact,
    EvidenceValidationContext,
    EvidenceValidationResult,
    ResultState,
    Validity,
    validate_artifact,
)
from fettle.runtime_secret_guard import redact_secrets

MUTMUT_VERSION = "2.5.1"
_STATES = ("killed", "survived", "timeout", "suspicious", "untested", "skipped")
_CACHE_STATES = {
    "ok_killed": "killed",
    "bad_survived": "survived",
    "bad_timeout": "timeout",
    "ok_suspicious": "suspicious",
    "untested": "untested",
    "skipped": "skipped",
}
_SENSITIVE_ENV = ("TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "API_KEY",
                  "ACCESS_KEY", "PRIVATE_KEY")
_ENV = {
    **{k: v for k, v in os.environ.items()
       # Mutation/canary children run git + pytest only — they never need
       # credentials the CI job env may carry (2026-08 audit).
       if not any(marker in k.upper() for marker in _SENSITIVE_ENV)},
    "PATH": os.pathsep.join((
        str(Path(sys.executable).parent),
        os.path.expanduser("~/.local/bin"),
        os.environ.get("PATH", ""),
    )),
}
_STABILITY_RUNTIME_MS = 35 * 60 * 1000
_TEST_RUNNER = "python -m pytest -x --assert=plain {mapped_tests}"
_MAX_SHOW_BYTES = 50 * 1024 * 1024
_PARTITION_SCHEMA_VERSION = "1"
_MUTATION_CACHE_SCHEMA_VERSION = "1"
_CHECKPOINT_SCHEMA_VERSION = "1"
_CAPACITY_PLAN_SCHEMA_VERSION = "2"
_CAPACITY_RESULT_SCHEMA_VERSION = "1"
_MUTATION_WATCH_NAMES = (
    ".fettle.toml", "pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini",
    "uv.lock", "poetry.lock", "Pipfile.lock", "requirements.txt", "requirements-dev.txt",
)
_MUTATION_CACHE_DIR = Path(".fettle/mutation-cache")
_D4_SHARD_COUNT = 256
_D4_ENGINE_BUDGET_SECONDS = 20_100
_D4_CONTAINER_DIGEST = "sha256:3cd9086bdb30f7c9bc08a3fa621d9842e0d3f6f9291aeb4677e0547817c10b12"


def _run(argv: list[str], root: str, timeout: int) -> subprocess.CompletedProcess[str]:
    if argv[:2] == ["mutmut", "run"]:
        return _run_mutmut_process(argv, root, timeout)
    return subprocess.run(argv, cwd=root, env=_ENV, capture_output=True, text=True, timeout=timeout)


def _git_blob_utf8(root: str, revision: str, path: str) -> str | None:
    """Read one Git blob as strict UTF-8 without newline translation."""
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", "show", f"{revision}:{path}"],
            cwd=root,
            env=_ENV,
            capture_output=True,
            timeout=10,
        )
        if result.returncode:
            return None
        return result.stdout.decode("utf-8")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def _git_commit_oid(root: str, revision: str) -> str | None:
    """Resolve one immutable commit identity without accepting ambiguous output."""
    try:
        result = subprocess.run(
            [
                "git", "--no-replace-objects", "rev-parse", "--verify",
                "--end-of-options", f"{revision}^{{commit}}",
            ],
            cwd=root,
            env=_ENV,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    oid = result.stdout.strip()
    if result.returncode or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", oid):
        return None
    return oid


def _git_path_is_added(
    root: str, revision: str, path: str, head_revision: str = "HEAD",
) -> bool | None:
    """Return whether Git reports an exact addition, or None when unprovable."""
    try:
        result = subprocess.run(
            [
                "git", "--no-replace-objects", "diff-tree", "-r", "--raw", "-z",
                "--no-abbrev", "-C50%", "--find-copies-harder", "-l0",
                revision, head_revision, "--",
            ],
            cwd=root,
            env=_ENV,
            capture_output=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode or result.stderr:
        return None
    if result.stdout and not result.stdout.endswith(b"\0"):
        return None
    fields = result.stdout.split(b"\0")
    index = 0
    records: dict[bytes, tuple[str, bytes, bytes, bytes, bytes]] = {}
    while index < len(fields) and fields[index]:
        try:
            header = fields[index].decode("ascii")
        except UnicodeDecodeError:
            return None
        parts = header.split(" ")
        if len(parts) != 5 or not parts[0].startswith(":"):
            return None
        old_mode = parts[0][1:].encode()
        new_mode, old_oid, new_oid = (part.encode() for part in parts[1:4])
        status = parts[4]
        if (
            len(old_mode) != 6 or len(new_mode) != 6
            or any(byte not in b"01234567" for byte in old_mode + new_mode)
            or len(old_oid) not in {40, 64} or len(new_oid) != len(old_oid)
            or any(byte not in b"0123456789abcdef" for byte in old_oid + new_oid)
        ):
            return None
        index += 1
        if status.startswith(("R", "C")) and (
            len(status) != 4 or not status[1:].isdigit() or int(status[1:]) > 100
        ):
            return None
        if status.startswith(("R", "C")):
            if index + 1 >= len(fields) or not fields[index] or not fields[index + 1]:
                return None
            changed_path = fields[index + 1]
            index += 2
        elif status in {"A", "D", "M", "T"}:
            if index >= len(fields) or not fields[index]:
                return None
            changed_path = fields[index]
            index += 1
        else:
            return None
        if changed_path in records:
            return None
        records[changed_path] = (status, old_mode, new_mode, old_oid, new_oid)
    if any(fields[index:]):
        return None
    record = records.get(path.encode("utf-8", errors="surrogateescape"))
    if record is None:
        return False
    status, old_mode, new_mode, old_oid, new_oid = record
    if status != "A":
        return False
    if old_mode != b"000000" or new_mode not in {b"100644", b"100755"}:
        return False
    if set(old_oid) != {ord("0")} or set(new_oid) == {ord("0")}:
        return None
    return True


_SOURCE_IGNORES = {
    ".fettle", ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".venv",
    "__pycache__", "build", "dist", "node_modules", "venv",
}
_MUTATION_RESIDUE_SUFFIXES = {".bak", ".orig", ".rej"}
_WINDOWS_CREATE_SUSPENDED = 0x00000004


class _MutationProcessTerminationError(OSError):
    """The mutation worker tree could not be confirmed stopped."""

    def __init__(self, message: str, *, tree_stopped: bool = False) -> None:
        super().__init__(message)
        self.tree_stopped = tree_stopped


def _attach_windows_kill_job(process: subprocess.Popen[str]) -> None:
    """Bind a Windows worker tree to a kill-on-close job object."""
    import ctypes
    from ctypes import wintypes

    class BasicLimitInformation(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimitInformation),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = ExtendedLimitInformation()
        limits.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel32.AssignProcessToJobObject(job, wintypes.HANDLE(process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        kernel32.CloseHandle(job)
        raise
    process._fettle_job_handle = job  # type: ignore[attr-defined]


def _resume_windows_process(process: subprocess.Popen[str]) -> None:
    """Resume a worker only after Job Object containment is established."""
    import ctypes
    from ctypes import wintypes

    ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    ntdll.NtResumeProcess.restype = wintypes.LONG
    status = ntdll.NtResumeProcess(wintypes.HANDLE(process._handle))
    if status != 0:
        raise OSError(f"NtResumeProcess failed with NTSTATUS 0x{status & 0xffffffff:08x}")


def _stop_unattached_windows_process(process: subprocess.Popen[str]) -> None:
    """Stop and confirm a suspended worker that could not join its Job Object."""
    try:
        process.kill()
        process.wait(timeout=10)
    except (OSError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        raise _MutationProcessTerminationError(
            f"cannot confirm unattached Windows mutation process stopped: {exc}",
            tree_stopped=False,
        ) from exc


def _close_windows_kill_job(process: subprocess.Popen[str]) -> None:
    import ctypes
    from ctypes import wintypes

    job = getattr(process, "_fettle_job_handle", None)
    if job is None:
        raise OSError("mutation process has no Windows job object")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateJobObject.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    termination_error = None
    try:
        if not kernel32.TerminateJobObject(job, 1):
            termination_error = ctypes.WinError(ctypes.get_last_error())
        wait_result = kernel32.WaitForSingleObject(job, 10_000)
        if wait_result != 0:  # WAIT_OBJECT_0
            if wait_result == 0x00000102:  # WAIT_TIMEOUT
                raise _MutationProcessTerminationError(
                    "timed out terminating Windows mutation job", tree_stopped=False,
                )
            raise _MutationProcessTerminationError(
                f"cannot confirm Windows mutation job termination: {ctypes.WinError(ctypes.get_last_error())}",
                tree_stopped=False,
            )
        if termination_error is not None:
            raise _MutationProcessTerminationError(
                f"Windows mutation job termination failed: {termination_error}", tree_stopped=True,
            )
    finally:
        kernel32.CloseHandle(job)
        process._fettle_job_handle = None  # type: ignore[attr-defined]


def _mutation_source_state(root: str) -> tuple[dict[str, tuple[bytes, int]], set[str]]:
    root_path = Path(root)
    sources: dict[str, tuple[bytes, int]] = {}
    residue: set[str] = set()
    for path in root_path.rglob("*"):
        relative = path.relative_to(root_path)
        if any(part in _SOURCE_IGNORES for part in relative.parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix == ".py":
            sources[relative.as_posix()] = (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
        if path.suffix in _MUTATION_RESIDUE_SUFFIXES:
            residue.add(relative.as_posix())
    return sources, residue


def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
    termination_error = None
    tree_stopped = False
    try:
        if os.name == "posix":
            # The session leader can exit before its workers. Kill the process
            # group even after the leader has returned so no descendant can
            # mutate source after the integrity check.
            os.killpg(process.pid, signal.SIGKILL)
        else:  # pragma: no cover - exercised by the Windows workflow
            _close_windows_kill_job(process)
        tree_stopped = True
    except ProcessLookupError:
        tree_stopped = True
    except (OSError, subprocess.SubprocessError) as exc:
        termination_error = exc
        tree_stopped = getattr(exc, "tree_stopped", False)
        try:
            process.kill()
        except ProcessLookupError:
            pass
    try:
        if process.poll() is None:
            process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        process.wait()
    if termination_error is not None:
        raise _MutationProcessTerminationError(
            f"mutation process tree termination failed: {termination_error}",
            tree_stopped=tree_stopped,
        ) from termination_error


def _restore_mutation_source_state(
    root: str,
    before_sources: dict[str, tuple[bytes, int]],
    before_residue: set[str],
    mutation_scope: set[str],
) -> tuple[str, list[str]]:
    root_path = Path(root)
    try:
        after_sources, after_residue = _mutation_source_state(root)
    except OSError as exc:
        return f"cannot verify source after mutation execution: {exc}", []
    errors = []
    restored = []
    for relative, (content, mode) in before_sources.items():
        if after_sources.get(relative) == (content, mode):
            continue
        target = root_path / relative
        backup = target.with_name(target.name + ".bak")
        try:
            observed = after_sources.get(relative)
            if observed is not None and observed[0] == content and relative in mutation_scope:
                os.chmod(target, mode)
                continue
            backup_relative = backup.relative_to(root_path).as_posix()
            if (
                backup_relative in before_residue
                or backup.is_symlink()
                or not backup.is_file()
                or backup.read_bytes() != content
            ):
                errors.append(f"{relative}: changed without a matching mutation backup")
                continue
            descriptor, temporary_name = tempfile.mkstemp(dir=target.parent, suffix=".fettle-restore")
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(temporary_name, mode)
                os.replace(temporary_name, target)
                backup.unlink()
                restored.append(relative)
            finally:
                if os.path.exists(temporary_name):
                    os.unlink(temporary_name)
        except OSError as exc:
            errors.append(f"{relative}: restoration failed ({exc})")
    try:
        restored_sources, restored_residue = _mutation_source_state(root)
    except OSError as exc:
        return f"cannot verify restored source: {exc}", restored
    if restored_sources != before_sources:
        errors.append("whole-source manifest differs after restoration")
    new_residue = sorted(restored_residue - before_residue)
    if new_residue:
        errors.append("new mutation residue remains: " + ", ".join(new_residue))
    return "; ".join(errors), restored


def _mutmut_source_scope(argv: list[str]) -> set[str]:
    prefix = "--paths-to-mutate="
    values = [argument.removeprefix(prefix) for argument in argv if argument.startswith(prefix)]
    if len(values) != 1:
        return set()
    scope = set()
    for value in values[0].split(","):
        path = Path(value)
        if not value or path.is_absolute() or ".." in path.parts:
            return set()
        scope.add(path.as_posix())
    return scope


def _run_mutmut_process(argv: list[str], root: str, timeout: int) -> subprocess.CompletedProcess[str]:
    """Run mutmut with whole-source restoration and residue verification."""
    try:
        before_sources, before_residue = _mutation_source_state(root)
    except OSError as exc:
        raise OSError(f"cannot capture pre-run mutation source manifest: {exc}") from exc
    mutation_scope = _mutmut_source_scope(argv)
    popen_kwargs = {"start_new_session": True} if os.name == "posix" else {
        "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | _WINDOWS_CREATE_SUSPENDED,
    }
    stdout = stderr = ""
    prior_handlers = {}
    process = None
    interrupted_by = None
    if os.name == "posix" and threading.current_thread() is threading.main_thread():
        def interrupted(signum, _frame):
            nonlocal interrupted_by
            interrupted_by = signum
            if process is not None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

        for signum in (signal.SIGHUP, signal.SIGTERM):
            prior_handlers[signum] = signal.signal(signum, interrupted)
    try:
        try:
            process = subprocess.Popen(
                argv, cwd=root, env=_ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, **popen_kwargs,
            )
            if os.name == "nt":  # pragma: no cover - exercised by the Windows workflow
                try:
                    _attach_windows_kill_job(process)
                    _resume_windows_process(process)
                except (OSError, KeyboardInterrupt) as exc:
                    try:
                        if getattr(process, "_fettle_job_handle", None) is not None:
                            _close_windows_kill_job(process)
                        else:
                            _stop_unattached_windows_process(process)
                    except (OSError, subprocess.SubprocessError, KeyboardInterrupt) as cleanup_exc:
                        if isinstance(cleanup_exc, _MutationProcessTerminationError):
                            raise cleanup_exc from exc
                        raise _MutationProcessTerminationError(
                            f"Windows mutation startup cleanup failed: {cleanup_exc}",
                            tree_stopped=False,
                        ) from exc
                    raise
        except (OSError, KeyboardInterrupt) as exc:
            if getattr(exc, "tree_stopped", True):
                integrity_error, _ = _restore_mutation_source_state(
                    root, before_sources, before_residue, mutation_scope,
                )
                if integrity_error:
                    raise OSError("mutation source integrity failure: " + integrity_error) from exc
            raise
        if interrupted_by is not None:
            _terminate_process_tree(process)
        try:
            stdout, stderr = process.communicate(timeout=timeout)
            _terminate_process_tree(process)
            if interrupted_by is not None:
                raise InterruptedError(
                    f"mutation execution interrupted by signal {interrupted_by}"
                )
        except (subprocess.TimeoutExpired, OSError, KeyboardInterrupt) as exc:
            termination_error = exc if isinstance(exc, _MutationProcessTerminationError) else None
            if termination_error is None:
                try:
                    _terminate_process_tree(process)
                except _MutationProcessTerminationError as cleanup_exc:
                    termination_error = cleanup_exc
            if process.poll() is not None:
                stdout, stderr = process.communicate()
            tree_stopped = termination_error is None or termination_error.tree_stopped
            if tree_stopped:
                integrity_error, _ = _restore_mutation_source_state(
                    root, before_sources, before_residue, mutation_scope,
                )
                if integrity_error:
                    raise OSError("mutation source integrity failure: " + integrity_error) from (
                        termination_error or exc
                    )
            if termination_error is not None:
                raise termination_error from exc
            if isinstance(exc, subprocess.TimeoutExpired):
                exc.output = stdout
                exc.stderr = stderr
            raise
    finally:
        for signum, handler in prior_handlers.items():
            signal.signal(signum, handler)
    integrity_error, restored = _restore_mutation_source_state(
        root, before_sources, before_residue, mutation_scope,
    )
    if integrity_error:
        raise OSError("mutation source integrity failure: " + integrity_error)
    if restored:
        raise OSError(
            "mutation source integrity failure: mutmut returned without restoring: "
            + ", ".join(restored)
        )
    return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


def _bounded(text: str) -> str:
    return text.strip()[-2000:]


_ABSOLUTE_DIAGNOSTIC_PATH = re.compile(
    r"(?i)(?:file:///|(?<![\w:/>])[A-Z]:[\\/]|(?<![\\])\\\\[^\\]"
    r"|(?<![\w:/>.])/[A-Z0-9._~-])"
)


def _safe_mutation_diagnostic(value: object, root: str | None = None) -> str:
    """Return bounded diagnostics without credentials or machine-local paths."""
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    elif isinstance(value, str):
        text = value
    else:
        text = ""
    if root:
        resolved = str(Path(root).resolve())
        text = text.replace(resolved, "<repo>").replace(resolved.replace("/", "\\"), "<repo>")
    text = redact_secrets(text)
    text = "\n".join(
        "[REDACTED: absolute path]" if _ABSOLUTE_DIAGNOSTIC_PATH.search(line) else line
        for line in text.splitlines()
    )
    return _bounded(text)


def _error(status: str, message: str, **evidence) -> dict:
    return {"status": status, "message": message, "score": None, "passed": False, **evidence}


def _get_changed_py_files(root: str, paths: list[str], base: str) -> dict:
    """Select existing implementation files against an explicit merge base."""
    try:
        merge_base = _run(["git", "merge-base", base, "HEAD"], root, 10)
        if merge_base.returncode or not merge_base.stdout.strip():
            return _error("unknown", "Cannot resolve merge base: " + _bounded(merge_base.stderr))
        sha = merge_base.stdout.strip()
        diff = _run(["git", "diff", "--name-status", "-M", sha, "HEAD", "--"], root, 10)
    except subprocess.TimeoutExpired:
        return _error("unknown", "Git change selection timed out")
    except OSError as exc:
        return _error("tool_error", f"Git change selection failed: {exc}")

    if diff.returncode:
        return _error("unknown", "Cannot select changed files: " + _bounded(diff.stderr))
    selected: set[str] = set()
    deleted: set[str] = set()
    changed_tests: set[str] = set()
    deleted_tests: set[str] = set()
    shared_test_support_changed = False
    pyproject_changed = False
    mapping_configuration_changed = False
    pyproject_modified = False
    version_file_statuses: dict[str, str] = {}
    for line in diff.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            return _error("unknown", "Unrecognized git --name-status output")
        status, changed_paths = parts[0][:1], parts[1:]
        if "pyproject.toml" in changed_paths:
            pyproject_changed = True
            pyproject_modified = status == "M"
        if ".fettle.toml" in changed_paths:
            mapping_configuration_changed = True
        for version_file in ("pyproject.toml", "fettle/__init__.py"):
            if version_file in changed_paths:
                version_file_statuses[version_file] = status
        path = changed_paths[-1]
        test_paths = [item for item in changed_paths if item.startswith("tests/") and item.endswith(".py")]
        if test_paths:
            changed_tests.update(test_paths)
            if status == "D":
                deleted_tests.update(test_paths)
            if any(
                Path(item).name == "conftest.py" or not Path(item).name.startswith("test_")
                for item in test_paths
            ):
                shared_test_support_changed = True
        if not path.endswith(".py") or (paths and not any(path.startswith(item) for item in paths)):
            continue
        if status == "D":
            deleted.add(path)
        elif status in {"A", "M", "R", "C"} and (Path(root) / path).is_file():
            selected.add(path)
    return {
        "status": "completed",
        "merge_base": sha,
        "files": sorted(selected),
        "deleted": sorted(deleted),
        "changed_tests": sorted(changed_tests),
        "deleted_tests": sorted(deleted_tests),
        "shared_test_support_changed": shared_test_support_changed,
        "pyproject_changed": pyproject_changed,
        "pyproject_modified": pyproject_modified,
        "mapping_configuration_changed": mapping_configuration_changed,
        "version_pair_modified": version_file_statuses == {
            "pyproject.toml": "M",
            "fettle/__init__.py": "M",
        },
    }


def _definition_intervals(tree: ast.AST) -> list[dict]:
    """Return lexical identities and complete source intervals for definitions."""
    intervals: list[dict] = []

    def visit(node: ast.AST, parents: tuple[str, ...] = ()) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            decorators = [item.lineno for item in node.decorator_list]
            start = min([node.lineno, *decorators])
            identity = (*parents, node.name)
            first_body_line = min((item.lineno for item in node.body), default=node.end_lineno)
            intervals.append({
                "kind": type(node).__name__,
                "qualname": ".".join(identity),
                "start": start,
                "end": node.end_lineno,
                "header_end": max(node.lineno, first_body_line - 1),
                "decorated": bool(node.decorator_list),
            })
            parents = identity
        for child in ast.iter_child_nodes(node):
            visit(child, parents)

    visit(tree)
    return intervals


def _smallest_definition(intervals: list[dict], lines: set[int]) -> dict | None:
    """Find one innermost definition containing every changed line."""
    matches = [
        item for item in intervals
        if lines and all(item["start"] <= line <= item["end"] for line in lines)
    ]
    if not matches:
        return None
    return min(matches, key=lambda item: (item["end"] - item["start"], -item["start"]))


def _intersecting_definitions(intervals: list[dict], lines: set[int]) -> list[dict]:
    """Return innermost definitions touched by at least one changed line."""
    matches = [
        item for item in intervals
        if any(item["start"] <= line <= item["end"] for line in lines)
    ]
    return [
        item for item in matches
        if not any(
            other is not item
            and item["start"] <= other["start"] <= other["end"] <= item["end"]
            and any(other["start"] <= line <= other["end"] for line in lines)
            for other in matches
        )
    ]


def _module_statement_lines(tree: ast.Module) -> set[int]:
    """Return physical lines owned by top-level statements, excluding definitions."""
    lines: set[int] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        lines.update(range(node.lineno, node.end_lineno + 1))
    return lines


def _definition_is_import_time(definition: dict, changed_lines: set[int]) -> bool:
    """Identify decorator or header changes that execute while defining an object."""
    return any(
        definition["start"] <= line <= definition["header_end"]
        for line in changed_lines
    )


def _zero_context_hunks(diff: str) -> list[tuple[set[int], set[int]]]:
    """Parse old/new physical line sets from a zero-context unified diff."""
    hunks: list[tuple[set[int], set[int]]] = []
    pattern = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
    for match in pattern.finditer(diff):
        old_start, old_count = int(match.group(1)), int(match.group(2) or "1")
        new_start, new_count = int(match.group(3)), int(match.group(4) or "1")
        old_lines = set(range(old_start, old_start + old_count)) if old_count else set()
        new_lines = set(range(new_start, new_start + new_count)) if new_count else set()
        hunks.append((old_lines, new_lines))
    return hunks


def _whole_file_scope(file: str, source: str, reason: str) -> dict:
    line_count = max(1, len(source.splitlines()))
    whole = {"file": file, "start": 1, "end": line_count}
    return {
        "file": file,
        "mode": "whole_file_fallback",
        "ranges": [whole],
        "import_time_ranges": [dict(whole)],
        "fallback_reason": reason,
    }


def _modules_imported_by_test(source: str, filename: str) -> set[str]:
    """Parse the static module names imported by one test blob."""
    tree = ast.parse(source, filename=filename)
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def _changed_test_mutation_scope(
    root: str,
    merge_base: str,
    cfg: dict,
    changed_tests: list[str],
    deleted_tests: list[str],
    excluded: list[str],
) -> tuple[dict | None, list[str]]:
    """Keep whole-file scope for every safely mapped changed test, else widen."""
    production = [
        file for file in _get_all_py_files(root, cfg.get("paths", ["src/"]))
        if not any(file.startswith(item) for item in excluded)
    ]
    mapped: set[str] = set()
    explicit = cfg.get("test_mappings", {})
    module_files = {}
    for file in production:
        module = file.removesuffix(".py").replace("/", ".")
        if module.endswith(".__init__"):
            module = module.removesuffix(".__init__")
        module_files[module] = file
    for test in changed_tests:
        if Path(test).parent != Path("tests") or not Path(test).name.startswith("test_"):
            return None, []
        sources: list[str] = []
        base_source = _git_blob_utf8(root, merge_base, test)
        head_path = Path(root) / test
        head_source = None
        if head_path.is_file():
            try:
                head_source = head_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                head_source = None
        if test in deleted_tests:
            head_source = None
        if base_source is not None:
            sources.append(base_source)
        if head_source is not None:
            sources.append(head_source)
        if not sources:
            return None, []
        explicit_mapped: set[str] = {
            file for file, tests in explicit.items()
            if test in tests and file in production
        }
        test_mapped = set(explicit_mapped)
        for source in sources:
            try:
                modules = _modules_imported_by_test(source, test)
            except SyntaxError:
                return None, []
            source_mapped = {
                file for module, file in module_files.items()
                if module in modules or any(name.startswith(module + ".") for name in modules)
            }
            test_mapped.update(source_mapped)
        if not test_mapped:
            return None, []
        mapped.update(test_mapped)
    if not mapped:
        return {"status": "completed", "files": [], "deleted": []}, []
    entries = []
    for file in sorted(mapped):
        source = (Path(root) / file).read_text(encoding="utf-8")
        entry = _whole_file_scope(file, source, "changed_test_mapping")
        entry["mode"] = "mapped_test_whole_file"
        entries.append(entry)
    return {"status": "completed", "files": entries, "deleted": []}, sorted(mapped)


def _select_changed_mutation_scope(root: str, merge_base: str, files: list[str]) -> dict:
    """Select proven changed definitions and exact module lines, widening on doubt."""
    selected: list[dict] = []
    deleted: list[str] = []
    root_path = Path(root).resolve()
    base_revision = _git_commit_oid(root, merge_base)
    head_revision = _git_commit_oid(root, "HEAD")
    if base_revision is None or head_revision is None:
        return _error("unknown", "Cannot resolve immutable revisions for mutation scope")
    for file in sorted(set(files)):
        try:
            canonical = _canonical_path(file)
        except ValueError:
            return _error("unknown", f"Changed mutation path is unsafe: {file}")
        head_path = root_path / canonical
        if head_path.is_symlink() or (
            head_path.exists() and not head_path.resolve().is_relative_to(root_path)
        ):
            return _error("unknown", f"Changed mutation path is unsafe: {file}")
        if not head_path.is_file():
            deleted.append(file)
            continue
        try:
            head_source = head_path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            selected.append(_whole_file_scope(file, "", "unreadable_head"))
            continue
        if _git_blob_utf8(root, head_revision, file) != head_source:
            selected.append(_whole_file_scope(file, head_source, "head_worktree_mismatch"))
            continue
        base_source = _git_blob_utf8(root, base_revision, file)
        if base_source is None:
            if _git_path_is_added(root, base_revision, file, head_revision) is not True:
                selected.append(_whole_file_scope(file, head_source, "missing_base_blob"))
                continue
            base_source = ""
        try:
            head_tree = ast.parse(head_source, filename=file)
            head_definitions = _definition_intervals(head_tree)
        except SyntaxError:
            selected.append(_whole_file_scope(file, head_source, "unparseable_head"))
            continue
        try:
            base_tree = ast.parse(base_source, filename=file)
            base_definitions = _definition_intervals(base_tree)
        except SyntaxError:
            selected.append(_whole_file_scope(file, head_source, "unparseable_base"))
            continue
        try:
            diff = _run(
                [
                    "git", "--no-replace-objects", "diff", "--unified=0",
                    base_revision, head_revision, "--", file,
                ],
                root,
                10,
            )
        except (OSError, subprocess.TimeoutExpired):
            selected.append(_whole_file_scope(file, head_source, "diff_unavailable"))
            continue
        if diff.returncode:
            selected.append(_whole_file_scope(file, head_source, "diff_unavailable"))
            continue

        ranges: set[tuple[int, int]] = set()
        import_lines: set[int] = set()
        import_definitions: set[tuple[int, int]] = set()
        fallback_reason = None
        for old_lines, new_lines in _zero_context_hunks(diff.stdout):
            if old_lines and not new_lines:
                fallback_reason = "deletion_only_hunk"
                break
            old_definition = _smallest_definition(base_definitions, old_lines)
            head_definition = _smallest_definition(head_definitions, new_lines)
            if old_lines and new_lines:
                if old_definition is None and head_definition is None:
                    import_lines.update(new_lines)
                    continue
                if (
                    old_definition is None
                    or head_definition is None
                    or old_definition["kind"] != head_definition["kind"]
                    or old_definition["qualname"] != head_definition["qualname"]
                ):
                    fallback_reason = "unmatched_definition"
                    break
                ranges.add((head_definition["start"], head_definition["end"]))
                if _definition_is_import_time(head_definition, new_lines):
                    import_definitions.add((head_definition["start"], head_definition["end"]))
                continue
            if new_lines:
                added_definitions = _intersecting_definitions(head_definitions, new_lines)
                for definition in added_definitions:
                    ranges.add((definition["start"], definition["end"]))
                    if _definition_is_import_time(definition, new_lines):
                        import_definitions.add((definition["start"], definition["end"]))
                covered = {
                    line for line in new_lines
                    if any(item["start"] <= line <= item["end"] for item in added_definitions)
                }
                import_lines.update((new_lines - covered) & _module_statement_lines(head_tree))

        if fallback_reason:
            selected.append(_whole_file_scope(file, head_source, fallback_reason))
            continue
        ranges.update((line, line) for line in import_lines)
        normalized = [
            {"file": file, "start": start, "end": end}
            for start, end in sorted(ranges)
        ]
        selected.append({
            "file": file,
            "mode": "changed_definitions",
            "ranges": normalized,
            "import_time_ranges": (
                [
                    {"file": file, "start": start, "end": end}
                    for start, end in sorted(import_definitions)
                ] + [
                {"file": file, "start": line, "end": line}
                for line in sorted(import_lines)
                ]
            ),
            "fallback_reason": None,
        })
    return {"status": "completed", "files": selected, "deleted": deleted}


def _literal_module_version(source: str) -> tuple[str, str]:
    """Return a literal module version and source with only its token normalized."""
    tree = ast.parse(source, filename="fettle/__init__.py")
    matches = [
        node for node in tree.body
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "__version__"
        )
    ]
    if len(matches) != 1:
        raise ValueError("fettle/__init__.py must have one literal __version__ assignment")
    assignment = matches[0]
    if not isinstance(assignment.value, ast.Constant) or not isinstance(assignment.value.value, str):
        raise ValueError("fettle/__init__.py __version__ must be literal text")
    version_stores = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id == "__version__"
    ]
    if version_stores != [assignment.targets[0]]:
        raise ValueError("fettle/__init__.py must not reassign __version__")
    lines = source.splitlines(keepends=True)
    start = sum(len(line.encode("utf-8")) for line in lines[:assignment.value.lineno - 1])
    start += assignment.value.col_offset
    end = sum(len(line.encode("utf-8")) for line in lines[:assignment.value.end_lineno - 1])
    end += assignment.value.end_col_offset
    encoded = source.encode("utf-8")
    normalized = encoded[:start] + b'"<version>"' + encoded[end:]
    return assignment.value.value, normalized.decode("utf-8")


def _literal_project_version(source: str) -> tuple[str, str]:
    """Return `[project].version` and source with only its literal normalized."""
    project_headers = list(re.finditer(
        r"(?m)^[ \t]*\[project\][ \t]*(?:#[^\r\n]*)?(?:\r?\n|$)", source,
    ))
    if len(project_headers) != 1:
        raise ValueError("pyproject.toml must have one direct [project] table")
    table_start = project_headers[0].end()
    next_table = re.search(r"(?m)^[ \t]*\[", source[table_start:])
    table_end = table_start + next_table.start() if next_table else len(source)
    table = source[table_start:table_end]
    assignments = list(re.finditer(
        r"(?m)^[ \t]*version[ \t]*=[ \t]*"
        r"(?P<literal>\"(?:\\.|[^\"\\\r\n])*\"|'[^'\r\n]*')"
        r"[ \t]*(?:#[^\r\n]*)?(?:\r?\n|$)",
        table,
    ))
    if len(assignments) != 1:
        raise ValueError("pyproject.toml must have one literal [project].version")
    assignment = assignments[0]
    literal = assignment.group("literal")
    parsed_literal = tomllib.loads(f"version = {literal}\n").get("version")
    if not isinstance(parsed_literal, str):
        raise ValueError("pyproject.toml project.version must be literal text")
    start = table_start + assignment.start("literal")
    end = table_start + assignment.end("literal")
    normalized = source[:start] + '"<version>"' + source[end:]
    return parsed_literal, normalized


def _is_version_only_pyproject_change(
    root: str,
    merge_base: str,
    changed_files: list[str] | None = None,
) -> bool:
    """Return true only for parsed release-version metadata changes."""
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", merge_base):
            return False
        root_path = Path(root).resolve()
        head_path = root_path / "pyproject.toml"
        if head_path.is_symlink() or not head_path.is_file() or not head_path.resolve().is_relative_to(root_path):
            return False
        base_source = _git_blob_utf8(root, merge_base, "pyproject.toml")
        if base_source is None:
            return False
        head_source = head_path.read_bytes().decode("utf-8")
        before = tomllib.loads(base_source)
        after = tomllib.loads(head_source)
        before_version, before_source = _literal_project_version(base_source)
        after_version, after_source = _literal_project_version(head_source)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, ValueError):
        return False
    if not isinstance(before.get("project"), dict) or not isinstance(after.get("project"), dict):
        return False
    if before["project"].get("version") != before_version:
        return False
    if after["project"].get("version") != after_version:
        return False
    if before_version == after_version:
        return False
    before["project"] = {key: value for key, value in before["project"].items() if key != "version"}
    after["project"] = {key: value for key, value in after["project"].items() if key != "version"}
    if before != after or before_source != after_source:
        return False
    if not changed_files:
        return True
    if changed_files != ["fettle/__init__.py"]:
        return False
    try:
        init_path = root_path / "fettle" / "__init__.py"
        if init_path.is_symlink() or not init_path.is_file() or not init_path.resolve().is_relative_to(root_path):
            return False
        base_init = _git_blob_utf8(root, merge_base, "fettle/__init__.py")
        if base_init is None:
            return False
        base_module_version, base_module = _literal_module_version(base_init)
        head_module_version, head_module = _literal_module_version(
            init_path.read_bytes().decode("utf-8"),
        )
    except (OSError, UnicodeError, SyntaxError, ValueError):
        return False
    return (
        base_module != ""
        and base_module == head_module
        and base_module_version == before_version
        and head_module_version == after_version
    )


def _get_all_py_files(root: str, paths: list[str]) -> list[str]:
    root_path = Path(root)
    files: set[str] = set()
    for item in paths:
        target = root_path / item
        if target.is_file() and target.suffix == ".py":
            files.add(target.relative_to(root_path).as_posix())
        elif target.is_dir():
            files.update(path.relative_to(root_path).as_posix() for path in target.rglob("*.py") if path.is_file())
    return sorted(files)


def _shard_files(root: str, files: list[str], index: int, count: int) -> list[str]:
    """Partition files deterministically while balancing source byte size."""
    if count < 1 or not 0 <= index < count:
        raise ValueError("shard index must be within shard count")
    if not files:
        raise ValueError("cannot shard an empty file list")
    shards: list[list[str]] = [[] for _ in range(count)]
    sizes = [0] * count
    ordered = sorted(files, key=lambda path: (-(Path(root) / path).stat().st_size, path))
    for path in ordered:
        target = min(range(count), key=lambda item: (sizes[item], item))
        shards[target].append(path)
        sizes[target] += (Path(root) / path).stat().st_size
    return sorted(shards[index])


def _shard_ranges(
    root: str,
    files: list[str],
    index: int,
    count: int,
    default_chunk_lines: int = 60,
    chunk_lines: dict[str, int] | None = None,
    test_mappings: dict[str, list[str]] | None = None,
) -> list[dict]:
    """Partition source lines exactly once, balancing mapped-test execution cost."""
    if count < 1 or not 0 <= index < count:
        raise ValueError("shard index must be within shard count")
    mapping = _mapped_tests(root, files, test_mappings)
    test_weights = {
        file: max(1, sum((Path(root) / test).stat().st_size for test in tests))
        for file, tests in mapping.items()
    }
    chunks: list[tuple[dict, int]] = []
    for file in files:
        line_count = len((Path(root) / file).read_text(encoding="utf-8").splitlines())
        chunk_size = (chunk_lines or {}).get(file, default_chunk_lines)
        for start in range(1, line_count + 1, chunk_size):
            chunk = {"file": file, "start": start, "end": min(start + chunk_size - 1, line_count)}
            chunks.append((chunk, (chunk["end"] - chunk["start"] + 1) * test_weights[file]))
    if len(chunks) < count:
        raise ValueError("shard count exceeds source range count")
    shards: list[list[dict]] = [[] for _ in range(count)]
    weights = [0] * count
    file_chunks = [{file: 0 for file in files} for _ in range(count)]
    for chunk, weight in sorted(chunks, key=lambda item: (-item[1], item[0]["file"], item[0]["start"])):
        target = min(range(count), key=lambda item: (file_chunks[item][chunk["file"]], weights[item], item))
        shards[target].append(chunk)
        weights[target] += weight
        file_chunks[target][chunk["file"]] += 1
    return sorted(shards[index], key=lambda item: (item["file"], item["start"]))


def _patch_for_ranges(root: str, ranges: list[dict]) -> str:
    """Create a parse-only unified diff whose added lines whitelist mutation locations."""
    root_path = Path(root)
    sections: list[str] = []
    for item in ranges:
        lines = (root_path / item["file"]).read_text(encoding="utf-8").splitlines()
        selected = lines[item["start"] - 1:item["end"]]
        sections.extend([
            f"--- a/{item['file']}",
            f"+++ b/{item['file']}",
            f"@@ -{item['start']},0 +{item['start']},{len(selected)} @@",
            *["+" + line for line in selected],
        ])
    return "\n".join(sections) + "\n"


def _mapped_tests(
    root: str,
    files: list[str],
    test_mappings: dict[str, list[str]] | None = None,
) -> dict[str, list[str]]:
    """Map each module to all matching tests, running its convention test first."""
    root_path = Path(root)
    test_paths = sorted((root_path / "tests").glob("test_*.py"))
    imports: dict[str, set[str]] = {}
    for test_path in test_paths:
        relative = test_path.relative_to(root_path).as_posix()
        try:
            tree = ast.parse(test_path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.setdefault(alias.name, set()).add(relative)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.setdefault(node.module, set()).add(relative)
                for alias in node.names:
                    imports.setdefault(f"{node.module}.{alias.name}", set()).add(relative)

    mapped: dict[str, list[str]] = {}
    for file in files:
        module = file.removesuffix(".py").replace("/", ".")
        if module.endswith(".__init__"):
            module = module.removesuffix(".__init__")
        matches = set(imports.get(module, set())) | set((test_mappings or {}).get(file, []))
        stem = Path(file).stem
        owner = f"tests/test_{stem}.py"
        if stem not in {"__init__", "__main__"}:
            candidate = root_path / owner
            if not candidate.is_file():
                nested_name = module.split(".", 1)[-1].replace(".", "_")
                owner = f"tests/test_{nested_name}.py"
                candidate = root_path / owner
            if candidate.is_file():
                matches.add(candidate.relative_to(root_path).as_posix())
        mapped[file] = sorted(matches, key=lambda test: (test != owner, test))
    return mapped


def _validated_mapped_test_order(recorded: list[str], actual: list[str]) -> list[str]:
    """Validate semantic membership while retaining the source runner's real order."""
    for value, label in ((recorded, "recorded"), (actual, "actual")):
        if (
            not isinstance(value, list)
            or any(not isinstance(item, str) or not item for item in value)
            or len(value) != len(set(value))
        ):
            raise ValueError(f"capacity validation {label} test mapping is malformed or duplicated")
    if set(recorded) != set(actual):
        raise ValueError("capacity validation selection test mapping differs")
    return actual


def _has_mutmut() -> bool:
    return shutil.which("mutmut", path=_ENV["PATH"]) is not None


def _parse_result_ids(output: str) -> list[str]:
    output = output.strip()
    if not output:
        return []
    if not re.fullmatch(r"\d+(?: \d+)*", output):
        raise ValueError("unrecognized mutmut result-ids output")
    return output.split()


def _canonical_path(path: str) -> str:
    path = unicodedata.normalize("NFC", path.replace("\\", "/"))
    if path.startswith("/") or re.match(r"^[A-Za-z]:/", path) or any(part == ".." for part in path.split("/")):
        raise ValueError("mutation path is outside the repository")
    path = path.removeprefix("a/").removeprefix("b/")
    if not path or path.startswith("/"):
        raise ValueError("mutation path is invalid")
    return path


def _mutation_hunks(lines: list[str]) -> list[dict]:
    indexes = [index for index, line in enumerate(lines) if line.startswith("@@ ")]
    if not indexes or indexes[0] != 2:
        raise ValueError("mutation detail must contain valid hunks")
    hunks = []
    for position, index in enumerate(indexes):
        match = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@.*", lines[index])
        if not match:
            raise ValueError("mutation detail must contain valid hunks")
        body = lines[index + 1:indexes[position + 1] if position + 1 < len(indexes) else len(lines)]
        if any(line and line[0] not in " +-\\" for line in body):
            raise ValueError("mutation detail contains malformed hunk lines")
        old = [unicodedata.normalize("NFC", line[1:]) for line in body if line.startswith((" ", "-"))]
        new = [unicodedata.normalize("NFC", line[1:]) for line in body if line.startswith((" ", "+"))]
        old_count = int(match.group(2) or 1)
        new_count = int(match.group(4) or 1)
        synthetic_eof_blank = (
            old[-1:] == new[-1:] == [""]
            and len(old) == old_count + 1
            and len(new) == new_count + 1
        )
        if (len(old) != old_count or len(new) != new_count) and not synthetic_eof_blank:
            raise ValueError("mutation detail hunk size does not match its header")
        old_start = int(match.group(1))
        if old and old_start < 1:
            raise ValueError("mutation detail hunk start is invalid")
        hunks.append({"old_start": old_start, "old": old, "new": new})
    return hunks


def _parse_mutation_diff(diff: str, expected_file: str | None = None) -> tuple[str, list[str], list[str]]:
    lines = diff.splitlines()
    if len(lines) < 4 or not lines[0].startswith("--- ") or not lines[1].startswith("+++ "):
        raise ValueError("mutation detail is not a unified diff")
    old_file = _canonical_path(lines[0][4:].split("\t", 1)[0])
    new_file = _canonical_path(lines[1][4:].split("\t", 1)[0])
    if old_file != new_file or (expected_file is not None and old_file != _canonical_path(expected_file)):
        raise ValueError("mutation detail path does not match its source file")
    _mutation_hunks(lines)
    removed = [line[1:] for line in lines[3:] if line.startswith("-")]
    added = [line[1:] for line in lines[3:] if line.startswith("+")]
    if not removed and not added:
        raise ValueError("mutation detail has no change")
    return old_file, removed, added


def _apply_multi_hunk_diff(source: str, diff: str) -> tuple[str, int]:
    source_lines = source.splitlines()
    edits: list[tuple[int, list[str], list[str]]] = []
    for hunk in _mutation_hunks(diff.splitlines()):
        old, new = hunk["old"], hunk["new"]
        start = hunk["old_start"] - 1 if old else hunk["old_start"]
        if start > len(source_lines) or start + len(old) > len(source_lines):
            raise ValueError("mutation hunk is outside source")
        if source_lines[start:start + len(old)] != old:
            raise ValueError("mutation hunk does not match source")
        prefix = 0
        while prefix < min(len(old), len(new)) and old[prefix] == new[prefix]:
            prefix += 1
        suffix = 0
        while (
            suffix < min(len(old) - prefix, len(new) - prefix)
            and old[len(old) - suffix - 1] == new[len(new) - suffix - 1]
        ):
            suffix += 1
        removed = old[prefix:len(old) - suffix if suffix else None]
        added = new[prefix:len(new) - suffix if suffix else None]
        edit = (start + prefix, removed, added)
        if removed or added:
            edits.append(edit)
    canonical_edits = [(start, tuple(old), tuple(new)) for start, old, new in edits]
    if len(canonical_edits) != len(set(canonical_edits)):
        raise ValueError("mutation hunks contain duplicate edits")
    ordered = sorted(canonical_edits)
    for previous, current in zip(ordered, ordered[1:]):
        if previous[0] + len(previous[1]) > current[0]:
            raise ValueError("mutation hunks contain conflicting edits")
    for start, old, new in reversed(ordered):
        source_lines[start:start + len(old)] = new
    if not ordered:
        raise ValueError("mutation detail has no change")
    mutated = "\n".join(source_lines) + ("\n" if source.endswith("\n") else "")
    return mutated, ordered[0][0] + 1


def _parse_show_all(output: str, expected_ids: set[str], max_bytes: int = _MAX_SHOW_BYTES) -> dict[str, str]:
    if len(output.encode("utf-8")) > max_bytes:
        raise ValueError("mutmut show output is too large")
    markers = list(re.finditer(r"(?m)^# mutant (\d+)\s*$", output))
    records: dict[str, str] = {}
    for index, marker in enumerate(markers):
        engine_id = marker.group(1)
        if engine_id in records:
            raise ValueError(f"duplicate mutation detail for engine ID {engine_id}")
        end = markers[index + 1].start() if index + 1 < len(markers) else len(output)
        detail = output[marker.end():end].strip("\n")
        summary = re.search(
            r"(?m)^(?:Timed out .*|Suspicious .*|Survived .*|Untested/skipped) \(\d+\)\n\n"
            r"---- [^\n]+ \(\d+\) ----$",
            detail,
        )
        records[engine_id] = detail[:summary.start()].strip("\n") + "\n" if summary else detail + "\n"
    missing = sorted(expected_ids - set(records), key=int)
    if missing:
        raise ValueError(f"mutation details are missing: {missing}")
    return {engine_id: records[engine_id] for engine_id in expected_ids}


def _find_replacement(
    source: str,
    removed: list[str],
    added: list[str],
    preferred_line: int | None = None,
) -> tuple[str, int]:
    source_lines = source.splitlines()
    matches = [
        index for index in range(len(source_lines) - len(removed) + 1)
        if source_lines[index:index + len(removed)] == removed
    ]
    if len(matches) > 1 and preferred_line is not None:
        distance = min(abs(index + 1 - preferred_line) for index in matches)
        matches = [index for index in matches if abs(index + 1 - preferred_line) == distance]
    if len(matches) != 1:
        raise ValueError("mutation replacement cannot be located uniquely")
    index = matches[0]
    mutated = source_lines[:index] + added + source_lines[index + len(removed):]
    return "\n".join(mutated) + ("\n" if source.endswith("\n") else ""), index + 1


def _find_insertion(source: str, diff: str, added: list[str], preferred_line: int) -> tuple[str, int]:
    source_lines = source.splitlines()
    body = diff.splitlines()[3:]
    old_hunk = [line[1:] for line in body if line.startswith((" ", "-"))]
    insertion_offset = sum(line.startswith((" ", "-")) for line in body[:next(
        index for index, line in enumerate(body) if line.startswith("+")
    )])
    if not old_hunk:
        raise ValueError("mutation insertion cannot be anchored uniquely")
    matches = [
        index for index in range(len(source_lines) - len(old_hunk) + 1)
        if source_lines[index:index + len(old_hunk)] == old_hunk
    ]
    if len(matches) > 1:
        distance = min(abs(index + 1 - preferred_line) for index in matches)
        matches = [index for index in matches if abs(index + 1 - preferred_line) == distance]
    if len(matches) != 1:
        raise ValueError("mutation insertion cannot be anchored uniquely")
    index = matches[0] + insertion_offset
    mutated = source_lines[:index] + added + source_lines[index:]
    return "\n".join(mutated) + ("\n" if source.endswith("\n") else ""), index + 1


def _enclosing_symbol(tree: ast.AST, line: int) -> ast.AST:
    candidates = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.lineno <= line <= getattr(node, "end_lineno", node.lineno)
    ]
    return min(candidates, key=lambda node: getattr(node, "end_lineno", node.lineno) - node.lineno) if candidates else tree


def _symbol_name(tree: ast.AST, node: ast.AST) -> str:
    if node is tree:
        return "<module>"
    parents = [
        candidate for candidate in ast.walk(tree)
        if isinstance(candidate, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and candidate.lineno <= node.lineno
        and getattr(candidate, "end_lineno", candidate.lineno) >= getattr(node, "end_lineno", node.lineno)
    ]
    parents.sort(key=lambda candidate: (candidate.lineno, -getattr(candidate, "end_lineno", candidate.lineno)))
    return ".".join(unicodedata.normalize("NFC", candidate.name) for candidate in parents)


def _ast_difference(before: ast.AST, after: ast.AST, path: tuple[str, ...] = ()) -> tuple[ast.AST, ast.AST, tuple[str, ...]]:
    if type(before) is not type(after):
        return before, after, path
    differences: list[tuple[ast.AST, ast.AST, tuple[str, ...]]] = []
    for field in before._fields:
        old_value, new_value = getattr(before, field), getattr(after, field)
        if isinstance(old_value, ast.AST) and isinstance(new_value, ast.AST):
            if ast.dump(old_value, include_attributes=False) != ast.dump(new_value, include_attributes=False):
                differences.append(_ast_difference(old_value, new_value, (*path, field)))
        elif isinstance(old_value, list) and isinstance(new_value, list) and len(old_value) == len(new_value):
            for old_item, new_item in zip(old_value, new_value, strict=True):
                if isinstance(old_item, ast.AST) and isinstance(new_item, ast.AST):
                    if ast.dump(old_item, include_attributes=False) != ast.dump(new_item, include_attributes=False):
                        anchor = f"{field}:{type(old_item).__name__}"
                        differences.append(_ast_difference(old_item, new_item, (*path, anchor)))
                elif old_item != new_item:
                    return before, after, path
        elif old_value != new_value:
            return before, after, path
    if len(differences) != 1:
        return before, after, path
    old_node, new_node, child_path = differences[0]
    if isinstance(old_node, (ast.operator, ast.unaryop, ast.boolop, ast.cmpop)):
        return before, after, path
    return old_node, new_node, child_path


def _fingerprint_digest(identity: str) -> str:
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _canonical_digest(value: object) -> str:
    content = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


def _write_json_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_mutation_report_candidates(root: Path) -> tuple[list[dict], list[dict]]:
    """Load canonical reports while retaining zero-byte historical objects as quarantine."""
    reports = []
    quarantined = []
    for path in sorted(root.rglob("mutation-report.json")) if root.exists() else []:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if not raw:
            quarantined.append({
                "path": path.as_posix(), "sha256": digest, "size": 0,
                "reason": "zero-byte historical report is not a selectable representation",
            })
            continue
        try:
            report = json.loads(raw)
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"mutation report {path} is malformed") from exc
        if not isinstance(report, dict):
            raise ValueError(f"mutation report {path} is not a JSON object")
        reports.append({**report, "_retained_path": path.as_posix(), "_retained_sha256": digest})
    return reports, quarantined


def build_calibration_representation_inventory(
    reports_root: Path,
    selected: list[dict],
    expected_shards: list[int],
    quarantined: list[dict],
) -> dict:
    """Bind consolidation to one explicitly selected immutable report per shard."""
    by_shard = {report.get("shard_index"): report for report in selected}
    if sorted(by_shard) != sorted(expected_shards) or len(by_shard) != len(selected):
        raise ValueError("calibration representation inventory is incomplete or duplicated")
    representations = []
    for index in sorted(expected_shards):
        report = by_shard[index]
        path = report.get("_retained_path")
        digest = report.get("_retained_sha256")
        if not isinstance(path, str) or not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
            raise ValueError("selected report lacks retained representation identity")
        try:
            relative_path = Path(path).relative_to(reports_root)
        except ValueError as exc:
            raise ValueError("selected report is outside the reports root") from exc
        representations.append({
            "shard_index": index, "kind": "report",
            "path": relative_path.as_posix(), "sha256": digest,
        })
    return {
        "schema_version": "1", "kind": "calibration_representation_inventory",
        "reports_root": reports_root.as_posix(),
        "representations": representations,
        "quarantined": quarantined,
    }


def read_calibration_representation_inventory(path: Path) -> list[dict]:
    """Read only the digest-bound report representations selected by validation."""
    inventory = json.loads(path.read_text(encoding="utf-8"))
    entries = inventory.get("representations") if isinstance(inventory, dict) else None
    if (
        inventory.get("schema_version") != "1"
        or inventory.get("kind") != "calibration_representation_inventory"
        or not isinstance(entries, list) or not entries
    ):
        raise ValueError("calibration representation inventory is malformed")
    reports_root = path.parent
    declared_root = inventory.get("reports_root")
    if isinstance(declared_root, str) and Path(declared_root).name != path.parent.name:
        reports_root = path.parent
    reports = []
    seen = set()
    for entry in entries:
        if (
            not isinstance(entry, dict) or entry.get("kind") != "report"
            or not isinstance(entry.get("shard_index"), int)
            or isinstance(entry.get("shard_index"), bool)
            or entry["shard_index"] in seen
            or not isinstance(entry.get("path"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", "")))
        ):
            raise ValueError("calibration representation inventory entry is malformed")
        report_path = reports_root / entry["path"]
        raw = report_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("calibration representation digest differs")
        report = json.loads(raw)
        if not isinstance(report, dict) or report.get("shard_index") != entry["shard_index"]:
            raise ValueError("calibration representation content differs")
        reports.append(report)
        seen.add(entry["shard_index"])
    return reports


def merge_mutation_checkpoints(checkpoints: list[dict], expected_fingerprints: set[str]) -> dict:
    """Merge compatible terminal evidence while leaving failed attempts pending."""
    if not checkpoints:
        raise ValueError("at least one mutation checkpoint is required")
    first = checkpoints[0]
    required = {"schema_version", "calibration_id", "identity", "outcomes", "attempts"}
    allowed = required | {"status", "pending", "incomplete_reason"}
    if not required <= set(first) <= allowed or first.get("schema_version") != _CHECKPOINT_SCHEMA_VERSION:
        raise ValueError("mutation checkpoint has an unsupported schema")
    calibration_id = first.get("calibration_id")
    identity = first.get("identity")
    if not isinstance(calibration_id, str) or not calibration_id or not isinstance(identity, dict):
        raise ValueError("mutation checkpoint identity is incomplete")
    outcomes: dict[str, dict] = {}
    attempts: list[dict] = []
    seen_attempts: set[str] = set()
    # `skipped` means mutmut did not make the required mutation decision. It is
    # retained in raw reports for diagnostics, but cannot close a calibration
    # ledger or disappear from the required corpus.
    terminal_states = set(_STATES) - {"untested", "skipped"}
    for checkpoint in checkpoints:
        if not isinstance(checkpoint, dict) or not required <= set(checkpoint) <= allowed:
            raise ValueError("mutation checkpoint has an unsupported schema")
        if checkpoint.get("schema_version") != _CHECKPOINT_SCHEMA_VERSION:
            raise ValueError("mutation checkpoint has an unsupported schema")
        if checkpoint.get("calibration_id") != calibration_id:
            raise ValueError("mutation checkpoints belong to different calibrations")
        if checkpoint.get("identity") != identity:
            raise ValueError("mutation checkpoint identity differs")
        reason = checkpoint.get("incomplete_reason")
        if reason is not None and reason not in {"deadline_exhausted", "execution_error"}:
            raise ValueError("mutation checkpoint incomplete reason is malformed")
        checkpoint_outcomes = checkpoint.get("outcomes")
        checkpoint_attempts = checkpoint.get("attempts")
        if not isinstance(checkpoint_outcomes, dict) or not isinstance(checkpoint_attempts, list):
            raise ValueError("mutation checkpoint evidence is malformed")
        for fingerprint, outcome in checkpoint_outcomes.items():
            if fingerprint not in expected_fingerprints:
                raise ValueError("mutation checkpoint contains a fingerprint outside its corpus")
            if (
                not isinstance(outcome, dict)
                or outcome.get("state") not in terminal_states
                or not isinstance(outcome.get("duration_ms"), int)
                or isinstance(outcome.get("duration_ms"), bool)
                or outcome["duration_ms"] < 0
            ):
                raise ValueError("mutation checkpoint outcome is malformed")
            previous = outcomes.get(fingerprint)
            if previous is not None and previous["state"] != outcome["state"]:
                raise ValueError("mutation checkpoints contain conflicting terminal outcomes")
            if previous is None or outcome["duration_ms"] < previous["duration_ms"]:
                outcomes[fingerprint] = dict(outcome)
        for attempt in checkpoint_attempts:
            if not isinstance(attempt, dict) or attempt.get("fingerprint") not in expected_fingerprints:
                raise ValueError("mutation checkpoint attempt is outside its corpus")
            if attempt.get("status") not in {"completed", "execution_error"}:
                raise ValueError("mutation checkpoint attempt is malformed")
            if attempt.get("status") == "execution_error":
                allowed_attempt = {"fingerprint", "status", "message", "stdout", "stderr"}
                if (
                    not set(attempt) <= allowed_attempt
                    or not isinstance(attempt.get("message"), str)
                    or attempt["message"] != _safe_mutation_diagnostic(attempt["message"])
                    or any(
                        not isinstance(attempt.get(stream, ""), str)
                        or attempt.get(stream, "") != _safe_mutation_diagnostic(attempt.get(stream, ""))
                        for stream in ("stdout", "stderr")
                    )
                ):
                    raise ValueError("mutation checkpoint execution diagnostic is unsafe")
            digest = _canonical_digest(attempt)
            if digest not in seen_attempts:
                attempts.append(dict(attempt))
                seen_attempts.add(digest)
    pending = len(expected_fingerprints - outcomes.keys())
    merged = {
        "schema_version": _CHECKPOINT_SCHEMA_VERSION,
        "calibration_id": calibration_id,
        "identity": identity,
        "outcomes": outcomes,
        "attempts": attempts,
        "status": "completed" if pending == 0 else "incomplete",
        "pending": pending,
    }
    reasons = {
        checkpoint.get("incomplete_reason") for checkpoint in checkpoints
        if checkpoint.get("incomplete_reason") is not None
    }
    if pending and reasons:
        merged["incomplete_reason"] = (
            "execution_error" if "execution_error" in reasons else "deadline_exhausted"
        )
    return merged


def pending_mutation_records(corpus: list[dict], checkpoint: dict) -> list[dict]:
    """Select canonical corpus records that lack a terminal outcome."""
    outcomes = checkpoint.get("outcomes")
    if not isinstance(outcomes, dict):
        raise ValueError("mutation checkpoint outcomes are malformed")
    fingerprints = [record.get("fingerprint") for record in corpus if isinstance(record, dict)]
    if len(fingerprints) != len(corpus) or len(fingerprints) != len(set(fingerprints)):
        raise ValueError("mutation corpus fingerprints are incomplete or duplicated")
    if not set(outcomes) <= set(fingerprints):
        raise ValueError("mutation checkpoint contains a fingerprint outside its corpus")
    return sorted(
        (record for record in corpus if record["fingerprint"] not in outcomes),
        key=lambda record: record["fingerprint"],
    )


def execute_pending_mutations(
    root: str,
    corpus: list[dict],
    mapping: dict[str, list[str]],
    line_ranges: list[dict],
    checkpoint: dict,
    timeout: int,
    checkpoint_path: Path | None = None,
) -> dict:
    """Execute only pending canonical mutants after verifying current local IDs."""
    expected = {record["fingerprint"] for record in corpus}
    merged = merge_mutation_checkpoints([checkpoint], expected)
    merged.pop("incomplete_reason", None)
    if checkpoint_path is not None:
        _write_json_atomic(checkpoint_path, merged)
    started = time.monotonic()
    deadline_exhausted = False
    for file in sorted(mapping):
        file_pending = [record for record in pending_mutation_records(corpus, merged) if record["file"] == file]
        if not file_pending:
            continue
        ranges = [item for item in line_ranges if item["file"] == file]
        remaining = timeout - int(time.monotonic() - started)
        if remaining < 1:
            deadline_exhausted = True
            break
        generated = _preflight_mutmut(
            root, [file], mapping[file], {file: mapping[file]}, remaining, ranges,
        )
        if generated.get("status") != "completed":
            deadline_exhausted = generated.get("deadline_exhausted") is True
            merged["incomplete_reason"] = (
                "deadline_exhausted" if deadline_exhausted else "execution_error"
            )
            break
        current = {record["fingerprint"]: record for record in generated.get("corpus", [])}
        file_expected = {record["fingerprint"] for record in corpus if record["file"] == file}
        if set(current) != file_expected:
            raise ValueError(f"regenerated mutation corpus differs for {file}")
        for record in file_pending:
            remaining = timeout - int(time.monotonic() - started)
            if remaining < 1:
                deadline_exhausted = True
                break
            regenerated = current[record["fingerprint"]]
            locator = regenerated.get("locator", {})
            if regenerated.get("file") != file or locator.get("file") != file:
                raise ValueError(f"regenerated mutation locator differs for {file}")
            engine_id = locator.get("engine_id")
            if not isinstance(engine_id, str) or re.fullmatch(r"[1-9][0-9]*", engine_id) is None:
                raise ValueError(f"regenerated mutation engine ID is invalid for {file}")
            attempt_started = time.monotonic()
            run = None
            try:
                run = _run([
                    "mutmut", "run", engine_id, "--paths-to-mutate=" + file,
                    "--test-time-base", str(timeout), "--runner",
                    "python -m pytest -x --assert=plain " + shlex.join(mapping[file]),
                ], root, remaining)
                if run.returncode < 0 or run.returncode & 1 or run.returncode & ~15:
                    raise OSError(f"mutmut exited with {run.returncode}")
                ids, error = _collect_range_results(root, ranges, MUTMUT_VERSION, run.returncode)
                if error:
                    raise OSError(error["message"])
                if ids is None:
                    raise OSError("mutmut did not return mutation results")
                observed = [state for state in _STATES if engine_id in ids[state]]
                if len(observed) != 1 or observed[0] == "untested":
                    raise OSError("mutmut did not produce one terminal outcome")
                if observed[0] == "skipped":
                    raise OSError("mutmut skipped a required mutation outcome")
                duration_ms = round((time.monotonic() - attempt_started) * 1000)
                merged["outcomes"][record["fingerprint"]] = {
                    "state": observed[0], "duration_ms": duration_ms,
                }
                merged["attempts"].append({
                    "fingerprint": record["fingerprint"], "status": "completed",
                    "state": observed[0], "duration_ms": duration_ms,
                })
                merged["pending"] = len(expected - merged["outcomes"].keys())
                merged["status"] = "completed" if merged["pending"] == 0 else "incomplete"
                if checkpoint_path is not None:
                    _write_json_atomic(checkpoint_path, merged)
            except subprocess.TimeoutExpired:
                deadline_exhausted = True
                merged["incomplete_reason"] = "deadline_exhausted"
                break
            except OSError as exc:
                attempt = {
                    "fingerprint": record["fingerprint"], "status": "execution_error",
                    "message": _safe_mutation_diagnostic(str(exc), root),
                }
                if run is not None:
                    attempt.update(
                        stdout=_safe_mutation_diagnostic(run.stdout, root),
                        stderr=_safe_mutation_diagnostic(run.stderr, root),
                    )
                merged["attempts"].append(attempt)
                merged["incomplete_reason"] = "execution_error"
                if checkpoint_path is not None:
                    _write_json_atomic(checkpoint_path, merged)
                break
        if deadline_exhausted:
            break
        if any(
            attempt["status"] == "execution_error"
            for attempt in merged["attempts"][-len(file_pending):]
        ):
            break
    merged["pending"] = len(expected - merged["outcomes"].keys())
    merged["status"] = "completed" if merged["pending"] == 0 else "incomplete"
    if merged["status"] == "completed":
        merged.pop("incomplete_reason", None)
    elif deadline_exhausted:
        merged["incomplete_reason"] = "deadline_exhausted"
    if checkpoint_path is not None:
        _write_json_atomic(checkpoint_path, merged)
    return merged


def report_from_mutation_checkpoint(corpus: list[dict], checkpoint: dict) -> dict:
    """Derive outcome counts and public non-killed evidence from a complete ledger."""
    if checkpoint.get("status") != "completed" or checkpoint.get("pending") != 0:
        raise ValueError("mutation checkpoint is incomplete")
    outcomes = checkpoint.get("outcomes", {})
    fingerprints = {record["fingerprint"] for record in corpus}
    if set(outcomes) != fingerprints:
        raise ValueError("mutation checkpoint does not exactly cover its corpus")
    counts = {state: 0 for state in _STATES}
    records = []
    for record in corpus:
        state = outcomes[record["fingerprint"]]["state"]
        counts[state] += 1
        if state != "killed":
            records.append({**record, "state": state})
    return {
        **counts,
        "non_killed": sorted(records, key=lambda record: record["fingerprint"]),
        "duration_ms": sum(outcome["duration_ms"] for outcome in outcomes.values()),
    }


def _capacity_unit_candidates(preflight: dict, manifests: list[dict]) -> list[dict]:
    """Map the corpus exactly once to executor-compatible shard/file windows."""
    corpus = preflight.get("corpus")
    if not isinstance(corpus, list):
        raise ValueError("capacity validation preflight corpus is malformed")
    by_shard: dict[int, list[dict]] = {}
    for record in corpus:
        if not isinstance(record, dict) or not isinstance(record.get("shard_index"), int):
            raise ValueError("capacity validation corpus record is malformed")
        by_shard.setdefault(record["shard_index"], []).append(record)
    candidates = []
    seen: set[str] = set()
    for manifest in manifests:
        shard = manifest["shard_index"]
        shard_records = by_shard.get(shard, [])
        ranges_by_file: dict[str, list[dict]] = {}
        for line_range in manifest["ranges"]:
            ranges_by_file.setdefault(line_range["file"], []).append(dict(line_range))
        for file, ranges in sorted(ranges_by_file.items()):
            records = sorted(
                (
                    record for record in shard_records
                    if record.get("file") == file
                ),
                key=lambda record: record["fingerprint"],
            )
            if not records:
                continue
            groups = {tuple(record.get("mapped_tests", [])) for record in records}
            if len(groups) != 1 or not next(iter(groups)):
                raise ValueError("capacity validation file window has inconsistent mapped tests")
            fingerprints = [record["fingerprint"] for record in records]
            if any(not isinstance(item, str) or item in seen for item in fingerprints):
                raise ValueError("capacity validation file-window fingerprints are duplicated or malformed")
            seen.update(fingerprints)
            mapped_tests = list(next(iter(groups)))
            candidates.append({
                "source_shard_index": shard,
                "manifest_digest": manifest["digest"],
                "file": file,
                "ranges": sorted(ranges, key=lambda item: (item["start"], item["end"])),
                "mapped_tests": mapped_tests,
                "mapped_test_group_digest": _canonical_digest(mapped_tests),
                "fingerprints": fingerprints,
            })
    declared = preflight.get("fingerprints")
    if not isinstance(declared, list) or seen != set(declared):
        raise ValueError("capacity validation file windows do not exactly cover the canonical corpus")
    return candidates


def build_capacity_validation_plan(
    root: str,
    cfg: dict,
    preflight: dict,
    manifests: list[dict],
    *,
    experiment_id: str,
    revision: str,
    historical_measured_files: set[str],
    historical_source: dict,
    prediction_seconds: dict[str, float],
    environment_identities: dict[str, dict] | None = None,
) -> dict:
    """Freeze low/high whole-file units across six mapped-test-cost strata."""
    from fettle.staged_preflight import (
        validate_capacity_authorization,
        validate_capacity_authorization_contract,
    )

    authorization_id = validate_capacity_authorization(preflight.get("authorization_id"))
    authorization_contract = validate_capacity_authorization_contract(
        preflight.get("authorization_contract"),
        authorization_id=authorization_id,
        candidate_sha=revision,
        experiment_id=experiment_id,
    )
    if re.fullmatch(r"capval-[A-Za-z0-9_-]{1,57}", experiment_id) is None:
        raise ValueError("capacity validation experiment ID is malformed")
    if (
        preflight.get("kind") != "capacity_validation_corpus"
        or preflight.get("status") != "enumerated"
        or preflight.get("passed") is not False
        or any(preflight.get(field) is not False for field in (
            "qualification_eligible", "billing_authority", "authoritative_predecessor",
        ))
    ):
        raise ValueError("capacity validation requires a completed canonical enumeration")
    if preflight.get("revision") != revision or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("capacity validation candidate revision differs")
    manifests = sorted(manifests, key=lambda item: item.get("shard_index", -1))
    if [item.get("shard_index") for item in manifests] != list(range(len(manifests))):
        raise ValueError("capacity validation manifests are incomplete")
    manifest_digests = [item["digest"] for item in manifests]
    if preflight.get("manifest_digests") != manifest_digests:
        raise ValueError("capacity validation enumeration is not bound to the manifests")
    corpus = preflight.get("corpus")
    fingerprints = preflight.get("fingerprints")
    if (
        preflight.get("shard_count") != len(manifests)
        or not isinstance(corpus, list)
        or not isinstance(fingerprints, list)
        or fingerprints != sorted(fingerprints)
        or len(fingerprints) != len(set(fingerprints))
        or preflight.get("corpus_digest") != _canonical_digest(corpus)
        or [record.get("fingerprint") for record in corpus if isinstance(record, dict)] != fingerprints
    ):
        raise ValueError("capacity validation canonical enumeration identity is malformed")
    required_predictions = {"optimistic", "central", "conservative", "stress"}
    if set(prediction_seconds) != required_predictions or any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 600
        for value in prediction_seconds.values()
    ):
        raise ValueError("capacity validation prediction assumptions are malformed")
    if any(not isinstance(item, str) or not item.endswith(".py") for item in historical_measured_files):
        raise ValueError("capacity validation historical file identity is malformed")
    historical_required = {
        "candidate_sha", "run_ids", "artifact_counts", "historical_fingerprint_digest",
        "candidate_matched_fingerprint_digest", "candidate_matched_fingerprint_count",
        "candidate_measured_file_digest", "candidate_measured_file_count",
        "engine_version", "evidence_role", "reusable_for_candidate",
    }
    if (
        set(historical_source) != historical_required
        or re.fullmatch(r"[0-9a-f]{40}", str(historical_source.get("candidate_sha", ""))) is None
        or historical_source.get("run_ids") != ["31850858224", "31865158733"]
        or historical_source.get("artifact_counts") != {
            "31850858224": 514, "31865158733": 514,
        }
        or re.fullmatch(r"[0-9a-f]{64}", str(historical_source.get("historical_fingerprint_digest", ""))) is None
        or re.fullmatch(r"[0-9a-f]{64}", str(historical_source.get("candidate_matched_fingerprint_digest", ""))) is None
        or historical_source.get("candidate_matched_fingerprint_digest")
        != "cc57b1f709083447884b31ac5f67d647d9fc15a73b2e84bda18d68e06e0aa1de"
        or historical_source.get("historical_fingerprint_digest")
        != "75807358bcaaed80efb2f0f3cd5ed99e9f573f2ded26c50e2c6281c851abe5b3"
        or historical_source.get("candidate_measured_file_digest") != _canonical_digest(
            sorted(historical_measured_files)
        )
        or historical_source.get("candidate_measured_file_count") != len(historical_measured_files)
        or historical_source.get("engine_version") != MUTMUT_VERSION
        or historical_source.get("evidence_role") != "modeling_only_terminal_non_pass"
        or historical_source.get("reusable_for_candidate") is not False
        or historical_source.get("candidate_sha") == revision
    ):
        raise ValueError("capacity validation historical source provenance is malformed")

    candidates = _capacity_unit_candidates(preflight, manifests)
    candidate_files = {candidate["file"] for candidate in candidates}
    if not historical_measured_files <= candidate_files:
        raise ValueError("capacity validation historical measured files differ from candidate")
    measured_files = historical_measured_files
    eligible = sorted(
        (candidate for candidate in candidates if candidate["file"] not in measured_files),
        key=lambda unit: (
            len(unit["mapped_tests"]), unit["mapped_test_group_digest"],
            unit["file"], unit["source_shard_index"],
        ),
    )
    if len(eligible) < 12:
        raise ValueError("capacity validation requires twelve historically unmeasured file windows")
    strata = [
        eligible[(len(eligible) * index) // 6:(len(eligible) * (index + 1)) // 6]
        for index in range(6)
    ]
    if any(len(stratum) < 2 for stratum in strata):
        raise ValueError("capacity validation mapped-test-cost strata are not meaningful")

    selected = []
    for stratum_index, stratum in enumerate(strata):
        units = sorted(
            stratum,
            key=lambda unit: (
                len(unit["fingerprints"]), unit["file"], unit["source_shard_index"],
            ),
        )
        choices = [units[0], units[-1]]
        if (choices[0]["source_shard_index"], choices[0]["file"]) == (
            choices[1]["source_shard_index"], choices[1]["file"]
        ):
            raise ValueError("capacity validation low/high units are not distinct")
        for cost_class, unit in zip(("low", "high"), choices, strict=True):
            count = len(unit["fingerprints"])
            mapping = _mapped_tests(root, [unit["file"]], cfg.get("test_mappings", {}))
            mapped_tests = _validated_mapped_test_order(
                unit["mapped_tests"], mapping.get(unit["file"], []),
            )
            environment = (
                environment_identities.get(unit["file"])
                if environment_identities is not None
                else _runtime_cache_identity(root, list(mapping), mapping, cfg)
            )
            if environment is None:
                raise ValueError("capacity validation selection environment identity is incomplete")
            selected.append({
                "unit_index": len(selected),
                "cost_class": cost_class,
                "cost_stratum": stratum_index,
                "historically_measured_file": False,
                **unit,
                "mapped_tests": mapped_tests,
                "environment_digest": _checkpoint_environment_digest(environment),
                "predicted_minutes": {
                    name: round(count * seconds / 60, 6)
                    for name, seconds in sorted(prediction_seconds.items())
                },
            })
    selected_fingerprints = [item for unit in selected for item in unit["fingerprints"]]
    if len(selected) != 12 or len(selected_fingerprints) != len(set(selected_fingerprints)):
        raise ValueError("capacity validation selection is incomplete or duplicated")
    plan = {
        "schema_version": _CAPACITY_PLAN_SCHEMA_VERSION,
        "kind": "capacity_validation_plan",
        "status": "completed",
        "passed": False,
        "qualification_eligible": False,
        "billing_authority": False,
        "authoritative_predecessor": False,
        "authorization_id": authorization_id,
        "authorization_contract": authorization_contract,
        "experiment_id": experiment_id,
        "revision": revision,
        "preflight_digest": _canonical_digest(preflight),
        "preflight_corpus_digest": preflight["corpus_digest"],
        "manifest_digests": manifest_digests,
        "selection_policy": "six-mapped-test-cost-strata-unmeasured-files-low-high-fingerprint-count-v2",
        "prediction_seconds_per_unobserved_fingerprint": dict(sorted(prediction_seconds.items())),
        "historical_measured_files": sorted(historical_measured_files),
        "historical_source": historical_source,
        "decision_contract": capacity_validation_decision_contract(),
        "coverage": {
            "canonical_fingerprints": len(preflight["fingerprints"]),
            "historically_measured_files": len(measured_files),
            "historically_unmeasured_file_windows": len(eligible),
            "selected_cost_strata": 6,
            "selected_units": 12,
            "selected_fingerprints": len(selected_fingerprints),
            "supports_corpus_wide_p95": False,
        },
        "units": selected,
    }
    plan["digest"] = _canonical_digest(plan)
    return plan


def load_capacity_validation_plan(path: Path) -> dict:
    """Load a strict non-authoritative sample plan."""
    value = json.loads(path.read_text(encoding="utf-8"))
    required = {
        "schema_version", "kind", "status", "passed", "qualification_eligible",
        "billing_authority", "authoritative_predecessor", "authorization_id",
        "authorization_contract",
        "experiment_id", "revision",
        "preflight_digest", "preflight_corpus_digest", "manifest_digests",
        "selection_policy", "prediction_seconds_per_unobserved_fingerprint",
        "historical_measured_files", "coverage", "units", "digest",
        "historical_source", "decision_contract",
    }
    if not isinstance(value, dict) or set(value) != required:
        raise ValueError("capacity validation plan has an unsupported schema")
    if (
        value.get("schema_version") != _CAPACITY_PLAN_SCHEMA_VERSION
        or value.get("kind") != "capacity_validation_plan"
        or value.get("status") != "completed"
        or value.get("passed") is not False
        or any(value.get(field) is not False for field in (
            "qualification_eligible", "billing_authority", "authoritative_predecessor",
        ))
        or len(value.get("units", [])) != 12
        or value.get("decision_contract") != capacity_validation_decision_contract()
    ):
        raise ValueError("capacity validation plan is not non-authoritative and complete")
    from fettle.staged_preflight import validate_capacity_authorization_contract

    validate_capacity_authorization_contract(
        value.get("authorization_contract"),
        authorization_id=value.get("authorization_id"),
        candidate_sha=value.get("revision"),
        experiment_id=value.get("experiment_id"),
    )
    payload = {key: item for key, item in value.items() if key != "digest"}
    if value["digest"] != _canonical_digest(payload):
        raise ValueError("capacity validation plan digest differs")
    indexes = [unit.get("unit_index") for unit in value["units"] if isinstance(unit, dict)]
    fingerprints = [
        fingerprint for unit in value["units"] if isinstance(unit, dict)
        for fingerprint in unit.get("fingerprints", [])
    ]
    if indexes != list(range(12)) or len(fingerprints) != len(set(fingerprints)):
        raise ValueError("capacity validation plan units are incomplete or duplicated")
    return value


def capacity_validation_decision_contract() -> dict:
    """Return the pre-observation model decision and timer semantics."""
    return {
        "schema_version": "1",
        "kind": "capacity_validation_decision_contract",
        "decision": (
            "invest_in_separately_reviewed_cost_aware_repartitioning_prototype_or_"
            "reject_fingerprint_ranking_and_or_range_granularity"
        ),
        "non_claims": [
            "optimal_scheduler", "corpus_wide_p95", "full_campaign_budget",
            "mutation_qualification",
        ],
        "reported_calibration_context_not_renewed": {
            "source": "docs/calibration-budget-contract-amendment.md",
            "launch_cutoff_runner_minutes": 10800,
            "material_reserve_runner_minutes": 2160,
            "material_reserve_fraction_of_launch_cutoff": 0.2,
            "material_reserve_projection_max_runner_minutes": 8640,
            "worker_window_seconds": 1740,
            "maximum_windows_per_shard": 2,
            "two_window_seconds": 3480,
        },
        "prediction_error": {
            "reference": "central_seconds_per_unobserved_fingerprint",
            "absolute_relative_error_median_max": 0.35,
            "optimistic_to_conservative_units_min": 10,
            "stress_rate_exceedances_max": 0,
        },
        "ranking": {
            "qualifying_count_ratio_min": 1.5,
            "qualifying_central_delta_seconds_min": 60,
            "concordance_duration_ratio_min": 1.2,
            "concordance_delta_seconds_min": 60,
            "investment_concordant_pairs_min": 5,
            "investment_material_inversions_max": 0,
            "material_inversion_duration_ratio_max": 0.8,
            "material_inversion_delta_seconds_min": 60,
            "reject_distinct_group_inversions_min": 2,
        },
        "timers": {
            "execution": {
                "deadline_seconds": 720,
                "interval": "execute_pending_mutations_monotonic_elapsed",
                "timeout_semantics": "right_censored_at_observed_execution_boundary",
            },
            "workflow_step": {
                "deadline_seconds": 840,
                "interval": "github_actions_execute_step_elapsed",
                "timeout_semantics": "not_an_execution_duration",
            },
            "operating_target": {
                "deadline_seconds": 960,
                "interval": "whole_provider_worker_elapsed",
                "timeout_semantics": "not_proven_exceeded_by_720_or_840_second_censoring",
            },
            "whole_worker": {
                "deadline_seconds": 1200,
                "interval": "whole_provider_worker_elapsed",
                "timeout_semantics": "hard_containment_not_success",
            },
        },
        "censoring": {
            "exact_completion": "closed_interval",
            "verified_incomplete": "right_censored_at_timer_specific_observed_boundary",
            "unknown": "missing_malformed_stale_conflicting_or_unverifiable",
            "shorter_timeout_never_proves_operating_target_exceeded": True,
        },
        "outcome_precedence": [
            "reject_granularity_if_exact_attributable_whole_worker_interval_exceeds_960_seconds",
            "reject_ranking_if_two_material_inversions_in_distinct_qualifying_groups",
            "invest_if_all_12_exact_and_all_prediction_ranking_timing_identity_gates_pass",
            "inconclusive",
        ],
        "granularity_limit": (
            "A 720-second execution censor or 840-second step timeout cannot reject the "
            "960-second range operating target; it makes investment fail and remains inconclusive."
        ),
        "substitution_allowed": False,
        "rerun_allowed": False,
    }


def validate_capacity_validation_package(
    root: str,
    cfg: dict,
    directory: Path,
    *,
    revision: str,
    experiment_id: str,
    plan_file_sha256: str,
) -> dict:
    """Validate every frozen preparation input before measurement fan-out."""
    plan_path = directory / "capacity-validation-plan.json"
    corpus_path = directory / "capacity-validation-corpus.json"
    manifest_dir = directory / "capacity-manifests"
    if hashlib.sha256(plan_path.read_bytes()).hexdigest() != plan_file_sha256:
        raise ValueError("capacity validation plan file SHA-256 differs")
    plan = load_capacity_validation_plan(plan_path)
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    manifests = [
        load_partition_manifest(path)
        for path in sorted(
            manifest_dir.glob("partition-*.json"),
            key=lambda path: int(path.stem.split("-")[1]),
        )
    ]
    if plan["revision"] != revision or plan["experiment_id"] != experiment_id:
        raise ValueError("capacity validation plan dispatch identity differs")
    if _canonical_digest(corpus) != plan["preflight_digest"]:
        raise ValueError("capacity validation corpus digest differs")
    if corpus.get("revision") != revision or corpus.get("corpus_digest") != plan["preflight_corpus_digest"]:
        raise ValueError("capacity validation corpus identity differs")
    if [manifest["digest"] for manifest in manifests] != plan["manifest_digests"]:
        raise ValueError("capacity validation manifest identity differs")
    if len(manifests) != corpus.get("shard_count"):
        raise ValueError("capacity validation manifests are incomplete")
    rebuilt = build_capacity_validation_plan(
        root, cfg, corpus, manifests,
        experiment_id=experiment_id, revision=revision,
        historical_measured_files=set(plan["historical_measured_files"]),
        historical_source=plan["historical_source"],
        prediction_seconds=plan["prediction_seconds_per_unobserved_fingerprint"],
    )
    if rebuilt != plan:
        raise ValueError("capacity validation plan does not reproduce from its frozen inputs")
    return plan


def build_capacity_recovery_lineage(
    corpus: dict,
    plan: dict,
    artifact_pages: list[dict],
    job_pages: list[dict],
    accounting: dict,
    historical_evidence: dict,
    *,
    controller_sha: str,
    source_executor_sha256: str,
    recovery_experiment_id: str,
    plan_file_sha256: str,
    continuation_run_id: str,
) -> dict:
    """Bind a recovered source package without changing its failed source history."""
    from fettle.staged_preflight import capacity_recovery_authorization_contract

    source_sha = "65e63d953b45d3672c24df74d0a1364b83a0157b"
    source_run_id = "39263581356"
    source_grant = "AH-PREP-CONTAINMENT-20261019-C"
    recovery_grant = "AH-CORPUS-RECOVERY-20261020-A"
    corpus_digest = "bec653555a4bdbd32159699f3c0bd3826403b326a287a5bf0cc97b157dee6ccf"
    if (
        not re.fullmatch(r"[0-9a-f]{40}", controller_sha)
        or controller_sha == source_sha
        or re.fullmatch(r"[0-9a-f]{64}", source_executor_sha256) is None
        or not re.fullmatch(r"[0-9a-f]{64}", plan_file_sha256)
    ):
        raise ValueError("capacity recovery controller or plan identity is malformed")
    if (
        corpus.get("kind") != "capacity_validation_corpus"
        or corpus.get("revision") != source_sha
        or corpus.get("corpus_digest") != corpus_digest
        or corpus.get("authorization_id") != source_grant
        or corpus.get("shard_count") != 256
        or len(corpus.get("manifest_digests", [])) != 256
        or len(set(corpus.get("manifest_digests", []))) != 256
        or len(corpus.get("fingerprints", [])) != 52609
        or len(set(corpus.get("fingerprints", []))) != 52609
    ):
        raise ValueError("capacity recovery source corpus identity differs")
    if (
        plan.get("kind") != "capacity_validation_plan"
        or plan.get("revision") != source_sha
        or plan.get("authorization_id") != source_grant
        or plan.get("preflight_corpus_digest") != corpus_digest
        or plan.get("manifest_digests") != corpus["manifest_digests"]
        or len(plan.get("units", [])) != 12
    ):
        raise ValueError("capacity recovery source plan identity differs")

    artifacts = [
        artifact for page in artifact_pages if isinstance(page, dict)
        for artifact in page.get("artifacts", []) if isinstance(artifact, dict)
    ]
    prefix = f"capacity-validation-enumeration-{source_run_id}-"
    enumeration = [artifact for artifact in artifacts if str(artifact.get("name", "")).startswith(prefix)]
    indexes = []
    artifact_digests = []
    for artifact in enumeration:
        try:
            index = int(artifact["name"].removeprefix(prefix))
        except (KeyError, ValueError) as exc:
            raise ValueError("capacity recovery artifact identity is malformed") from exc
        workflow_run = artifact.get("workflow_run")
        digest = str(artifact.get("digest", ""))
        if (
            not isinstance(workflow_run, dict)
            or str(workflow_run.get("id")) != source_run_id
            or workflow_run.get("head_sha") != source_sha
            or artifact.get("expired") is not False
            or re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is None
        ):
            raise ValueError("capacity recovery artifact origin or digest differs")
        indexes.append(index)
        artifact_digests.append(digest.removeprefix("sha256:"))
    if sorted(indexes) != list(range(256)) or len(artifact_digests) != len(set(artifact_digests)):
        raise ValueError("capacity recovery artifacts are missing, duplicated, or substituted")

    historical_artifacts = {
        artifact.get("name"): artifact for artifact in artifacts
        if artifact.get("name") in {
            f"capacity-preparation-admission-{source_run_id}-18",
            f"capacity-preparation-monitor-{source_run_id}",
        }
    }
    expected_historical_digests = {
        f"capacity-preparation-admission-{source_run_id}-18":
            "6215c9dd61fe67deaacee09958177115782de2acaf4b80dbd02b0c4928b616ca",
        f"capacity-preparation-monitor-{source_run_id}":
            "cefe007d9ff958e4c7c504176544f439e8fb03d63d85b62b5b87391c5ae0f8f4",
    }
    if set(historical_artifacts) != set(expected_historical_digests):
        raise ValueError("capacity recovery historical artifacts are missing or substituted")
    for name, expected_digest in expected_historical_digests.items():
        artifact = historical_artifacts[name]
        workflow_run = artifact.get("workflow_run")
        if (
            artifact.get("expired") is not False
            or artifact.get("digest") != f"sha256:{expected_digest}"
            or not isinstance(workflow_run, dict)
            or str(workflow_run.get("id")) != source_run_id
            or workflow_run.get("head_sha") != source_sha
        ):
            raise ValueError("capacity recovery historical artifact origin or digest differs")
    expected_historical = {
        "gate_18": {
            "artifact_sha256": expected_historical_digests[
                f"capacity-preparation-admission-{source_run_id}-18"
            ],
            "collection_sha256":
                "08092c3d8d3e293a769741ad69026736aefcb6c1582cbf0dc7ce932fee2d9b96",
            "jobs_sha256":
                "81696980bb48b8493928507db0260338b133bf902348dede279934061726c3a4",
            "observed_nonterminal_job_id": 118127166658,
            "observed_nonterminal_shard": 249,
            "observed_status": "in_progress",
            "observed_conclusion": None,
            "disposition": "failed_closed_non_pass",
        },
        "monitor": {
            "artifact_sha256": expected_historical_digests[
                f"capacity-preparation-monitor-{source_run_id}"
            ],
            "final_decision_sha256":
                "be85db0399088309da689f8196dad1efd7efe8aacb775c64993ed66996c19a3a",
            "action": "stop_and_reconcile",
            "terminal_evidence": "unavailable",
            "next_permitted_action": "stop_and_reconcile",
        },
    }
    if historical_evidence != expected_historical:
        raise ValueError("capacity recovery historical non-pass evidence differs")

    jobs = [
        job for page in job_pages if isinstance(page, dict)
        for job in page.get("jobs", []) if isinstance(job, dict)
    ]
    worker_by_index = {}
    pattern = re.compile(r"capacity-enumerate-[0-9]+ \(([0-9]+)\) / capacity validation \(enumerate [0-9]+\)")
    for job in jobs:
        match = pattern.fullmatch(str(job.get("name", "")))
        if match is None:
            continue
        index = int(match.group(1))
        if index in worker_by_index:
            raise ValueError("capacity recovery worker origin is duplicated")
        if (
            str(job.get("run_id")) != source_run_id
            or str(job.get("run_attempt")) != "1"
            or job.get("status") != "completed"
            or job.get("conclusion") != "success"
        ):
            raise ValueError("capacity recovery worker is foreign or nonterminal")
        worker_by_index[index] = job.get("id")
    if sorted(worker_by_index) != list(range(256)):
        raise ValueError("capacity recovery terminal worker coverage differs")

    floors = {
        "workers": 475.89,
        "support": 10.27,
        "cancellation_uncertainty": 56.88,
    }
    if (
        not isinstance(accounting, dict)
        or accounting.get("billing_authority") is not False
        or accounting.get("historical_operational_floor_minutes") != floors
        or accounting.get("observed_operational_minutes") != floors
    ):
        raise ValueError("capacity recovery historical accounting is incompatible")
    recovery_contract = capacity_recovery_authorization_contract(
        recovery_grant, source_sha, recovery_experiment_id,
    )
    lineage = {
        "schema_version": "1",
        "kind": "capacity_validation_recovery_lineage",
        "status": "completed",
        "passed": False,
        "qualification_eligible": False,
        "billing_authority": False,
        "authoritative_predecessor": False,
        "source": {
            "candidate_sha": source_sha,
            "executor_module_sha256": source_executor_sha256,
            "run_id": source_run_id,
            "run_attempt": "1",
            "gate_id": 18,
            "authorization_id": source_grant,
            "historical_disposition": "failed_closed_non_pass",
            "historical_evidence": historical_evidence,
            "corpus_digest": corpus_digest,
            "manifest_digests": corpus["manifest_digests"],
            "artifact_zip_sha256": artifact_digests,
            "worker_job_ids": [worker_by_index[index] for index in range(256)],
            "operational_floor_minutes": floors,
            "observed_operational_minutes": accounting["observed_operational_minutes"],
        },
        "recovery": {
            "authorization_id": recovery_grant,
            "authorization_contract": recovery_contract,
            "experiment_id": recovery_experiment_id,
            "controller_sha": controller_sha,
            "continuation": {
                "failed_admitted_run_id": continuation_run_id,
                "head_sha": "ebd1e057ae3497b6ec72ef709a08d0c33d1b2bb8",
                "marker_artifact_id": 12250220498,
                "marker_digest": "sha256:6a938890d590b7dbb48eb5f91c650e5d347f7e86d27d74ef30052f307ba52280",
                "disposition": "failed_closed_non_pass",
            },
        },
        "package": {
            "plan_digest": plan["digest"],
            "plan_file_sha256": plan_file_sha256,
            "preflight_digest": _canonical_digest(corpus),
            "selected_units": 12,
        },
        "enumeration_repeated": False,
        "rerun_allowed": False,
        "substitution_allowed": False,
    }
    lineage["digest"] = _canonical_digest(lineage)
    return lineage


def validate_capacity_recovery_lineage(
    lineage: dict, corpus: dict, plan: dict, *, controller_sha: str,
    recovery_experiment_id: str, plan_file_sha256: str,
) -> dict:
    """Validate the data-only recovery boundary consumed before measurement."""
    from fettle.staged_preflight import validate_capacity_recovery_authorization_contract

    if not isinstance(lineage, dict) or lineage.get("kind") != "capacity_validation_recovery_lineage":
        raise ValueError("capacity recovery lineage is missing or malformed")
    payload = {key: value for key, value in lineage.items() if key != "digest"}
    source = lineage.get("source")
    recovery = lineage.get("recovery")
    package = lineage.get("package")
    expected_floors = {
        "workers": 475.89,
        "support": 10.27,
        "cancellation_uncertainty": 56.88,
    }
    expected_historical = {
        "gate_18": {
            "artifact_sha256":
                "6215c9dd61fe67deaacee09958177115782de2acaf4b80dbd02b0c4928b616ca",
            "collection_sha256":
                "08092c3d8d3e293a769741ad69026736aefcb6c1582cbf0dc7ce932fee2d9b96",
            "jobs_sha256":
                "81696980bb48b8493928507db0260338b133bf902348dede279934061726c3a4",
            "observed_nonterminal_job_id": 118127166658,
            "observed_nonterminal_shard": 249,
            "observed_status": "in_progress",
            "observed_conclusion": None,
            "disposition": "failed_closed_non_pass",
        },
        "monitor": {
            "artifact_sha256":
                "cefe007d9ff958e4c7c504176544f439e8fb03d63d85b62b5b87391c5ae0f8f4",
            "final_decision_sha256":
                "be85db0399088309da689f8196dad1efd7efe8aacb775c64993ed66996c19a3a",
            "action": "stop_and_reconcile",
            "terminal_evidence": "unavailable",
            "next_permitted_action": "stop_and_reconcile",
        },
    }
    artifact_digests = source.get("artifact_zip_sha256", []) if isinstance(source, dict) else []
    worker_ids = source.get("worker_job_ids", []) if isinstance(source, dict) else []
    observed = source.get("observed_operational_minutes", {}) if isinstance(source, dict) else {}
    if (
        lineage.get("digest") != _canonical_digest(payload)
        or any(lineage.get(field) is not False for field in (
            "passed", "qualification_eligible", "billing_authority", "authoritative_predecessor",
        ))
        or lineage.get("enumeration_repeated") is not False
        or lineage.get("rerun_allowed") is not False
        or lineage.get("substitution_allowed") is not False
        or not isinstance(source, dict) or not isinstance(recovery, dict) or not isinstance(package, dict)
        or source.get("historical_disposition") != "failed_closed_non_pass"
        or source.get("run_id") != "39263581356"
        or source.get("run_attempt") != "1"
        or source.get("gate_id") != 18
        or source.get("authorization_id") != "AH-PREP-CONTAINMENT-20261019-C"
        or source.get("historical_evidence") != expected_historical
        or source.get("operational_floor_minutes") != expected_floors
        or observed != expected_floors
        or len(artifact_digests) != 256
        or len(set(artifact_digests)) != 256
        or any(re.fullmatch(r"[0-9a-f]{64}", str(digest)) is None for digest in artifact_digests)
        or len(worker_ids) != 256
        or len(set(worker_ids)) != 256
        or any(type(job_id) is not int or job_id < 1 for job_id in worker_ids)
        or re.fullmatch(r"[0-9a-f]{64}", str(source.get("executor_module_sha256", ""))) is None
        or source.get("candidate_sha") != corpus.get("revision")
        or source.get("corpus_digest") != corpus.get("corpus_digest")
        or source.get("manifest_digests") != corpus.get("manifest_digests")
        or recovery.get("controller_sha") != controller_sha
        or recovery.get("continuation") != {
            "failed_admitted_run_id": "39391306615",
            "head_sha": "ebd1e057ae3497b6ec72ef709a08d0c33d1b2bb8",
            "marker_artifact_id": 12250220498,
            "marker_digest": "sha256:6a938890d590b7dbb48eb5f91c650e5d347f7e86d27d74ef30052f307ba52280",
            "disposition": "failed_closed_non_pass",
        }
        or recovery.get("experiment_id") != recovery_experiment_id
        or package.get("plan_digest") != plan.get("digest")
        or package.get("plan_file_sha256") != plan_file_sha256
        or package.get("preflight_digest") != _canonical_digest(corpus)
        or package.get("selected_units") != 12
    ):
        raise ValueError("capacity recovery lineage is stale or conflicting")
    validate_capacity_recovery_authorization_contract(
        recovery.get("authorization_contract"),
        authorization_id=recovery.get("authorization_id"),
        candidate_sha=source.get("candidate_sha"),
        experiment_id=recovery_experiment_id,
    )
    return lineage


def validate_capacity_validation_results(
    reports: list[dict],
    expected_indexes: list[int],
    *,
    revision: str,
    experiment_id: str,
    plan_digest: str,
    authorization_id: str,
    authorization_contract: dict,
) -> None:
    """Require complete, distinct, digest-valid unit results before later admission."""
    if len(reports) != len(expected_indexes):
        raise ValueError("capacity validation result count differs")
    if sorted(report.get("unit_index") for report in reports if isinstance(report, dict)) != expected_indexes:
        raise ValueError("capacity validation result indexes differ")
    required = {
        "schema_version", "kind", "status", "passed", "qualification_eligible",
        "billing_authority", "authoritative_predecessor", "authorization_id",
        "authorization_contract",
        "experiment_id", "revision",
        "plan_digest", "unit_index", "unit", "environment_digest", "outcomes",
        "attempts", "pending", "elapsed_ms", "source_restoration", "digest",
    }
    for report in reports:
        if (
            set(report) != required
            or report.get("schema_version") != _CAPACITY_RESULT_SCHEMA_VERSION
            or report.get("kind") != "capacity_validation_unit_result"
            or report.get("status") != "completed"
            or report.get("pending") != 0
            or any(report.get(field) is not False for field in (
                "passed", "qualification_eligible", "billing_authority", "authoritative_predecessor",
            ))
            or report.get("revision") != revision
            or report.get("experiment_id") != experiment_id
            or report.get("plan_digest") != plan_digest
            or report.get("authorization_id") != authorization_id
            or report.get("authorization_contract") != authorization_contract
            or report.get("source_restoration", {}).get("restored") is not True
        ):
            raise ValueError("capacity validation result is incomplete, stale, or authoritative")
        payload = {key: value for key, value in report.items() if key != "digest"}
        if report["digest"] != _canonical_digest(payload):
            raise ValueError("capacity validation result digest differs")
        fingerprints = report["unit"].get("fingerprints", [])
        if set(report["outcomes"]) != set(fingerprints) or len(fingerprints) != len(set(fingerprints)):
            raise ValueError("capacity validation result coverage differs")


def validate_capacity_recovery_results(
    reports: list[dict], provenances: list[dict], expected_indexes: list[int], *, revision: str,
    experiment_id: str, plan_digest: str, authorization_id: str,
    authorization_contract: dict, recovery_authorization_id: str,
    controller_sha: str, lineage_digest: str, source_executor_sha256: str,
    adapter_sha256: str, approved_environment_digest: str | None = None,
) -> None:
    """Require source-valid results plus immutable recovery provenance."""
    provenance_by_index = {
        provenance.get("unit_index"): provenance
        for provenance in provenances if isinstance(provenance, dict)
    }
    if len(provenances) != len(reports):
        raise ValueError("capacity recovery provenance count differs")
    for report in reports:
        provenance = provenance_by_index.get(report.get("unit_index"))
        if (
            not isinstance(provenance, dict)
            or len(provenance_by_index) != len(provenances)
            or provenance.get("authorization_id") != recovery_authorization_id
            or provenance.get("controller_sha") != controller_sha
            or provenance.get("source_candidate_sha") != revision
            or provenance.get("lineage_digest") != lineage_digest
            or provenance.get("executor_module") != "fettle/mutation_test.py"
            or provenance.get("executor_module_sha256") != source_executor_sha256
            or provenance.get("adapter_sha256") != adapter_sha256
            or not isinstance(provenance.get("interpreter"), str)
            or not isinstance(provenance.get("sys_path"), list)
            or any("controller" in path for path in provenance["sys_path"] if isinstance(path, str))
            or provenance.get("ordered_tests") != report.get("unit", {}).get("mapped_tests")
            or (
                recovery_authorization_id == "AH-LINUX-MEASUREMENT-20261021-A"
                and (
                    approved_environment_digest is None
                    or not _valid_captured_runtime_environment(
                        provenance.get("runtime_environment"), approved_environment_digest,
                    )
                )
            )
            or provenance.get("digest") != _canonical_digest({
                key: value for key, value in provenance.items() if key != "digest"
            })
        ):
            raise ValueError("capacity recovery execution provenance differs")
    validate_capacity_validation_results(
        reports, expected_indexes, revision=revision,
        experiment_id=experiment_id, plan_digest=plan_digest,
        authorization_id=authorization_id,
        authorization_contract=authorization_contract,
    )


def _valid_captured_runtime_environment(evidence: object, approved_digest: str) -> bool:
    """Validate an exact pre-mutation checkpoint projection against its binding."""
    if not isinstance(evidence, dict) or set(evidence) != {
        "schema_version", "kind", "captured_before_mutation", "envelope", "digest",
    }:
        return False
    envelope = evidence.get("envelope")
    return (
        evidence.get("schema_version") == "1"
        and evidence.get("kind") == "capacity_validation_runtime_environment"
        and evidence.get("captured_before_mutation") is True
        and isinstance(envelope, dict)
        and set(envelope) == {"engine", "environment", "dependencies"}
        and isinstance(envelope.get("dependencies"), list)
        and evidence.get("digest") == approved_digest
        and _canonical_digest(envelope) == approved_digest
    )


def validate_captured_runtime_environment(evidence: object, approved_digest: str) -> dict:
    """Fail closed on missing, altered, or mismatched runtime evidence."""
    if not _valid_captured_runtime_environment(evidence, approved_digest):
        raise ValueError("captured runtime environment evidence differs")
    return evidence


def evaluate_capacity_validation_decision(
    plan: dict,
    reports: list[dict],
    worker_elapsed_seconds: dict[int, int],
) -> dict:
    """Apply the frozen paired-falsification contract without refitting it."""
    contract = plan.get("decision_contract")
    if contract != capacity_validation_decision_contract():
        raise ValueError("capacity validation decision contract differs")
    if (
        not isinstance(worker_elapsed_seconds, dict)
        or any(type(index) is not int or type(seconds) is not int or seconds < 1
               for index, seconds in worker_elapsed_seconds.items())
    ):
        raise ValueError("capacity validation provider worker timing is malformed")
    report_by_index = {
        report.get("unit_index"): report for report in reports if isinstance(report, dict)
    }
    if len(report_by_index) != len(reports):
        raise ValueError("capacity validation result indexes are duplicated or malformed")

    exact = []
    unknown = []
    for unit in plan["units"]:
        index = unit["unit_index"]
        report = report_by_index.get(index)
        if report is None or report.get("status") != "completed":
            unknown.append(index)
            continue
        count = len(unit["fingerprints"])
        elapsed_ms = report.get("elapsed_ms")
        if (
            count < 1 or not isinstance(elapsed_ms, int) or isinstance(elapsed_ms, bool)
            or elapsed_ms < 0 or report.get("unit") != unit
            or report.get("plan_digest") != plan["digest"]
        ):
            unknown.append(index)
            continue
        exact.append({
            "unit_index": index,
            "group": str(unit["cost_stratum"]),
            "cost_class": unit["cost_class"],
            "fingerprint_count": count,
            "execution_seconds": elapsed_ms / 1000,
            "seconds_per_fingerprint": elapsed_ms / 1000 / count,
            "whole_worker_seconds": worker_elapsed_seconds.get(index),
        })

    predictions = plan["prediction_seconds_per_unobserved_fingerprint"]
    errors = sorted(
        abs(item["seconds_per_fingerprint"] / predictions["central"] - 1)
        for item in exact
    )
    median_error = (
        (errors[5] + errors[6]) / 2 if len(errors) == 12 else None
    )
    within_band = sum(
        predictions["optimistic"] <= item["seconds_per_fingerprint"]
        <= predictions["conservative"] for item in exact
    )
    stress_exceedances = sum(
        item["seconds_per_fingerprint"] > predictions["stress"] for item in exact
    )

    pairs = []
    inversions = []
    concordances = []
    by_group: dict[str, dict[str, dict]] = {}
    for item in exact:
        by_group.setdefault(item["group"], {})[item["cost_class"]] = item
    for group in sorted(by_group):
        values = by_group[group]
        if set(values) != {"low", "high"}:
            continue
        low, high = values["low"], values["high"]
        qualifying = (
            high["fingerprint_count"] >= 1.5 * low["fingerprint_count"]
            and predictions["central"]
            * (high["fingerprint_count"] - low["fingerprint_count"]) >= 60
        )
        concordant = qualifying and (
            high["execution_seconds"] >= 1.2 * low["execution_seconds"]
            and high["execution_seconds"] - low["execution_seconds"] >= 60
        )
        inverted = qualifying and (
            high["execution_seconds"] <= 0.8 * low["execution_seconds"]
            and low["execution_seconds"] - high["execution_seconds"] >= 60
        )
        pair = {"group": group, "qualifying": qualifying,
                "concordant": concordant, "material_inversion": inverted}
        pairs.append(pair)
        if concordant:
            concordances.append(group)
        if inverted:
            inversions.append(group)

    granularity_failures = sorted(
        item["unit_index"] for item in exact
        if item["whole_worker_seconds"] is not None
        and item["whole_worker_seconds"] > contract["timers"]["operating_target"]["deadline_seconds"]
    )
    reasons = []
    if granularity_failures:
        outcome = "reject_granularity"
        reasons.append("exact attributable whole-worker interval exceeded 960 seconds")
    elif len(inversions) >= contract["ranking"]["reject_distinct_group_inversions_min"]:
        outcome = "reject_ranking"
        reasons.append("at least two qualifying mapped-test groups materially inverted")
    else:
        prediction_passed = (
            median_error is not None
            and median_error <= contract["prediction_error"]["absolute_relative_error_median_max"]
            and within_band >= contract["prediction_error"]["optimistic_to_conservative_units_min"]
            and stress_exceedances <= contract["prediction_error"]["stress_rate_exceedances_max"]
        )
        ranking_passed = (
            len(concordances) >= contract["ranking"]["investment_concordant_pairs_min"]
            and not inversions
        )
        timing_passed = (
            len(exact) == 12 and set(worker_elapsed_seconds) == set(range(12))
            and all(seconds <= contract["timers"]["operating_target"]["deadline_seconds"]
                    for seconds in worker_elapsed_seconds.values())
        )
        if not unknown and prediction_passed and ranking_passed and timing_passed:
            outcome = "invest"
            reasons.append("all frozen prediction, ranking, identity, and timing gates passed")
        else:
            outcome = "inconclusive"
            reasons.append("the complete frozen investment and rejection gates were not established")
    return {
        "schema_version": "1", "kind": "capacity_validation_model_decision",
        "status": "completed", "passed": False, "qualification_eligible": False,
        "billing_authority": False, "authoritative_predecessor": False,
        "authorization_id": plan["authorization_id"],
        "authorization_contract": plan["authorization_contract"],
        "experiment_id": plan["experiment_id"], "revision": plan["revision"],
        "plan_digest": plan["digest"], "outcome": outcome, "reasons": reasons,
        "exact_units": sorted(item["unit_index"] for item in exact),
        "unknown_or_censored_units": sorted(unknown),
        "prediction": {"median_absolute_relative_error": median_error,
                       "within_optimistic_conservative": within_band,
                       "stress_exceedances": stress_exceedances},
        "ranking": {"pairs": pairs, "concordant_groups": concordances,
                    "material_inversion_groups": inversions},
        "granularity": {"exact_whole_worker_target_exceedances": granularity_failures,
                        "shorter_timeout_inference_allowed": False},
        "limitations": plan["decision_contract"]["non_claims"],
    }


def reconcile_capacity_provider_accounting(
    run: dict,
    job_pages: list[dict],
    source: dict,
    *,
    repository: str,
    revision: str,
    experiment_id: str,
    execution_run_id: str,
    preparation_run_id: str,
    plan_file_sha256: str,
    authorization_id: str,
    authorization_contract: dict,
) -> dict:
    """Reconcile exact terminal provider records into separate non-authoritative ledgers."""
    if source.get("authorization_id") != authorization_id:
        raise ValueError("capacity execution source authorization differs")
    if source.get("authorization_contract") != authorization_contract:
        raise ValueError("capacity execution source authorization contract differs")
    if (
        not isinstance(run, dict) or not isinstance(source, dict)
        or str(run.get("id")) != execution_run_id
        or str(run.get("run_attempt")) != "1"
        or run.get("head_sha") != revision
        or run.get("event") != "workflow_dispatch"
        or run.get("status") != "completed"
        or run.get("conclusion") not in {
            "success", "failure", "cancelled", "timed_out", "action_required",
        }
        or run.get("path") != ".github/workflows/mutation.yml"
        or source.get("kind") != "capacity_validation_execution_source"
        or source.get("revision") != revision
        or str(source.get("run_id")) != execution_run_id
        or str(source.get("run_attempt")) != "1"
        or source.get("experiment_id") != experiment_id
        or str(source.get("preparation_run_id")) != preparation_run_id
        or source.get("plan_file_sha256") != plan_file_sha256
        or source.get("workflow_sha") != revision
        or not str(source.get("workflow_ref", "")).startswith(
            repository + "/.github/workflows/mutation.yml@"
        )
    ):
        raise ValueError("capacity execution provider identity is nonterminal or stale")
    if not job_pages or any(not isinstance(page, dict) for page in job_pages):
        raise ValueError("capacity provider job pages are unavailable")
    total_counts = {page.get("total_count") for page in job_pages}
    jobs = [job for page in job_pages for job in page.get("jobs", [])]
    job_ids = [job.get("id") for job in jobs if isinstance(job, dict)]
    if (
        len(total_counts) != 1 or not isinstance(next(iter(total_counts)), int)
        or next(iter(total_counts)) != len(jobs)
        or len(job_ids) != len(jobs) or len(job_ids) != len(set(job_ids))
        or any(
            not isinstance(job_id, int) or isinstance(job_id, bool) or job_id < 1
            for job_id in job_ids
        )
    ):
        raise ValueError("capacity provider job pagination is incomplete or duplicated")

    def record(job: dict) -> dict:
        started = job.get("started_at")
        completed = job.get("completed_at")
        if not isinstance(started, str) or not isinstance(completed, str):
            raise ValueError("provider job timing is unavailable")
        try:
            seconds = round((
                datetime.fromisoformat(completed.replace("Z", "+00:00"))
                - datetime.fromisoformat(started.replace("Z", "+00:00"))
            ).total_seconds())
        except ValueError as exc:
            raise ValueError("provider job timing is malformed") from exc
        if seconds < 0:
            raise ValueError("provider job timing is contradictory")
        return {
            "job_id": job.get("id"), "name": job.get("name"),
            "status": job.get("status"), "conclusion": job.get("conclusion"),
            "started_at": started, "completed_at": completed,
            "elapsed_seconds": seconds, "charged_minutes_ceiling": math.ceil(seconds / 60),
        }

    worker = []
    support = []
    for job in jobs:
        name = str(job.get("name", ""))
        if re.search(r"capacity validation unit [0-9]+$", name):
            worker.append(record(job))
        elif "capacity validation" in name:
            support.append(record(job))
    indexes = [int(re.search(r"([0-9]+)$", item["name"]).group(1)) for item in worker]
    expected_support = {
        "capacity validation (execution admission)",
        "capacity validation (admit batch 2)",
        "capacity validation (admit batch 3)",
        "capacity validation (non-authoritative readback)",
    }
    controller_name = "capacity validation (monitor measurement containment)"
    controller = [item for item in support if item["name"].endswith(controller_name)]
    support = [item for item in support if not item["name"].endswith(controller_name)]
    support_names = [item["name"] for item in support]
    worker_minutes = sum(item["charged_minutes_ceiling"] for item in worker)
    support_minutes = sum(item["charged_minutes_ceiling"] for item in support)
    terminal_success = all(
        item["status"] == "completed" and item["conclusion"] == "success"
        for item in worker + support + controller
    )
    controller_minutes = sum(item["charged_minutes_ceiling"] for item in controller)
    passed = (
        sorted(indexes) == list(range(12)) and len(indexes) == len(set(indexes))
        and set(support_names) == expected_support and len(support_names) == len(expected_support)
        and len(controller) == 1 and controller[0]["name"].endswith(controller_name)
        and terminal_success and run.get("conclusion") == "success"
        and worker_minutes <= 240 and support_minutes <= 25 and controller_minutes <= 30
    )
    return {
        "schema_version": "1", "kind": "capacity_validation_provider_accounting",
        "status": "completed" if passed else "non_pass", "passed": False,
        "qualification_eligible": False, "billing_authority": False,
        "authoritative_predecessor": False, "experiment_id": experiment_id,
        "authorization_id": authorization_id,
        "authorization_contract": authorization_contract,
        "revision": revision, "execution_run_id": execution_run_id,
        "worker": {"ceiling_minutes": 240, "observed_minutes": worker_minutes,
                   "transferable": False, "jobs": worker},
        "routine_support": {"ceiling_minutes": 25, "observed_minutes": support_minutes,
                            "transferable": False, "jobs": support},
        "terminal_readback_support": {
            "ceiling_minutes": 10, "charged_minutes": 10, "transferable": False,
            "status": "conservative_ceiling_charged",
            "measurement_basis": "The readback cannot observe its own terminal timestamp; charge the full independent ceiling.",
        },
        "cancellation_controller": {
            "ceiling_minutes": 30, "observed_minutes": controller_minutes,
            "transferable": False, "jobs": controller,
            "status": "completed" if len(controller) == 1 and controller_minutes <= 30
            else "indeterminate_non_pass",
            "note": "Failure or cancellation remains non-pass even when controller exposure is bounded.",
        },
    }


def reconcile_capacity_recovery_provider_accounting(
    run: dict, job_pages: list[dict], recovery_run: dict,
    recovery_job_pages: list[dict], failed_recovery_run: dict,
    failed_recovery_job_pages: list[dict], missing_input_recovery_run: dict,
    missing_input_recovery_job_pages: list[dict], source: dict, *, repository: str,
    source_revision: str, controller_sha: str, recovery_experiment_id: str,
    execution_run_id: str, recovery_run_id: str, plan_file_sha256: str,
    recovery_authorization_id: str, recovery_authorization_contract: dict,
    package_controller_sha: str | None = None,
    retry_recovery_run: dict | None = None,
    retry_recovery_job_pages: list[dict] | None = None,
) -> dict:
    """Reconcile the exact recovery graph without granting billing authority."""
    package_controller_sha = package_controller_sha or controller_sha
    source_identity = {
        "schema_version": "1",
        "kind": "capacity_validation_recovery_execution_source",
        "source_candidate_sha": source_revision,
        "package_controller_sha": package_controller_sha,
        "execution_controller_sha": controller_sha,
        "recovery_experiment_id": recovery_experiment_id,
        "recovery_run_id": recovery_run_id,
        "plan_file_sha256": plan_file_sha256,
        "authorization_id": recovery_authorization_id,
        "authorization_contract": recovery_authorization_contract,
    }
    legacy_source_identity = {
        **source_identity,
        "controller_sha": controller_sha,
    }
    legacy_source_identity.pop("package_controller_sha")
    legacy_source_identity.pop("execution_controller_sha")
    if (
        source not in (source_identity, legacy_source_identity)
        or str(run.get("id")) != execution_run_id
        or str(run.get("run_attempt")) != "1"
        or run.get("head_sha") != controller_sha
        or run.get("event") != "workflow_dispatch"
        or run.get("status") != "completed"
        or run.get("conclusion") not in {"success", "failure", "cancelled", "timed_out"}
        or run.get("path") != ".github/workflows/mutation.yml"
    ):
        raise ValueError("capacity recovery execution provider identity is stale")
    if not job_pages or any(not isinstance(page, dict) for page in job_pages):
        raise ValueError("capacity recovery provider job pages are unavailable")
    if (
        str(recovery_run.get("id")) != recovery_run_id
        or recovery_run.get("run_attempt") != 1
        or recovery_run.get("head_sha") != package_controller_sha
        or recovery_run.get("event") != "workflow_dispatch"
        or recovery_run.get("status") != "completed"
        or recovery_run.get("conclusion") != "success"
        or recovery_run.get("path") != ".github/workflows/mutation.yml"
    ):
        raise ValueError("capacity recovery freeze provider identity is stale")
    if not recovery_job_pages or any(not isinstance(page, dict) for page in recovery_job_pages):
        raise ValueError("capacity recovery freeze provider job pages are unavailable")
    if (
        str(failed_recovery_run.get("id")) != "39369184372"
        or failed_recovery_run.get("run_attempt") != 1
        or failed_recovery_run.get("head_sha") != "276ac10bb7b2ec7b80346e821c2324d12bfab73f"
        or failed_recovery_run.get("event") != "workflow_dispatch"
        or failed_recovery_run.get("status") != "completed"
        or failed_recovery_run.get("conclusion") != "failure"
        or failed_recovery_run.get("path") != ".github/workflows/mutation.yml"
    ):
        raise ValueError("failed recovery predecessor identity is stale")
    if not failed_recovery_job_pages or any(
        not isinstance(page, dict) for page in failed_recovery_job_pages
    ):
        raise ValueError("failed recovery predecessor job pages are unavailable")
    if (
        str(missing_input_recovery_run.get("id")) != "39378451442"
        or missing_input_recovery_run.get("run_attempt") != 1
        or missing_input_recovery_run.get("head_sha") != "8e46125ff7d0e6f7d3a845faed32fb14336a5185"
        or missing_input_recovery_run.get("event") != "workflow_dispatch"
        or missing_input_recovery_run.get("status") != "completed"
        or missing_input_recovery_run.get("conclusion") != "failure"
        or missing_input_recovery_run.get("path") != ".github/workflows/mutation.yml"
    ):
        raise ValueError("missing-input recovery predecessor identity is stale")
    if not missing_input_recovery_job_pages or any(
        not isinstance(page, dict) for page in missing_input_recovery_job_pages
    ):
        raise ValueError("missing-input recovery predecessor job pages are unavailable")
    retry_jobs: list[dict] = []
    retry_run_id = ""
    if retry_recovery_run is not None or retry_recovery_job_pages is not None:
        retry_id = str(retry_recovery_run.get("id")) if isinstance(retry_recovery_run, dict) else ""
        retry_run_id = retry_id
        expected_retry_sha = (
            "ebd1e057ae3497b6ec72ef709a08d0c33d1b2bb8"
            if retry_id == "39391306615" else controller_sha
        )
        if (
            not isinstance(retry_recovery_run, dict)
            or retry_id in {"39369184372", "39378451442", recovery_run_id}
            or retry_recovery_run.get("run_attempt") != 1
            or retry_recovery_run.get("head_sha") != expected_retry_sha
            or retry_recovery_run.get("event") != "workflow_dispatch"
            or retry_recovery_run.get("status") != "completed"
            or retry_recovery_run.get("conclusion") != "failure"
            or retry_recovery_run.get("path") != ".github/workflows/mutation.yml"
        ):
            raise ValueError("conditional retry recovery predecessor identity is stale")
        if not retry_recovery_job_pages or any(
            not isinstance(page, dict) for page in retry_recovery_job_pages
        ):
            raise ValueError("conditional retry recovery predecessor job pages are unavailable")
        retry_totals = {page.get("total_count") for page in retry_recovery_job_pages}
        retry_jobs = [job for page in retry_recovery_job_pages for job in page.get("jobs", [])]
        retry_ids = [job.get("id") for job in retry_jobs]
        if (
            len(retry_totals) != 1 or retry_totals.pop() != len(retry_jobs)
            or len(retry_ids) != len(set(retry_ids))
            or any(type(job_id) is not int or job_id < 1 for job_id in retry_ids)
        ):
            raise ValueError("conditional retry recovery predecessor pagination differs")
    totals = {page.get("total_count") for page in job_pages}
    jobs = [job for page in job_pages for job in page.get("jobs", [])]
    ids = [job.get("id") for job in jobs]
    if (
        len(totals) != 1 or totals.pop() != len(jobs)
        or len(ids) != len(set(ids))
        or any(type(job_id) is not int or job_id < 1 for job_id in ids)
    ):
        raise ValueError("capacity recovery provider pagination differs")
    recovery_totals = {page.get("total_count") for page in recovery_job_pages}
    recovery_jobs = [job for page in recovery_job_pages for job in page.get("jobs", [])]
    recovery_ids = [job.get("id") for job in recovery_jobs]
    if (
        len(recovery_totals) != 1 or recovery_totals.pop() != len(recovery_jobs)
        or len(recovery_ids) != len(set(recovery_ids))
        or any(type(job_id) is not int or job_id < 1 for job_id in recovery_ids)
    ):
        raise ValueError("capacity recovery freeze provider pagination differs")
    failed_totals = {page.get("total_count") for page in failed_recovery_job_pages}
    failed_jobs = [job for page in failed_recovery_job_pages for job in page.get("jobs", [])]
    failed_ids = [job.get("id") for job in failed_jobs]
    if (
        len(failed_totals) != 1 or failed_totals.pop() != len(failed_jobs)
        or len(failed_ids) != len(set(failed_ids))
        or any(type(job_id) is not int or job_id < 1 for job_id in failed_ids)
    ):
        raise ValueError("failed recovery predecessor pagination differs")
    missing_totals = {page.get("total_count") for page in missing_input_recovery_job_pages}
    missing_jobs = [
        job for page in missing_input_recovery_job_pages for job in page.get("jobs", [])
    ]
    missing_ids = [job.get("id") for job in missing_jobs]
    if (
        len(missing_totals) != 1 or missing_totals.pop() != len(missing_jobs)
        or len(missing_ids) != len(set(missing_ids))
        or any(type(job_id) is not int or job_id < 1 for job_id in missing_ids)
    ):
        raise ValueError("missing-input recovery predecessor pagination differs")

    for records, expected_run_id, label in (
        (jobs, execution_run_id, "execution"),
        (recovery_jobs, recovery_run_id, "recovery freeze"),
        (failed_jobs, "39369184372", "failed recovery predecessor"),
        (missing_jobs, "39378451442", "missing-input recovery predecessor"),
        (retry_jobs, retry_run_id, "conditional retry recovery predecessor"),
    ):
        if any(
            str(job.get("run_id")) != expected_run_id
            or str(job.get("run_attempt")) != "1"
            for job in records
        ):
            raise ValueError(f"capacity recovery {label} job identity differs")

    def record(job: dict) -> dict:
        try:
            seconds = round((
                datetime.fromisoformat(job["completed_at"].replace("Z", "+00:00"))
                - datetime.fromisoformat(job["started_at"].replace("Z", "+00:00"))
            ).total_seconds())
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("capacity recovery provider timing is unavailable") from exc
        if seconds < 0:
            raise ValueError("capacity recovery provider timing is contradictory")
        return {
            "job_id": job["id"], "name": job.get("name"),
            "status": job.get("status"), "conclusion": job.get("conclusion"),
            "started_at": job["started_at"], "completed_at": job["completed_at"],
            "elapsed_seconds": seconds, "charged_minutes_ceiling": math.ceil(seconds / 60),
        }

    worker_pattern = re.compile(r"(?:[^/]+ / )?capacity recovery validation unit ([0-9]+)$")
    workers = []
    support = []
    controllers = []
    for job in jobs:
        name = str(job.get("name", ""))
        match = worker_pattern.fullmatch(name)
        if match is not None:
            workers.append({**record(job), "unit_index": int(match.group(1))})
        elif name.endswith("capacity validation (monitor measurement containment)"):
            controllers.append(record(job))
        elif name in {
            "capacity recovery (execution admission)",
            "capacity recovery (execution finalization)",
        }:
            support.append(record(job))
    freeze = [record(job) for job in recovery_jobs if job.get("name") == "capacity validation (recover retained corpus)"]
    failed_freeze = [
        record(job) for job in failed_jobs
        if job.get("name") == "capacity validation (recover retained corpus)"
    ]
    missing_input_freeze = [
        record(job) for job in missing_jobs
        if job.get("name") == "capacity validation (recover retained corpus)"
    ]
    retry_freeze = [
        record(job) for job in retry_jobs
        if job.get("name") == "capacity validation (recover retained corpus)"
    ]
    if (
        len(failed_freeze) != 1
        or failed_freeze[0]["status"] != "completed"
        or failed_freeze[0]["conclusion"] != "failure"
        or any(
            job.get("status") != "completed"
            or (
                job.get("name") != "capacity validation (recover retained corpus)"
                and job.get("conclusion") != "skipped"
            )
            for job in failed_jobs
        )
    ):
        raise ValueError("failed recovery predecessor jobs differ")
    if (
        len(missing_input_freeze) != 1
        or missing_input_freeze[0]["status"] != "completed"
        or missing_input_freeze[0]["conclusion"] != "failure"
        or any(
            job.get("status") != "completed"
            or (
                job.get("name") != "capacity validation (recover retained corpus)"
                and job.get("conclusion") != "skipped"
            )
            for job in missing_jobs
        )
    ):
        raise ValueError("missing-input recovery predecessor jobs differ")
    if retry_jobs and (
        len(retry_freeze) != 1
        or retry_freeze[0]["status"] != "completed"
        or retry_freeze[0]["conclusion"] != "failure"
        or any(
            job.get("status") != "completed"
            or (
                job.get("name") != "capacity validation (recover retained corpus)"
                and job.get("conclusion") != "skipped"
            )
            for job in retry_jobs
        )
    ):
        raise ValueError("conditional retry recovery predecessor jobs differ")
    if retry_jobs and str(retry_recovery_run.get("id")) == "39391306615" and (
        retry_freeze[0]["job_id"] != 118523223941
        or retry_freeze[0]["started_at"] != "2026-10-20T08:08:56Z"
        or retry_freeze[0]["completed_at"] != "2026-10-20T08:10:03Z"
        or retry_freeze[0]["charged_minutes_ceiling"] != 2
    ):
        raise ValueError("admitted recovery predecessor execution differs")
    indexes = [item["unit_index"] for item in workers]
    worker_minutes = sum(item["charged_minutes_ceiling"] for item in workers)
    support_minutes = sum(item["charged_minutes_ceiling"] for item in support)
    controller_minutes = sum(item["charged_minutes_ceiling"] for item in controllers)
    freeze_minutes = sum(
        item["charged_minutes_ceiling"]
        for item in freeze + failed_freeze + missing_input_freeze + retry_freeze
    )
    terminal_success = all(
        item["status"] == "completed" and item["conclusion"] == "success"
        for item in workers + support + controllers + freeze
    )
    passed = (
        sorted(indexes) == list(range(12)) and len(indexes) == len(set(indexes))
        and len(support) == 2 and len(controllers) == 1
        and len(freeze) == 1 and terminal_success
        and run.get("conclusion") == "success"
        and freeze_minutes <= 30 and worker_minutes <= 240
        and support_minutes <= 25 and controller_minutes <= 30
    )
    return {
        "schema_version": "1", "kind": "capacity_validation_recovery_provider_accounting",
        "status": "completed" if passed else "non_pass", "passed": False,
        "qualification_eligible": False, "billing_authority": False,
        "authoritative_predecessor": False,
        "source_candidate_sha": source_revision, "controller_sha": controller_sha,
        "recovery_experiment_id": recovery_experiment_id,
        "authorization_id": recovery_authorization_id,
        "authorization_contract": recovery_authorization_contract,
        "execution_run_id": execution_run_id, "recovery_run_id": recovery_run_id,
        "historical_non_billing_floor_minutes": {
            "workers": 475.89, "support": 10.27, "cancellation_uncertainty": 56.88,
        },
        "recovery_freeze": {"jobs": failed_freeze + missing_input_freeze + retry_freeze + freeze, "minutes": freeze_minutes, "ceiling_minutes": 30, "transferable": False},
        "worker": {"jobs": workers, "minutes": worker_minutes, "ceiling_minutes": 240, "transferable": False},
        "support": {"jobs": support, "minutes": support_minutes, "ceiling_minutes": 25, "transferable": False},
        "cancellation_controller": {"jobs": controllers, "minutes": controller_minutes, "ceiling_minutes": 30, "transferable": False},
        "terminal_readback": {"charged_minutes": 10, "ceiling_minutes": 10, "transferable": False, "status": "conservative_ceiling_charged"},
    }


def run_capacity_validation_unit(
    root: str,
    cfg: dict,
    plan_path: Path,
    preflight_path: Path,
    unit_index: int,
    timeout: int,
    checkpoint_path: Path | None = None,
) -> dict:
    """Execute exactly one frozen sample unit as non-authoritative modeling evidence."""
    plan = None
    try:
        plan = load_capacity_validation_plan(plan_path)
        preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
        if _canonical_digest(preflight) != plan["preflight_digest"]:
            raise ValueError("capacity validation preflight digest differs")
        if preflight.get("revision") != plan["revision"]:
            raise ValueError("capacity validation preflight revision differs")
        if not 0 <= unit_index < len(plan["units"]):
            raise ValueError("capacity validation unit index is outside the frozen plan")
        if not 1 <= timeout <= 720:
            raise ValueError("capacity validation execution timeout must be between 1 and 720 seconds")
        unit = plan["units"][unit_index]
        corpus_by_fingerprint = {
            record.get("fingerprint"): record for record in preflight.get("corpus", [])
            if isinstance(record, dict)
        }
        corpus = []
        for fingerprint in unit["fingerprints"]:
            record = corpus_by_fingerprint.get(fingerprint)
            if (
                record is None or record.get("file") != unit["file"]
                or record.get("shard_index") != unit["source_shard_index"]
                or record.get("mapped_tests") != unit["mapped_tests"]
            ):
                raise ValueError("capacity validation unit differs from the canonical corpus")
            corpus.append(record)
        mapping = _mapped_tests(root, [unit["file"]], cfg.get("test_mappings", {}))
        if mapping != {unit["file"]: unit["mapped_tests"]}:
            raise ValueError("capacity validation test mapping differs")
        environment = _runtime_cache_identity(root, list(mapping), mapping, cfg)
        if environment is None:
            raise ValueError("capacity validation environment identity is incomplete")
        environment_digest = _checkpoint_environment_digest(environment)
        if environment_digest != unit.get("environment_digest"):
            raise ValueError("capacity validation environment identity differs")
        source_path = Path(root) / unit["file"]
        source_before = hashlib.sha256(source_path.read_bytes()).hexdigest()
        checkpoint = {
            "schema_version": _CHECKPOINT_SCHEMA_VERSION,
            "calibration_id": f"{plan['experiment_id']}-unit-{unit_index}",
            "identity": {
                "revision": plan["revision"], "plan_digest": plan["digest"],
                "unit_index": unit_index,
                "environment_digest": environment_digest,
            },
            "outcomes": {}, "attempts": [],
        }
        checkpoint_path = checkpoint_path or plan_path.parent / f"capacity-validation-checkpoint-{unit_index}.json"
        started = time.monotonic()
        result = execute_pending_mutations(
            root, corpus, mapping, unit["ranges"], checkpoint, timeout, checkpoint_path,
        )
        elapsed_ms = round((time.monotonic() - started) * 1000)
        source_after = hashlib.sha256(source_path.read_bytes()).hexdigest()
        restored = source_before == source_after
        pending = result["pending"]
        capacity_result = {
            "schema_version": _CAPACITY_RESULT_SCHEMA_VERSION,
            "kind": "capacity_validation_unit_result",
            "status": "completed" if pending == 0 and restored else "incomplete",
            "passed": False,
            "qualification_eligible": False,
            "billing_authority": False,
            "authoritative_predecessor": False,
            "authorization_id": plan["authorization_id"],
            "authorization_contract": plan["authorization_contract"],
            "experiment_id": plan["experiment_id"],
            "revision": plan["revision"],
            "plan_digest": plan["digest"],
            "unit_index": unit_index,
            "unit": unit,
            "environment_digest": environment_digest,
            "outcomes": result["outcomes"],
            "attempts": result["attempts"],
            "pending": pending,
            "elapsed_ms": elapsed_ms,
            "source_restoration": {
                "before_sha256": source_before,
                "after_sha256": source_after,
                "restored": restored,
            },
        }
        capacity_result["digest"] = _canonical_digest(capacity_result)
        return capacity_result
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        failure = {
            "schema_version": _CAPACITY_RESULT_SCHEMA_VERSION,
            "kind": "capacity_validation_unit_result",
            "status": "unknown", "passed": False,
            "qualification_eligible": False, "billing_authority": False,
            "authoritative_predecessor": False,
            "message": _safe_mutation_diagnostic(str(exc), root),
        }
        if plan is not None:
            failure.update({
                "authorization_id": plan["authorization_id"],
                "authorization_contract": plan["authorization_contract"],
                "experiment_id": plan["experiment_id"],
                "revision": plan["revision"],
                "plan_digest": plan["digest"],
                "unit_index": unit_index,
            })
        return failure


def run_resumable_mutation_shard(
    root: str,
    cfg: dict,
    manifest_path: Path,
    preflight_path: Path,
    calibration_id: str,
    checkpoint_path: Path,
    timeout: int,
    resume_paths: list[Path] | None = None,
) -> dict:
    """Resume one manifest-bound calibration shard from compatible checkpoints."""
    try:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", calibration_id):
            raise ValueError("calibration ID must use 1-64 letters, numbers, hyphens, or underscores")
        manifest = load_partition_manifest(manifest_path)
        preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
        if not isinstance(preflight, dict) or preflight.get("status") != "completed":
            raise ValueError("retained mutation preflight is not completed")
        if preflight.get("revision") != manifest["revision"]:
            raise ValueError("retained mutation preflight revision differs from manifest")
        aggregate_corpus = preflight.get("corpus")
        declared_fingerprints = preflight.get("fingerprints")
        if not isinstance(aggregate_corpus, list) or not isinstance(declared_fingerprints, list):
            raise ValueError("retained mutation preflight corpus is malformed")
        sorted_corpus = sorted(aggregate_corpus, key=lambda record: record.get("fingerprint", "") if isinstance(record, dict) else "")
        aggregate_fingerprints = [
            record.get("fingerprint") for record in sorted_corpus if isinstance(record, dict)
        ]
        if (
            len(aggregate_fingerprints) != len(aggregate_corpus)
            or aggregate_fingerprints != sorted(declared_fingerprints)
            or preflight.get("corpus_digest") != _canonical_digest(sorted_corpus)
        ):
            raise ValueError("retained mutation preflight corpus digest differs")
        manifest_digests = preflight.get("manifest_digests")
        if (
            not isinstance(manifest_digests, list)
            or len(manifest_digests) != manifest["shard_count"]
            or manifest_digests[manifest["shard_index"]] != manifest["digest"]
        ):
            raise ValueError("retained mutation preflight is not bound to this manifest")
        corpus = [
            record for record in aggregate_corpus
            if isinstance(record, dict) and record.get("shard_index") == manifest["shard_index"]
        ]
        fingerprints = {record.get("fingerprint") for record in corpus}
        if len(fingerprints) != len(corpus) or None in fingerprints:
            raise ValueError("retained mutation preflight shard corpus is malformed")
        mapping = _mapped_tests(root, manifest["files"], cfg.get("test_mappings", {}))
        if any(not tests for tests in mapping.values()):
            raise ValueError("retained mutation preflight shard has unmapped tests")
        environment_identity = _runtime_cache_identity(root, manifest["files"], mapping, cfg)
        if environment_identity is None:
            raise ValueError("mutation execution environment identity is incomplete")
        identity = {
            "revision": manifest["revision"],
            "preflight_digest": _canonical_digest(preflight),
            "manifest_digest": manifest["digest"],
            "corpus_digest": _canonical_digest(sorted(corpus, key=lambda record: record["fingerprint"])),
            "environment_digest": _checkpoint_environment_digest(environment_identity),
        }
        checkpoints = []
        for path in resume_paths or []:
            checkpoints.append(json.loads(path.read_text(encoding="utf-8")))
        if checkpoints:
            checkpoint = merge_mutation_checkpoints(checkpoints, fingerprints)
            if checkpoint["calibration_id"] != calibration_id or checkpoint["identity"] != identity:
                raise ValueError("resume checkpoint identity differs from this calibration")
        else:
            checkpoint = {
                "schema_version": _CHECKPOINT_SCHEMA_VERSION,
                "calibration_id": calibration_id,
                "identity": identity,
                "outcomes": {},
                "attempts": [],
            }
        result = execute_pending_mutations(
            root, corpus, mapping, manifest["ranges"], checkpoint, timeout, checkpoint_path,
        )
        if result["status"] != "completed":
            return result
        outcome_report = report_from_mutation_checkpoint(corpus, result)
        for engine_id, record in enumerate(outcome_report["non_killed"], start=1):
            record["engine_id"] = str(engine_id)
            record["rerun_command"] = shlex.join([
                "mutmut", "run", record["locator"]["engine_id"],
            ])
        policy = evaluate_policy(outcome_report, cfg)
        return {
            "schema_version": "2", "status": "completed",
            "revision": manifest["revision"], "merge_base": None, "selection": "shard",
            "files_tested": manifest["files"], "deleted_files": [],
            "engine_version": MUTMUT_VERSION, "test_runner": _TEST_RUNNER,
            "tests_run": sorted({test for tests in mapping.values() for test in tests}),
            "line_ranges": manifest["ranges"], "shard_index": manifest["shard_index"],
            "calibration_id": calibration_id,
            "preflight_digest": identity["preflight_digest"],
            "preflight_corpus_digest": preflight["corpus_digest"],
            "manifest_digest": identity["manifest_digest"],
            "corpus_digest": identity["corpus_digest"],
            "environment_digest": identity["environment_digest"],
            "shard_count": manifest["shard_count"], **outcome_report, **policy,
            "threshold": float(cfg.get("score_target", 70)),
        }
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return _error("unknown", f"Cannot resume mutation shard: {exc}")


def run_d4_mutation_shard(
    root: str,
    cfg: dict,
    manifest_path: Path,
    preflight_path: Path,
    d4_id: str,
    checkpoint_path: Path | None,
    timeout: int,
    *,
    run_id: str,
    run_attempt: str,
    job_id: str,
    container_digest: str,
    runner_image_version: str,
) -> dict:
    """Execute one fresh D4 shard and bind its report to provider lineage."""
    started = time.monotonic()
    temporary = None
    if checkpoint_path is None:
        temporary = tempfile.TemporaryDirectory(prefix="fettle-d4-")
        checkpoint_path = Path(temporary.name) / "mutation-checkpoint.json"
    try:
        report = run_resumable_mutation_shard(
            root, cfg, manifest_path, preflight_path, d4_id, checkpoint_path, timeout, [],
        )
    finally:
        if temporary is not None:
            temporary.cleanup()
    manifest_index = None
    try:
        manifest_index = load_partition_manifest(manifest_path)["shard_index"]
    except ValueError:
        pass
    report.update({
        "run_id": str(run_id),
        "run_attempt": str(run_attempt),
        "job_id": str(job_id),
        "shard_index": report.get("shard_index", manifest_index),
        "container_digest": container_digest,
        "runner_image_version": runner_image_version,
        "engine_wall_seconds": round(time.monotonic() - started, 3),
        "fresh_execution": True,
    })
    return report


def write_timeout_evidence(path: Path, timeout_s: int, manifest: dict | None = None) -> None:
    identity = {}
    if manifest is not None:
        identity = {
            "revision": manifest["revision"],
            "shard_index": manifest["shard_index"],
            "shard_count": manifest["shard_count"],
        }
    _write_json_atomic(path, _error(
        "tool_error", f"Mutation execution exceeded its {timeout_s}s deadline",
        partial=True, **identity,
    ))


def format_github_summary(report: dict, artifact_name: str, artifact_url: str) -> str:
    comparison = report.get("comparison") if isinstance(report.get("comparison"), dict) else {}
    records = comparison.get("records", [])
    new_survivors = sum(
        record.get("disposition") == "new"
        for record in records if isinstance(records, list) and isinstance(record, dict)
    )
    delta = comparison.get("score_delta")
    delta_text = "n/a" if delta is None else f"{delta:+.1f}"
    lines = [
        "## Mutation evidence", "",
        f"Status: **{report.get('status', 'unknown')}**  ",
        f"Evidence: **{'usable' if report.get('status') == 'completed' else 'unusable'}**  ",
        f"Score: **{report.get('score', 'n/a')}**  ",
        f"Delta: **{delta_text}**  ",
        f"Killed: **{report.get('killed', 0)}**  ",
        f"Survived: **{report.get('survived', 0)}**  ",
        f"New survivors: **{new_survivors}**  ",
        f"Artifact: [{artifact_name}]({artifact_url})",
    ]
    if report.get("message"):
        lines.extend(["", f"Message: {report['message']}"])
    return "\n".join(lines) + "\n"


def build_mutation_cache_identity(
    root: str,
    files: list[str],
    mapping: dict[str, list[str]],
    config: dict,
    *,
    dependencies: list[dict],
    environment: dict[str, str],
    engine_version: str = MUTMUT_VERSION,
) -> dict:
    """Build an exact content identity; incomplete inputs are never cacheable."""
    root_path = Path(root)
    if set(environment) != {"python", "platform"} or any(
        not isinstance(value, str) or not value for value in environment.values()
    ):
        raise ValueError("mutation cache environment identity is incomplete")
    normalized_dependencies = []
    for dependency in dependencies:
        if not isinstance(dependency, dict):
            raise ValueError("mutation cache dependency identity is incomplete")
        digest_fields = ("record_digest", "direct_url_digest", "editable_source_digest")
        present_digests = {key: dependency[key] for key in digest_fields if key in dependency}
        if (
            not isinstance(dependency.get("name"), str) or not dependency["name"]
            or not isinstance(dependency.get("version"), str) or not dependency["version"]
            or not present_digests
            or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                   for value in present_digests.values())
            or not ({"record_digest", "editable_source_digest"} & present_digests.keys())
            or {"record_digest", "editable_source_digest"} <= present_digests.keys()
        ):
            raise ValueError("mutation cache dependency identity is incomplete")
        normalized_dependencies.append(dependency)

    watched = set(files)
    watched.update(test for tests in mapping.values() for test in tests)
    watched.update(name for name in _MUTATION_WATCH_NAMES if (root_path / name).is_file())
    tests_path = root_path / "tests"
    if tests_path.is_dir():
        watched.update(path.relative_to(root_path).as_posix() for path in tests_path.rglob("conftest.py"))
        fixtures_path = tests_path / "fixtures"
        if fixtures_path.is_dir():
            ignored_fixture_parts = {".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".venv", "__pycache__"}
            watched.update(
                path.relative_to(root_path).as_posix()
                for path in fixtures_path.rglob("*")
                if path.is_file()
                and not path.is_symlink()
                and not any(part in ignored_fixture_parts for part in path.relative_to(fixtures_path).parts)
            )

    file_digests = {}
    for relative in sorted(watched):
        try:
            canonical = _canonical_path(relative)
            path = root_path / canonical
            if not path.is_file() or not path.resolve().is_relative_to(root_path.resolve()):
                raise OSError("not a repository file")
            file_digests[canonical] = hashlib.sha256(path.read_bytes()).hexdigest()
        except (OSError, UnicodeError, ValueError) as exc:
            raise ValueError(f"mutation cache watched file is unreadable: {relative}") from exc

    payload = {
        "engine": {"name": "mutmut", "version": engine_version},
        "environment": environment,
        "files": file_digests,
        "mapping": mapping,
        "config": config,
        "dependencies": sorted(normalized_dependencies, key=lambda item: (item["name"].casefold(), item["version"])),
    }
    return {
        "schema_version": _MUTATION_CACHE_SCHEMA_VERSION,
        "digest": _canonical_digest(payload),
        "inputs": payload,
    }


def _source_tree_digest(root: Path) -> str:
    if not root.is_dir():
        raise ValueError(f"mutation cache editable source is unreadable: {root}")
    ignored = {
        ".fettle", ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".venv",
        "__pycache__", ".mutmut-cache", "mutation-manifests", "mutation-preflight-shards",
        "mutation-shards", "retained-preflight", "resume-checkpoints", "mutation-checkpoint.json",
        "mutation-report.json", "capacity-manifests", "capacity-enumeration",
        "capacity-preparation", "capacity-results", "capacity-validation-result.json",
        "capacity-validation-command.json", "capacity-validation-checkpoint.json",
        "capacity-validation-plan.json", "capacity-plan-command.json",
        "capacity-manifest-summary.json", "capacity-observed-groups.json",
        "capacity-predictions.json", "capacity-validation-plan.sha256",
        "capacity-validation-corpus.json",
    }
    files = sorted(
        path for path in root.rglob("*")
        if path.is_file() and not any(part in ignored for part in path.relative_to(root).parts)
    )
    try:
        return _canonical_digest([
            [path.relative_to(root).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()]
            for path in files
        ])
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"mutation cache editable source is unreadable: {root}") from exc


def collect_mutation_dependency_identities(
    distributions: list[importlib.metadata.Distribution],
) -> list[dict]:
    """Collect installed wheel or editable source identities without guessing."""
    identities = []
    for distribution in distributions:
        name, version = distribution.metadata.get("Name"), distribution.version
        if not name or not version:
            raise ValueError("mutation cache dependency metadata is incomplete")
        direct_url_text = distribution.read_text("direct_url.json")
        identity = {"name": name, "version": version}
        if direct_url_text is not None:
            try:
                direct_url = json.loads(direct_url_text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"mutation cache direct URL metadata is invalid for {name}") from exc
            identity["direct_url_digest"] = hashlib.sha256(direct_url_text.encode()).hexdigest()
        else:
            direct_url = None
        if isinstance(direct_url, dict) and direct_url.get("dir_info", {}).get("editable") is True:
            parsed = urlparse(str(direct_url.get("url", "")))
            if parsed.scheme != "file" or parsed.netloc not in {"", "localhost"}:
                raise ValueError(f"mutation cache editable source is unreadable for {name}")
            identity["editable_source_digest"] = _source_tree_digest(Path(unquote(parsed.path)))
        else:
            record = distribution.read_text("RECORD")
            metadata_path = Path(str(getattr(distribution, "_path", "")))
            if record is None and metadata_path.name.endswith(".egg-info"):
                identity["editable_source_digest"] = _source_tree_digest(metadata_path.parent)
            elif record is None:
                raise ValueError(f"mutation cache dependency {name} has no RECORD")
            else:
                identity["record_digest"] = hashlib.sha256(record.encode()).hexdigest()
        identities.append(identity)
    return sorted(identities, key=lambda item: (item["name"].casefold(), item["version"]))


def mutation_cache_reusable(cache_entry: dict, current_identity: dict) -> bool:
    """Allow reuse only when both identity envelopes are valid and exactly equal."""
    if not isinstance(cache_entry, dict) or not isinstance(current_identity, dict):
        return False
    cached = cache_entry.get("identity")
    for identity in (cached, current_identity):
        if (
            not isinstance(identity, dict)
            or set(identity) != {"schema_version", "digest", "inputs"}
            or identity["schema_version"] != _MUTATION_CACHE_SCHEMA_VERSION
            or not isinstance(identity["inputs"], dict)
            or identity["digest"] != _canonical_digest(identity["inputs"])
        ):
            return False
    return cached == current_identity


def _checkpoint_environment_digest(cache_identity: dict) -> str:
    """Bind execution semantics without installation-instance metadata."""
    inputs = cache_identity["inputs"]
    dependencies = [
        {"name": dependency["name"], "version": dependency["version"]}
        for dependency in inputs["dependencies"]
    ]
    return _canonical_digest({
        "engine": inputs["engine"],
        "environment": inputs["environment"],
        "dependencies": dependencies,
    })


def _read_regular_file(path: Path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError("cache entry is not a regular file")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            return handle.read()
    finally:
        os.close(descriptor)


def restore_mutation_native_cache(root: str, current_identity: dict) -> bool:
    """Restore mutmut's native cache only from an exact, regular-file entry."""
    root_path = Path(root)
    cache_dir = root_path / _MUTATION_CACHE_DIR
    identity_path = cache_dir / "identity.json"
    native_path = cache_dir / "mutmut-cache.sqlite"
    try:
        entry = json.loads(_read_regular_file(identity_path).decode("utf-8"))
        if not mutation_cache_reusable(entry, current_identity):
            return False
        data = _read_regular_file(native_path)
        if entry.get("native_digest") != hashlib.sha256(data).hexdigest():
            return False
        fd, temporary = tempfile.mkstemp(dir=str(root_path), prefix=".mutmut-cache.")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, root_path / ".mutmut-cache")
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return True


def save_mutation_native_cache(root: str, identity: dict) -> bool:
    """Atomically retain native mutmut state after successful execution."""
    if not mutation_cache_reusable({"identity": identity}, identity):
        return False
    root_path = Path(root)
    native_path = root_path / ".mutmut-cache"
    cache_dir = root_path / _MUTATION_CACHE_DIR
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        data = _read_regular_file(native_path)
        metadata = {
            "identity": identity,
            "native_digest": hashlib.sha256(data).hexdigest(),
        }
        for target, content in (
            (cache_dir / "mutmut-cache.sqlite", data),
            (cache_dir / "identity.json", (json.dumps(metadata, sort_keys=True) + "\n").encode()),
        ):
            fd, temporary = tempfile.mkstemp(dir=str(cache_dir), suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, target)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
    except OSError:
        return False
    return True


def _runtime_cache_identity(
    root: str,
    files: list[str],
    mapping: dict[str, list[str]],
    cfg: dict,
) -> dict | None:
    try:
        dependencies = collect_mutation_dependency_identities(list(importlib.metadata.distributions()))
        return build_mutation_cache_identity(
            root, files, mapping, cfg, dependencies=dependencies,
            environment={
                "python": platform.python_version(),
                "platform": f"{platform.system()}-{platform.machine()}",
            },
        )
    except (OSError, UnicodeError, ValueError):
        return None


def _revision(root: str) -> str:
    result = _run(["git", "rev-parse", "HEAD"], root, 10)
    revision = result.stdout.strip()
    if result.returncode or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("cannot resolve tested revision")
    return revision


def load_partition_manifest(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot parse mutation partition manifest {path}: {exc}") from exc
    required = {"schema_version", "revision", "shard_index", "shard_count", "files", "ranges", "digest"}
    if not isinstance(value, dict) or set(value) != required or value.get("schema_version") != _PARTITION_SCHEMA_VERSION:
        raise ValueError("mutation partition manifest has an unsupported schema")
    payload = {key: value[key] for key in required - {"digest"}}
    if value["digest"] != _canonical_digest(payload):
        raise ValueError("mutation partition manifest digest does not match content")
    if (
        not re.fullmatch(r"[0-9a-f]{40}", str(value["revision"]))
        or not isinstance(value["shard_index"], int) or isinstance(value["shard_index"], bool)
        or not isinstance(value["shard_count"], int) or isinstance(value["shard_count"], bool)
        or value["shard_count"] < 1 or not 0 <= value["shard_index"] < value["shard_count"]
        or not isinstance(value["files"], list) or value["files"] != sorted(set(value["files"]))
        or not isinstance(value["ranges"], list)
    ):
        raise ValueError("mutation partition manifest contains invalid identity")
    if value["files"] != sorted({item.get("file") for item in value["ranges"] if isinstance(item, dict)}):
        raise ValueError("mutation partition manifest files do not match ranges")
    return value


def load_mutation_pr_scope(path: Path, manifests: list[dict], *, root: str) -> dict:
    """Validate a Q22 scope record against its complete ordered manifest set."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot parse Q22 mutation scope record {path}: {exc}") from exc
    required = {
        "schema_version", "kind", "base", "head", "merge_base", "files", "deleted",
        "source_digests", "diff_digest", "policy_digest", "partition_strategy",
        "manifest_digests", "digest",
    }
    if (
        not isinstance(value, dict)
        or set(value) != required
        or value.get("schema_version") != "1"
        or value.get("kind") != "mutation_pr_scope"
        or value.get("partition_strategy") not in {"selected_ranges", "configured_topology"}
    ):
        raise ValueError("Q22 mutation scope record has an unsupported schema")
    payload = {key: value[key] for key in required - {"digest"}}
    if value["digest"] != _canonical_digest(payload):
        raise ValueError("Q22 mutation scope record digest does not match content")
    ordered = sorted(manifests, key=lambda item: item.get("shard_index", -1))
    if (
        not ordered
        or [item.get("shard_index") for item in ordered] != list(range(len(ordered)))
        or any(item.get("shard_count") != len(ordered) for item in ordered)
    ):
        raise ValueError("Q22 mutation scope manifests are incomplete or unordered")
    if value["manifest_digests"] != [item.get("digest") for item in ordered]:
        raise ValueError("Q22 mutation scope manifest digests do not match")
    all_ranges = [item for manifest in ordered for item in manifest["ranges"]]
    by_file: dict[str, list[tuple[int, int]]] = {}
    root_path = Path(root).resolve()
    for item in all_ranges:
        if (
            not isinstance(item, dict)
            or set(item) != {"file", "start", "end"}
            or not isinstance(item.get("file"), str)
            or not isinstance(item.get("start"), int)
            or isinstance(item.get("start"), bool)
            or not isinstance(item.get("end"), int)
            or isinstance(item.get("end"), bool)
            or item["start"] < 1
            or item["end"] < item["start"]
        ):
            raise ValueError("Q22 mutation scope range has invalid bounds")
        source_path = root_path / item["file"]
        if (
            source_path.is_symlink()
            or not source_path.is_file()
            or not source_path.resolve().is_relative_to(root_path)
        ):
            raise ValueError("Q22 mutation scope range source is unreadable or escapes root")
        try:
            line_count = max(1, len(source_path.read_text(encoding="utf-8").splitlines()))
        except (OSError, UnicodeError) as exc:
            raise ValueError("Q22 mutation scope range source is unreadable or escapes root") from exc
        if item["end"] > line_count:
            raise ValueError("Q22 mutation scope range is outside head source")
        by_file.setdefault(item["file"], []).append((item["start"], item["end"]))
    for ranges in by_file.values():
        ordered_ranges = sorted(ranges)
        if any(start <= prior_end for (_, prior_end), (start, _) in zip(ordered_ranges, ordered_ranges[1:])):
            raise ValueError("Q22 mutation scope ranges overlap")
    manifest_lines = {
        (item["file"], line)
        for manifest in ordered for item in manifest["ranges"]
        for line in range(item["start"], item["end"] + 1)
    }
    scope_lines = {
        (item["file"], line)
        for entry in value["files"] for item in entry.get("ranges", [])
        for line in range(item["start"], item["end"] + 1)
    }
    if manifest_lines != scope_lines:
        raise ValueError("Q22 mutation scope ranges do not match manifests")
    if any(item.get("revision") != value["head"] for item in ordered):
        raise ValueError("Q22 mutation scope head does not match manifests")
    return value


def write_partition_manifests(root: str, cfg: dict, output_dir: Path) -> list[Path]:
    files = [
        path for path in _get_all_py_files(root, cfg.get("paths", ["src/"]))
        if not any(path.startswith(item) for item in cfg.get("exclude", ["tests/", "migrations/"]))
    ]
    count = int(cfg.get("full_shards", 1))
    if count < 1 or count > 256:
        raise ValueError("mutation full_shards must be between 1 and 256")
    revision = _revision(root)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for index in range(count):
        ranges = _shard_ranges(
            root, files, index, count, int(cfg.get("default_chunk_lines", 60)),
            cfg.get("chunk_lines", {}), cfg.get("test_mappings", {}),
        )
        payload = {
            "schema_version": _PARTITION_SCHEMA_VERSION,
            "revision": revision,
            "shard_index": index,
            "shard_count": count,
            "files": sorted({item["file"] for item in ranges}),
            "ranges": ranges,
        }
        path = output_dir / f"partition-{index}.json"
        content = {**payload, "digest": _canonical_digest(payload)}
        path.write_text(json.dumps(content, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        paths.append(path)
    return paths


def _write_selected_partition_manifests(
    root: str,
    cfg: dict,
    output_dir: Path,
    ranges: list[dict],
) -> list[Path]:
    """Pack selected source lines per file using the configured line budget."""
    if not ranges:
        return []
    default_budget = int(cfg.get("default_chunk_lines", 60))
    configured_budgets = cfg.get("chunk_lines", {})
    if default_budget < 1 or not isinstance(configured_budgets, dict):
        raise ValueError("mutation chunk line budgets must be positive integers")
    revision = _revision(root)
    shards: list[list[dict]] = []
    for file in sorted({item["file"] for item in ranges}):
        budget = configured_budgets.get(file, default_budget)
        if not isinstance(budget, int) or isinstance(budget, bool) or budget < 1:
            raise ValueError("mutation chunk line budgets must be positive integers")
        shard: list[dict] = []
        remaining = budget
        for item in sorted(
            (value for value in ranges if value["file"] == file),
            key=lambda value: (value["start"], value["end"]),
        ):
            start = item["start"]
            while start <= item["end"]:
                end = min(item["end"], start + remaining - 1)
                shard.append({"file": file, "start": start, "end": end})
                remaining -= end - start + 1
                start = end + 1
                if remaining == 0:
                    shards.append(shard)
                    shard = []
                    remaining = budget
        if shard:
            shards.append(shard)
    count = len(shards)
    if count > 512:
        raise ValueError(
            f"Q22 selected scope requires {count} jobs; maximum bounded capacity is 512"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, shard in enumerate(shards):
        ordered = sorted(shard, key=lambda item: (item["file"], item["start"], item["end"]))
        payload = {
            "schema_version": _PARTITION_SCHEMA_VERSION,
            "revision": revision,
            "shard_index": index,
            "shard_count": count,
            "files": sorted({item["file"] for item in ordered}),
            "ranges": ordered,
        }
        path = output_dir / f"partition-{index}.json"
        path.write_text(
            json.dumps({**payload, "digest": _canonical_digest(payload)}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        paths.append(path)
    return paths


def _write_mutation_pr_scope(
    root: str,
    cfg: dict,
    output_dir: Path,
    base: str,
    merge_base: str,
    scope: dict,
    manifests: list[Path],
    *,
    partition_strategy: str,
) -> dict:
    """Bind selected ranges and unchanged manifests without changing their schema."""
    files = sorted({
        *[entry["file"] for entry in scope["files"]],
        *scope["deleted"],
    })
    source_digests = {}
    for file in files:
        base_source = _git_blob_utf8(root, merge_base, file)
        try:
            head_data = (Path(root) / file).read_bytes()
        except OSError:
            head_data = None
        source_digests[file] = {
            "base": hashlib.sha256(base_source.encode("utf-8")).hexdigest()
            if base_source is not None else None,
            "head": hashlib.sha256(head_data).hexdigest() if head_data is not None else None,
        }
    diff = _run(
        ["git", "diff", "--unified=0", merge_base, "HEAD", "--", *files],
        root,
        10,
    ) if files else subprocess.CompletedProcess([], 0, "", "")
    if diff.returncode:
        raise ValueError("Cannot retain changed mutation scope diff")
    loaded_manifests = [load_partition_manifest(path) for path in manifests]
    payload = {
        "schema_version": "1",
        "kind": "mutation_pr_scope",
        "base": base,
        "head": _revision(root),
        "merge_base": merge_base,
        "files": scope["files"],
        "deleted": scope["deleted"],
        "source_digests": source_digests,
        "diff_digest": hashlib.sha256(diff.stdout.encode("utf-8")).hexdigest(),
        "policy_digest": _canonical_digest({
            "selector_policy_version": "q22-v1",
            "paths": cfg.get("paths", ["src/"]),
            "exclude": cfg.get("exclude", ["tests/", "migrations/"]),
            "advisory_exclude": cfg.get("advisory_exclude", []),
            "full_shards": cfg.get("full_shards", 1),
            "default_chunk_lines": cfg.get("default_chunk_lines", 60),
            "chunk_lines": cfg.get("chunk_lines", {}),
            "test_mappings": cfg.get("test_mappings", {}),
        }),
        "partition_strategy": partition_strategy,
        "manifest_digests": [manifest["digest"] for manifest in loaded_manifests],
    }
    record = {**payload, "digest": _canonical_digest(payload)}
    _write_json_atomic(output_dir / "mutation-pr-scope.json", record)
    return record


def _whole_configured_mutation_scope(root: str, cfg: dict, excluded: list[str], reason: str) -> dict:
    """Represent the existing configured corpus as an explicit Q22 fallback."""
    entries = []
    for file in _get_all_py_files(root, cfg.get("paths", ["src/"])):
        if any(file.startswith(item) for item in excluded):
            continue
        try:
            line_count = max(1, len((Path(root) / file).read_text(encoding="utf-8").splitlines()))
        except (OSError, UnicodeError):
            line_count = 1
        whole = {"file": file, "start": 1, "end": line_count}
        entries.append({
            "file": file,
            "mode": "whole_file_fallback",
            "ranges": [whole],
            "import_time_ranges": [dict(whole)],
            "fallback_reason": reason,
        })
    return {"status": "completed", "files": entries, "deleted": []}


def _write_full_mutation_pr_scope(
    root: str,
    cfg: dict,
    output_dir: Path,
    base: str,
    merge_base: str,
    excluded: list[str],
    deleted: list[str],
    reason: str,
) -> list[Path]:
    scope = _whole_configured_mutation_scope(root, cfg, excluded, reason)
    if not scope["files"]:
        raise ValueError("Cannot fail closed: configured mutation scope is empty")
    manifests = write_partition_manifests(root, {**cfg, "exclude": excluded}, output_dir)
    scope["deleted"] = deleted
    try:
        _write_mutation_pr_scope(
            root, cfg, output_dir, base, merge_base, scope, manifests,
            partition_strategy="configured_topology",
        )
    except ValueError as exc:
        if str(exc) != "Cannot retain changed mutation scope diff":
            raise
    return manifests


def build_d4_corpus_identity(
    root: str,
    cfg: dict,
    manifests: list[dict],
    preflight: dict,
    *,
    container_digest: str = _D4_CONTAINER_DIGEST,
    engine_budget_seconds: int = _D4_ENGINE_BUDGET_SECONDS,
    workflow_files: tuple[str, str] = (
        ".github/workflows/mutation-d4.yml",
        ".github/workflows/mutation-d4-shard.yml",
    ),
) -> dict:
    """Seal every repository and runtime input that defines the D4 corpus."""
    if (
        len(manifests) != _D4_SHARD_COUNT
        or [manifest.get("shard_index") for manifest in manifests] != list(range(_D4_SHARD_COUNT))
        or any(manifest.get("shard_count") != _D4_SHARD_COUNT for manifest in manifests)
    ):
        raise ValueError("D4 corpus requires exactly 256 ordered manifests")
    if (
        preflight.get("status") != "completed" or preflight.get("passed") is not True
        or preflight.get("shard_count") != _D4_SHARD_COUNT
        or preflight.get("generated") != preflight.get("canonicalized")
        or preflight.get("collisions") != 0
        or preflight.get("manifest_digests") != [manifest.get("digest") for manifest in manifests]
    ):
        raise ValueError("D4 preflight corpus is incomplete or inconsistent")
    root_path = Path(root)
    revision = _revision(root)
    tree_result = _run(["git", "rev-parse", "HEAD^{tree}"], root, 10)
    tree = tree_result.stdout.strip()
    if tree_result.returncode or not re.fullmatch(r"[0-9a-f]{40}", tree):
        raise ValueError("cannot resolve D4 source tree")
    if preflight.get("revision") != revision or any(
        manifest.get("revision") != revision for manifest in manifests
    ):
        raise ValueError("D4 corpus revision differs from the checkout")
    files = sorted({file for manifest in manifests for file in manifest["files"]})
    mapping = _mapped_tests(root, files, cfg.get("test_mappings", {}))
    tests = sorted({test for mapped in mapping.values() for test in mapped})
    if any(not mapped for mapped in mapping.values()):
        raise ValueError("D4 corpus has unmapped mutation paths")

    def digests(paths: list[str]) -> dict[str, str]:
        result = {}
        for relative in paths:
            canonical = _canonical_path(relative)
            path = root_path / canonical
            if not path.is_file() or not path.resolve().is_relative_to(root_path.resolve()):
                raise ValueError(f"D4 corpus path is unreadable: {relative}")
            result[canonical] = hashlib.sha256(path.read_bytes()).hexdigest()
        return result

    required_paths = ("requirements-mutation.txt", "pyproject.toml", *workflow_files)
    required_digests = digests(list(required_paths))
    identity = {
        "schema_version": "1",
        "kind": "d4_corpus_identity",
        "revision": revision,
        "tree": tree,
        "manifest_count": len(manifests),
        "manifests_digest": _canonical_digest(manifests),
        "manifest_digests": [manifest["digest"] for manifest in manifests],
        "canonical_fingerprints_digest": _canonical_digest(preflight["fingerprints"]),
        "corpus_digest": preflight["corpus_digest"],
        "mutation_paths": files,
        "source_digests": digests(files),
        "mapped_test_paths": tests,
        "mapped_test_digests": digests(tests),
        "requirements_mutation_digest": required_digests["requirements-mutation.txt"],
        "pyproject_digest": required_digests["pyproject.toml"],
        "policy_digest": _canonical_digest({
            key: cfg.get(key) for key in (
                "mode", "paths", "exclude", "full_shards", "default_chunk_lines",
                "chunk_lines", "test_mappings", "score_target", "minimum_scored_mutants",
                "max_new_actionable_survivors", "max_untested", "max_mutant_timeouts",
                "max_suspicious_mutants",
            )
        }),
        "workflow_digests": {
            Path(path).name: required_digests[path] for path in workflow_files
        },
        "container_digest": container_digest,
        "python_version": platform.python_version(),
        "mutmut_version": MUTMUT_VERSION,
        "pytest_version": importlib.metadata.version("pytest"),
        "engine_budget_seconds": engine_budget_seconds,
    }
    identity["digest"] = _canonical_digest(identity)
    return identity


def write_changed_partition_manifests(
    root: str,
    cfg: dict,
    output_dir: Path,
    base: str,
) -> tuple[list[Path], list[str]]:
    """Write the stable configured topology when mutation source is changed."""
    selection = _get_changed_py_files(root, cfg.get("paths", ["src/"]), base)
    if selection["status"] != "completed":
        raise ValueError(selection["message"])
    excluded = [
        *cfg.get("exclude", ["tests/", "migrations/"]),
        *cfg.get("advisory_exclude", []),
    ]
    files = [
        path for path in selection["files"]
        if not any(path.startswith(item) for item in excluded)
    ]
    raw_files = selection["files"]
    version_only_candidate = (
        selection.get("pyproject_modified", False)
        and not selection["deleted"]
        and (
            not raw_files
            or (
                selection.get("version_pair_modified", False)
                and raw_files == ["fettle/__init__.py"]
            )
        )
    )
    if version_only_candidate:
        if _is_version_only_pyproject_change(root, selection["merge_base"], raw_files):
            return [], []
        return _write_full_mutation_pr_scope(
            root, cfg, output_dir, base, selection["merge_base"], excluded,
            selection["deleted"], "consequential_release_metadata",
        ), files
    if selection.get("mapping_configuration_changed"):
        return _write_full_mutation_pr_scope(
            root, cfg, output_dir, base, selection["merge_base"], excluded,
            selection["deleted"], "changed_mapping_configuration",
        ), files
    if selection.get("changed_tests"):
        test_scope, mapped_files = _changed_test_mutation_scope(
            root, selection["merge_base"], cfg, selection["changed_tests"],
            selection.get("deleted_tests", []), excluded,
        )
        if test_scope is None:
            return _write_full_mutation_pr_scope(
                root, cfg, output_dir, base, selection["merge_base"], excluded,
                selection["deleted"], "changed_test_mapping_uncertain",
            ), files
        production_scope = _select_changed_mutation_scope(
            root, selection["merge_base"], files,
        )
        if production_scope["status"] != "completed":
            raise ValueError(production_scope.get("message", "Cannot select changed mutation ranges"))
        by_file = {entry["file"]: entry for entry in production_scope["files"]}
        by_file.update({entry["file"]: entry for entry in test_scope["files"]})
        scope = {
            "status": "completed",
            "files": [by_file[file] for file in sorted(by_file)],
            "deleted": sorted(set(production_scope["deleted"]) | set(test_scope["deleted"])),
        }
        if not scope["files"]:
            return [], []
        manifests = _write_selected_partition_manifests(
            root, cfg, output_dir,
            [item for entry in scope["files"] for item in entry["ranges"]],
        )
        _write_mutation_pr_scope(
            root, cfg, output_dir, base, selection["merge_base"], scope, manifests,
            partition_strategy="selected_ranges",
        )
        return manifests, sorted(set(files) | set(mapped_files))
    if selection.get("pyproject_changed") or selection["deleted"]:
        reason = "deleted_python" if selection["deleted"] else "consequential_configuration_change"
        return _write_full_mutation_pr_scope(
            root, cfg, output_dir, base, selection["merge_base"], excluded,
            selection["deleted"], reason,
        ), files
    if not files and not selection.get("pyproject_changed"):
        return [], []
    scope = _select_changed_mutation_scope(root, selection["merge_base"], files)
    if scope["status"] != "completed":
        raise ValueError(scope.get("message", "Cannot select changed mutation ranges"))
    if any(
        entry["fallback_reason"] in {
            "missing_base_blob", "diff_unavailable", "unreadable_head",
            "head_worktree_mismatch",
        }
        for entry in scope["files"]
    ):
        reason = next(entry["fallback_reason"] for entry in scope["files"] if entry["fallback_reason"])
        return _write_full_mutation_pr_scope(
            root, cfg, output_dir, base, selection["merge_base"], excluded,
            selection["deleted"], reason,
        ), files
    ranges = [item for entry in scope["files"] for item in entry["ranges"]]
    manifests = _write_selected_partition_manifests(root, cfg, output_dir, ranges)
    _write_mutation_pr_scope(
        root, cfg, output_dir, base, selection["merge_base"], scope, manifests,
        partition_strategy="selected_ranges",
    )
    return manifests, files


def _advisory_policy_digest(config: dict) -> str:
    return _canonical_digest({
        key: config.get(key)
        for key in (
            "mode",
            "score_target",
            "minimum_scored_mutants",
            "max_new_actionable_survivors",
            "max_untested",
            "max_mutant_timeouts",
            "max_suspicious_mutants",
        )
    })


def _pinned_mutation_tool_versions(requirements: bytes) -> dict[str, str]:
    """Read tool identity from the digest-bound mutation lock, not the caller environment."""
    try:
        text = requirements.decode("utf-8")
    except UnicodeError as exc:
        raise ValueError("advisory reuse pinned runtime is not UTF-8") from exc
    versions: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r"(mutmut|pytest)==([^\s\\]+)\s*\\?", line)
        if not match:
            continue
        name, version = match.groups()
        if name in versions or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+(?:[A-Za-z0-9_.+-]*)?", version):
            raise ValueError(f"advisory reuse pinned {name} version is malformed or duplicated")
        versions[name] = version
    if set(versions) != {"mutmut", "pytest"}:
        raise ValueError("advisory reuse pinned tool versions are incomplete")
    return versions


def build_advisory_reuse_identity(root: str, manifest: dict, config: dict) -> dict:
    """Bind advisory reuse to every byte that can affect one shard's outcome."""
    root_path = Path(root)
    files = manifest.get("files")
    ranges = manifest.get("ranges")
    if not isinstance(files, list) or not files or not isinstance(ranges, list):
        raise ValueError("advisory reuse manifest scope is malformed")
    mapping = _mapped_tests(root, files, config.get("test_mappings", {}))
    tests = sorted({test for mapped in mapping.values() for test in mapped})
    if not tests or any(not mapped for mapped in mapping.values()):
        raise ValueError("advisory reuse test mapping is incomplete")

    def digests(paths: list[str], label: str) -> dict[str, str]:
        result = {}
        for relative in paths:
            try:
                canonical = _canonical_path(relative)
                path = root_path / canonical
                if not path.is_file() or not path.resolve().is_relative_to(root_path.resolve()):
                    raise OSError("not a repository file")
                result[canonical] = hashlib.sha256(path.read_bytes()).hexdigest()
            except (OSError, UnicodeError, ValueError) as exc:
                raise ValueError(f"advisory reuse {label} is unreadable: {relative}") from exc
        return result

    runtime = root_path / "requirements-mutation.txt"
    try:
        runtime_bytes = runtime.read_bytes()
        runtime_digest = hashlib.sha256(runtime_bytes).hexdigest()
    except (OSError, UnicodeError) as exc:
        raise ValueError("advisory reuse pinned runtime is unreadable") from exc
    tool_versions = _pinned_mutation_tool_versions(runtime_bytes)
    manifest_scope = {
        key: manifest.get(key)
        for key in ("schema_version", "shard_index", "shard_count", "files", "ranges")
    }
    payload = {
        "manifest_digest": _canonical_digest(manifest_scope),
        "source_digests": digests(files, "source"),
        "mapped_test_digests": digests(tests, "mapped test"),
        "requirements_mutation_digest": runtime_digest,
        "tool_versions_digest": _canonical_digest({
            "python": platform.python_version(),
            **tool_versions,
            "test_runner": _TEST_RUNNER,
        }),
        "policy_digest": _advisory_policy_digest(config),
    }
    return {"schema_version": "1", "digest": _canonical_digest(payload), **payload}


def _bound_advisory_reuse_provenance(report: dict) -> dict | None:
    provenance = report.get("reuse_provenance")
    if provenance is None:
        return None
    if (
        not isinstance(provenance, dict)
        or set(provenance) != {
            "source_run_id", "source_run_attempt", "original_revision",
            "original_manifest_digest", "original_report_digest",
        }
        or not re.fullmatch(r"[1-9][0-9]*", str(provenance.get("source_run_id", "")))
        or not re.fullmatch(r"[1-9][0-9]*", str(provenance.get("source_run_attempt", "")))
        or not re.fullmatch(r"[0-9a-f]{40}", str(provenance.get("original_revision", "")))
        or not re.fullmatch(r"[0-9a-f]{64}", str(provenance.get("original_manifest_digest", "")))
        or not re.fullmatch(r"[0-9a-f]{64}", str(provenance.get("original_report_digest", "")))
        or provenance["original_revision"] == report.get("revision")
    ):
        return None
    original_report = {
        key: value for key, value in report.items() if key != "reuse_provenance"
    }
    original_report.update(
        revision=provenance["original_revision"],
        manifest_digest=provenance["original_manifest_digest"],
    )
    if _canonical_digest(original_report) != provenance["original_report_digest"]:
        return None
    return provenance


def prepare_advisory_reuse(
    root: str,
    config: dict,
    manifests: list[dict],
    reports: list[dict],
    *,
    source_run_id: str,
    source_run_attempt: str,
    source_scope_digest: str | None = None,
    scope_digest: str | None = None,
) -> dict:
    """Select exact advisory reports and attach immutable source provenance."""
    if (
        not re.fullmatch(r"[1-9][0-9]*", source_run_id)
        or not re.fullmatch(r"[1-9][0-9]*", source_run_attempt)
    ):
        raise ValueError("advisory reuse source run provenance is malformed")
    for digest in (source_scope_digest, scope_digest):
        if digest is not None and not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("advisory reuse scope digest is malformed")
    manifests = sorted(manifests, key=lambda item: item.get("shard_index", -1))
    expected = list(range(len(manifests)))
    if not manifests or [item.get("shard_index") for item in manifests] != expected:
        raise ValueError("advisory reuse manifests are incomplete or unordered")
    current_revision = _revision(root)
    reusable_by_index = {}
    for report in reports:
        index = report.get("shard_index") if isinstance(report, dict) else None
        if not isinstance(index, int) or isinstance(index, bool) or index not in expected:
            continue
        if index in reusable_by_index:
            reusable_by_index[index] = None
            continue
        reusable_by_index[index] = report

    reused_reports = []
    reused_shards = []
    for index, manifest in enumerate(manifests):
        report = reusable_by_index.get(index)
        if (
            not isinstance(report, dict)
            or report.get("status") not in {"completed", "not_applicable"}
            or (report.get("status") == "completed" and report.get("passed") is not True)
        ):
            continue
        original_revision = report.get("revision")
        if (
            not re.fullmatch(r"[0-9a-f]{40}", str(original_revision or ""))
            or report.get("shard_count") != len(manifests)
            or report.get("selection") != "shard"
            or (
                source_scope_digest is not None
                and report.get("scope_digest") != source_scope_digest
            )
        ):
            continue
        try:
            identity = build_advisory_reuse_identity(root, manifest, config)
            _validate_report_schema(report)
        except (OSError, TypeError, ValueError):
            continue
        if report.get("advisory_reuse_identity") != identity:
            continue
        existing_provenance = report.get("reuse_provenance")
        if existing_provenance is not None:
            provenance = _bound_advisory_reuse_provenance(report)
            if provenance is None:
                continue
        else:
            provenance = {
                "source_run_id": source_run_id,
                "source_run_attempt": source_run_attempt,
                "original_revision": original_revision,
                "original_manifest_digest": report.get("manifest_digest"),
                "original_report_digest": _canonical_digest(report),
            }
        reused_reports.append({
            **report,
            "revision": current_revision,
            "manifest_digest": manifest["digest"],
            **({"scope_digest": scope_digest} if scope_digest is not None else {}),
            "reuse_provenance": provenance,
        })
        reused_shards.append(index)
    return {
        "schema_version": "1",
        "status": "completed",
        "passed": True,
        "revision": current_revision,
        **({"scope_digest": scope_digest} if scope_digest is not None else {}),
        "source_run_id": source_run_id,
        "source_run_attempt": source_run_attempt,
        "reused_shards": reused_shards,
        "matrix": {"shard": [index for index in expected if index not in reused_shards]},
        "reports": reused_reports,
    }


def prepare_advisory_reuse_candidates(
    root: str,
    config: dict,
    manifests: list[dict],
    candidates: list[dict],
    *,
    scope_digest: str | None = None,
    current_pull_request_number: int,
) -> dict:
    """Select each shard from the newest valid retained content match."""
    manifests = sorted(manifests, key=lambda item: item.get("shard_index", -1))
    expected = list(range(len(manifests)))
    if not manifests or [item.get("shard_index") for item in manifests] != expected:
        raise ValueError("advisory reuse manifests are incomplete or unordered")
    if scope_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", scope_digest):
        raise ValueError("advisory reuse scope digest is malformed")
    if (
        not isinstance(current_pull_request_number, int)
        or isinstance(current_pull_request_number, bool)
        or current_pull_request_number < 1
    ):
        raise ValueError("advisory reuse pull request identity is malformed")
    current_revision = _revision(root)
    valid_candidates = []
    for candidate in candidates:
        identity = candidate.get("identity") if isinstance(candidate, dict) else None
        reports = candidate.get("reports") if isinstance(candidate, dict) else None
        run_id = str(candidate.get("run_id", "")) if isinstance(candidate, dict) else ""
        attempt = str(candidate.get("run_attempt", "")) if isinstance(candidate, dict) else ""
        started = candidate.get("run_started_at") if isinstance(candidate, dict) else None
        pull_request_number = candidate.get("pull_request_number") if isinstance(candidate, dict) else None
        run_conclusion = candidate.get("run_conclusion") if isinstance(candidate, dict) else None
        if (
            not isinstance(identity, dict)
            or identity.get("kind") != "mutation_pr_advisory_identity"
            or identity.get("scope") not in {"changed", "full_configured"}
            or not re.fullmatch(r"[0-9a-f]{40}", str(identity.get("head_sha", "")))
            or not re.fullmatch(r"[0-9a-f]{40}", str(identity.get("base_sha", "")))
            or not re.fullmatch(r"[0-9a-f]{40}", str(identity.get("merge_base", "")))
            or identity.get("shard_count") != len(manifests)
            or (
                scope_digest is not None
                and identity.get("scope_digest") != scope_digest
            )
            or not re.fullmatch(r"[1-9][0-9]*", run_id)
            or not re.fullmatch(r"[1-9][0-9]*", attempt)
            or not isinstance(started, str)
            or not isinstance(reports, list)
            or run_conclusion not in {"success", "failure"}
            or (
                run_conclusion == "failure"
                and (
                    type(pull_request_number) is not int
                    or pull_request_number != current_pull_request_number
                    or type(identity.get("pull_request_number")) is not int
                    or identity.get("pull_request_number") != current_pull_request_number
                )
            )
        ):
            continue
        by_index: dict[int, dict | None] = {}
        malformed_reports = False
        for report in reports:
            index = report.get("shard_index") if isinstance(report, dict) else None
            if not isinstance(index, int) or isinstance(index, bool) or index not in expected:
                malformed_reports = True
                break
            by_index[index] = report if index not in by_index else None
        if malformed_reports:
            continue
        valid_candidates.append((started, run_id, attempt, run_conclusion, identity, by_index))
    valid_candidates.sort(key=lambda item: item[0], reverse=True)

    reused_reports = []
    reused_shards = []
    reasons = []
    digest_fields = (
        "manifest_digest", "source_digests", "mapped_test_digests",
        "requirements_mutation_digest", "tool_versions_digest", "policy_digest",
    )
    for index, manifest in enumerate(manifests):
        current_identity = build_advisory_reuse_identity(root, manifest, config)
        observed = None
        for _started, run_id, attempt, run_conclusion, source_identity, by_index in valid_candidates:
            report = by_index.get(index)
            if not isinstance(report, dict):
                continue
            if observed is None:
                observed = report.get("advisory_reuse_identity")
            try:
                _validate_report_schema(report)
            except (TypeError, ValueError):
                continue
            if (
                report.get("status") not in {"completed", "not_applicable"}
                or (report.get("status") == "completed" and report.get("passed") is not True)
                or report.get("selection") != "shard"
                or report.get("shard_count") != len(manifests)
                or report.get("revision") != source_identity["head_sha"]
                or (
                    scope_digest is not None
                    and report.get("scope_digest") != scope_digest
                )
                or report.get("advisory_reuse_identity") != current_identity
            ):
                continue
            existing_provenance = report.get("reuse_provenance")
            if run_conclusion == "failure" and "reuse_provenance" in report:
                continue
            if existing_provenance is not None:
                provenance = _bound_advisory_reuse_provenance(report)
                if provenance is None:
                    continue
            else:
                if run_conclusion == "failure" and (
                    str(report.get("run_id", "")) != run_id
                    or str(report.get("run_attempt", "")) != attempt
                    or report.get("fresh_execution") is not True
                ):
                    continue
                provenance = {
                    "source_run_id": run_id,
                    "source_run_attempt": attempt,
                    "original_revision": report["revision"],
                    "original_manifest_digest": report.get("manifest_digest"),
                    "original_report_digest": _canonical_digest(report),
                }
            reused_reports.append({
                **report,
                "revision": current_revision,
                "manifest_digest": manifest["digest"],
                **({"scope_digest": scope_digest} if scope_digest is not None else {}),
                "reuse_provenance": provenance,
            })
            reused_shards.append(index)
            break
        else:
            differing = [
                field for field in digest_fields
                if not isinstance(observed, dict) or observed.get(field) != current_identity[field]
            ]
            reasons.append({
                "shard_index": index,
                "differing_digests": differing or ["compatible_completed_report"],
            })
    return {
        "schema_version": "1",
        "status": "completed",
        "passed": True,
        "revision": current_revision,
        **({"scope_digest": scope_digest} if scope_digest is not None else {}),
        "reused_shards": reused_shards,
        "matrix": {"shard": [index for index in expected if index not in reused_shards]},
        "reexecution_reasons": reasons,
        "reports": reused_reports,
    }


def evaluate_advisory_projection(
    manifests: list[dict],
    matrix: dict,
    ledger: dict,
    *,
    engine_budget_seconds: int,
    scope_digest: str | None = None,
    partition_strategy: str = "configured_topology",
) -> dict:
    """Project current manifest content from validated historical observations."""
    def projection_path(value: object) -> str:
        if not isinstance(value, str) or not value:
            raise ValueError("advisory projection path is not canonical")
        try:
            canonical = _canonical_path(value)
        except ValueError as exc:
            raise ValueError("advisory projection path is not canonical") from exc
        if canonical != value or PurePosixPath(value).as_posix() != value:
            raise ValueError("advisory projection path is not canonical")
        return value

    ledger_fields = {
        "schema_version", "kind", "runner", "engine", "shard_count", "p95_method",
        "minimum_observations", "source_runs", "shards",
    }
    if (
        not isinstance(engine_budget_seconds, int)
        or isinstance(engine_budget_seconds, bool)
        or engine_budget_seconds < 1
    ):
        raise ValueError("advisory engine budget must be a positive integer")
    threshold = engine_budget_seconds * 0.85
    if scope_digest is not None:
        if not re.fullmatch(r"[0-9a-f]{64}", scope_digest):
            raise ValueError("advisory projection scope digest is malformed")
    indexes = matrix.get("shard") if isinstance(matrix, dict) else None
    if (
        not isinstance(indexes, list)
        or any(not isinstance(index, int) or isinstance(index, bool) for index in indexes)
        or len(indexes) != len(set(indexes))
    ):
        raise ValueError("advisory dispatch matrix is malformed or duplicated")
    shard_count = len(manifests)
    if (
        not manifests
        or [manifest.get("shard_index") for manifest in manifests] != list(range(shard_count))
        or any(manifest.get("shard_count") != shard_count for manifest in manifests)
        or any(index < 0 or index >= shard_count for index in indexes)
    ):
        raise ValueError("advisory projection manifests are incomplete or unordered")
    manifest_intervals: dict[str, list[tuple[int, int]]] = {}
    for manifest in manifests:
        files = manifest.get("files")
        ranges = manifest.get("ranges")
        if (
            not isinstance(files, list)
            or files != sorted(set(files))
            or not isinstance(ranges, list)
        ):
            raise ValueError("advisory projection manifest ranges are malformed or overlapping")
        for file in files:
            projection_path(file)
        intervals: dict[str, list[tuple[int, int]]] = {}
        for item in ranges:
            if (
                not isinstance(item, dict)
                or set(item) != {"file", "start", "end"}
                or not isinstance(item.get("start"), int)
                or isinstance(item.get("start"), bool)
                or not isinstance(item.get("end"), int)
                or isinstance(item.get("end"), bool)
                or item["start"] < 1
                or item["end"] < item["start"]
            ):
                raise ValueError("advisory projection manifest ranges are malformed or overlapping")
            file = projection_path(item.get("file"))
            intervals.setdefault(file, []).append((item["start"], item["end"]))
            manifest_intervals.setdefault(file, []).append((item["start"], item["end"]))
        if files != sorted(intervals):
            raise ValueError("advisory projection manifest ranges are malformed or overlapping")
        for file_ranges in intervals.values():
            ordered_ranges = sorted(file_ranges)
            if any(
                current[0] <= previous[1]
                for previous, current in zip(ordered_ranges, ordered_ranges[1:])
            ):
                raise ValueError("advisory projection manifest ranges are malformed or overlapping")
    for file_ranges in manifest_intervals.values():
        ordered_ranges = sorted(file_ranges)
        if any(
            current[0] <= previous[1]
            for previous, current in zip(ordered_ranges, ordered_ranges[1:])
        ):
            raise ValueError("advisory projection ranges overlap across manifests")
    if not isinstance(ledger, dict):
        raise ValueError("target-runner observed ledger identity is malformed or stale")
    source_runs = ledger.get("source_runs")
    shards = ledger.get("shards")
    minimum = ledger.get("minimum_observations")
    ledger_shard_count = ledger.get("shard_count")
    if (
        set(ledger) != ledger_fields
        or ledger.get("schema_version") != "1"
        or ledger.get("kind") != "mutation_target_runner_observed_ledger"
        or ledger.get("runner") != "ubuntu-latest"
        or ledger.get("engine") != f"mutmut {MUTMUT_VERSION}"
        or not isinstance(ledger_shard_count, int)
        or isinstance(ledger_shard_count, bool)
        or ledger_shard_count < 1
        or (
            partition_strategy == "selected_ranges" and ledger_shard_count != 256
        )
        or (
            partition_strategy == "configured_topology" and ledger_shard_count != shard_count
        )
        or ledger.get("p95_method") != "nearest_rank"
        or not isinstance(minimum, int)
        or isinstance(minimum, bool)
        or minimum < 3
        or not isinstance(source_runs, list)
        or not isinstance(shards, list)
    ):
        raise ValueError("target-runner observed ledger identity is malformed or stale")
    run_ids = []
    for source in source_runs:
        if (
            not isinstance(source, dict)
            or set(source) != {"run_id", "attempt", "revision"}
            or not isinstance(source.get("run_id"), str)
            or not re.fullmatch(r"[1-9][0-9]*", source["run_id"])
            or not isinstance(source.get("attempt"), int)
            or isinstance(source.get("attempt"), bool)
            or source["attempt"] < 1
            or not isinstance(source.get("revision"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", source["revision"])
        ):
            raise ValueError("target-runner ledger source provenance is malformed")
        run_ids.append(source["run_id"])
    if len(run_ids) < minimum or len(run_ids) != len(set(run_ids)):
        raise ValueError("target-runner ledger has insufficient distinct source runs")
    source_identities = {
        source["run_id"]: (source["attempt"], source["revision"])
        for source in source_runs
    }
    by_index = {}
    for shard in shards:
        index = shard.get("shard_index") if isinstance(shard, dict) else None
        if (
            not isinstance(shard, dict)
            or set(shard) != {"shard_index", "observations"}
            or not isinstance(index, int)
            or isinstance(index, bool)
            or index in by_index
        ):
            raise ValueError("target-runner ledger shard indexes are malformed or duplicated")
        by_index[index] = shard
    if sorted(by_index) != list(range(ledger_shard_count)):
        raise ValueError("target-runner ledger shard observations are incomplete")

    validated_by_index = {}
    file_rates: dict[str, float] = {}
    ledger_wide_shard_fallback = 0.0
    for index, shard in by_index.items():
        observations = shard.get("observations") if isinstance(shard, dict) else None
        if not isinstance(observations, list) or len(observations) < minimum:
            raise ValueError(f"shard {index} has insufficient target-runner observations")
        observed_runs = []
        validated = []
        for observation in observations:
            modules = observation.get("modules") if isinstance(observation, dict) else None
            seconds = observation.get("engine_seconds") if isinstance(observation, dict) else None
            if (
                not isinstance(observation, dict)
                or set(observation)
                != {"source_run_id", "source_run_attempt", "revision", "engine_seconds", "modules"}
                or not isinstance(observation.get("source_run_id"), str)
                or not re.fullmatch(r"[1-9][0-9]*", observation["source_run_id"])
                or observation.get("source_run_id") not in run_ids
                or not isinstance(observation.get("source_run_attempt"), int)
                or isinstance(observation.get("source_run_attempt"), bool)
                or not isinstance(observation.get("revision"), str)
                or not re.fullmatch(r"[0-9a-f]{40}", observation["revision"])
                or (
                    observation.get("source_run_attempt"), observation.get("revision")
                ) != source_identities.get(observation.get("source_run_id"))
                or not isinstance(seconds, (int, float))
                or isinstance(seconds, bool)
                or seconds < 0
                or not math.isfinite(float(seconds))
                or not isinstance(modules, list)
                or not modules
            ):
                raise ValueError(f"shard {index} target-runner observation is malformed")
            valid_modules = []
            observed_files = []
            for module in modules:
                if (
                    not isinstance(module, dict)
                    or set(module) != {"file", "engine_seconds", "mutants", "line_count"}
                    or not isinstance(module.get("file"), str)
                    or not module["file"]
                    or not isinstance(module.get("engine_seconds"), (int, float))
                    or isinstance(module.get("engine_seconds"), bool)
                    or module["engine_seconds"] <= 0
                    or not isinstance(module.get("mutants"), int)
                    or isinstance(module.get("mutants"), bool)
                    or module["mutants"] < 0
                    or not isinstance(module.get("line_count"), int)
                    or isinstance(module.get("line_count"), bool)
                    or module["line_count"] < 1
                    or not math.isfinite(float(module["engine_seconds"]))
                ):
                    raise ValueError(f"shard {index} target-runner module observation is malformed")
                valid_modules.append(module)
                observed_files.append(projection_path(module.get("file")))
            if len(observed_files) != len(set(observed_files)):
                raise ValueError(f"shard {index} target-runner module observations are duplicated")
            if not math.isclose(
                float(seconds),
                sum(float(module["engine_seconds"]) for module in valid_modules),
                rel_tol=0.0,
                abs_tol=0.1,
            ):
                raise ValueError(f"shard {index} target-runner observation totals conflict")
            module_seconds = sum(float(module["engine_seconds"]) for module in valid_modules)
            residual_scale = max(1.0, float(seconds) / module_seconds)
            for module in valid_modules:
                rate = module["engine_seconds"] * residual_scale / module["line_count"]
                file_rates[module["file"]] = max(file_rates.get(module["file"], 0.0), rate)
            observed_runs.append(observation["source_run_id"])
            validated.append({
                **observation,
                "engine_seconds": max(
                    float(seconds),
                    sum(float(module["engine_seconds"]) for module in valid_modules),
                ),
                "modules": valid_modules,
            })
        if len(observed_runs) != len(set(observed_runs)):
            raise ValueError(f"shard {index} target-runner observations are duplicated")
        if set(observed_runs) != set(run_ids):
            raise ValueError(f"shard {index} target-runner source runs are incomplete")
        validated_by_index[index] = validated
        ledger_wide_shard_fallback = max(
            ledger_wide_shard_fallback,
            max(observation["engine_seconds"] for observation in validated),
        )

    if not file_rates or any(rate <= 0 or not math.isfinite(rate) for rate in file_rates.values()):
        raise ValueError("target-runner ledger has no valid per-line observations")
    if ledger_wide_shard_fallback <= 0 or not math.isfinite(ledger_wide_shard_fallback):
        raise ValueError("target-runner ledger has no complete shard observation")

    projections = []
    blockers = []
    if partition_strategy == "selected_ranges":
        for index in indexes:
            selected_lines: dict[str, int] = {}
            for item in manifests[index]["ranges"]:
                selected_lines[item["file"]] = (
                    selected_lines.get(item["file"], 0) + item["end"] - item["start"] + 1
                )
            files = []
            estimated_seconds = 0.0
            for file, line_count in sorted(selected_lines.items()):
                known = file in file_rates
                if known:
                    rate = file_rates[file]
                    estimated_seconds += line_count * rate
                    files.append({
                        "file": file,
                        "selected_lines": line_count,
                        "seconds_per_line": round(rate, 6),
                        "rate_source": "file",
                    })
                else:
                    estimated_seconds += ledger_wide_shard_fallback
                    files.append({
                        "file": file,
                        "selected_lines": line_count,
                        "estimated_engine_seconds": round(ledger_wide_shard_fallback, 6),
                        "rate_source": "ledger_wide_shard_fallback",
                    })
            projection = {
                "shard_index": index,
                "projection_method": "worst_observed_seconds_per_line",
                "estimated_engine_seconds": round(estimated_seconds, 6),
                "files": files,
            }
            projections.append(projection)
            if estimated_seconds > threshold:
                blockers.append(projection)
    elif partition_strategy == "configured_topology":
        for index in indexes:
            validated = validated_by_index[index]
            ordered = sorted(validated, key=lambda observation: observation["engine_seconds"])
            p95_observation = ordered[math.ceil(0.95 * len(ordered)) - 1]
            modules = [module for module in p95_observation["modules"] if module["mutants"] > 0]
            if not modules:
                raise ValueError(f"shard {index} P95 observation has no measured mutants")
            bottleneck = max(
                modules,
                key=lambda module: module["engine_seconds"] / module["mutants"],
            )
            projection = {
                "shard_index": index,
                "module": bottleneck["file"],
                "p95_engine_seconds": p95_observation["engine_seconds"],
                "seconds_per_mutant": round(
                    bottleneck["engine_seconds"] / bottleneck["mutants"], 6
                ),
                "source_run_id": p95_observation["source_run_id"],
                "observation_count": len(validated),
            }
            projections.append(projection)
            if projection["p95_engine_seconds"] > threshold:
                blockers.append(projection)
    else:
        raise ValueError("advisory partition strategy is malformed")
    return {
        "schema_version": "1",
        "kind": "mutation_advisory_projection_decision",
        "status": "completed",
        "passed": not blockers,
        "qualification_eligible": False,
        "engine_budget_seconds": engine_budget_seconds,
        "admission_ratio": 0.85,
        "admission_threshold_seconds": threshold,
        "dispatch_shards": indexes,
        **({"scope_digest": scope_digest} if scope_digest is not None else {}),
        "projections": projections,
        "blockers": blockers,
        "message": (
            "Target-runner content projection is within the advisory engine budget"
            if not blockers
            else "Target-runner projection exceeds 85% of the advisory engine budget"
        ),
    }


def _canonical_mutant(
    root: str,
    file: str,
    source: str,
    diff: str,
    engine_id: str,
    state: str,
    mapped_tests: list[str],
) -> dict:
    del root
    canonical_file, removed, added = _parse_mutation_diff(diff, file)
    normalized_source = unicodedata.normalize("NFC", source)
    normalized_removed = [unicodedata.normalize("NFC", line) for line in removed]
    normalized_added = [unicodedata.normalize("NFC", line) for line in added]
    if normalized_source.endswith("\n") and normalized_removed[-1:] == [""] and normalized_added[-1:] == [""]:
        normalized_removed.pop()
        normalized_added.pop()
    diff_lines = diff.splitlines()
    hunk = re.match(r"@@ -(\d+)", diff_lines[2])
    context_before = next(
        (index for index, value in enumerate(diff_lines[3:]) if value.startswith(("-", "+"))),
        0,
    )
    preferred_line = int(hunk.group(1)) + context_before if hunk else None
    if len(_mutation_hunks(diff_lines)) > 1:
        mutated_source, line = _apply_multi_hunk_diff(normalized_source, diff)
    elif normalized_removed:
        mutated_source, line = _find_replacement(
            normalized_source, normalized_removed, normalized_added, preferred_line,
        )
    elif preferred_line is not None:
        mutated_source, line = _find_insertion(
            normalized_source, diff, normalized_added, preferred_line,
        )
    else:
        raise ValueError("mutation insertion cannot be anchored uniquely")
    try:
        before_tree = ast.parse(normalized_source)
    except SyntaxError as exc:
        raise ValueError("mutation source is not valid Python") from exc

    def textual_record() -> dict:
        before_symbol = _enclosing_symbol(before_tree, line)
        symbol = _symbol_name(before_tree, before_symbol)
        before = "\n".join(normalized_removed).strip()
        after = "\n".join(normalized_added).strip()
        context = [
            unicodedata.normalize("NFC", value[1:])
            for value in diff_lines[3:] if value.startswith(" ")
        ]
        symbol_start = getattr(before_symbol, "lineno", 1)
        symbol_end = getattr(before_symbol, "end_lineno", len(normalized_source.splitlines()))
        symbol_lines = normalized_source.splitlines()[symbol_start - 1:symbol_end]
        anchor = normalized_removed or context
        occurrences = [
            index for index in range(len(symbol_lines) - len(anchor) + 1)
            if symbol_lines[index:index + len(anchor)] == anchor
        ]
        occurrence = occurrences.index(line - symbol_start) if line - symbol_start in occurrences else None
        identity = json.dumps(
            [
                "v2", canonical_file, symbol, ["textual"], "textual",
                before, after, context, occurrence,
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return {
            "fingerprint_version": "2",
            "fingerprint": _fingerprint_digest(identity),
            "source_context_digest": _canonical_digest(
                [canonical_file, symbol, ast.dump(before_symbol, include_attributes=False)]
            ),
            "engine_id": engine_id,
            "locator": {"file": canonical_file, "engine_id": engine_id},
            "state": state,
            "file": canonical_file,
            "line": line,
            "symbol": symbol,
            "operator": "textual",
            "before": before,
            "after": after,
            "mapped_tests": sorted(set(mapped_tests)),
            "rerun_command": shlex.join(["mutmut", "run", engine_id]),
        }

    if not normalized_removed or not normalized_added:
        return textual_record()
    try:
        after_tree = ast.parse(mutated_source)
    except SyntaxError:
        return textual_record()
    before_symbol = _enclosing_symbol(before_tree, line)
    after_symbol = _enclosing_symbol(after_tree, line)
    symbol = _symbol_name(before_tree, before_symbol)
    if symbol != _symbol_name(after_tree, after_symbol):
        raise ValueError("mutation changes its structural anchor")
    old_node, new_node, structural_path = _ast_difference(before_symbol, after_symbol)
    if ast.dump(old_node, include_attributes=False) == ast.dump(new_node, include_attributes=False):
        raise ValueError("mutation detail has no structural AST change")
    before = unicodedata.normalize("NFC", ast.unparse(old_node))
    after = unicodedata.normalize("NFC", ast.unparse(new_node))
    operator = f"{type(old_node).__name__}->{type(new_node).__name__}"
    if type(old_node) is type(new_node):
        operator = type(old_node).__name__
    old_dump = ast.dump(old_node, include_attributes=False)
    occurrences = sorted(
        (
            (node.lineno, node.col_offset)
            for node in ast.walk(before_symbol)
            if hasattr(node, "lineno") and ast.dump(node, include_attributes=False) == old_dump
        ),
    )
    occurrence = occurrences.index((old_node.lineno, old_node.col_offset)) if len(occurrences) > 1 else None
    identity_parts = [
        "v2", canonical_file, symbol, structural_path, operator,
        old_dump, ast.dump(new_node, include_attributes=False),
    ]
    if occurrence is not None:
        identity_parts.append(occurrence)
    identity = json.dumps(
        identity_parts,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return {
        "fingerprint_version": "2",
        "fingerprint": _fingerprint_digest(identity),
        "source_context_digest": _canonical_digest(
            [canonical_file, symbol, ast.dump(before_symbol, include_attributes=False)]
        ),
        "engine_id": engine_id,
        "locator": {"file": canonical_file, "engine_id": engine_id},
        "state": state,
        "file": canonical_file,
        "line": line,
        "symbol": symbol,
        "operator": operator,
        "before": before,
        "after": after,
        "mapped_tests": sorted(set(mapped_tests)),
        "rerun_command": shlex.join(["mutmut", "run", engine_id]),
    }


def _collect_mutant_records(
    root: str,
    ids: dict[str, list[str]],
    mapped_tests: list[str] | dict[str, list[str]],
    expected_files: list[str] | None = None,
) -> tuple[list[dict] | None, dict | None]:
    states = {engine_id: state for state in _STATES for engine_id in ids[state]}
    if not states:
        return [], None
    selected_files = {_canonical_path(item) for item in expected_files} if expected_files is not None else None
    try:
        shown = _run(["mutmut", "show", "all"], root, 120)
        if shown.returncode:
            return None, _error("tool_error", "mutmut show all failed", stderr=_bounded(shown.stderr or shown.stdout))
        try:
            details = _parse_show_all(shown.stdout, set(states))
        except ValueError as exc:
            if "mutation details are missing" not in str(exc):
                raise
            details = {}
            for engine_id in sorted(states, key=int):
                detail = _run(["mutmut", "show", engine_id], root, 120)
                if detail.returncode:
                    return None, _error(
                        "tool_error", f"mutmut show {engine_id} failed",
                        stderr=_bounded(detail.stderr or detail.stdout),
                    )
                details[engine_id] = detail.stdout
        for engine_id, state in list(states.items()):
            if state in {"untested", "skipped"} and not details[engine_id].strip():
                ids[state].remove(engine_id)
                del states[engine_id]
        records = []
        for engine_id in sorted(states, key=int):
            file, _, _ = _parse_mutation_diff(details[engine_id])
            if selected_files is not None and file not in selected_files:
                raise ValueError(f"mutation detail is outside selected scope: {file}")
            source = (Path(root) / file).read_text(encoding="utf-8")
            tests = mapped_tests.get(file, []) if isinstance(mapped_tests, dict) else mapped_tests
            if not tests:
                raise ValueError(f"mutation detail has no mapped tests for {file}")
            try:
                record = _canonical_mutant(
                    root, file, source, details[engine_id], engine_id, states[engine_id], tests,
                )
            except ValueError as exc:
                return None, _error(
                    "unknown",
                    f"Cannot construct canonical mutant evidence: {exc}",
                    diagnostics=[{
                        "engine_id": engine_id,
                        "file": file,
                        "stage": "canonicalization",
                        "reason": str(exc),
                        "raw_diff": _bounded(details[engine_id]),
                    }],
                )
            records.append(record)
    except subprocess.TimeoutExpired:
        return None, _error("tool_error", "mutmut detail collection timed out")
    except (OSError, UnicodeError, ValueError) as exc:
        return None, _error("unknown", f"Cannot construct canonical mutant evidence: {exc}")
    fingerprints = [record["fingerprint"] for record in records]
    if len(fingerprints) != len(set(fingerprints)):
        return None, _error("unknown", "Canonical mutant fingerprint is duplicated or collided")
    return records, None


def _validate_report_schema(report: dict) -> None:
    if report.get("schema_version") == "1":
        raise ValueError("schema version 1 mutation evidence is read-only and cannot be compared")
    if report.get("schema_version") != "2":
        raise ValueError("unsupported mutation report schema")
    records = report.get("non_killed")
    if not isinstance(records, list):
        raise ValueError("schema v2 requires complete non-killed records")
    counts = [report.get(state) for state in _STATES]
    if any(not isinstance(count, int) or isinstance(count, bool) or count < 0 for count in counts):
        raise ValueError("schema v2 contains invalid outcome counts")
    expected = sum(report[state] for state in _STATES[1:])
    required = {
        "fingerprint", "source_context_digest", "engine_id", "state", "file", "line",
        "operator", "before", "after", "mapped_tests", "rerun_command",
    }
    if len(records) != expected or any(not isinstance(record, dict) or not required <= set(record) for record in records):
        raise ValueError("schema v2 requires complete non-killed records")
    if any(
        not isinstance(record["state"], str)
        or record["state"] not in _STATES[1:]
        or not isinstance(record["fingerprint"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", record["fingerprint"])
        or not isinstance(record["source_context_digest"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", record["source_context_digest"])
        or not isinstance(record["engine_id"], str)
        or not isinstance(record["mapped_tests"], list)
        or any(not isinstance(test, str) for test in record["mapped_tests"])
        or not isinstance(record["line"], int)
        or isinstance(record["line"], bool)
        or record["line"] < 1
        or any(not isinstance(record[field], str) or not record[field] for field in ("file", "operator", "rerun_command"))
        or not isinstance(record["before"], str)
        or not isinstance(record["after"], str)
        or not (record["before"] or record["after"])
        for record in records
    ):
        raise ValueError("schema v2 contains malformed non-killed records")
    for state in _STATES[1:]:
        if sum(record["state"] == state for record in records) != report.get(state, 0):
            raise ValueError("schema v2 non-killed record outcomes do not match counts")
    engine_ids = [record["engine_id"] for record in records]
    if len(engine_ids) != len(set(engine_ids)) or any(not re.fullmatch(r"\d+", item) for item in engine_ids):
        raise ValueError("schema v2 requires unique numeric engine IDs")
    if any(not record["mapped_tests"] or record["mapped_tests"] != sorted(set(record["mapped_tests"])) for record in records):
        raise ValueError("schema v2 requires mapped tests for every non-killed record")
    fingerprints = [record["fingerprint"] for record in records]
    if len(fingerprints) != len(set(fingerprints)):
        raise ValueError("schema v2 requires unique mutant fingerprints")


def build_mutation_report_artifact(
    report: dict,
    report_location: str,
    *,
    run_ids: list[str],
    calibration_ids: list[str] | None = None,
    expected_report_digest: str | None = None,
    observation_id: str | None = None,
    observed_at: str | None = None,
) -> EvidenceArtifact:
    """Reference a complete schema-v2 report without replacing domain evidence."""
    _validate_report_schema(report)
    if report.get("status") != "completed":
        raise ValueError("mutation artifact requires a completed report")
    if not isinstance(report.get("passed"), bool):
        raise ValueError("completed mutation report requires a boolean policy result")
    if not re.fullmatch(r"[0-9a-f]{40}", str(report.get("revision", ""))):
        raise ValueError("completed mutation report revision is invalid")
    digest_fields = (
        "policy_digest", "source_scope_digest", "test_mapping_digest", "line_range_digest",
    )
    if any(not re.fullmatch(r"[0-9a-f]{64}", str(report.get(field, ""))) for field in digest_fields):
        raise ValueError("completed mutation report identity digests are invalid")
    if (
        not isinstance(run_ids, list) or not run_ids or run_ids != list(dict.fromkeys(run_ids))
        or any(not isinstance(item, str) or not item for item in run_ids)
    ):
        raise ValueError("mutation artifact run IDs are invalid")
    calibration_ids = calibration_ids or []
    if (
        not isinstance(calibration_ids, list)
        or calibration_ids != list(dict.fromkeys(calibration_ids))
        or any(not isinstance(item, str) or not item for item in calibration_ids)
    ):
        raise ValueError("mutation artifact calibration IDs are invalid")
    report_calibration = report.get("calibration_id")
    if report_calibration is not None and report_calibration not in calibration_ids:
        raise ValueError("mutation artifact calibration identity differs from the report")

    location = _canonical_path(report_location)
    report_digest = "sha256:" + _canonical_digest(report)
    if expected_report_digest is not None and expected_report_digest != report_digest:
        raise ValueError("mutation report digest does not match retained content")
    source_digest = "sha256:" + report["source_scope_digest"]
    policy_digest = "sha256:" + report["policy_digest"]
    scope_digest = "sha256:" + _canonical_digest({
        "selection": report.get("selection"),
        "files_tested": report.get("files_tested"),
        "tests_run": report.get("tests_run"),
        "line_ranges": report.get("line_ranges"),
    })
    return EvidenceArtifact.create(
        kind="fettle.mutation.report",
        producer={
            "id": "fettle.mutation",
            "version": __version__,
            "implementation_digest": "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        result_state="pass" if report["passed"] else "violation",
        completeness="complete",
        trust_class="authoritative",
        source={"snapshot_digest": source_digest, "revision": report["revision"]},
        policy_digest=policy_digest,
        scope_digest=scope_digest,
        observation_id=observation_id or "mutation-" + uuid.uuid4().hex,
        observed_at=observed_at or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        payload={
            "report": {
                "location": location,
                "digest": report_digest,
                "schema_version": report["schema_version"],
            },
            "identity_digests": {field: report[field] for field in digest_fields},
            "counts": {state: report[state] for state in _STATES},
            "run_ids": run_ids,
            "calibration_ids": calibration_ids,
        },
    )


def validate_canonical_evidence(
    root: str, config: dict, report: dict,
    report_location: str = "mutation-report.json",
) -> EvidenceValidationResult:
    """Validate a retained mutation report through its canonical wrapper contract."""
    recovery = "fettle mutation run --changed"

    def failure(validity: Validity) -> EvidenceValidationResult:
        return EvidenceValidationResult(validity, ResultState.UNKNOWN, recovery)

    if report.get("status") != "completed":
        return failure(Validity.INCOMPLETE)
    try:
        report_digest = "sha256:" + _canonical_digest(report)
        artifact = build_mutation_report_artifact(
            report,
            report_location,
            run_ids=report.get("run_ids") or [report_digest],
            calibration_ids=(
                [report["calibration_id"]] if report.get("calibration_id") else []
            ),
        )
        files = report["files_tested"]
        tests = report["tests_run"]
        ranges = report["line_ranges"]
        if (
            report.get("engine_version") != MUTMUT_VERSION
            or report.get("test_runner") != _TEST_RUNNER
            or not files or files != sorted(set(files))
            or not tests or tests != sorted(set(tests))
            or not ranges
            or report.get("selection") not in {"all", "changed"}
        ):
            return failure(Validity.MALFORMED)
        source_scope = {
            file: hashlib.sha256((Path(root) / file).read_bytes()).hexdigest()
            for file in files
        }
        policy = {
            key: config.get(key) for key in (
                "mode", "score_target", "minimum_scored_mutants",
                "max_new_actionable_survivors", "max_untested",
                "max_mutant_timeouts", "max_suspicious_mutants",
            )
        }
        if report["policy_digest"] != _canonical_digest(policy):
            return failure(Validity.WRONG_POLICY)
        if report["source_scope_digest"] != _canonical_digest(source_scope):
            return failure(Validity.WRONG_SOURCE)
        if report["revision"] != _revision(root):
            return failure(Validity.WRONG_SOURCE)
        mapping = _mapped_tests(root, files, config.get("test_mappings", {}))
        if report["test_mapping_digest"] != _canonical_digest(mapping):
            return failure(Validity.WRONG_SCOPE)
        if report["line_range_digest"] != _canonical_digest(ranges):
            return failure(Validity.TAMPERED)
        score = compute_score(*(report[state] for state in _STATES[:5]))
        if score is None or report.get("score") != round(score, 1):
            return failure(Validity.TAMPERED)
        if report["passed"] is not evaluate_policy(report, config)["passed"]:
            return failure(Validity.TAMPERED)
        context = EvidenceValidationContext(
            kind="fettle.mutation.report",
            source_snapshot_digest=artifact.source["snapshot_digest"],
            source_revision=report["revision"],
            policy_digest=artifact.policy_digest,
            scope_digest=artifact.scope_digest,
            producer_id="fettle.mutation",
            producer_versions=frozenset({__version__}),
            producer_implementation_digest=artifact.producer["implementation_digest"],
            recovery_action=recovery,
        )
        return validate_artifact(artifact, context)
    except (KeyError, OSError, TypeError, ValueError):
        return failure(Validity.MALFORMED)


def _rerun_mutant(root: str, record: dict, current_ids: dict[str, list[str]], timeout: int) -> dict:
    engine_id, state = record.get("engine_id"), record.get("state")
    occurrences = sum(ids.count(engine_id) for ids in current_ids.values()) if isinstance(engine_id, str) else 0
    if not isinstance(engine_id, str) or not re.fullmatch(r"\d+", engine_id) or engine_id not in current_ids.get(state, []) or occurrences != 1:
        return _error("unknown", "Selected mutant engine ID is missing, stale, or ambiguous")
    try:
        result = _run(["mutmut", "run", engine_id], root, timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _error("tool_error", f"Cannot rerun selected mutant: {exc}")
    if result.returncode < 0 or result.returncode & 1 or result.returncode & ~15:
        return _error("unknown", "Selected mutant rerun outcome changed", rerun_exit_code=result.returncode)
    rerun_ids, error = _collect_results(root, MUTMUT_VERSION, result.returncode)
    if error:
        return error
    assert rerun_ids is not None
    observed = [outcome for outcome in _STATES if engine_id in rerun_ids[outcome]]
    if observed != [state]:
        return _error("unknown", "Selected mutant rerun outcome changed", expected_state=state, observed_states=observed)
    return {"status": "completed", "passed": False, "state": state, "engine_id": engine_id}


def _collect_results(root: str, engine_version: str, run_exit_code: int) -> tuple[dict[str, list[str]] | None, dict | None]:
    try:
        results = _run(["mutmut", "results"], root, 30)
        if results.returncode:
            return None, _error(
                "tool_error", "mutmut results failed", engine_version=engine_version,
                run_exit_code=run_exit_code, results_exit_code=results.returncode,
                stderr=_bounded(results.stderr or results.stdout),
            )
        ids: dict[str, list[str]] = {}
        for state in _STATES:
            result_ids = _run(["mutmut", "result-ids", state], root, 30)
            if result_ids.returncode:
                return None, _error(
                    "tool_error", f"mutmut result-ids {state} failed",
                    engine_version=engine_version, result_ids_exit_code=result_ids.returncode,
                    stderr=_bounded(result_ids.stderr or result_ids.stdout),
                )
            ids[state] = _parse_result_ids(result_ids.stdout)
    except ValueError as exc:
        return None, _error("unknown", str(exc), engine_version=engine_version, run_exit_code=run_exit_code)
    except subprocess.TimeoutExpired:
        return None, _error("tool_error", "mutmut result collection timed out", engine_version=engine_version)
    except OSError as exc:
        return None, _error("tool_error", f"Cannot read mutmut results: {exc}", engine_version=engine_version)
    all_ids = [item for state_ids in ids.values() for item in state_ids]
    if len(all_ids) != len(set(all_ids)):
        return None, _error("unknown", "mutmut reported overlapping outcome IDs", engine_version=engine_version)
    return ids, None


def _collect_range_results(root: str, line_ranges: list[dict], engine_version: str, run_exit_code: int) -> tuple[dict[str, list[str]] | None, dict | None]:
    cache = Path(root) / ".mutmut-cache"
    try:
        connection = sqlite3.connect(f"file:{cache.resolve()}?mode=ro", uri=True)
        rows = connection.execute(
            "SELECT Mutant.id, SourceFile.filename, Line.line_number, Mutant.status "
            "FROM Mutant JOIN Line ON Mutant.line = Line.id "
            "JOIN SourceFile ON Line.sourcefile = SourceFile.id"
        ).fetchall()
        connection.close()
    except sqlite3.Error as exc:
        return None, _error(
            "tool_error", f"Cannot read mutmut range results: {exc}",
            engine_version=engine_version, run_exit_code=run_exit_code,
        )
    allowed = {(item["file"], line) for item in line_ranges for line in range(item["start"], item["end"] + 1)}
    ids = {state: [] for state in _STATES}
    for mutant_id, filename, line, status in rows:
        if (filename, line + 1) not in allowed:
            continue
        state = _CACHE_STATES.get(status)
        if state is None:
            return None, _error("unknown", f"mutmut reported unknown status {status}", engine_version=engine_version)
        ids[state].append(str(mutant_id))
    return ids, None


def _reset_generated_mutants(root: str, records: list[dict]) -> dict | None:
    """Make the exact canonicalized corpus executable after the no-op preflight."""
    locators = [(record.get("engine_id"), record.get("file")) for record in records]
    if (
        len(locators) != len(set(locators))
        or any(not isinstance(engine_id, str) or not re.fullmatch(r"\d+", engine_id)
               or not isinstance(file, str) or not file for engine_id, file in locators)
    ):
        return _error("tool_error", "Mutation preflight cache locators are incomplete or duplicated")
    cache = Path(root) / ".mutmut-cache"
    try:
        connection = sqlite3.connect(cache)
        with connection:
            for engine_id, file in locators:
                row = connection.execute(
                    "SELECT SourceFile.filename FROM Mutant "
                    "JOIN Line ON Mutant.line = Line.id "
                    "JOIN SourceFile ON Line.sourcefile = SourceFile.id "
                    "WHERE Mutant.id = ?",
                    (int(engine_id),),
                ).fetchone()
                if row != (file,):
                    raise ValueError("generated mutant locator does not match native cache")
            connection.executemany(
                "UPDATE Mutant SET status = 'untested' WHERE id = ?",
                [(int(engine_id),) for engine_id, _ in locators],
            )
            connection.execute(
                "DELETE FROM MiscData WHERE key IN ('baseline_time_elapsed', 'hash_of_tests')"
            )
            statuses = dict(connection.execute("SELECT id, status FROM Mutant").fetchall())
            if any(statuses.get(int(engine_id)) != "untested" for engine_id, _ in locators):
                raise ValueError("generated mutant reset is incomplete")
        connection.close()
    except (sqlite3.Error, ValueError) as exc:
        return _error("tool_error", f"Cannot reset mutation preflight cache: {exc}")
    return None


def _preflight_mutmut(
    root: str,
    files: list[str],
    tests: list[str],
    test_mapping: dict[str, list[str]],
    timeout: int,
    line_ranges: list[dict] | None = None,
) -> dict:
    """Generate and canonicalize mutmut's complete detail corpus without project tests."""
    if not files or not tests:
        return _error("unknown", "Mutation preflight requires source files and targeted tests")
    try:
        version = _run(["mutmut", "version"], root, 30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _error("tool_error", f"Cannot check mutmut version: {exc}")
    match = re.fullmatch(r"\s*mutmut version (\d+\.\d+\.\d+)\s*", version.stdout)
    actual = match.group(1) if match else "unrecognized"
    if version.returncode or actual != MUTMUT_VERSION:
        return _error(
            "tool_error",
            f"Unsupported mutmut version {actual}; install mutmut=={MUTMUT_VERSION}",
            engine_version=actual,
            version_exit_code=version.returncode,
            stderr=_bounded(version.stderr),
        )
    patch_path: str | None = None
    try:
        argv = [
            "mutmut", "run", "--paths-to-mutate=" + ",".join(files),
            "--runner", "python -c pass", "--no-progress", "--simple-output",
        ]
        if line_ranges:
            with tempfile.NamedTemporaryFile("w", suffix=".patch", dir=root, delete=False) as patch:
                patch.write(_patch_for_ranges(root, line_ranges))
                patch_path = patch.name
            argv.extend(["--use-patch-file", patch_path])
        run = _run(argv, root, timeout)
    except subprocess.TimeoutExpired:
        return _error(
            "tool_error", f"Mutation preflight timed out after {timeout}s",
            engine_version=actual, deadline_exhausted=True,
        )
    except OSError as exc:
        return _error("tool_error", f"Cannot execute mutmut preflight: {exc}", engine_version=actual)
    finally:
        if patch_path:
            Path(patch_path).unlink(missing_ok=True)
    if run.returncode < 0 or run.returncode & 1 or run.returncode & ~15:
        return _error(
            "tool_error", "mutmut preflight generation failed", engine_version=actual,
            run_exit_code=run.returncode, stderr=_bounded(run.stderr or run.stdout),
        )
    ids, error = (
        _collect_range_results(root, line_ranges, actual, run.returncode)
        if line_ranges else _collect_results(root, actual, run.returncode)
    )
    if error:
        return error
    assert ids is not None
    generated = sum(len(state_ids) for state_ids in ids.values())
    if generated == 0:
        if line_ranges:
            return {
                "status": "completed", "passed": True, "engine_version": actual,
                "generated": 0, "canonicalized": 0, "collisions": 0,
                "files": sorted(files), "fingerprints": [], "corpus": [], "line_ranges": line_ranges,
            }
        return _error("unknown", "Mutation preflight generated no mutants", engine_version=actual)
    records, error = _collect_mutant_records(root, ids, test_mapping, files)
    if error:
        return {**error, "engine_version": actual, "generated": generated}
    assert records is not None
    generated = sum(len(state_ids) for state_ids in ids.values())
    fingerprints = [record["fingerprint"] for record in records]
    if len(records) != generated or len(fingerprints) != len(set(fingerprints)):
        return _error(
            "unknown", "Mutation preflight corpus is incomplete or contains collisions",
            engine_version=actual, generated=generated, canonicalized=len(records),
        )
    reset_error = _reset_generated_mutants(root, records)
    if reset_error:
        return {**reset_error, "engine_version": actual, "generated": generated}
    return {
        "status": "completed",
        "passed": True,
        "engine_version": actual,
        "generated": generated,
        "canonicalized": len(records),
        "collisions": 0,
        "files": sorted(files),
        "fingerprints": sorted(fingerprints),
        "corpus": sorted(records, key=lambda record: record["fingerprint"]),
        **({"line_ranges": line_ranges} if line_ranges else {}),
    }


def _preflight_shard_modules(
    root: str,
    mapping: dict[str, list[str]],
    line_ranges: list[dict],
    timeout: int,
) -> dict:
    """Generate each module separately so numeric locators remain executable."""
    started = time.monotonic()
    reports = []
    for file in sorted(mapping):
        remaining = timeout - int(time.monotonic() - started)
        if remaining < 1:
            return _error("tool_error", f"Mutation preflight timed out after {timeout}s")
        try:
            (Path(root) / ".mutmut-cache").unlink(missing_ok=True)
        except OSError as exc:
            return _error("tool_error", f"Cannot isolate mutation preflight cache: {exc}")
        ranges = [item for item in line_ranges if item["file"] == file]
        report = _preflight_mutmut(
            root, [file], mapping[file], {file: mapping[file]}, remaining, ranges,
        )
        if report["status"] != "completed":
            return report
        reports.append(report)
    corpus = [record for report in reports for record in report["corpus"]]
    fingerprints = [record["fingerprint"] for record in corpus]
    if len(fingerprints) != len(set(fingerprints)):
        return _error("unknown", "Mutation preflight corpus contains collisions")
    generated = sum(report["generated"] for report in reports)
    return {
        "status": "completed", "passed": True, "engine_version": MUTMUT_VERSION,
        "generated": generated, "canonicalized": len(corpus), "collisions": 0,
        "files": sorted(mapping), "fingerprints": sorted(fingerprints),
        "corpus": sorted(corpus, key=lambda record: record["fingerprint"]),
        "line_ranges": line_ranges,
    }


def _run_mutmut(
    root: str,
    files: list[str],
    tests: list[str],
    timeout: int,
    line_ranges: list[dict] | None = None,
    test_mapping: dict[str, list[str]] | None = None,
) -> dict:
    """Run mutmut 2.5.1 and reconstruct each outcome from verified ID output."""
    if not tests:
        return _error("unknown", "Mutation execution requires at least one targeted test")
    try:
        version = _run(["mutmut", "version"], root, 30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _error("tool_error", f"Cannot check mutmut version: {exc}")
    match = re.fullmatch(r"\s*mutmut version (\d+\.\d+\.\d+)\s*", version.stdout)
    actual = match.group(1) if match else "unrecognized"
    if version.returncode or actual != MUTMUT_VERSION:
        return _error(
            "tool_error",
            f"Unsupported mutmut version {actual}; install mutmut=={MUTMUT_VERSION}",
            engine_version=actual,
            version_exit_code=version.returncode,
            stderr=_bounded(version.stderr),
        )

    started = time.monotonic()
    patch_path: str | None = None
    try:
        if line_ranges:
            with tempfile.NamedTemporaryFile("w", suffix=".patch", dir=root, delete=False) as patch:
                patch.write(_patch_for_ranges(root, line_ranges))
                patch_path = patch.name
        argv = [
            "mutmut", "run", "--paths-to-mutate=" + ",".join(files),
            "--runner", "python -m pytest -x --assert=plain " + shlex.join(tests),
            "--no-progress", "--simple-output",
        ]
        if patch_path:
            argv.extend(["--use-patch-file", patch_path])
        run = _run(argv, root, timeout)
    except subprocess.TimeoutExpired:
        return _error("tool_error", f"Mutation run timed out after {timeout}s", engine_version=actual)
    except OSError as exc:
        return _error("tool_error", f"Cannot execute mutmut: {exc}", engine_version=actual)
    finally:
        if patch_path:
            Path(patch_path).unlink(missing_ok=True)

    # mutmut 2.x uses bits 2/4/8 for survivor/timeout/suspicious outcomes.
    if run.returncode < 0 or run.returncode & 1 or run.returncode & ~15:
        return _error(
            "tool_error",
            "mutmut run failed",
            engine_version=actual,
            run_exit_code=run.returncode,
            stderr=_bounded(run.stderr or run.stdout),
        )
    ids, error = (
        _collect_range_results(root, line_ranges, actual, run.returncode)
        if line_ranges else _collect_results(root, actual, run.returncode)
    )
    if error:
        return error
    assert ids is not None
    records, error = _collect_mutant_records(root, ids, test_mapping or tests, files)
    if error:
        return {**error, "engine_version": actual, "run_exit_code": run.returncode}
    assert records is not None

    non_killed = [record for record in records if record["state"] != "killed"]
    return {
        "status": "completed",
        "engine_version": actual,
        "test_runner": _TEST_RUNNER,
        "tests_run": tests,
        "line_ranges": line_ranges or [],
        "run_exit_code": run.returncode,
        "results_exit_code": 0,
        **{state: len(ids[state]) for state in _STATES},
        "non_killed": non_killed,
        "survivor_preview": [record for record in non_killed if record["state"] == "survived"][:20],
        "survivors": [record["fingerprint"] for record in non_killed if record["state"] == "survived"],
        "stderr": _bounded(run.stderr),
        "duration_ms": round((time.monotonic() - started) * 1000),
    }


def _run_shard_modules(root: str, mapping: dict[str, list[str]], line_ranges: list[dict], timeout: int) -> dict:
    """Run each module with only its mapped tests, within one shard deadline."""
    started = time.monotonic()
    results: list[dict] = []
    module_runs: list[dict] = []
    for file in sorted(mapping):
        remaining = timeout - int(time.monotonic() - started)
        if remaining < 1:
            return _error(
                "tool_error", f"Mutation shard timed out after {timeout}s",
                duration_ms=round((time.monotonic() - started) * 1000), module_runs=module_runs,
            )
        try:
            (Path(root) / ".mutmut-cache").unlink(missing_ok=True)
        except OSError as exc:
            return _error(
                "tool_error", f"Cannot isolate mutation module cache: {exc}",
                duration_ms=round((time.monotonic() - started) * 1000), module_runs=module_runs,
            )
        ranges = [item for item in line_ranges if item["file"] == file]
        module_started = time.monotonic()
        result = _run_mutmut(root, [file], mapping[file], remaining, ranges, {file: mapping[file]})
        module_run = {
            "file": file,
            "line_ranges": ranges,
            "tests_run": mapping[file],
            "timeout_s": remaining,
            "duration_ms": round((time.monotonic() - module_started) * 1000),
            "status": result["status"],
        }
        if result["status"] == "completed":
            module_run["mutants"] = sum(result[state] for state in _STATES)
        elif result.get("message"):
            module_run["message"] = result["message"]
        module_runs.append(module_run)
        if result["status"] != "completed":
            return {
                **result,
                "duration_ms": round((time.monotonic() - started) * 1000),
                "module_runs": module_runs,
            }
        results.append(result)
    counts = {state: sum(result[state] for result in results) for state in _STATES}
    records = [item for result in results for item in result.get("non_killed", [])]
    for engine_id, record in enumerate(records, start=1):
        record["engine_id"] = str(engine_id)
    return {
        "status": "completed",
        "engine_version": MUTMUT_VERSION,
        "test_runner": _TEST_RUNNER,
        "tests_run": sorted({test for tests in mapping.values() for test in tests}),
        "line_ranges": line_ranges,
        "run_exit_code": 0,
        "results_exit_code": 0,
        **counts,
        "non_killed": records,
        "survivor_preview": [item for result in results for item in result.get("survivor_preview", [])][:20],
        "survivors": [item for result in results for item in result.get("survivors", [])],
        "stderr": "\n".join(result.get("stderr", "") for result in results if result.get("stderr")),
        "duration_ms": round((time.monotonic() - started) * 1000),
        "module_runs": module_runs,
    }


def compute_score(killed: int, survived: int, timeout: int, suspicious: int, untested: int) -> float | None:
    del timeout, suspicious, untested
    total = killed + survived
    return None if total == 0 else killed / total * 100


def evaluate_policy(report: dict, cfg: dict) -> dict:
    """Evaluate raw mutation outcomes without converting evidence debt into test failures."""
    mode = cfg.get("mode", "advisory")
    score = compute_score(*(report[state] for state in _STATES[:5]))
    violations: list[str] = []
    debt: list[str] = []
    skipped = report.get("skipped", 0)
    required_incomplete = False
    if not isinstance(skipped, int) or isinstance(skipped, bool) or skipped < 0:
        required_incomplete = True
        violations.append("required skipped outcome count is malformed")
    elif skipped:
        required_incomplete = True
        violations.append(f"required skipped outcomes are incomplete: {skipped} observed")
    if required_incomplete:
        score = None
    checks = (
        ("untested", "max_untested", 0, "untested"),
        ("timeout", "max_mutant_timeouts", None, "timeout"),
        ("suspicious", "max_suspicious_mutants", None, "suspicious"),
    )
    for state, key, default, label in checks:
        budget = cfg.get(key, default)
        count = report[state]
        if budget is None:
            if count:
                debt.append(f"{label} outcome budget is uncalibrated ({count} observed)")
        elif count > budget:
            violations.append(f"{label} budget exceeded: {count} > {budget}")
    target = float(cfg.get("score_target", 70))
    decided = report["killed"] + report["survived"]
    minimum = int(cfg.get("minimum_scored_mutants", 0))
    score_eligible = not required_incomplete and decided >= minimum
    if score is None:
        violations.append("no decided mutants were reported")
    elif not score_eligible:
        debt.append(f"mutation score decision suppressed below minimum: {decided} < {minimum}")
    elif score < target:
        violations.append(f"mutation score below target: {score:.1f} < {target:.1f}")
    reasons = [*violations, *debt]
    return {
        "mode": mode,
        "score": None if score is None else round(score, 1),
        "score_eligible": score_eligible,
        "eligible": not violations and not debt,
        "passed": not required_incomplete and (mode != "enforce" or not violations),
        "reasons": reasons,
    }


def select_shard_attempts(reports: list[dict], shard_count: int) -> list[dict]:
    """Select one completed report per shard while rejecting conflicting retries."""
    return select_shard_subset_attempts(reports, shard_count, list(range(shard_count)))


def select_bounded_shard_attempts(
    reports: list[dict],
    shard_count: int,
    *,
    run_id: str | None = None,
    allow_successful_reuse: bool = False,
    report_sources: list[str] | None = None,
) -> tuple[list[dict], dict]:
    """Select attempt 1 or one explicit attempt-2 supersession per shard."""
    if not isinstance(shard_count, int) or isinstance(shard_count, bool) or shard_count < 1:
        raise ValueError("bounded attempt selection has invalid shard topology")
    if report_sources is not None and len(report_sources) != len(reports):
        raise ValueError("bounded attempt selection source count differs from reports")
    by_shard: dict[int, dict[str, dict]] = {index: {} for index in range(shard_count)}
    reused_by_shard: dict[int, dict] = {}
    provider_attempts: set[tuple[int, str]] = set()
    for position, report in enumerate(reports):
        index = report.get("shard_index") if isinstance(report, dict) else None
        attempt = str(report.get("run_attempt", "")) if isinstance(report, dict) else ""
        if (
            not isinstance(index, int) or isinstance(index, bool)
            or not 0 <= index < shard_count
            or report.get("shard_count") != shard_count
        ):
            raise ValueError("bounded shard attempt has invalid topology")
        if allow_successful_reuse and isinstance(report.get("reuse_provenance"), dict):
            if report.get("status") not in {"completed", "not_applicable"}:
                raise ValueError(f"shard {index} has malformed successful-run reuse")
            if index in reused_by_shard or by_shard[index]:
                raise ValueError(f"shard {index} has conflicting fresh and reused reports")
            reused_by_shard[index] = report
            continue
        if report_sources is not None:
            source = Path(report_sources[position])
            match = re.fullmatch(
                r"(?:d4-shard-report|mutation-pr-shard)-(\d+)-([12])-(\d+)",
                source.parent.name,
            ) if source.name == "mutation-report.json" else None
            if match is None:
                raise ValueError(f"shard {index} artifact lineage is malformed")
            source_run, source_attempt, source_shard = match.groups()
            if run_id is not None and source_run != str(run_id):
                raise ValueError(f"shard {index} has conflicting run lineage")
            if "run_id" in report and str(report["run_id"]) != source_run:
                raise ValueError(f"shard {index} has conflicting run lineage")
            if "run_attempt" in report and str(report["run_attempt"]) != source_attempt:
                raise ValueError(f"shard {index} has conflicting attempt lineage")
            if int(source_shard) != index:
                raise ValueError(f"shard {index} has conflicting shard lineage")
            attempt = source_attempt
            provider_attempts.add((index, attempt))
        if attempt not in {"1", "2"}:
            raise ValueError(f"shard {index} attempt {attempt or 'missing'} is outside the bounded policy")
        if attempt in by_shard[index]:
            raise ValueError(f"shard {index} has duplicate attempt {attempt}")
        if run_id is not None and report_sources is None and str(report.get("run_id", "")) != str(run_id):
            raise ValueError(f"shard {index} has conflicting run lineage")
        provider_partial = (
            (index, attempt) in provider_attempts
            and report.get("status") != "completed"
            and report.get("partial") is True
            and "fresh_execution" not in report
        )
        if (report.get("fresh_execution") is not True and not provider_partial) or "reuse_provenance" in report:
            raise ValueError(f"shard {index} attempt {attempt} is not a fresh execution")
        by_shard[index][attempt] = report

    selected = []
    selections = []
    compatibility_fields = (
        "revision", "calibration_id", "manifest_digest", "preflight_digest",
        "preflight_corpus_digest", "corpus_digest", "container_digest",
    )
    for index in range(shard_count):
        attempts = by_shard[index]
        reused = reused_by_shard.get(index)
        if reused is not None:
            if attempts:
                raise ValueError(f"shard {index} has conflicting fresh and reused reports")
            selected.append(reused)
            selections.append({
                "shard_index": index,
                "selected_attempt": None,
                "selected_digest": _canonical_digest(reused),
                "superseded_attempt": None,
                "superseded_digest": None,
                "reason": "validated_successful_run_reuse",
            })
            continue
        first = attempts.get("1")
        second = attempts.get("2")
        if first is None:
            if second is not None:
                if (index, "2") not in provider_attempts:
                    raise ValueError(f"shard {index} attempt 2 has no attempt 1 to supersede")
                chosen = second
                superseded = None
                reason = "provider_retained_attempt_2"
            else:
                raise ValueError(f"shard {index} has no attempt report")
        elif second is None:
            if first.get("status") not in {"completed", "not_applicable"}:
                raise ValueError(f"shard {index} has no completed attempt")
            chosen = first
            superseded = None
            reason = "completed_attempt_1"
        else:
            if first.get("status") in {"completed", "not_applicable"} and second.get("status") in {"completed", "not_applicable"}:
                raise ValueError(f"shard {index} has two completed reports")
            if first.get("status") in {"completed", "not_applicable"} and second.get("status") not in {"completed", "not_applicable"}:
                chosen = first
                superseded = None
                reason = "completed_attempt_1_retained_over_non_completed_attempt_2"
            elif second.get("status") not in {"completed", "not_applicable"}:
                raise ValueError(f"shard {index} attempt 2 does not supersede a non-completed attempt 1")
            else:
                for field in compatibility_fields:
                    if field in first and field in second and first[field] != second[field]:
                        raise ValueError(f"shard {index} has conflicting {field.removesuffix('_digest')}")
                chosen = second
                superseded = first
                reason = "completed_attempt_2_supersedes_non_completed_attempt_1"
        selected.append(chosen)
        selections.append({
            "shard_index": index,
            "selected_attempt": str(chosen["run_attempt"]),
            "selected_digest": _canonical_digest(chosen),
            "superseded_attempt": (
                "1" if first is None and second is chosen
                else None if superseded is None
                else "1"
            ),
            "superseded_digest": None if superseded is None else _canonical_digest(superseded),
            "reason": reason,
        })
    selection_record = {
        "schema_version": "1",
        "kind": "mutation_attempt_selection",
        "status": "completed",
        "shard_count": shard_count,
        "selections": selections,
    }
    selection_record["content_digest"] = _canonical_digest(selection_record)
    return selected, selection_record


def select_shard_subset_attempts(
    reports: list[dict],
    shard_count: int,
    expected_shards: list[int],
) -> list[dict]:
    """Select one compatible completed report for every explicitly required shard."""
    if (
        not isinstance(shard_count, int) or isinstance(shard_count, bool) or shard_count < 1
        or len(expected_shards) != len(set(expected_shards))
        or any(
            not isinstance(index, int) or isinstance(index, bool)
            or not 0 <= index < shard_count
            for index in expected_shards
        )
    ):
        raise ValueError("required shard subset has invalid topology")
    expected = set(expected_shards)
    attempts: dict[int, list[dict]] = {index: [] for index in expected_shards}
    for report in reports:
        index = report.get("shard_index") if isinstance(report, dict) else None
        if (
            not isinstance(index, int) or isinstance(index, bool)
            or index not in expected or report.get("shard_count") != shard_count
        ):
            raise ValueError("shard attempt has invalid topology")
        attempts[index].append(report)
    selected = []
    for index in sorted(expected):
        completed = [
            report for report in attempts[index]
            if report.get("status") in {"completed", "not_applicable"}
        ]
        if not completed:
            raise ValueError(f"shard {index} has no completed attempt")
        canonical = {_canonical_digest(report) for report in completed}
        if len(canonical) != 1:
            raise ValueError(f"shard {index} has conflicting completed attempts")
        selected.append(completed[0])
    return selected


def prepare_shard_replay_matrix(reports: list[dict], shard_count: int) -> dict:
    """Derive a bounded retry matrix after the initial shard matrix is terminal."""
    if len(reports) > shard_count:
        raise ValueError(f"replay preparation accepts at most {shard_count} initial reports")
    by_index: dict[int, dict] = {}
    revisions = set()
    for report in reports:
        index = report.get("shard_index") if isinstance(report, dict) else None
        if (
            not isinstance(index, int) or isinstance(index, bool)
            or not 0 <= index < shard_count or index in by_index
            or report.get("shard_count") != shard_count
            or not re.fullmatch(r"[0-9a-f]{40}", str(report.get("revision", "")))
        ):
            raise ValueError(f"initial shard report {index!r} has invalid or duplicated identity")
        by_index[index] = report
        revisions.add(report["revision"])
    if len(revisions) > 1:
        raise ValueError("initial shard reports have conflicting identity")
    replay = [
        index for index in range(shard_count)
        if index not in by_index
        or by_index[index].get("status") not in {"completed", "not_applicable"}
    ]
    return {"status": "completed", "passed": True, "matrix": {"shard": replay}, "shard_count": len(replay)}


def aggregate_shards(
    root: str,
    reports: list[dict],
    paths: list[str],
    excluded: list[str],
    shard_count: int,
    threshold: float,
    test_mappings: dict[str, list[str]] | None = None,
    policy_config: dict | None = None,
    manifests: list[dict] | None = None,
    preflight: dict | None = None,
    calibration_id: str | None = None,
    advisory: bool = False,
    scope_digest: str | None = None,
) -> dict:
    """Combine only complete, equivalent shards that exactly cover full scope."""
    if shard_count < 1:
        return _error("unknown", "Aggregation requires a positive shard count")
    if len(reports) != shard_count:
        return _error("unknown", f"Aggregation requires exactly {shard_count} shard reports")
    reports = sorted(reports, key=lambda report: report.get("shard_index", -1))
    expected_indexes = list(range(shard_count))
    if [report.get("shard_index") for report in reports] != expected_indexes:
        return _error("unknown", "Shard indexes are incomplete or duplicated")
    if advisory:
        if manifests is None or preflight is not None or calibration_id is not None:
            return _error(
                "unknown",
                "Advisory aggregation requires manifests without qualification evidence",
            )
        if scope_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", scope_digest):
            return _error("unknown", "Advisory scope digest is malformed")
        if (
            not isinstance(manifests, list)
            or len(manifests) != shard_count
            or [manifest.get("shard_index") for manifest in manifests] != expected_indexes
        ):
            return _error("unknown", "Advisory manifests are incomplete or unordered")
        try:
            current_revision = _revision(root)
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            return _error("tool_error", f"Cannot verify advisory revision: {exc}")
        if any(
            manifest.get("revision") != current_revision
            or manifest.get("shard_count") != shard_count
            for manifest in manifests
        ):
            return _error("unknown", "Advisory manifest revision or topology is stale")
    qualification_inputs = (manifests, preflight, calibration_id)
    if not advisory and any(value is not None for value in qualification_inputs):
        if not all(value is not None for value in qualification_inputs):
            return _error("unknown", "Qualification source evidence is incomplete")
        if (
            not isinstance(manifests, list)
            or len(manifests) != shard_count
            or [manifest.get("shard_index") for manifest in manifests] != expected_indexes
        ):
            return _error("unknown", "Qualification manifests are incomplete or unordered")
        try:
            current_revision = _revision(root)
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            return _error("tool_error", f"Cannot verify qualification revision: {exc}")
        if (
            not isinstance(preflight, dict)
            or preflight.get("status") != "completed"
            or preflight.get("passed") is not True
            or preflight.get("shard_count") != shard_count
            or preflight.get("revision") != current_revision
        ):
            return _error("unknown", "Qualification preflight is incomplete or stale")
        preflight_corpus = preflight.get("corpus")
        if (
            not isinstance(preflight_corpus, list)
            or preflight.get("corpus_digest") != _canonical_digest(preflight_corpus)
            or preflight.get("manifest_digests") != [manifest.get("digest") for manifest in manifests]
        ):
            return _error("unknown", "Qualification preflight identity is invalid")
        if any(
            manifest.get("revision") != current_revision
            or manifest.get("shard_count") != shard_count
            for manifest in manifests
        ):
            return _error("unknown", "Qualification manifest revision or topology is stale")
        preflight_digest = _canonical_digest(preflight)
    else:
        preflight_corpus = None
        preflight_digest = None
    for index, report in enumerate(reports):
        if report.get("status") not in {"completed", "not_applicable"}:
            return _error("tool_error", f"Shard {index} is not completed")
        if report.get("schema_version") != "2" or report.get("selection") != "shard":
            return _error("unknown", f"Shard {index} has unsupported evidence")
        if not isinstance(report.get("files_tested"), list) or not report["files_tested"]:
            return _error("unknown", f"Shard {index} has no tested files")
        try:
            _validate_report_schema(report)
        except ValueError as exc:
            return _error("unknown", f"Shard {index} has invalid evidence: {exc}")
        if report.get("shard_count") != shard_count:
            return _error("unknown", f"Shard {index} has inconsistent shard count")
        if advisory:
            manifest = manifests[index]
            if (
                report.get("files_tested") != manifest.get("files")
                or report.get("line_ranges") != manifest.get("ranges")
            ):
                return _error("unknown", f"Shard {index} scope differs from its advisory manifest")
            if report.get("manifest_digest") != manifest.get("digest"):
                return _error("unknown", f"Shard {index} manifest digest differs from advisory scope")
            if scope_digest is not None and report.get("scope_digest") != scope_digest:
                return _error("unknown", f"Shard {index} scope digest differs from advisory scope")
            provenance = report.get("reuse_provenance")
            if provenance is not None:
                try:
                    current_reuse_identity = build_advisory_reuse_identity(
                        root, manifest, policy_config or {},
                    )
                except ValueError as exc:
                    return _error(
                        "unknown",
                        f"Shard {index} reuse identity cannot be verified: {exc}",
                    )
                if report.get("advisory_reuse_identity") != current_reuse_identity:
                    return _error(
                        "unknown", f"Shard {index} advisory reuse identity is stale"
                    )
                if (
                    not isinstance(provenance, dict)
                    or set(provenance) != {
                        "source_run_id", "source_run_attempt", "original_revision",
                        "original_manifest_digest", "original_report_digest",
                    }
                    or not re.fullmatch(r"[1-9][0-9]*", str(provenance.get("source_run_id", "")))
                    or not re.fullmatch(r"[1-9][0-9]*", str(provenance.get("source_run_attempt", "")))
                    or not re.fullmatch(r"[0-9a-f]{40}", str(provenance.get("original_revision", "")))
                    or not re.fullmatch(r"[0-9a-f]{64}", str(provenance.get("original_manifest_digest", "")))
                    or not re.fullmatch(r"[0-9a-f]{64}", str(provenance.get("original_report_digest", "")))
                    or provenance["original_revision"] == report.get("revision")
                ):
                    return _error("unknown", f"Shard {index} reuse provenance is malformed or stale")
                original_report = {
                    key: value for key, value in report.items() if key != "reuse_provenance"
                }
                original_report.update(
                    revision=provenance["original_revision"],
                    manifest_digest=provenance["original_manifest_digest"],
                )
                if _canonical_digest(original_report) != provenance["original_report_digest"]:
                    return _error(
                        "unknown", f"Shard {index} reuse provenance does not bind its source report"
                    )
        else:
            execution_fields = (
                "preflight_digest", "preflight_corpus_digest", "manifest_digest",
                "corpus_digest", "environment_digest",
            )
            if (
                not isinstance(report.get("calibration_id"), str)
                or not report["calibration_id"]
                or any(not re.fullmatch(r"[0-9a-f]{64}", str(report.get(field, ""))) for field in execution_fields)
            ):
                return _error("unknown", f"Shard {index} has incomplete qualification identity")
        if not advisory and manifests is not None and preflight is not None and calibration_id is not None:
            manifest = manifests[index]
            if (
                report.get("files_tested") != manifest.get("files")
                or report.get("line_ranges") != manifest.get("ranges")
            ):
                return _error("unknown", f"Shard {index} scope differs from its qualification manifest")
            shard_corpus = sorted(
                (
                    record for record in preflight_corpus
                    if isinstance(record, dict) and record.get("shard_index") == index
                ),
                key=lambda record: record.get("fingerprint", ""),
            )
            mapping = _mapped_tests(root, manifest["files"], test_mappings)
            environment = _runtime_cache_identity(root, manifest["files"], mapping, policy_config or {})
            if environment is None:
                return _error("unknown", f"Shard {index} execution environment cannot be verified")
            expected_qualification = {
                "calibration_id": calibration_id,
                "preflight_digest": preflight_digest,
                "preflight_corpus_digest": preflight["corpus_digest"],
                "manifest_digest": manifest["digest"],
                "corpus_digest": _canonical_digest(shard_corpus),
                "environment_digest": _checkpoint_environment_digest(environment),
            }
            if any(report.get(key) != value for key, value in expected_qualification.items()):
                return _error("unknown", f"Shard {index} qualification identity is stale or unrelated")
        if report.get("engine_version") != MUTMUT_VERSION or report.get("test_runner") != _TEST_RUNNER:
            return _error("unknown", f"Shard {index} has unsupported execution identity")
        if not re.fullmatch(r"[0-9a-f]{40}", str(report.get("revision", ""))):
            return _error("unknown", f"Shard {index} has an invalid revision")
        expected_tests = sorted({
            test
            for tests in _mapped_tests(root, report["files_tested"], test_mappings).values()
            for test in tests
        })
        if report.get("tests_run") != expected_tests or not expected_tests:
            return _error("unknown", f"Shard {index} has an invalid test mapping")
        counts = [report.get(state) for state in _STATES]
        if any(not isinstance(count, int) or isinstance(count, bool) or count < 0 for count in counts):
            return _error("unknown", f"Shard {index} has invalid outcomes")
        if report["status"] == "not_applicable" and sum(counts) != 0:
            return _error("unknown", f"Shard {index} is not applicable but reports mutant outcomes")
        ranges = report.get("line_ranges")
        if not isinstance(ranges, list) or not ranges:
            return _error("unknown", f"Shard {index} has no source ranges")
        duration = report.get("duration_ms")
        if not isinstance(duration, int) or isinstance(duration, bool) or duration < 0:
            return _error("unknown", f"Shard {index} has invalid duration")
    first = reports[0]
    identity = ("revision", "engine_version", "test_runner")
    if any(any(report.get(key) != first.get(key) for key in identity) for report in reports[1:]):
        return _error("unknown", "Shard execution identities differ")
    if not advisory:
        shared_identity = ("calibration_id", "preflight_digest", "preflight_corpus_digest")
        if any(any(report.get(key) != first.get(key) for key in shared_identity) for report in reports[1:]):
            return _error("unknown", "Shard qualification identities differ")

    expected = [
        path for path in _get_all_py_files(root, paths)
        if not any(path.startswith(item) for item in excluded)
    ]
    tested = sorted({path for report in reports for path in report.get("files_tested", [])})
    if tested != expected:
        return _error("unknown", "Shard file scope does not match full mutation scope")
    expected_lines = (
        {
            (item["file"], line)
            for manifest in manifests or []
            for item in manifest["ranges"]
            for line in range(item["start"], item["end"] + 1)
        }
        if advisory else
        {(file, line) for file in expected for line in range(1, len((Path(root) / file).read_text(encoding="utf-8").splitlines()) + 1)}
    )
    tested_lines: list[tuple[str, int]] = []
    for report in reports:
        for item in report["line_ranges"]:
            if not isinstance(item, dict) or set(item) != {"file", "start", "end"}:
                return _error("unknown", "Shard source ranges are malformed")
            if item["file"] not in report["files_tested"] or not isinstance(item["start"], int) or not isinstance(item["end"], int):
                return _error("unknown", "Shard source ranges are malformed")
            tested_lines.extend((item["file"], line) for line in range(item["start"], item["end"] + 1))
    if len(tested_lines) != len(set(tested_lines)) or set(tested_lines) != expected_lines:
        return _error("unknown", "Shard source ranges do not exactly cover full mutation scope")
    try:
        revision = _run(["git", "rev-parse", "HEAD"], root, 10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _error("tool_error", "Cannot verify aggregate revision: " + str(exc))
    if revision.returncode or revision.stdout.strip() != first["revision"]:
        return _error("unknown", "Shard revision does not match aggregate checkout")
    counts = {state: sum(report[state] for report in reports) for state in _STATES}
    score = compute_score(*(counts[state] for state in _STATES[:5]))
    not_applicable_ranges = [
        item for report in reports if report["status"] == "not_applicable"
        for item in report["line_ranges"]
    ]
    outcome_count = sum(counts.values())
    all_not_applicable = score is None and outcome_count == 0
    if score is None and not advisory:
        return _error("unknown", "Aggregated shards reported zero scored mutants")
    records = [{**item} for report in reports for item in report["non_killed"]]
    fingerprints = [record["fingerprint"] for record in records]
    if len(fingerprints) != len(set(fingerprints)):
        return _error("unknown", "Aggregated mutant fingerprints are duplicated or collided")
    for engine_id, record in enumerate(records, start=1):
        record["engine_id"] = str(engine_id)
        record["rerun_command"] = shlex.join(["mutmut", "run", str(engine_id)])
    survivors = [record["fingerprint"] for record in records if record["state"] == "survived"]
    mapping = _mapped_tests(root, expected, test_mappings)
    line_ranges = sorted(
        (item for report in reports for item in report["line_ranges"]),
        key=lambda item: (item["file"], item["start"]),
    )
    policy = policy_config or {"score_target": threshold}
    policy_result = evaluate_policy(counts, policy)
    if advisory:
        reused_shards = [
            report["shard_index"] for report in reports if "reuse_provenance" in report
        ]
        evidence_identity = {
            "advisory_exclude": policy.get("advisory_exclude", []),
            "policy_digest": _advisory_policy_digest(policy),
            "source_scope_digest": _canonical_digest({
                file: hashlib.sha256((Path(root) / file).read_bytes()).hexdigest()
                for file in expected
            }),
            "test_mapping_digest": _canonical_digest(mapping),
            "line_range_digest": _canonical_digest(line_ranges),
            "execution_identity_digest": _canonical_digest([
                {
                    "shard_index": report["shard_index"],
                    "manifest_digest": report["manifest_digest"],
                }
                for report in reports
            ]),
            "aggregation_mode": "advisory",
            "qualification_eligible": False,
            "reused_shards": reused_shards,
            "reuse_provenance": [
                {"shard_index": report["shard_index"], **report["reuse_provenance"]}
                for report in reports if "reuse_provenance" in report
            ],
        }
    else:
        evidence_identity = {
            "policy_digest": _canonical_digest({
                key: policy.get(key) for key in (
                    "mode", "score_target", "minimum_scored_mutants", "max_new_actionable_survivors",
                    "max_untested", "max_mutant_timeouts", "max_suspicious_mutants",
                )
            }),
            "source_scope_digest": _canonical_digest({
                file: hashlib.sha256((Path(root) / file).read_bytes()).hexdigest()
                for file in expected
            }),
            "test_mapping_digest": _canonical_digest(mapping),
            "line_range_digest": _canonical_digest(line_ranges),
            "calibration_id": first["calibration_id"],
            "preflight_digest": first["preflight_digest"],
            "corpus_digest": first["preflight_corpus_digest"],
            "execution_identity_digest": _canonical_digest([
                {
                    "shard_index": report["shard_index"],
                    "manifest_digest": report["manifest_digest"],
                    "corpus_digest": report["corpus_digest"],
                    "environment_digest": report["environment_digest"],
                }
                for report in reports
            ]),
        }
    return {
        "schema_version": "2",
        "status": "not_applicable" if all_not_applicable else "completed",
        **({"message": "No mutants in selected ranges"} if all_not_applicable else {}),
        "revision": first["revision"],
        "merge_base": None,
        "selection": "all",
        "files_tested": expected,
        "deleted_files": [],
        "engine_version": first["engine_version"],
        "test_runner": first["test_runner"],
        "tests_run": sorted({test for report in reports for test in report["tests_run"]}),
        "line_ranges": line_ranges,
        **({"not_applicable_ranges": not_applicable_ranges} if advisory else {}),
        "shard_count": shard_count,
        **evidence_identity,
        **counts,
        "non_killed": records,
        "survivor_preview": [record for record in records if record["state"] == "survived"][:20],
        "survivors": survivors,
        **policy_result,
        "threshold": threshold,
        "duration_ms": max(report["duration_ms"] for report in reports),
        "total_duration_ms": sum(report["duration_ms"] for report in reports),
    }


def _d4_offending_shards(reports: list[dict], run_id: str, run_attempt: str) -> dict[str, list]:
    """Classify report-set defects without losing the offending shard identities."""
    indexes = [report.get("shard_index") if isinstance(report, dict) else None for report in reports]
    valid_indexes = [index for index in indexes if type(index) is int and 0 <= index < _D4_SHARD_COUNT]
    duplicates = sorted({index for index in valid_indexes if valid_indexes.count(index) > 1})
    present = set(valid_indexes)
    malformed = sorted({
        index for index, report in zip(indexes, reports, strict=True)
        if type(index) is not int or not isinstance(report, dict)
        or report.get("status") != "completed"
        or report.get("partial") is True
        or report.get("checkpoint_only") is True
    }, key=lambda value: (value is None, value if type(value) is int else str(value)))
    lineage = sorted({
        index for index, report in zip(indexes, reports, strict=True)
        if isinstance(report, dict)
        and (str(report.get("run_id", "")) != str(run_id)
             or not re.fullmatch(r"[1-9][0-9]*", str(report.get("run_attempt", "")))
             or not (1 <= int(report["run_attempt"]) <= int(run_attempt)))
    }, key=lambda value: (value is None, value if type(value) is int else str(value)))
    not_fresh = sorted({
        index for index, report in zip(indexes, reports, strict=True)
        if isinstance(report, dict)
        and (report.get("fresh_execution") is not True or "reuse_provenance" in report)
    }, key=lambda value: (value is None, value if type(value) is int else str(value)))
    return {
        "missing": sorted(set(range(_D4_SHARD_COUNT)) - present),
        "duplicates": duplicates,
        "malformed": malformed,
        "lineage": lineage,
        "not_fresh": not_fresh,
    }


def aggregate_d4_shards(
    root: str,
    reports: list[dict],
    paths: list[str],
    excluded: list[str],
    threshold: float,
    *,
    run_id: str,
    run_attempt: str,
    d4_id: str,
    manifests: list[dict],
    preflight: dict,
    corpus_identity: dict,
    attempt_selection: dict | None = None,
    test_mappings: dict[str, list[str]] | None = None,
    policy_config: dict | None = None,
) -> dict:
    """Aggregate exactly one fresh D4 report per frozen shard from the current run, accepting attempt 1 or one bounded failed-job rerun."""
    if not re.fullmatch(r"[1-9][0-9]*", str(run_attempt)) or int(run_attempt) > 2:
        return _error(
            "unknown", "D4 permits at most one bounded failed-job rerun",
            offending_shards={}, reused_shards=[],
        )
    if attempt_selection is None:
        try:
            reports, attempt_selection = select_bounded_shard_attempts(
                reports, _D4_SHARD_COUNT, run_id=run_id,
            )
        except ValueError as exc:
            raw_defects = _d4_offending_shards(reports, run_id, run_attempt)
            return _error(
                "unknown", f"D4 attempt selection failed: {exc}",
                offending_shards=raw_defects, reused_shards=[],
            )
    else:
        selections = attempt_selection.get("selections", [])
        if (
            attempt_selection.get("kind") != "mutation_attempt_selection"
            or attempt_selection.get("status") != "completed"
            or attempt_selection.get("shard_count") != _D4_SHARD_COUNT
            or len(selections) != _D4_SHARD_COUNT
            or attempt_selection.get("content_digest") != _canonical_digest({
                key: value for key, value in attempt_selection.items()
                if key != "content_digest"
            })
        ):
            return _error(
                "unknown", "D4 attempt selection record is malformed",
                offending_shards={}, reused_shards=[],
            )
        selected_by_shard = {
            selection.get("shard_index"): selection for selection in selections
            if isinstance(selection, dict)
        }
        for report in reports:
            selection = selected_by_shard.get(report.get("shard_index"))
            if (
                selection is None
                or selection.get("selected_attempt") != str(report.get("run_attempt", ""))
                or selection.get("selected_digest") != _canonical_digest(report)
            ):
                return _error(
                    "unknown", "D4 selected reports do not match the attempt selection record",
                    offending_shards={}, reused_shards=[],
                )
    defects = _d4_offending_shards(reports, run_id, run_attempt)
    if len(reports) != _D4_SHARD_COUNT or any(defects.values()):
        return _error(
            "unknown", "D4 reports are incomplete, malformed, reused, or have incompatible lineage",
            offending_shards=defects, reused_shards=[],
        )
    reports = sorted(reports, key=lambda report: report["shard_index"])
    if (
        len(manifests) != _D4_SHARD_COUNT
        or [manifest.get("shard_index") for manifest in manifests] != list(range(_D4_SHARD_COUNT))
        or preflight.get("status") != "completed"
        or preflight.get("passed") is not True
        or preflight.get("shard_count") != _D4_SHARD_COUNT
        or preflight.get("manifest_digests") != [manifest.get("digest") for manifest in manifests]
    ):
        return _error("unknown", "D4 frozen preflight or manifest topology is invalid", reused_shards=[])
    if (
        corpus_identity.get("kind") != "d4_corpus_identity"
        or corpus_identity.get("digest")
        != _canonical_digest({key: value for key, value in corpus_identity.items() if key != "digest"})
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(corpus_identity.get("container_digest", "")))
    ):
        return _error("unknown", "D4 sealed corpus identity is invalid", reused_shards=[])
    preflight_digest = _canonical_digest(preflight)
    for index, (report, manifest) in enumerate(zip(reports, manifests, strict=True)):
        shard_corpus = sorted(
            (
                record for record in preflight.get("corpus", [])
                if isinstance(record, dict) and record.get("shard_index") == index
            ),
            key=lambda record: record.get("fingerprint", ""),
        )
        if (
            report.get("shard_count") != _D4_SHARD_COUNT
            or report.get("calibration_id") != d4_id
            or report.get("manifest_digest") != manifest.get("digest")
            or report.get("preflight_digest") != preflight_digest
            or report.get("preflight_corpus_digest") != preflight.get("corpus_digest")
            or report.get("corpus_digest") != _canonical_digest(shard_corpus)
            or report.get("container_digest") != corpus_identity["container_digest"]
        ):
            return _error(
                "unknown", f"D4 shard {index} is not bound to the frozen corpus and execution identity",
                offending_shards={"identity": [index]}, reused_shards=[],
            )
    aggregate = aggregate_shards(
        root, reports, paths, excluded, _D4_SHARD_COUNT, threshold,
        test_mappings=test_mappings, policy_config=policy_config,
    )
    aggregate.update({
        "aggregation_mode": "d4",
        "d4_id": d4_id,
        "run_id": str(run_id),
        "run_attempt": str(run_attempt),
        "accepted_attempts": sorted({str(report["run_attempt"]) for report in reports}, key=int),
        "attempt_selection": attempt_selection,
        "reused_shards": [],
        "fresh_execution": [
            {
                "shard_index": report["shard_index"],
                "run_id": str(report["run_id"]),
                "run_attempt": str(report["run_attempt"]),
                "job_id": str(report["job_id"]),
                "manifest_digest": report["manifest_digest"],
                "container_digest": report["container_digest"],
            }
            for report in reports
        ],
    })
    return aggregate


def build_d4_evidence_index(
    root: str,
    retained_files: list[tuple[str, Path]],
    *,
    run_id: str,
    run_attempt: str,
    dispatch_timestamp: str,
    complete_timestamp: str,
    policy_digest: str,
    corpus_identity_digest: str,
) -> dict:
    """Index retained D4 bytes; artifact IDs may be appended after provider upload."""
    entries = []
    for artifact_name, path in retained_files:
        payload = path.read_bytes()
        entries.append({
            "artifact_name": artifact_name,
            "path": path.as_posix(),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size": len(payload),
        })
    root_path = Path(root)
    index = {
        "schema_version": "1",
        "kind": "d4_evidence_index",
        "run_id": str(run_id),
        "run_attempt": str(run_attempt),
        "dispatch_timestamp": dispatch_timestamp,
        "complete_timestamp": complete_timestamp,
        "workflow_sha256": hashlib.sha256((root_path / ".github/workflows/mutation-d4.yml").read_bytes()).hexdigest(),
        "d4_workflow_sha256": hashlib.sha256((root_path / ".github/workflows/mutation-d4-shard.yml").read_bytes()).hexdigest(),
        "ledger_sha256": hashlib.sha256((root_path / ".github/mutation-observed-ledger.json").read_bytes()).hexdigest(),
        "requirements_mutation_sha256": hashlib.sha256((root_path / "requirements-mutation.txt").read_bytes()).hexdigest(),
        "pyproject_sha256": hashlib.sha256((root_path / "pyproject.toml").read_bytes()).hexdigest(),
        "policy_digest": policy_digest,
        "corpus_identity_digest": corpus_identity_digest,
        "files": sorted(entries, key=lambda entry: (entry["artifact_name"], entry["path"])),
        "provider_artifacts": [],
    }
    index["content_digest"] = _canonical_digest(index)
    return index


def append_d4_provider_artifacts(index: dict, provider_pages: list[dict]) -> dict:
    """Append provider artifact identities and re-seal an evidence index."""
    expected = index.get("content_digest")
    content = {key: value for key, value in index.items() if key != "content_digest"}
    if expected != _canonical_digest(content):
        raise ValueError("D4 evidence index content digest is invalid")
    artifacts = [item for page in provider_pages for item in page.get("artifacts", [])]
    content["provider_artifacts"] = sorted(
        ({"id": item["id"], "name": item["name"]} for item in artifacts
         if str(item.get("name", "")).startswith("d4-")),
        key=lambda item: (item["name"], item["id"]),
    )
    content["content_digest"] = _canonical_digest(content)
    return content


def evaluate_d4_admission(ledger: dict, ceiling_minutes: float) -> dict:
    """Apply nearest-rank per-shard P95 and the fixed D4 cancellation reserve."""
    try:
        if (
            ledger.get("p95_method") != "nearest_rank"
            or ledger.get("shard_count") != _D4_SHARD_COUNT
            or len(ledger.get("shards", [])) != _D4_SHARD_COUNT
        ):
            raise ValueError("ledger topology or P95 method is incompatible")
        p95_seconds = []
        for index, shard in enumerate(ledger["shards"]):
            observations = sorted(float(item["engine_seconds"]) for item in shard["observations"])
            minimum = int(ledger.get("minimum_observations", 1))
            if shard.get("shard_index") != index or len(observations) < minimum:
                raise ValueError(f"shard {index} has insufficient observations")
            rank = max(1, math.ceil(0.95 * len(observations)))
            p95_seconds.append(observations[rank - 1])
        projected = sum(p95_seconds) / 60
        required = projected + 1200
        passed = math.isfinite(float(ceiling_minutes)) and float(ceiling_minutes) >= required
        return {
            "status": "completed", "passed": passed,
            "p95_method": "nearest_rank", "projected_p95_total_minutes": projected,
            "cancellation_reserve_minutes": 1200,
            "required_ceiling_minutes": required,
            "supplied_ceiling_minutes": float(ceiling_minutes),
            "derivation": f"{projected:.6f} + 1200 = {required:.6f} runner-minutes",
        }
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return _error("unknown", f"Cannot derive D4 admission ceiling: {exc}", passed=False)


def aggregate_preflight_shards(
    root: str,
    reports: list[dict],
    paths: list[str],
    excluded: list[str],
    shard_count: int,
) -> dict:
    """Accept a preflight corpus only when bounded shards exactly cover it once."""
    if len(reports) != shard_count:
        return _error("unknown", f"Preflight aggregation requires exactly {shard_count} shard reports")
    reports = sorted(reports, key=lambda report: report.get("shard_index", -1))
    if [report.get("shard_index") for report in reports] != list(range(shard_count)):
        return _error("unknown", "Preflight shard indexes are incomplete or duplicated")
    fingerprints: list[str] = []
    corpus: list[dict] = []
    tested_lines: list[tuple[str, int]] = []
    for index, report in enumerate(reports):
        if report.get("status") != "completed" or report.get("passed") is not True:
            return _error("tool_error", f"Preflight shard {index} is not completed")
        if report.get("engine_version") != MUTMUT_VERSION or report.get("shard_count") != shard_count:
            return _error("unknown", f"Preflight shard {index} has inconsistent execution identity")
        if report.get("generated") != report.get("canonicalized"):
            return _error("unknown", f"Preflight shard {index} does not reconcile generated details")
        shard_fingerprints = report.get("fingerprints")
        shard_corpus = report.get("corpus")
        ranges = report.get("line_ranges")
        if (
            not isinstance(shard_fingerprints, list) or not isinstance(shard_corpus, list)
            or not isinstance(ranges, list) or not ranges
            or sorted(record.get("fingerprint") for record in shard_corpus if isinstance(record, dict))
            != sorted(shard_fingerprints)
            or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("manifest_digest", "")))
        ):
            return _error("unknown", f"Preflight shard {index} has incomplete evidence")
        fingerprints.extend(shard_fingerprints)
        corpus.extend({**record, "shard_index": index} for record in shard_corpus)
        for item in ranges:
            if not isinstance(item, dict) or set(item) != {"file", "start", "end"}:
                return _error("unknown", f"Preflight shard {index} has malformed ranges")
            tested_lines.extend((item["file"], line) for line in range(item["start"], item["end"] + 1))
    expected_files = [
        path for path in _get_all_py_files(root, paths)
        if not any(path.startswith(item) for item in excluded)
    ]
    expected_lines = {
        (file, line)
        for file in expected_files
        for line in range(1, len((Path(root) / file).read_text(encoding="utf-8").splitlines()) + 1)
    }
    if len(tested_lines) != len(set(tested_lines)) or set(tested_lines) != expected_lines:
        return _error("unknown", "Preflight shards do not exactly cover full mutation scope")
    if len(fingerprints) != len(set(fingerprints)):
        return _error("unknown", "Preflight shards contain duplicate or colliding fingerprints")
    generated = sum(report["generated"] for report in reports)
    return {
        "status": "completed", "passed": True, "engine_version": MUTMUT_VERSION,
        "revision": _revision(root),
        "shard_count": shard_count, "generated": generated, "canonicalized": generated,
        "collisions": 0, "files": expected_files, "fingerprints": sorted(fingerprints),
        "corpus": sorted(corpus, key=lambda record: record["fingerprint"]),
        "corpus_digest": _canonical_digest(sorted(corpus, key=lambda record: record["fingerprint"])),
        "manifest_digests": [report["manifest_digest"] for report in reports],
    }


def aggregate_capacity_validation_shards(
    root: str,
    reports: list[dict],
    paths: list[str],
    excluded: list[str],
    shard_count: int,
    *,
    candidate_sha: str | None = None,
    experiment_id: str | None = None,
) -> dict:
    """Validate isolated enumeration shards without publishing qualification input."""
    canonical = []
    authorization_ids = {
        report.get("authorization_id") for report in reports if isinstance(report, dict)
    }
    if len(authorization_ids) != 1:
        return _error("unknown", "Capacity enumeration shard authorizations conflict")
    authorization_id = next(iter(authorization_ids))
    from fettle.staged_preflight import validate_capacity_authorization
    try:
        validate_capacity_authorization(authorization_id)
    except ValueError as exc:
        return _error("unknown", str(exc))
    for report in reports:
        if not isinstance(report, dict):
            return _error("unknown", "Capacity enumeration shard is malformed")
        try:
            validate_capacity_authorization(
                report.get("authorization_id"),
                expected_authorization_id=authorization_id,
            )
        except ValueError as exc:
            return _error("unknown", str(exc))
        if (
            not isinstance(report, dict)
            or report.get("kind") != "capacity_validation_enumeration_shard"
            or report.get("status") != "enumerated"
            or report.get("passed") is not False
            or report.get("qualification_eligible") is not False
            or report.get("billing_authority") is not False
            or report.get("authoritative_predecessor") is not False
        ):
            return _error("unknown", "Capacity enumeration shard is authoritative, malformed, or incomplete")
        converted = {
            key: value for key, value in report.items()
            if key not in {
                "kind", "qualification_eligible", "billing_authority",
                "authoritative_predecessor", "authorization_id",
            }
        }
        converted["status"] = "completed"
        converted["passed"] = True
        canonical.append(converted)
    aggregate = aggregate_preflight_shards(root, canonical, paths, excluded, shard_count)
    if aggregate.get("status") != "completed" or aggregate.get("passed") is not True:
        return aggregate
    result = {
        **aggregate,
        "kind": "capacity_validation_corpus",
        "status": "enumerated",
        "passed": False,
        "qualification_eligible": False,
        "billing_authority": False,
        "authoritative_predecessor": False,
        "authorization_id": authorization_id,
    }
    if candidate_sha is not None or experiment_id is not None:
        from fettle.staged_preflight import capacity_authorization_contract
        if candidate_sha is None or experiment_id is None:
            return _error("unknown", "Capacity authorization contract identity is incomplete")
        try:
            result["authorization_contract"] = capacity_authorization_contract(
                authorization_id, candidate_sha, experiment_id,
            )
        except ValueError as exc:
            return _error("unknown", str(exc))
    return result


def evaluate_stability(reports: list[dict], run_ids: list[str] | None = None) -> dict:
    """Accept only three equivalent, successful full-run mutation reports."""
    if len(reports) != 3:
        return {"status": "unstable", "errors": ["stability requires exactly three reports"]}
    if run_ids is not None and len(run_ids) != 3:
        return {"status": "unstable", "errors": ["stability requires exactly three run IDs"]}

    for index, report in enumerate(reports, start=1):
        if report.get("status") != "completed":
            return {"status": "unstable", "errors": [f"report {index} is not completed"]}
        if report.get("schema_version") != "2":
            return {"status": "unstable", "errors": [f"report {index} has an unsupported schema"]}
        try:
            _validate_report_schema(report)
        except ValueError as exc:
            return {"status": "unstable", "errors": [f"report {index} has invalid evidence: {exc}"]}
        if report.get("selection") != "all":
            return {"status": "unstable", "errors": [f"report {index} is not a full mutation run"]}
        if not re.fullmatch(r"[0-9a-f]{40}", str(report.get("revision", ""))):
            return {"status": "unstable", "errors": [f"report {index} has an invalid revision"]}
        if report.get("engine_version") != MUTMUT_VERSION:
            return {"status": "unstable", "errors": [f"report {index} has an unsupported engine"]}
        if report.get("test_runner") != _TEST_RUNNER:
            return {"status": "unstable", "errors": [f"report {index} has an unsupported test runner"]}
        if not isinstance(report.get("files_tested"), list) or not report["files_tested"]:
            return {"status": "unstable", "errors": [f"report {index} has no tested files"]}
        tests_run = report.get("tests_run")
        if not isinstance(tests_run, list) or not tests_run or tests_run != sorted(set(tests_run)):
            return {"status": "unstable", "errors": [f"report {index} has invalid targeted tests"]}
        if not isinstance(report.get("line_ranges"), list) or not report["line_ranges"]:
            return {"status": "unstable", "errors": [f"report {index} has no source ranges"]}
        counts = [report.get(state) for state in _STATES]
        if any(not isinstance(count, int) or isinstance(count, bool) or count < 0 for count in counts):
            return {"status": "unstable", "errors": [f"report {index} has invalid outcomes"]}
        expected_score = compute_score(*(report[state] for state in _STATES[:5]))
        if expected_score is None or report.get("score") != round(expected_score, 1):
            return {"status": "unstable", "errors": [f"report {index} has an invalid score"]}
        duration = report.get("duration_ms")
        if not isinstance(duration, int) or isinstance(duration, bool) or not 0 <= duration <= _STABILITY_RUNTIME_MS:
            return {"status": "unstable", "errors": [f"report {index} exceeds the runtime bound"]}

    first = reports[0]
    if any(report["revision"] != first["revision"] for report in reports[1:]):
        return {"status": "unstable", "errors": ["report revisions differ"]}
    identity = ("engine_version", "test_runner", "files_tested", "tests_run", "line_ranges")
    if any(any(report[key] != first[key] for key in identity) for report in reports[1:]):
        return {"status": "unstable", "errors": ["report execution scopes differ"]}
    outcomes = (*_STATES, "score")
    if any(any(report[key] != first[key] for key in outcomes) for report in reports[1:]):
        return {"status": "unstable", "errors": ["report outcomes differ"]}
    canonical = sorted((record["fingerprint"], record["state"]) for record in first["non_killed"])
    if any(sorted((record["fingerprint"], record["state"]) for record in report["non_killed"]) != canonical for report in reports[1:]):
        return {"status": "unstable", "errors": ["report canonical mutant outcomes differ"]}

    return {
        "status": "stable",
        "baseline": {
            "schema_version": "2",
            "revision": first["revision"],
            "engine_version": first["engine_version"],
            "test_runner": first["test_runner"],
            "files_tested": first["files_tested"],
            "non_killed": first["non_killed"],
            **{key: first[key] for key in outcomes},
            "run_ids": run_ids or [],
            "max_duration_ms": max(report["duration_ms"] for report in reports),
        },
    }


def _rerun(root: str, paths: list[str], timeout: int, threshold: float, base: str, all_files: bool) -> str:
    argv = [
        sys.executable, "-m", "fettle.mutation_test", "--root", root,
        "--paths", ",".join(paths), "--timeout", str(timeout), "--threshold", str(threshold),
    ]
    argv.extend(["--all"] if all_files else ["--base", base])
    return shlex.join([*argv, "--json"])


def run_mutation_test(root: str, cfg: dict) -> dict:
    paths = cfg.get("paths", ["src/"])
    excluded = cfg.get("exclude", ["tests/", "migrations/"])
    timeout = int(cfg.get("timeout_s", 600))
    threshold = float(cfg.get("score_target", cfg.get("threshold", 70)))
    base = str(cfg.get("base", "origin/main"))
    all_files = bool(cfg.get("all", False))
    shard_index = cfg.get("shard_index")
    shard_count = cfg.get("shard_count")
    test_mappings = cfg.get("test_mappings", {})
    default_chunk_lines = int(cfg.get("default_chunk_lines", 60))
    chunk_lines = cfg.get("chunk_lines", {})
    manifest_path = Path(cfg["manifest"]) if cfg.get("manifest") else None
    manifest = load_partition_manifest(manifest_path) if manifest_path else None
    mutation_pr_scope = None
    if manifest is not None:
        scope_path = cfg.get("scope_record")
        if scope_path:
            try:
                scope_manifests = cfg.get("scope_manifests") or [manifest]
                mutation_pr_scope = load_mutation_pr_scope(
                    Path(scope_path), scope_manifests, root=root,
                )
            except ValueError as exc:
                return _error("unknown", f"Cannot validate Q22 mutation scope: {exc}")
        elif manifest_path.parent.joinpath("mutation-pr-scope.json").exists():
            return _error(
                "unknown", "Q22 mutation partition manifest requires a valid scope record",
            )
        if manifest["shard_count"] != cfg.get("full_shards", manifest["shard_count"]):
            return _error("unknown", "Mutation partition manifest shard count does not match configuration")
        all_files = True
        shard_index = manifest["shard_index"]
        shard_count = manifest["shard_count"]
    rerun = _rerun(root, paths, timeout, threshold, base, all_files)
    if not _has_mutmut():
        return _error(
            "tool_error",
            f"mutmut not found. Install: python -m pip install mutmut=={MUTMUT_VERSION}",
            rerun_command=rerun,
        )

    try:
        revision_result = _run(["git", "rev-parse", "HEAD"], root, 10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _error("tool_error", f"Cannot resolve tested revision: {exc}", rerun_command=rerun)
    revision = revision_result.stdout.strip()
    if revision_result.returncode or not re.fullmatch(r"[0-9a-f]{40}", revision):
        return _error("unknown", "Cannot resolve tested revision", rerun_command=rerun)
    if manifest is not None and manifest["revision"] != revision:
        return _error("unknown", "Mutation partition manifest revision is stale", rerun_command=rerun)
    if all_files:
        try:
            (Path(root) / ".mutmut-cache").unlink(missing_ok=True)
        except OSError as exc:
            return _error("tool_error", f"Cannot clear native mutation cache: {exc}", rerun_command=rerun)

    selection = (
        {"status": "completed", "merge_base": None, "files": _get_all_py_files(root, paths), "deleted": []}
        if all_files else _get_changed_py_files(root, paths, base)
    )
    if selection["status"] != "completed":
        return {**selection, "files_tested": [], "deleted_files": selection.get("deleted", []), "rerun_command": rerun}
    files = [path for path in selection["files"] if not any(path.startswith(item) for item in excluded)]
    line_ranges: list[dict] | None = None
    if shard_index is not None or shard_count is not None:
        if not all_files or not isinstance(shard_index, int) or not isinstance(shard_count, int):
            return _error("unknown", "Sharding requires --all, --shard-index, and --shard-count")
        try:
            line_ranges = manifest["ranges"] if mutation_pr_scope else _shard_ranges(
                root, files, shard_index, shard_count, default_chunk_lines, chunk_lines,
                test_mappings,
            )
            files = sorted({item["file"] for item in line_ranges})
            if manifest is not None and (manifest["files"] != files or manifest["ranges"] != line_ranges):
                return _error("unknown", "Mutation partition manifest does not match recomputed scope")
        except (OSError, ValueError) as exc:
            return _error("unknown", "Cannot choose mutation partition: " + str(exc))
    common = {
        "schema_version": "2",
        "revision": revision,
        "merge_base": selection["merge_base"],
        "selection": "shard" if shard_index is not None else ("all" if all_files else "changed"),
        "files_tested": files,
        "deleted_files": selection["deleted"],
        "rerun_command": rerun,
    }
    if shard_index is not None:
        common.update({"shard_index": shard_index, "shard_count": shard_count})
    if not files:
        return {
            "status": "not_applicable", "message": "No existing implementation files changed",
            "score": None, "passed": True, **common,
        }
    mapping = _mapped_tests(root, files, test_mappings)
    unmapped = [file for file, tests in mapping.items() if not tests]
    if unmapped:
        return _error("unknown", "No targeted tests mapped for: " + ", ".join(unmapped), **common)
    tests = sorted({test for mapped in mapping.values() for test in mapped})
    source_scope = {
        file: hashlib.sha256((Path(root) / file).read_bytes()).hexdigest()
        for file in files
    }
    evidence_identity = {
        "policy_digest": _canonical_digest({
            key: cfg.get(key) for key in (
                "mode", "score_target", "minimum_scored_mutants", "max_new_actionable_survivors",
                "max_untested", "max_mutant_timeouts", "max_suspicious_mutants",
            )
        }),
        "source_scope_digest": _canonical_digest(source_scope),
        "test_mapping_digest": _canonical_digest(mapping),
        "line_range_digest": _canonical_digest(line_ranges or [
            {"file": file, "start": 1, "end": len((Path(root) / file).read_text(encoding="utf-8").splitlines())}
            for file in files
        ]),
    }
    if manifest is not None:
        evidence_identity["manifest_digest"] = manifest["digest"]
    if mutation_pr_scope is not None:
        evidence_identity["scope_digest"] = mutation_pr_scope["digest"]
    if manifest is not None and cfg.get("advisory_execution") is True:
        try:
            evidence_identity["advisory_reuse_identity"] = build_advisory_reuse_identity(
                root, manifest, cfg,
            )
        except ValueError as exc:
            return _error("unknown", str(exc), **common)
    cache_identity = None if all_files or line_ranges else _runtime_cache_identity(root, files, mapping, cfg)
    cache_reused = bool(
        cache_identity is not None and restore_mutation_native_cache(root, cache_identity)
    )
    result = (
        _run_shard_modules(root, mapping, line_ranges, timeout)
        if line_ranges else _run_mutmut(root, files, tests, timeout, test_mapping=mapping)
    )
    if result["status"] != "completed":
        return {**result, **common}
    if cache_identity is not None:
        save_mutation_native_cache(root, cache_identity)
    result["cache_reused"] = cache_reused
    policy = evaluate_policy(result, cfg)
    if policy["score"] is None:
        outcome_count = sum(result[state] for state in _STATES)
        if line_ranges and outcome_count == 0:
            return {
                **result, **policy, **evidence_identity, "threshold": threshold,
                "status": "not_applicable", "message": "No mutants in range",
                "passed": True, **common,
            }
        if not line_ranges:
            evidence = {key: value for key, value in result.items() if key != "status"}
            return _error("unknown", "mutmut reported zero scored mutants", **evidence, **common)
    return {**result, **policy, **evidence_identity, "threshold": threshold, **common}


def run_mutation_preflight(root: str, cfg: dict) -> dict:
    paths = cfg.get("paths", ["src/"])
    excluded = cfg.get("exclude", ["tests/", "migrations/"])
    if not _has_mutmut():
        return _error(
            "tool_error",
            f"mutmut not found. Install: python -m pip install mutmut=={MUTMUT_VERSION}",
        )
    try:
        (Path(root) / ".mutmut-cache").unlink(missing_ok=True)
    except OSError as exc:
        return _error("tool_error", f"Cannot clear native mutation cache: {exc}")
    manifest = load_partition_manifest(Path(cfg["manifest"])) if cfg.get("manifest") else None
    files = [
        path for path in _get_all_py_files(root, paths)
        if not any(path.startswith(item) for item in excluded)
    ]
    line_ranges = None
    if manifest is not None:
        revision = _revision(root)
        if manifest["revision"] != revision:
            return _error("unknown", "Mutation preflight partition manifest revision is stale")
        files = manifest["files"]
        line_ranges = manifest["ranges"]
    if not files:
        return _error("unknown", "Mutation preflight found no configured implementation files")
    mapping = _mapped_tests(root, files, cfg.get("test_mappings", {}))
    unmapped = [file for file, tests in mapping.items() if not tests]
    if unmapped:
        return _error("unknown", "No targeted tests mapped for: " + ", ".join(unmapped))
    tests = sorted({test for mapped in mapping.values() for test in mapped})
    timeout = int(cfg.get("full_timeout_s", 2100))
    result = (
        _preflight_shard_modules(root, mapping, line_ranges, timeout)
        if line_ranges else _preflight_mutmut(root, files, tests, mapping, timeout)
    )
    if manifest is not None:
        result.update({
            "shard_index": manifest["shard_index"], "shard_count": manifest["shard_count"],
            "manifest_digest": manifest["digest"],
        })
    return result


def format_report(report: dict) -> str:
    lines = ["# Mutation Test Report", "", f"**Status:** {report['status']}"]
    if report.get("message"):
        lines.extend(["", report["message"]])
    if report["status"] == "completed":
        lines.extend([
            f"**Score:** {report['score']}%" + (" PASS" if report["passed"] else " FAIL"),
            f"**Engine:** mutmut {report['engine_version']}",
            *[f"**{state.title()}:** {report[state]}" for state in _STATES],
            f"**Threshold:** {report['threshold']}%",
        ])
        preview = report.get("survivor_preview", [])
        if preview:
            lines.extend([
                "", "## Surviving Mutants",
                *[f"- {item['file']}:{item['line']} {item['before']} -> {item['after']} (`{item['rerun_command']}`)" for item in preview],
            ])
    if report.get("rerun_command"):
        lines.extend(["", f"**Rerun:** `{report['rerun_command']}`"])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Fettle mutation testing")
    parser.add_argument("--root", default=".")
    parser.add_argument("--paths")
    parser.add_argument("--base")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--timeout", type=int)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--shard-index", type=int)
    parser.add_argument("--shard-count", type=int)
    parser.add_argument("--manifest", help="Digest-bound full-run partition manifest")
    parser.add_argument("--manifest-scope", metavar="DIRECTORY", help="Complete manifest set defining execution scope")
    parser.add_argument("--scope-record", metavar="PATH", help="Digest-bound Q22 selection record")
    parser.add_argument("--prepare-manifests", metavar="DIRECTORY", help="Write configured full-run manifests")
    parser.add_argument("--prepare-changed-manifests", metavar="DIRECTORY", help="Write bounded changed-scope manifests")
    parser.add_argument("--prepare-advisory-reuse", metavar="DIRECTORY", help="Select digest-compatible retained advisory shards")
    parser.add_argument("--reuse-manifest-scope", metavar="DIRECTORY", help="Current advisory manifests for reuse selection")
    parser.add_argument("--reuse-scope-record", metavar="PATH", help="Current digest-bound Q22 reuse scope")
    parser.add_argument("--reuse-output", metavar="DIRECTORY", help="Write selected retained shard reports")
    parser.add_argument("--reuse-source-run-id")
    parser.add_argument("--reuse-source-run-attempt")
    parser.add_argument("--reuse-candidates-index", metavar="PATH")
    parser.add_argument("--reuse-pull-request-number", type=int)
    parser.add_argument("--advisory-projection-ledger", metavar="PATH")
    parser.add_argument("--advisory-projection-manifests", metavar="DIRECTORY")
    parser.add_argument("--advisory-projection-matrix", metavar="PATH")
    parser.add_argument("--advisory-projection-scope-record", metavar="PATH")
    parser.add_argument("--engine-budget-seconds", type=int)
    parser.add_argument("--prepare-replay-matrix", metavar="DIRECTORY", help="Select incomplete initial shards for retry")
    parser.add_argument("--select-bounded-attempts", metavar="DIRECTORY", help="Select one bounded attempt per shard")
    parser.add_argument("--selected-reports-output", metavar="DIRECTORY")
    parser.add_argument("--attempt-selection-record", metavar="PATH")
    parser.add_argument("--allow-successful-reuse", action="store_true")
    parser.add_argument("--aggregate", metavar="DIRECTORY", help="Aggregate reports; requires --shard-count")
    parser.add_argument("--aggregate-d4", metavar="DIRECTORY", help="Aggregate exactly 256 fresh same-run D4 reports (attempt 1 or one bounded rerun)")
    parser.add_argument("--aggregate-scope", metavar="DIRECTORY", help="Digest-bound manifests defining aggregate scope")
    parser.add_argument("--aggregate-scope-record", metavar="PATH", help="Digest-bound Q22 aggregate scope record")
    parser.add_argument("--aggregate-advisory", action="store_true", help="Validate a manifest-bound advisory aggregate")
    parser.add_argument("--advisory-execution", action="store_true", help="Bind one shard for advisory-only result reuse")
    parser.add_argument("--aggregate-preflight-evidence", help="Retained preflight that binds a qualification aggregate")
    parser.add_argument("--preflight-manifest", help="Run bounded preflight from a partition manifest")
    parser.add_argument("--aggregate-preflight", metavar="DIRECTORY", help="Aggregate bounded preflight reports")
    parser.add_argument("--aggregate-capacity-enumeration", metavar="DIRECTORY", help="Aggregate isolated capacity enumeration")
    parser.add_argument("--resume-manifest", help="Run a resumable manifest-bound calibration shard")
    parser.add_argument("--d4-manifest", help="Run one fresh manifest-bound D4 shard")
    parser.add_argument("--d4-id", help="Logical D4 execution identity")
    parser.add_argument("--d4-run-id", help="Provider run ID for D4 lineage")
    parser.add_argument("--d4-run-attempt", help="Provider run attempt for D4 lineage")
    parser.add_argument("--d4-job-id", help="Provider job ID for D4 lineage")
    parser.add_argument("--d4-container-digest", default=_D4_CONTAINER_DIGEST)
    parser.add_argument("--d4-runner-image-version", default="")
    parser.add_argument("--write-d4-corpus-identity", metavar="PATH")
    parser.add_argument("--d4-admission-ledger", metavar="PATH")
    parser.add_argument("--d4-runner-minute-ceiling", type=float)
    parser.add_argument("--d4-evidence-index", metavar="PATH")
    parser.add_argument("--d4-retained-files", metavar="PATH")
    parser.add_argument("--d4-dispatch-timestamp")
    parser.add_argument("--d4-complete-timestamp")
    parser.add_argument("--d4-corpus-identity", metavar="PATH")
    parser.add_argument("--retained-preflight", help="Complete retained preflight aggregate")
    parser.add_argument("--calibration-id", help="Logical calibration identity")
    parser.add_argument("--checkpoint-output", help="Atomic resumable checkpoint output")
    parser.add_argument("--resume-checkpoints", help="Directory containing same-calibration checkpoints")
    parser.add_argument("--capacity-plan", metavar="PATH", help="Write a non-authoritative capacity-validation plan")
    parser.add_argument("--capacity-unit", type=int, help="Execute one frozen capacity-validation unit")
    parser.add_argument("--capacity-experiment-id")
    parser.add_argument("--capacity-history", help="JSON file containing frozen historical fingerprints")
    parser.add_argument("--capacity-predictions", help="JSON file containing frozen prediction seconds")
    parser.add_argument("--capacity-manifests", help="Complete manifest directory for capacity preparation")
    parser.add_argument("--capacity-result", help="Atomic capacity-validation result output")
    parser.add_argument("--capacity-checkpoint", help="Atomic capacity-validation partial checkpoint output")
    parser.add_argument("--initialize-timeout-report", metavar="PATH", help=argparse.SUPPRESS)
    parser.add_argument("--github-summary", metavar="REPORT", help=argparse.SUPPRESS)
    parser.add_argument("--artifact-name", help=argparse.SUPPRESS)
    parser.add_argument("--artifact-url", help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    from fettle.config import load_config

    mutation = load_config(args.root)["mutation"]
    if args.d4_evidence_index:
        try:
            if not args.d4_retained_files:
                raise ValueError("--d4-evidence-index requires --d4-retained-files")
            index_path = Path(args.d4_evidence_index)
            retained_path = Path(args.d4_retained_files)
            if index_path.exists():
                pages = json.loads(retained_path.read_text(encoding="utf-8"))
                if not isinstance(pages, list):
                    raise ValueError("provider artifacts must be a JSON page list")
                report = append_d4_provider_artifacts(
                    json.loads(index_path.read_text(encoding="utf-8")), pages,
                )
            else:
                if not all((args.d4_run_id, args.d4_run_attempt, args.d4_dispatch_timestamp,
                            args.d4_complete_timestamp, args.d4_corpus_identity)):
                    raise ValueError(
                        "new D4 evidence index requires run lineage, timestamps, and corpus identity"
                    )
                corpus = json.loads(Path(args.d4_corpus_identity).read_text(encoding="utf-8"))
                aggregate_paths = list(retained_path.rglob("d4-mutation-report.json"))
                if len(aggregate_paths) != 1:
                    raise ValueError("retained D4 evidence requires exactly one aggregate report")
                aggregate = json.loads(aggregate_paths[0].read_text(encoding="utf-8"))
                retained_files = []
                for path in sorted(item for item in retained_path.rglob("*") if item.is_file()):
                    relative = path.relative_to(retained_path)
                    category = relative.parts[0]
                    if category == "shards":
                        artifact_name = relative.parts[1]
                    elif category == "gate":
                        artifact_name = f"d4-gate-report-{args.d4_run_id}-{args.d4_run_attempt}"
                    elif category == "corpus":
                        artifact_name = f"d4-current-corpus-{args.d4_run_id}"
                    elif category == "aggregate":
                        artifact_name = f"d4-aggregate-{args.d4_run_id}-{args.d4_run_attempt}"
                    elif category == "admission":
                        artifact_name = f"d4-admission-{args.d4_run_id}-{args.d4_run_attempt}"
                    else:
                        artifact_name = f"d4-{category}-{args.d4_run_id}-{args.d4_run_attempt}"
                    retained_files.append((artifact_name, path))
                report = build_d4_evidence_index(
                    args.root, retained_files, run_id=args.d4_run_id,
                    run_attempt=args.d4_run_attempt,
                    dispatch_timestamp=args.d4_dispatch_timestamp,
                    complete_timestamp=args.d4_complete_timestamp,
                    policy_digest=aggregate.get("policy_digest", ""),
                    corpus_identity_digest=corpus["digest"],
                )
            _write_json_atomic(index_path, report)
        except (KeyError, OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            print(f"Cannot build D4 evidence index: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(report, indent=2) if args.json else str(index_path))
        return 0
    if args.d4_admission_ledger:
        try:
            if args.d4_runner_minute_ceiling is None:
                raise ValueError("D4 admission requires --d4-runner-minute-ceiling")
            ledger = json.loads(Path(args.d4_admission_ledger).read_text(encoding="utf-8"))
            report = evaluate_d4_admission(ledger, args.d4_runner_minute_ceiling)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot evaluate D4 admission: {exc}", passed=False)
        print(json.dumps(report, indent=2))
        return 0 if report.get("passed") is True else 2
    if args.initialize_timeout_report:
        manifest = load_partition_manifest(Path(args.manifest)) if args.manifest else None
        write_timeout_evidence(Path(args.initialize_timeout_report), args.timeout or 720, manifest)
        return 0
    if args.github_summary:
        try:
            report = json.loads(Path(args.github_summary).read_text(encoding="utf-8"))
            if not isinstance(report, dict):
                raise ValueError("mutation summary report must be a JSON object")
            summary = format_github_summary(
                report, args.artifact_name or "mutation-evidence", args.artifact_url or "#",
            )
            Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(summary, encoding="utf-8")
        except (KeyError, OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            print(f"Cannot write mutation summary: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.prepare_replay_matrix:
        try:
            if args.shard_count is None or args.shard_count < 1:
                raise ValueError("--prepare-replay-matrix requires a positive --shard-count")
            report_paths = sorted(Path(args.prepare_replay_matrix).rglob("mutation-report.json"))
            reports = [json.loads(path.read_text(encoding="utf-8")) for path in report_paths]
            report = prepare_shard_replay_matrix(reports, args.shard_count)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot prepare mutation replay: {exc}")
        print(json.dumps(report, indent=2) if args.json else format_report(report))
        return 0 if report["status"] == "completed" else 2
    if args.select_bounded_attempts:
        try:
            if args.shard_count is None or args.shard_count < 1:
                raise ValueError("--select-bounded-attempts requires a positive --shard-count")
            if not args.selected_reports_output or not args.attempt_selection_record:
                raise ValueError(
                    "--select-bounded-attempts requires selected output and a selection record"
                )
            raw_root = Path(args.select_bounded_attempts)
            report_paths = sorted(raw_root.rglob("mutation-report.json"))
            reports = [json.loads(path.read_text(encoding="utf-8")) for path in report_paths]
            selected, report = select_bounded_shard_attempts(
                reports, args.shard_count, run_id=args.d4_run_id,
                allow_successful_reuse=args.allow_successful_reuse,
                report_sources=[str(path) for path in report_paths],
            )
            output_root = Path(args.selected_reports_output)
            for selected_report in selected:
                destination = output_root / str(selected_report["shard_index"])
                destination.mkdir(parents=True, exist_ok=False)
                _write_json_atomic(destination / "mutation-report.json", selected_report)
            _write_json_atomic(Path(args.attempt_selection_record), report)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot select bounded shard attempts: {exc}")
            if args.attempt_selection_record:
                try:
                    _write_json_atomic(Path(args.attempt_selection_record), report)
                except OSError:
                    pass
        print(json.dumps(report, indent=2) if args.json else format_report(report))
        return 0 if report.get("status") == "completed" else 2
    if args.advisory_projection_ledger:
        try:
            if not args.advisory_projection_manifests or not args.advisory_projection_matrix:
                raise ValueError(
                    "--advisory-projection-ledger requires manifests and a dispatch matrix"
                )
            manifests = [
                load_partition_manifest(path)
                for path in sorted(
                    Path(args.advisory_projection_manifests).glob("partition-*.json"),
                    key=lambda path: int(path.stem.split("-")[1]),
                )
            ]
            selection = json.loads(
                Path(args.advisory_projection_matrix).read_text(encoding="utf-8")
            )
            if not args.advisory_projection_scope_record:
                raise ValueError("advisory projection requires a Q22 scope record")
            mutation_pr_scope = load_mutation_pr_scope(
                Path(args.advisory_projection_scope_record), manifests, root=args.root,
            )
            if mutation_pr_scope["head"] != _revision(args.root):
                raise ValueError("Q22 advisory projection scope head is stale")
            if (
                not isinstance(selection, dict)
                or selection.get("scope_digest") != mutation_pr_scope["digest"]
            ):
                raise ValueError("advisory projection scope digest differs from dispatch scope")
            ledger = json.loads(
                Path(args.advisory_projection_ledger).read_text(encoding="utf-8")
            )
            report = evaluate_advisory_projection(
                manifests,
                selection.get("matrix") if isinstance(selection, dict) else None,
                ledger,
                engine_budget_seconds=args.engine_budget_seconds or 0,
                scope_digest=mutation_pr_scope["digest"],
                partition_strategy=mutation_pr_scope["partition_strategy"],
            )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot evaluate advisory projection: {exc}")
        print(json.dumps(report, indent=2) if args.json else format_report(report))
        return 0 if report.get("passed") is True else 2
    if args.prepare_advisory_reuse:
        try:
            if not args.reuse_manifest_scope or not args.reuse_output or not args.reuse_scope_record:
                raise ValueError(
                    "--prepare-advisory-reuse requires --reuse-manifest-scope, "
                    "--reuse-scope-record, and --reuse-output"
                )
            manifests = [
                load_partition_manifest(path)
                for path in sorted(
                    Path(args.reuse_manifest_scope).glob("partition-*.json"),
                    key=lambda path: int(path.stem.split("-")[1]),
                )
            ]
            mutation_pr_scope = load_mutation_pr_scope(
                Path(args.reuse_scope_record), manifests, root=args.root,
            )
            if mutation_pr_scope["head"] != _revision(args.root):
                raise ValueError("Q22 advisory reuse scope head is stale")
            if args.reuse_candidates_index:
                index = json.loads(Path(args.reuse_candidates_index).read_text(encoding="utf-8"))
                candidates = []
                for item in index.get("candidates", []):
                    candidate_root = Path(args.prepare_advisory_reuse) / str(item["run_id"])
                    identities = list(candidate_root.rglob("mutation-pr-identity.json"))
                    if len(identities) != 1:
                        continue
                    selected_paths = sorted(
                        path for path in candidate_root.rglob("mutation-report.json")
                        if "mutation-pr-reports" in path.parts
                    )
                    raw_paths = sorted(
                        path for path in candidate_root.rglob("mutation-report.json")
                        if "mutation-pr-raw-reports" in path.parts
                    )
                    identity = json.loads(identities[0].read_text(encoding="utf-8"))
                    selected_complete = (
                        isinstance(identity.get("shard_count"), int)
                        and len(selected_paths) == identity["shard_count"]
                    )
                    use_raw = item.get("run_conclusion") == "failure" and not selected_complete
                    candidates.append({
                        **item,
                        "identity": identity,
                        "reports": [
                            json.loads(path.read_text(encoding="utf-8"))
                            for path in (raw_paths if use_raw else selected_paths)
                        ],
                    })
                report = prepare_advisory_reuse_candidates(
                    args.root, mutation, manifests, candidates,
                    scope_digest=mutation_pr_scope["digest"],
                    current_pull_request_number=args.reuse_pull_request_number,
                )
            else:
                reports = [
                    json.loads(path.read_text(encoding="utf-8"))
                    for path in sorted(Path(args.prepare_advisory_reuse).rglob("mutation-report.json"))
                ]
                report = prepare_advisory_reuse(
                    args.root,
                    mutation,
                    manifests,
                    reports,
                    source_run_id=args.reuse_source_run_id or "",
                    source_run_attempt=args.reuse_source_run_attempt or "",
                    scope_digest=mutation_pr_scope["digest"],
                )
            output = Path(args.reuse_output)
            output.mkdir(parents=True, exist_ok=True)
            for reused in report.pop("reports"):
                destination = output / str(reused["shard_index"])
                destination.mkdir()
                (destination / "mutation-report.json").write_text(
                    json.dumps(reused, indent=2) + "\n", encoding="utf-8"
                )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot prepare advisory reuse: {exc}")
        print(json.dumps(report, indent=2) if args.json else format_report(report))
        return 0 if report["status"] == "completed" else 2
    if args.prepare_manifests or args.prepare_changed_manifests:
        try:
            if args.prepare_changed_manifests:
                paths, changed_files = write_changed_partition_manifests(
                    args.root, mutation, Path(args.prepare_changed_manifests), args.base or mutation["base"],
                )
            else:
                paths = write_partition_manifests(args.root, mutation, Path(args.prepare_manifests))
                changed_files = []
            report = {
                "status": "completed", "passed": True, "shard_count": len(paths),
                "matrix": {"shard": list(range(len(paths)))},
                **({
                    "files": changed_files,
                    "advisory_exclude": mutation.get("advisory_exclude", []),
                    **({
                        "notes": json.loads(
                            (Path(args.prepare_changed_manifests) / "mutation-pr-notes.json").read_text()
                        )["notes"],
                    } if (Path(args.prepare_changed_manifests) / "mutation-pr-notes.json").is_file() else {}),
                } if args.prepare_changed_manifests else {}),
            }
        except (OSError, ValueError) as exc:
            report = _error("unknown", f"Cannot prepare mutation manifests: {exc}")
        print(json.dumps(report, indent=2) if args.json else format_report(report))
        return 0 if report["status"] == "completed" else 2
    paths = args.paths.split(",") if args.paths else mutation["paths"]
    excluded = mutation["exclude"]
    threshold = args.threshold if args.threshold is not None else mutation["score_target"]
    timeout = args.timeout if args.timeout is not None else (
        mutation["full_timeout_s"] if args.all else mutation["timeout_s"]
    )
    base = args.base or mutation["base"]
    if args.write_d4_corpus_identity:
        try:
            if not args.aggregate_scope or not args.aggregate_preflight_evidence:
                raise ValueError("D4 corpus identity requires --aggregate-scope and --aggregate-preflight-evidence")
            manifests = [
                load_partition_manifest(path) for path in sorted(
                    Path(args.aggregate_scope).glob("partition-*.json"),
                    key=lambda path: int(path.stem.split("-")[1]),
                )
            ]
            preflight = json.loads(Path(args.aggregate_preflight_evidence).read_text(encoding="utf-8"))
            report = build_d4_corpus_identity(args.root, mutation, manifests, preflight)
            _write_json_atomic(Path(args.write_d4_corpus_identity), report)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot write D4 corpus identity: {exc}")
            print(json.dumps(report, indent=2) if args.json else format_report(report))
            return 2
        print(
            json.dumps(report, indent=2)
            if args.json else str(Path(args.write_d4_corpus_identity))
        )
        return 0
    elif args.d4_manifest:
        missing = [name for name, value in (
            ("--retained-preflight", args.retained_preflight), ("--d4-id", args.d4_id),
            ("--d4-run-id", args.d4_run_id),
            ("--d4-run-attempt", args.d4_run_attempt), ("--d4-job-id", args.d4_job_id),
        ) if not value]
        if missing:
            report = _error("unknown", "--d4-manifest requires " + ", ".join(missing))
        else:
            report = run_d4_mutation_shard(
                args.root, mutation, Path(args.d4_manifest), Path(args.retained_preflight),
                args.d4_id, Path(args.checkpoint_output) if args.checkpoint_output else None, timeout,
                run_id=args.d4_run_id, run_attempt=args.d4_run_attempt,
                job_id=args.d4_job_id, container_digest=args.d4_container_digest,
                runner_image_version=args.d4_runner_image_version,
            )
    elif args.capacity_plan and args.capacity_unit is None:
        try:
            if not all((args.retained_preflight, args.capacity_experiment_id, args.capacity_history, args.capacity_predictions, args.capacity_manifests)):
                raise ValueError("capacity plan requires retained preflight, experiment ID, history, predictions, and manifests")
            preflight = json.loads(Path(args.retained_preflight).read_text(encoding="utf-8"))
            manifests = [
                load_partition_manifest(path)
                for path in sorted(
                    Path(args.capacity_manifests).glob("partition-*.json"),
                    key=lambda path: int(path.stem.split("-")[1]),
                )
            ]
            history = json.loads(Path(args.capacity_history).read_text(encoding="utf-8"))
            predictions = json.loads(Path(args.capacity_predictions).read_text(encoding="utf-8"))
            if (
                not isinstance(history, dict)
                or not isinstance(history.get("measured_files"), list)
                or not isinstance(history.get("source"), dict)
                or not isinstance(predictions, dict)
            ):
                raise ValueError("capacity plan assumptions are malformed")
            report = build_capacity_validation_plan(
                args.root, mutation, preflight, manifests,
                experiment_id=args.capacity_experiment_id,
                revision=_revision(args.root),
                historical_measured_files=set(history["measured_files"]),
                historical_source=history["source"],
                prediction_seconds=predictions,
            )
            _write_json_atomic(Path(args.capacity_plan), report)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot prepare capacity validation: {exc}")
            print(json.dumps(report, indent=2) if args.json else format_report(report))
            return 2
        print(json.dumps(report, indent=2) if args.json else str(Path(args.capacity_plan)))
        return 0
    elif args.capacity_unit is not None:
        if not args.capacity_plan or not args.retained_preflight or not args.capacity_result:
            report = _error("unknown", "capacity unit requires plan, retained preflight, and result output")
        else:
            report = run_capacity_validation_unit(
                args.root, mutation, Path(args.capacity_plan), Path(args.retained_preflight),
                args.capacity_unit, timeout,
                Path(args.capacity_checkpoint) if args.capacity_checkpoint else None,
            )
            _write_json_atomic(Path(args.capacity_result), report)
        if report.get("kind") != "capacity_validation_unit_result":
            print(json.dumps(report, indent=2) if args.json else format_report(report))
            return 2
        print(json.dumps(report, indent=2) if args.json else str(Path(args.capacity_result)))
        return 0
    elif args.resume_manifest:
        missing = [
            name for name, value in (
                ("--retained-preflight", args.retained_preflight),
                ("--calibration-id", args.calibration_id),
                ("--checkpoint-output", args.checkpoint_output),
            ) if not value
        ]
        if missing:
            report = _error("unknown", "--resume-manifest requires " + ", ".join(missing))
        else:
            resume_paths = (
                sorted(Path(args.resume_checkpoints).rglob("mutation-checkpoint.json"))
                if args.resume_checkpoints else []
            )
            report = run_resumable_mutation_shard(
                args.root, mutation, Path(args.resume_manifest), Path(args.retained_preflight),
                args.calibration_id, Path(args.checkpoint_output), timeout, resume_paths,
            )
    elif args.preflight_manifest:
        report = run_mutation_preflight(args.root, {**mutation, "manifest": args.preflight_manifest})
    elif args.aggregate_capacity_enumeration:
        if args.shard_count is None or args.shard_count < 1:
            report = _error("unknown", "--aggregate-capacity-enumeration requires a positive --shard-count")
        else:
            report_paths = sorted(
                Path(args.aggregate_capacity_enumeration).rglob("capacity-validation-enumeration.json")
            )
            try:
                reports = [json.loads(path.read_text()) for path in report_paths]
            except (OSError, json.JSONDecodeError) as exc:
                report = _error("unknown", f"Cannot read capacity enumeration shards: {exc}")
            else:
                report = aggregate_capacity_validation_shards(
                    args.root, reports, paths, excluded, args.shard_count,
                    candidate_sha=_revision(args.root),
                    experiment_id=args.capacity_experiment_id,
                )
    elif args.aggregate_preflight:
        if args.shard_count is None or args.shard_count < 1:
            report = _error("unknown", "--aggregate-preflight requires a positive --shard-count")
        else:
            report_paths = sorted(Path(args.aggregate_preflight).rglob("mutation-preflight.json"))
            try:
                reports = [json.loads(path.read_text()) for path in report_paths]
            except (OSError, json.JSONDecodeError) as exc:
                report = _error("unknown", f"Cannot read preflight shard reports: {exc}")
            else:
                report = aggregate_preflight_shards(args.root, reports, paths, excluded, args.shard_count)
    elif args.aggregate_d4:
        try:
            if not all((args.aggregate_scope, args.aggregate_preflight_evidence, args.d4_id,
                        args.d4_run_id, args.d4_run_attempt, args.d4_corpus_identity)):
                raise ValueError(
                    "D4 aggregation requires scope, preflight, corpus identity, D4 ID, run ID, and run attempt"
                )
            report_paths = sorted(Path(args.aggregate_d4).rglob("mutation-report.json"))
            reports = [json.loads(path.read_text(encoding="utf-8")) for path in report_paths]
            manifests = [
                load_partition_manifest(path) for path in sorted(
                    Path(args.aggregate_scope).glob("partition-*.json"),
                    key=lambda path: int(path.stem.split("-")[1]),
                )
            ]
            retained_preflight = json.loads(
                Path(args.aggregate_preflight_evidence).read_text(encoding="utf-8")
            )
            corpus_identity = json.loads(
                Path(args.d4_corpus_identity).read_text(encoding="utf-8")
            )
            attempt_selection = None
            if args.attempt_selection_record:
                attempt_selection = json.loads(
                    Path(args.attempt_selection_record).read_text(encoding="utf-8")
                )
            report = aggregate_d4_shards(
                args.root, reports, paths, excluded, threshold,
                run_id=args.d4_run_id, run_attempt=args.d4_run_attempt, d4_id=args.d4_id,
                manifests=manifests, preflight=retained_preflight,
                corpus_identity=corpus_identity,
                attempt_selection=attempt_selection,
                test_mappings=mutation["test_mappings"], policy_config=mutation,
            )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            report = _error("unknown", f"Cannot read D4 evidence: {exc}", reused_shards=[])
    elif args.aggregate:
        if args.shard_count is None or args.shard_count < 1:
            report = _error("unknown", "--aggregate requires a positive --shard-count")
        else:
            report_paths = sorted(Path(args.aggregate).rglob("mutation-report.json"))
            try:
                if args.aggregate_advisory and (
                    not args.aggregate_scope
                    or not args.aggregate_scope_record
                    or args.aggregate_preflight_evidence
                    or args.calibration_id
                ):
                    raise ValueError(
                        "--aggregate-advisory requires --aggregate-scope and "
                        "--aggregate-scope-record and rejects --aggregate-preflight-evidence "
                        "and --calibration-id"
                    )
                reports = [json.loads(path.read_text()) for path in report_paths]
                manifests = None
                mutation_pr_scope = None
                retained_preflight = None
                if args.aggregate_scope:
                    manifests = [
                        load_partition_manifest(path)
                        for path in sorted(Path(args.aggregate_scope).glob("partition-*.json"))
                    ]
                    manifests.sort(key=lambda manifest: manifest["shard_index"])
                    if len(manifests) != args.shard_count:
                        raise ValueError("aggregate scope manifests are incomplete")
                    paths = sorted({file for manifest in manifests for file in manifest["files"]})
                    if args.aggregate_advisory:
                        mutation_pr_scope = load_mutation_pr_scope(
                            Path(args.aggregate_scope_record), manifests, root=args.root,
                        )
                        if mutation_pr_scope["head"] != _revision(args.root):
                            raise ValueError("Q22 aggregate scope head is stale")
                        expected = sorted({
                            item["file"] for entry in mutation_pr_scope["files"]
                            for item in entry["ranges"]
                        })
                    elif args.aggregate_preflight_evidence or args.aggregate_advisory:
                        aggregate_excluded = [
                            *excluded,
                            *(mutation.get("advisory_exclude", []) if args.aggregate_advisory else []),
                        ]
                        expected = [
                            file for file in _get_all_py_files(args.root, mutation["paths"])
                            if not any(file.startswith(item) for item in aggregate_excluded)
                        ]
                    else:
                        selection = _get_changed_py_files(
                            args.root, mutation["paths"], args.base or mutation["base"]
                        )
                        if selection["status"] != "completed":
                            raise ValueError(selection["message"])
                        expected = [
                            file for file in selection["files"]
                            if not any(file.startswith(item) for item in excluded)
                        ]
                    if paths != expected:
                        scope = (
                            "full configured"
                            if args.aggregate_preflight_evidence or args.aggregate_advisory
                            else "changed-file"
                        )
                        raise ValueError(f"aggregate manifests do not match {scope} scope")
                if args.aggregate_preflight_evidence:
                    if not args.aggregate_scope or not args.calibration_id:
                        raise ValueError(
                            "qualification aggregation requires --aggregate-scope and --calibration-id"
                        )
                    retained_preflight = json.loads(
                        Path(args.aggregate_preflight_evidence).read_text(encoding="utf-8")
                    )
            except (OSError, json.JSONDecodeError) as exc:
                report = _error("unknown", f"Cannot read shard reports: {exc}")
            except ValueError as exc:
                report = _error("unknown", f"Cannot verify aggregate scope: {exc}")
            else:
                try:
                    reports = select_shard_attempts(reports, args.shard_count)
                except ValueError as exc:
                    report = _error("unknown", f"Cannot reconcile shard attempts: {exc}")
                    output = json.dumps(report, indent=2) if args.json else format_report(report)
                    sys.stdout.write(output + ("" if output.endswith("\n") else "\n"))
                    return 2
                report = aggregate_shards(
                    args.root, reports, paths,
                    [*excluded, *(mutation.get("advisory_exclude", []) if args.aggregate_advisory else [])],
                    args.shard_count, threshold,
                    mutation["test_mappings"], mutation, manifests, retained_preflight,
                    args.calibration_id, advisory=args.aggregate_advisory,
                    scope_digest=(mutation_pr_scope or {}).get("digest"),
                )
    else:
        if args.manifest_scope:
            try:
                scope_manifests = [
                    load_partition_manifest(path)
                    for path in sorted(Path(args.manifest_scope).glob("partition-*.json"))
                ]
                if args.shard_count is None or len(scope_manifests) != args.shard_count:
                    raise ValueError("execution scope manifests are incomplete")
                paths = sorted({file for manifest in scope_manifests for file in manifest["files"]})
            except (OSError, ValueError) as exc:
                report = _error("unknown", f"Cannot verify execution scope: {exc}")
                output = json.dumps(report, indent=2) if args.json else format_report(report)
                sys.stdout.write(output + ("" if output.endswith("\n") else "\n"))
                return 2
        report = run_mutation_test(args.root, {
            **mutation,
            "paths": paths, "exclude": excluded, "base": base, "all": args.all,
            "timeout_s": timeout, "score_target": threshold,
            "shard_index": args.shard_index, "shard_count": args.shard_count,
            "manifest": args.manifest,
            "scope_record": args.scope_record,
            "scope_manifests": scope_manifests if args.manifest_scope else None,
            "advisory_execution": args.advisory_execution,
            **({"full_shards": args.shard_count} if args.manifest and args.shard_count is not None else {}),
        })
    output = json.dumps(report, indent=2) if args.json else format_report(report)
    sys.stdout.write(output + ("" if output.endswith("\n") else "\n"))
    if report["status"] not in {"completed", "not_applicable", "enumerated"}:
        return 2
    if report.get("kind") in {
        "capacity_validation_corpus", "capacity_validation_plan",
        "capacity_validation_unit_result",
    }:
        return 0
    return 0 if report.get("passed", True) else 1


if __name__ == "__main__":
    sys.exit(main())
