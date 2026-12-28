"""[gates.verify] — functional test verification gate (Stage 7, S7.1; closes WP2).

Two worlds, one contract (same split as Stage 5 UAT):

- ``fettle verify`` (CLI, minutes-world) actually *runs* the project's test
  suite — command resolved via fettle/test_discovery.py (which honors the
  ``[profile] test_command`` override in .fettle.toml), optionally scoped to
  tests impacted by this session's edits, failure-first via
  fettle/test_runner_opts.py. It writes a result stamp to
  ``.fettle/verify.json``.
- ``run_check`` (Stop gate, milliseconds-world) never runs tests. It checks
  that a *fresh, green* stamp exists for the code edited this session —
  the same freshness model as coverage_gate. Missing, stale, or red stamp
  surfaces as advisory/block with the exact command to run.

This completes the loop: tdd_gate (tests exist) → bdd_gate (tests trace
specs) → tests gate (tests pass) → UAT (a user confirms behavior).

Off by default. Modes: advisory | enforce.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fettle import __version__
from fettle.dispatcher_types import CheckResult, HookContext
from fettle.evidence import (
    EvidenceArtifact,
    EvidenceValidationContext,
    EvidenceValidationResult,
    ResultState,
    Validity,
    validate_artifact,
)
from fettle.paths import classify_file
from fettle.profile import detect_profile
from fettle.test_discovery import discover_test_config
from fettle.test_evidence import (
    classify_test_result,
    invokes_pytest,
    portable_argv,
    prepare_test_command,
    read_junit_counts,
    report_identity,
)
from fettle.test_runner_opts import build_pytest_args, record_failures
from fettle.trace import build_evidence, log_evidenced_decision
from fettle.workspace import Workspace, route_file_to_workspace


class SourceStateError(RuntimeError):
    """Git could not provide a trustworthy view of repository source state."""


class GitExitError(SourceStateError):
    """Git ran but returned a nonzero status."""


STAMP_RELPATH = os.path.join(".fettle", "verify.json")
EVIDENCE_RELPATH = os.path.join(".fettle", "verify-evidence.json")
FAILURE_HISTORY_RELPATH = os.path.join(".fettle", "test-failures.json")

# ── Impacted-test mapping (deterministic, name-convention based) ──────────


def _edited_files(edits_path: Path) -> list[str]:
    """Unique file paths from the session edit-tracking file, oldest first."""
    if not edits_path.is_file():
        return []
    seen: dict[str, None] = {}
    try:
        for line in edits_path.read_text().splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            f = entry.get("file", "")
            if isinstance(f, str) and f:
                seen[f] = None
    except OSError:
        return []
    return list(seen)


def _edited_code_files(edits_path: Path) -> list[str]:
    """Return edited implementation/tests, including files deleted after editing."""
    return [
        f for f in _edited_files(edits_path)
        if classify_file(f) in ("implementation", "test")
    ]


def impacted_tests(cwd: str, edited: list[str], test_roots: list[str]) -> list[str]:
    """Map edited files to test files by naming convention.

    - An edited file that *is* a test file maps to itself.
    - An edited implementation file ``pkg/foo.py`` maps to any
      ``test_foo.py`` / ``foo_test.py`` under the discovered test roots.

    Returns cwd-relative paths, deduplicated, order-stable. An empty result
    means the mapping found nothing — callers must treat that as "run the
    full suite", never as "nothing to test".
    """
    return _impact_mapping(cwd, edited, test_roots).tests


@dataclass(frozen=True)
class _ImpactMapping:
    tests: list[str]
    unmapped: list[str]


def _impact_mapping(
    cwd: str,
    edited: list[str],
    test_roots: list[str],
    *,
    existing_only: bool = False,
) -> _ImpactMapping:
    """Return convention-mapped tests and existing implementation files without a match."""
    root = Path(cwd)
    out: dict[str, None] = {}
    unmapped: dict[str, None] = {}
    for f in edited:
        abs_f = os.path.abspath(f) if not os.path.isabs(f) else f
        try:
            rel = os.path.relpath(abs_f, cwd)
        except ValueError:
            continue
        if rel.startswith(".."):
            continue
        exists = (root / rel).is_file()
        if existing_only and not exists:
            continue
        base = os.path.basename(rel)
        if classify_file(rel) == "test":
            out[rel] = None
            continue
        if classify_file(rel) != "implementation":
            continue
        stem = Path(base).stem
        matched = False
        for tr in test_roots:
            tr_path = root / tr
            if not tr_path.is_dir():
                continue
            for pattern in (f"test_{stem}.py", f"{stem}_test.py"):
                for hit in sorted(tr_path.rglob(pattern)):
                    out[str(hit.relative_to(root))] = None
                    matched = True
        if not matched and exists:
            unmapped[Path(rel).as_posix()] = None
    return _ImpactMapping(list(out), list(unmapped))


# ── fettle verify (minutes-world) ─────────────────────────────────────────


def run_verify(
    cwd: str,
    config: dict,
    *,
    full: bool = False,
    session_id: str | None = None,
) -> dict:
    """Run the project's test suite and write the verification stamp.

    Returns the stamp dict (also persisted to .fettle/verify.json):
    ok, command, exit_code, duration_s, scope, impacted, error, ts.
    Never raises — every failure mode lands in the stamp's ``error``.
    """
    gate_cfg = config.get("gates", {}).get("verify", {})
    timeout_s = int(gate_cfg.get("timeout_s", 120))
    scope_cfg = str(gate_cfg.get("scope", "full"))

    edits_path = _edits_path(session_id)
    edited = _edited_code_files(edits_path) if edits_path else []
    affected = _affected_workspaces(cwd, edited)
    if len(affected) > 1 or affected and affected[0][0].path != ".":
        return _run_workspace_verification(
            cwd,
            affected,
            timeout_s=timeout_s,
            session_id=session_id,
            impacted=not full and scope_cfg == "impacted",
            parallel=bool(gate_cfg.get("parallel", False)),
            config=config,
        )

    tc = discover_test_config(cwd)
    effective_command = config.get("profile", {}).get("test_command", "")
    if isinstance(effective_command, str) and effective_command:
        tc.command = effective_command
        try:
            effective_argv = shlex.split(effective_command)
        except ValueError:
            effective_argv = []
        tc.framework = "pytest" if invokes_pytest(effective_argv) else "custom"
    stamp: dict = {
        "ok": False, "command": "", "exit_code": -1, "duration_s": 0.0,
        "scope": "full", "impacted": [], "error": "", "ts": time.time(),
        # binding fields (WP-7): which session verified WHAT, exactly
        "session_id": session_id or "",
        "head_sha": "",
        "dirty_digest": "",
        "edited": [_relative_path(cwd, path) for path in edited],
        "unmapped": [],
    }
    _capture_pre_run_state(cwd, stamp)
    if not tc.command:
        stamp["error"] = (
            "no test command discovered — set [profile] test_command "
            "in .fettle.toml"
        )
        _capture_post_run_state(cwd, stamp)
        _write_stamp(cwd, stamp, config)
        return stamp

    argv, report_path = prepare_test_command(
        tc.command, cwd=cwd, report=str(gate_cfg.get("report", "")),
    )
    previous_report = report_identity(report_path)
    scope = "full"
    impacted: list[str] = []
    if not full and scope_cfg == "impacted" and tc.framework == "pytest":
        mapping = _impact_mapping(
            cwd, edited, tc.test_roots or ["tests"], existing_only=True,
        )
        impacted = mapping.tests
        stamp["unmapped"] = mapping.unmapped
        if mapping.unmapped:
            stamp["scope_reason"] = "unmapped_files"
            sys.stdout.write(
                "fettle verify: unmapped implementation file(s) "
                f"{', '.join(mapping.unmapped)}; falling back to the full test suite\n"
            )
        elif impacted:
            scope = "impacted"
            # Replace any positional test-root path from discovery with the
            # impacted set (exact match only — "pytest" ends with "test").
            argv = [a for a in argv if a.rstrip("/") not in (tc.test_roots or [])]
            argv += build_pytest_args(
                mode="changed",
                files=impacted,
                failure_history=os.path.join(cwd, FAILURE_HISTORY_RELPATH),
                parallel=bool(gate_cfg.get("parallel", False)),
            )

    stamp["command"] = " ".join(argv)
    stamp["argv"] = argv
    stamp["scope"] = scope
    stamp["impacted"] = impacted

    start = time.monotonic()
    try:
        proc = subprocess.run(
            argv, cwd=cwd, capture_output=True, text=True, timeout=timeout_s,
        )
        stamp["exit_code"] = proc.returncode
        stamp["tests"] = (
            read_junit_counts(report_path)
            if previous_report is None or report_identity(report_path) != previous_report else None
        )
        test_result_state, classification_error = classify_test_result(
            proc.returncode, stamp["tests"],
        )
        if stamp.get("source_state_unavailable"):
            stamp["result_state"] = ResultState.TOOL_ERROR
        else:
            stamp["result_state"] = test_result_state
            stamp["error"] = classification_error
        stamp["ok"] = stamp["result_state"] == ResultState.PASS
        if proc.returncode != 0:
            tail = (proc.stdout + proc.stderr).strip().splitlines()[-15:]
            stamp["error"] = "\n".join(tail)
            _record_pytest_failures(cwd, proc.stdout)
    except subprocess.TimeoutExpired:
        stamp["error"] = f"test run exceeded timeout ({timeout_s}s) — result unknown"
        stamp["tests"] = None
        stamp["result_state"] = ResultState.TOOL_ERROR
    except (OSError, FileNotFoundError) as e:
        stamp["error"] = f"could not launch test command: {e}"
        stamp["tests"] = None
        stamp["result_state"] = ResultState.TOOL_ERROR
    stamp["duration_s"] = round(time.monotonic() - start, 2)
    _capture_post_run_state(cwd, stamp)
    stamp["ts"] = time.time()
    _write_stamp(cwd, stamp, config)
    if stamp.get("result_state") == ResultState.PASS:
        from fettle.quality_gate import record_verified_tests
        record_verified_tests(session_id)
    return stamp


def _affected_workspaces(cwd: str, edited: list[str]) -> list[tuple[Workspace, list[str]]]:
    """Group edited code by its canonical workspace."""
    if not edited:
        return []
    root = Path(cwd).resolve()
    profile = detect_profile(cwd, use_cache=False)
    grouped: dict[str, tuple[Workspace, list[str]]] = {}
    for file_path in edited:
        try:
            relative = Path(file_path).resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        workspace = route_file_to_workspace(relative, profile.workspaces)
        if workspace is None:
            continue
        grouped.setdefault(workspace.path, (workspace, []))[1].append(relative)
    return [grouped[path] for path in sorted(grouped)]


def _run_workspace_verification(
    cwd: str,
    affected: list[tuple[Workspace, list[str]]],
    *,
    timeout_s: int,
    session_id: str | None,
    impacted: bool,
    parallel: bool,
    config: dict | None = None,
) -> dict:
    """Run reliable impacted tests or each affected workspace's full suite."""
    records: list[dict] = []
    root_state: dict = {"ok": True, "error": ""}
    _capture_pre_run_state(cwd, root_state)
    for workspace, edited in affected:
        workspace_root = Path(cwd) if workspace.path == "." else Path(cwd) / workspace.path
        record = {
            "path": workspace.path,
            "command": workspace.test_command,
            "exit_code": -1,
            "ok": False,
            "scope": "full",
            "edited": edited,
            "error": "",
            "impacted": [],
            "head_sha": "",
            "dirty_digest": "",
            "unmapped": [],
        }
        _capture_pre_run_state(str(workspace_root), record)
        if not workspace.test_command:
            record["error"] = "no test command discovered for workspace"
            record["tests"] = None
            record["result_state"] = ResultState.TOOL_ERROR
            _capture_post_run_state(str(workspace_root), record)
            records.append(record)
            continue
        argv, report_path = prepare_test_command(
            workspace.test_command, cwd=str(workspace_root),
        )
        previous_report = report_identity(report_path)
        if impacted and workspace.language == "python":
            workspace_files = [str(Path(cwd) / file_path) for file_path in edited]
            mapping = _impact_mapping(
                str(workspace_root), workspace_files, workspace.test_roots or ["tests"],
                existing_only=True,
            )
            mapped = mapping.tests
            record["unmapped"] = mapping.unmapped
            if mapping.unmapped:
                record["scope_reason"] = "unmapped_files"
                display = [
                    str(Path(workspace.path) / path) if workspace.path != "." else path
                    for path in mapping.unmapped
                ]
                sys.stdout.write(
                    "fettle verify: unmapped implementation file(s) "
                    f"{', '.join(display)}; falling back to the full test suite "
                    f"for workspace {workspace.path}\n"
                )
            elif mapped:
                record["scope"] = "impacted"
                record["impacted"] = mapped
                argv = [
                    arg for arg in argv
                    if arg.rstrip("/") not in (workspace.test_roots or [])
                ]
                argv += build_pytest_args(
                    mode="changed",
                    files=mapped,
                    failure_history=str(workspace_root / FAILURE_HISTORY_RELPATH),
                    parallel=parallel,
                )
                record["command"] = shlex.join(argv)
        record["argv"] = argv
        start = time.monotonic()
        try:
            proc = subprocess.run(
                argv, cwd=str(workspace_root),
                capture_output=True, text=True, timeout=timeout_s,
            )
            record["exit_code"] = proc.returncode
            record["tests"] = (
                read_junit_counts(report_path)
                if previous_report is None or report_identity(report_path) != previous_report else None
            )
            record["result_state"], classification_error = classify_test_result(
                proc.returncode, record["tests"],
            )
            if record.get("source_state_unavailable"):
                record["result_state"] = ResultState.TOOL_ERROR
            else:
                record["error"] = classification_error
            record["ok"] = record["result_state"] == ResultState.PASS
            if proc.returncode != 0:
                failure = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-15:])
                record["error"] = "\n".join(filter(None, (record["error"], failure)))
        except subprocess.TimeoutExpired:
            record["error"] = f"test run exceeded timeout ({timeout_s}s) — result unknown"
            record["tests"] = None
            record["result_state"] = ResultState.TOOL_ERROR
        except (OSError, FileNotFoundError) as error:
            record["error"] = f"could not launch test command: {error}"
            record["tests"] = None
            record["result_state"] = ResultState.TOOL_ERROR
        record["duration_s"] = round(time.monotonic() - start, 2)
        _capture_post_run_state(str(workspace_root), record)
        evidence = build_evidence(
            "verify", command=record["command"], exit_code=record["exit_code"],
            duration_ms=record["duration_s"] * 1000, scope=record["scope"], workspace=workspace.path,
        )
        record["evidence_id"] = evidence["evidence_id"]
        records.append(record)

    _capture_post_run_state(cwd, root_state)
    failed = [record for record in records if not record["ok"]]
    result_states = {record.get("result_state") for record in records}
    if ResultState.TOOL_ERROR in result_states:
        result_state = ResultState.TOOL_ERROR
    elif ResultState.VIOLATION in result_states:
        result_state = ResultState.VIOLATION
    elif ResultState.UNKNOWN in result_states:
        result_state = ResultState.UNKNOWN
    else:
        result_state = ResultState.PASS
    counted = [record.get("tests") for record in records]
    aggregate_tests = None
    if counted and all(isinstance(counts, dict) for counts in counted):
        aggregate_tests = {
            key: sum(counts[key] for counts in counted)
            for key in ("collected", "executed", "passed", "failed", "errors", "skipped")
        }
    stamp = {
        "ok": result_state == ResultState.PASS,
        "result_state": result_state,
        "tests": aggregate_tests,
        "command": " && ".join(record["command"] for record in records),
        "exit_code": max((record["exit_code"] for record in failed), default=0),
        "duration_s": round(sum(record.get("duration_s", 0.0) for record in records), 2),
        "scope": "workspace",
        "impacted": [],
        "error": "\n".join(
            f"[{record['path']}] {record['error']}" for record in failed
        ),
        "ts": time.time(),
        "session_id": session_id or "",
        "head_sha": root_state.get("head_sha", ""),
        "workspaces": records,
        "source_snapshot_digest": root_state["source_snapshot_digest"],
        "source_revision": root_state["source_revision"],
        "dirty_digest": root_state.get("dirty_digest", ""),
        "post_run_dirty_digest": root_state.get("post_run_dirty_digest", ""),
        "post_run_snapshot_digest": root_state["post_run_snapshot_digest"],
        "source_drift": root_state.get("source_drift", False),
    }
    if root_state.get("source_drift"):
        stamp["ok"] = False
        stamp["result_state"] = ResultState.TOOL_ERROR
        stamp["error"] = "\n".join(filter(None, (
            stamp["error"], str(root_state.get("error") or ""),
        )))
    _write_stamp(cwd, stamp, config or {})
    if stamp.get("result_state") == ResultState.PASS:
        from fettle.quality_gate import record_verified_tests
        record_verified_tests(session_id)
    return stamp


def _record_pytest_failures(cwd: str, stdout: str) -> None:
    """Persist failed test ids for failure-first ordering on the next run."""
    failed = [
        line.split()[1]
        for line in stdout.splitlines()
        if line.startswith("FAILED ") and len(line.split()) > 1
    ]
    if failed:
        with contextlib.suppress(OSError):
            record_failures(os.path.join(cwd, FAILURE_HISTORY_RELPATH), failed)


def _write_stamp(cwd: str, stamp: dict, config: dict) -> None:
    evidence = build_evidence(
        "verify", command=stamp.get("command", ""), exit_code=stamp.get("exit_code"),
        duration_ms=float(stamp.get("duration_s", 0)) * 1000, scope=stamp.get("scope", ""),
    )
    stamp["evidence_id"] = evidence["evidence_id"]
    try:
        artifact = _verification_artifact(cwd, stamp, config)
        _write_bytes_atomic(Path(cwd) / EVIDENCE_RELPATH, artifact.to_bytes())
        stamp["canonical_evidence"] = _artifact_reference(artifact)
        stamp["canonical_observation_id"] = artifact.observation_id
    except (OSError, TypeError, ValueError) as exc:
        stamp.pop("canonical_evidence", None)
        stamp.pop("canonical_observation_id", None)
        stamp["ok"] = False
        stamp["canonical_evidence_error"] = "unavailable"
        detail = (
            str(exc)
            if isinstance(exc, ValueError) and "FETTLE_ASSESSMENT_NONCE" in str(exc)
            else "canonical evidence could not be persisted"
        )
        stamp["error"] = "\n".join(filter(None, (str(stamp.get("error") or ""), detail)))
    path = Path(cwd) / STAMP_RELPATH
    try:
        _write_bytes_atomic(path, (json.dumps(stamp, indent=2) + "\n").encode())
    except OSError:
        pass  # gate will report the missing stamp — failure stays visible
    reference = stamp.get("canonical_evidence")
    if isinstance(reference, dict):
        with contextlib.suppress(Exception):
            log_evidenced_decision(
                cwd,
                hook="verify",
                status="pass" if stamp.get("ok") else "violation",
                evidence=[{**reference, "availability": "available"}],
                tool="fettle verify",
                file=str(path),
                session_id=str(stamp.get("session_id") or ""),
            )


def _json_digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    )
    normalized = unicodedata.normalize("NFC", encoded).encode("utf-8")
    return "sha256:" + hashlib.sha256(normalized).hexdigest()


def _policy_digest(config: dict) -> str:
    return _json_digest(config)


def _source_snapshot(cwd: str) -> tuple[str, str]:
    revision = _source_revision(cwd)
    records = _source_status_records(cwd)
    status = _status_identity(records)
    untracked: list[dict[str, str]] = []
    root = Path(cwd).resolve()
    for state, paths in records:
        if state != "??":
            continue
        relative = paths[0]
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
            digest = hashlib.sha256()
            with candidate.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
        except (OSError, ValueError):
            continue
        untracked.append({
            "path": relative.replace("\\", "/"),
            "digest": digest.hexdigest(),
        })
    snapshot = {
        "revision": revision,
        "status": status,
        "diff": _source_diff(cwd, binary=True, revision=revision),
        "untracked": sorted(untracked, key=lambda item: item["path"]),
    }
    return _json_digest(snapshot), revision


def _relative_path(cwd: str, path: str) -> str:
    try:
        relative = Path(path).resolve().relative_to(Path(cwd).resolve())
    except ValueError:
        return path
    return relative.as_posix()


def _snapshot_status(cwd: str) -> str:
    return _status_identity(_source_status_records(cwd))


def _status_identity(records: list[tuple[str, tuple[str, ...]]]) -> str:
    return json.dumps(records, ensure_ascii=False, separators=(",", ":"))


def _is_fettle_state_path(path: str) -> bool:
    return path.startswith(".fettle/")


def _source_diff(
    cwd: str, *, binary: bool = False, revision: str | None = None,
) -> str:
    if revision is None:
        revision = _source_revision(cwd)
    args = ["diff"]
    if revision:
        args.append("HEAD")
    else:
        args.append("--cached")
    if binary:
        args.append("--binary")
    args.extend(("--", ".", ":(exclude).fettle/**"))
    return _source_git_out(cwd, *args)


def _source_path_states(cwd: str) -> dict[str, str]:
    root = Path(cwd).resolve()
    states: dict[str, str] = {}
    for state, paths in _source_status_records(cwd):
        for path in paths:
            candidate = root / path
            try:
                content = candidate.read_bytes()
            except OSError:
                content = b"<missing>"
            states[path] = state + ":" + hashlib.sha256(content).hexdigest()
    return states


def _source_status_records(cwd: str) -> list[tuple[str, tuple[str, ...]]]:
    output = _source_git_bytes(
        cwd, "status", "--porcelain=v1", "-z", "--untracked-files=all",
    )
    if output and not output.endswith(b"\0"):
        raise SourceStateError("Git returned an incomplete source status")
    fields = output.split(b"\0")
    if any(not field for field in fields[:-1]):
        raise SourceStateError("Git returned malformed source status")
    records: list[tuple[str, tuple[str, ...]]] = []
    index = 0
    while index < len(fields) - 1:
        field = fields[index]
        if len(field) < 4 or field[2:3] != b" ":
            raise SourceStateError("Git returned malformed source status")
        try:
            state = field[:2].decode("ascii", "strict")
        except UnicodeDecodeError as error:
            raise SourceStateError("Git returned malformed source status") from error
        if not _is_valid_source_status(state):
            raise SourceStateError("Git returned malformed source status")
        paths = [_source_path(field[3:])]
        index += 1
        if "R" in state or "C" in state:
            if index >= len(fields) or not fields[index]:
                raise SourceStateError("Git returned an incomplete rename status")
            paths.append(_source_path(fields[index]))
            index += 1
        if not all(_is_fettle_state_path(path) for path in paths):
            records.append((state, tuple(paths)))
    return records


def _is_valid_source_status(state: str) -> bool:
    documented = state in {
        "??", "!!",
        " M", " T", " A", " D", " R", " C",
        "M ", "MM", "MT", "MD",
        "T ", "TM", "TT", "TD",
        "A ", "AM", "AT", "AD",
        "D ",
        "R ", "RM", "RT", "RD",
        "C ", "CM", "CT", "CD",
        "DD", "AU", "UD", "UA", "DU", "AA", "UU",
    }
    return documented


def _source_path(value: bytes) -> str:
    path = os.fsdecode(value)
    if any(0xD800 <= ord(character) <= 0xDFFF for character in path):
        raise SourceStateError("Git returned a source path that is not valid UTF-8")
    return path


def _source_revision(cwd: str) -> str:
    try:
        output = _source_git_bytes(
            cwd, "rev-parse", "--verify", "HEAD^{commit}",
        )
    except GitExitError as head_error:
        try:
            inside = _source_git_bytes(cwd, "rev-parse", "--is-inside-work-tree")
        except SourceStateError as inside_error:
            raise head_error from inside_error
        if inside in {b"true\n", b"true\r\n"}:
            return ""
        if inside in {b"false\n", b"false\r\n"}:
            raise head_error from None
        raise SourceStateError("Git returned malformed worktree status") from None
    match = re.fullmatch(rb"([0-9a-f]{40}|[0-9a-f]{64})\r?\n", output)
    if match is None:
        raise SourceStateError("Git returned a malformed source revision")
    return match.group(1).decode("ascii")


def _capture_pre_run_state(cwd: str, target: dict) -> None:
    try:
        digest, revision = _source_snapshot(cwd)
        target["source_snapshot_digest"] = digest
        target["source_revision"] = revision
        target["head_sha"] = revision
        target["dirty_digest"] = _dirty_digest(cwd)
        target["_pre_run_path_states"] = _source_path_states(cwd)
    except SourceStateError as error:
        _mark_source_state_unavailable(target, error)


def _capture_post_run_state(cwd: str, target: dict) -> None:
    try:
        digest, _revision = _source_snapshot(cwd)
        target["post_run_snapshot_digest"] = digest
        target["post_run_dirty_digest"] = _dirty_digest(cwd)
        before_states = target.pop("_pre_run_path_states", {})
        after_states = _source_path_states(cwd)
    except SourceStateError as error:
        _mark_source_state_unavailable(target, error)
        return
    if target.get("source_state_unavailable"):
        return
    if (
        digest == target.get("source_snapshot_digest")
        and target["post_run_dirty_digest"] == target.get("dirty_digest")
    ):
        return
    changed = sorted(
        path for path in set(before_states) | set(after_states)
        if before_states.get(path) != after_states.get(path)
    )
    detail = "source tree changed during verification"
    if changed:
        detail += ": " + ", ".join(changed)
    target["ok"] = False
    target["source_drift"] = True
    target["error"] = "\n".join(filter(None, (str(target.get("error") or ""), detail)))


def _mark_source_state_unavailable(target: dict, error: Exception) -> None:
    unavailable_digest = _json_digest({"source_state": "unavailable"})
    target.setdefault("source_snapshot_digest", unavailable_digest)
    target.setdefault("post_run_snapshot_digest", unavailable_digest)
    target.setdefault("source_revision", "")
    target["ok"] = False
    target["source_drift"] = True
    target["source_state_unavailable"] = True
    target["result_state"] = ResultState.TOOL_ERROR
    detail = f"could not inspect source state with Git: {error}"
    target["error"] = "\n".join(filter(None, (str(target.get("error") or ""), detail)))


def _scope_projection(stamp: dict) -> dict:
    projection: dict = {
        "session_id": str(stamp.get("session_id") or ""),
        "scope": str(stamp.get("scope") or ""),
        "impacted": sorted(str(path) for path in stamp.get("impacted") or []),
        "scope_reason": str(stamp.get("scope_reason") or ""),
        "unmapped": sorted(str(path) for path in stamp.get("unmapped") or []),
    }
    if stamp.get("workspaces"):
        projection["workspaces"] = sorted((
            {
                "path": str(record.get("path") or ""),
                "scope": str(record.get("scope") or ""),
                "impacted": sorted(str(path) for path in record.get("impacted") or []),
                "scope_reason": str(record.get("scope_reason") or ""),
                "unmapped": sorted(str(path) for path in record.get("unmapped") or []),
            }
            for record in stamp["workspaces"] if isinstance(record, dict)
        ), key=lambda record: record["path"])
    return projection


def _producer_digest() -> str:
    return "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _verification_artifact(cwd: str, stamp: dict, config: dict) -> EvidenceArtifact:
    source_digest = str(stamp.get("source_snapshot_digest") or "")
    revision = str(stamp.get("source_revision") or "")
    source_unavailable = False
    if not source_digest:
        try:
            source_digest, revision = _source_snapshot(cwd)
        except SourceStateError:
            source_digest = _json_digest({"source_state": "unavailable"})
            revision = ""
            source_unavailable = True
    source = {"snapshot_digest": source_digest}
    if revision:
        source["revision"] = revision
    post_run_digest = str(stamp.get("post_run_snapshot_digest") or "")
    if post_run_digest:
        source["post_run_snapshot_digest"] = post_run_digest
    exit_code = stamp.get("exit_code")
    if stamp.get("source_drift") or source_unavailable:
        result_state = "tool_error"
    elif stamp.get("result_state") in set(ResultState):
        result_state = str(stamp["result_state"])
    else:
        result_state = "tool_error"
    payload = {
        "exit_code": exit_code if isinstance(exit_code, int) else -1,
        "scope": str(stamp.get("scope") or ""),
        "tests": stamp.get("tests"),
        "argv": (
            [
                portable_argv(list(record.get("argv") or []), cwd=cwd)
                for record in stamp.get("workspaces", []) if isinstance(record, dict)
            ]
            if stamp.get("workspaces") else portable_argv(
                list(stamp.get("argv") or []), cwd=cwd,
            )
        ),
    }
    assessment_id = os.environ.get("FETTLE_ASSESSMENT_ID", "").strip()
    if assessment_id:
        nonce = os.environ.get("FETTLE_ASSESSMENT_NONCE", "")
        if len(nonce) != 64 or any(character not in "0123456789abcdef" for character in nonce):
            raise ValueError(
                "FETTLE_ASSESSMENT_NONCE must be a fresh 64-character lowercase hex value"
            )
        payload["assessment_id"] = assessment_id
        payload["assessment_nonce_digest"] = "sha256:" + hashlib.sha256(
            nonce.encode()
        ).hexdigest()
    observed_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    if assessment_id:
        payload["verification_observed_at"] = observed_at
    return EvidenceArtifact.create(
        kind="fettle.verify",
        producer={
            "id": "fettle.verify",
            "version": __version__,
            "implementation_digest": _producer_digest(),
        },
        result_state=result_state,
        completeness=(
            "unknown" if stamp.get("source_drift")
            else "complete" if isinstance(exit_code, int) and exit_code >= 0
            else "unknown"
        ),
        trust_class="authoritative",
        source=source,
        policy_digest=_policy_digest(config),
        scope_digest=_json_digest(_scope_projection(stamp)),
        observation_id="verify-" + uuid.uuid4().hex,
        observed_at=observed_at,
        payload=payload,
    )


def _artifact_reference(artifact: EvidenceArtifact) -> dict:
    expected = {
        "source_snapshot_digest": artifact.source["snapshot_digest"],
        "policy_digest": artifact.policy_digest,
        "scope_digest": artifact.scope_digest,
        "producer_id": artifact.producer["id"],
    }
    return {
        "artifact_digest": artifact.artifact_digest,
        "kind": artifact.kind,
        "schema_version": artifact.schema_version,
        "expected": expected,
    }


def _write_bytes_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temporary)


def validate_canonical_evidence(
    cwd: str, config: dict, stamp: dict,
) -> EvidenceValidationResult:
    """Validate the canonical evidence referenced by a verify stamp."""
    def failure(validity: Validity) -> EvidenceValidationResult:
        return EvidenceValidationResult(validity, ResultState.UNKNOWN, "fettle verify")

    reference = stamp.get("canonical_evidence")
    if not isinstance(reference, dict):
        return failure(Validity.MALFORMED)
    if (
        reference.get("schema_version") != "1"
        or reference.get("kind") != "fettle.verify"
    ):
        return failure(Validity.UNSUPPORTED)
    expected = reference.get("expected")
    if not isinstance(expected, dict):
        return failure(Validity.MALFORMED)
    source_digest, revision = _source_snapshot(cwd)
    context = EvidenceValidationContext(
        kind="fettle.verify",
        source_snapshot_digest=source_digest,
        source_revision=revision or None,
        policy_digest=_policy_digest(config),
        scope_digest=_json_digest(_scope_projection(stamp)),
        producer_id="fettle.verify",
        producer_versions=frozenset({__version__}),
        producer_implementation_digest=_producer_digest(),
        recovery_action="fettle verify",
    )
    path = Path(cwd) / EVIDENCE_RELPATH
    if not path.is_file():
        return failure(Validity.MISSING)
    try:
        content = path.read_bytes()
    except OSError:
        return failure(Validity.UNAVAILABLE)
    result = validate_artifact(content, context)
    if result.validity != Validity.VALID:
        return result
    try:
        artifact_data = json.loads(content)
        artifact_digest = artifact_data["artifact_digest"]
        observation_id = artifact_data["observation_id"]
    except (KeyError, TypeError, json.JSONDecodeError):
        return failure(Validity.MALFORMED)
    if reference.get("artifact_digest") != artifact_digest:
        return failure(Validity.TAMPERED)
    if stamp.get("canonical_observation_id") != observation_id:
        return failure(Validity.DUPLICATE_ID)
    requested = {
        "source_snapshot_digest": source_digest,
        "policy_digest": context.policy_digest,
        "scope_digest": context.scope_digest,
        "producer_id": context.producer_id,
    }
    if expected != requested:
        return failure(Validity.MALFORMED)
    return result


def _canonical_evidence_validity(cwd: str, config: dict, stamp: dict) -> Validity:
    return validate_canonical_evidence(cwd, config, stamp).validity


def _edits_path(session_id: str | None) -> Path | None:
    if not session_id:
        return None
    from fettle.edit_journal import path
    return path(session_id)


# ── Stamp binding (WP-7, audit M-04) ──────────────────────────────────


def _git_out(cwd: str, *args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=5,
        )
        return proc.stdout if proc.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _source_git_bytes(cwd: str, *args: str) -> bytes:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SourceStateError(str(error)) from error
    if isinstance(proc.stdout, str):
        proc = subprocess.CompletedProcess(
            proc.args, proc.returncode, b"", proc.stderr.encode(),
        )
    stderr = proc.stderr.encode() if isinstance(proc.stderr, str) else proc.stderr
    stdout = proc.stdout.encode() if isinstance(proc.stdout, str) else proc.stdout
    if proc.returncode != 0:
        detail = stderr.decode("utf-8", "replace").strip()
        raise GitExitError(detail or f"Git exited with status {proc.returncode}")
    return stdout


def _source_git_out(cwd: str, *args: str) -> str:
    try:
        return _source_git_bytes(cwd, *args).decode("utf-8", "strict")
    except UnicodeDecodeError as error:
        raise SourceStateError("Git returned output that is not valid UTF-8") from error


def _head_sha(cwd: str) -> str:
    return _git_out(cwd, "rev-parse", "HEAD").strip()


def _dirty_digest(cwd: str) -> str:
    """Fingerprint of the uncommitted state: status listing + tracked diffs.

    Known limitation: content changes inside files that stay untracked do
    not alter the digest — the mtime freshness check remains the primary
    signal; this digest only *redeems* an mtime-stale stamp when the tree
    provably matches the verified one.
    """
    import hashlib
    material = (
        _snapshot_status(cwd)
        + _source_diff(cwd)
    )
    return hashlib.sha256(material.encode("utf-8", "replace")).hexdigest()[:16]


def _tree_matches_stamp(cwd: str, stamp: dict) -> bool:
    try:
        head = str(stamp.get("head_sha") or "")
        return (bool(head)
                and head == _source_git_out(cwd, "rev-parse", "HEAD").strip()
                and str(stamp.get("dirty_digest") or "") == _dirty_digest(cwd))
    except SourceStateError:
        return False


# ── Stop gate (milliseconds-world) ────────────────────────────────────────


def run_check(ctx: HookContext) -> CheckResult:
    """Stop hook — demand a fresh, green ``fettle verify`` stamp."""
    cfg = ctx.config.get("gates", {}).get("verify", {})
    if not cfg.get("enabled", False):
        return CheckResult.allow()

    from fettle.edit_journal import entries, needs_verification, path
    journal = entries(ctx.session_id)
    if not needs_verification(ctx.session_id, ctx.cwd):
        return CheckResult.allow()  # docs-only session — nothing to verify
    edits_path = path(ctx.session_id)
    edited = _edited_code_files(edits_path) if edits_path.is_file() and not journal.malformed_lines else []

    stamp_path = ctx.cwd / STAMP_RELPATH
    problem = ""
    advisory_unknown = False
    if not stamp_path.is_file():
        problem = "no verification run recorded this session"
    else:
        try:
            stamp = json.loads(stamp_path.read_text())
        except (json.JSONDecodeError, OSError):
            stamp = None
        if not isinstance(stamp, dict):
            problem = "verification stamp is unreadable"
        elif str(stamp.get("session_id") or "") != (ctx.session_id or ""):
            # WP-7: a stamp from another session (or a hand-written one
            # without a session) proves nothing about THIS session's edits.
            problem = "verification stamp was written by another session"
        elif (edits_path.is_file() and stamp_path.stat().st_mtime < edits_path.stat().st_mtime
              and not _tree_matches_stamp(str(ctx.cwd), stamp)):
            problem = "code was edited after the last verification run (stale)"
        elif stamp.get("workspaces"):
            affected = _affected_workspaces(str(ctx.cwd), edited)
            needed = {workspace.path for workspace, _files in affected}
            verified = {
                str(record.get("path"))
                for record in stamp.get("workspaces", [])
                if isinstance(record, dict)
                and record.get("result_state") in {ResultState.PASS, ResultState.UNKNOWN}
            }
            missing = sorted(needed - verified)
            if missing:
                problem = "the last verification run omitted affected workspace(s): " + ", ".join(missing)
            if not problem:
                records = {
                    str(record.get("path")): record
                    for record in stamp.get("workspaces", [])
                    if isinstance(record, dict)
                }
                for workspace, files in affected:
                    record = records.get(workspace.path, {})
                    if record.get("scope") != "impacted":
                        continue
                    workspace_root = (
                        ctx.cwd if workspace.path == "." else ctx.cwd / workspace.path
                    )
                    workspace_files = [str(ctx.cwd / path) for path in files]
                    mapping = _impact_mapping(
                        str(workspace_root), workspace_files,
                        workspace.test_roots or ["tests"],
                        existing_only=True,
                    )
                    verified_tests = set(record.get("impacted") or [])
                    if mapping.unmapped:
                        names = [
                            str(Path(workspace.path) / path)
                            if workspace.path != "." else path
                            for path in mapping.unmapped
                        ]
                        problem = (
                            "the last verification run used impacted scope but "
                            "currently unmapped file(s) require full scope: "
                            + ", ".join(names)
                        )
                        break
                    if not set(mapping.tests) <= verified_tests:
                        problem = (
                            "the last verification run did not cover every file "
                            f"edited in workspace {workspace.path}"
                        )
                        break
        elif stamp.get("scope") == "impacted":
            # WP-7: everything edited this session must fall inside the
            # verified scope. Full-suite stamps are always a superset; an
            # impacted stamp must cover the impacted set as of NOW — and a
            # now-unmappable edit demands the full suite.
            tc = discover_test_config(str(ctx.cwd))
            mapping = _impact_mapping(
                str(ctx.cwd), edited, tc.test_roots or ["tests"], existing_only=True,
            )
            needed = mapping.tests
            verified = set(stamp.get("impacted") or [])
            if mapping.unmapped:
                problem = (
                    "the last verification run used impacted scope but currently "
                    "unmapped file(s) require full scope: " + ", ".join(mapping.unmapped)
                )
            elif not needed or not set(needed) <= verified:
                problem = ("the last verification run did not cover every "
                           "file edited this session")
        if not problem:
            # The stamp writer always embeds a canonical reference (or forces
            # ok=false) — a green stamp without one is forged or pre-canonical.
            if "canonical_evidence" not in stamp:
                problem = "canonical verification evidence is missing"
                detail = str(stamp.get("error") or "").strip()
                if detail:
                    problem += f":\n{detail}"
            else:
                try:
                    evidence_result = validate_canonical_evidence(
                        str(ctx.cwd), ctx.config, stamp,
                    )
                except SourceStateError:
                    evidence_result = EvidenceValidationResult(
                        Validity.UNAVAILABLE, ResultState.UNKNOWN, "fettle verify",
                    )
                if evidence_result.validity != Validity.VALID:
                    problem = f"canonical verification evidence is {evidence_result.validity.value}"
                elif evidence_result.result_state == ResultState.UNKNOWN:
                    advisory_unknown = True
                    problem = (
                        "last verification evidence is unknown: the test command "
                        "exited 0 but no test count is available; set "
                        "[gates.verify] report to a JUnit XML path"
                    )
                elif evidence_result.result_state != ResultState.PASS:
                    problem = f"last verification evidence is {evidence_result.result_state.value}"

    if not problem:
        return CheckResult.allow()

    change = (
        f"{len(edited)} code file(s) edited this session"
        if edited
        else "the source snapshot or HEAD changed during this session"
    )
    msg = (
        f"Verify gate: {change} but the "
        f"test suite is not verified green — {problem}\n"
        f"Run: fettle verify"
    )
    hso = {
        "hookEventName": ctx.input.hook_event_name,
        "additionalContext": msg,
    }
    if not advisory_unknown and cfg.get("mode", "advisory") == "enforce":
        return CheckResult.block(msg, hook_specific_output=hso)
    return CheckResult.advisory(msg, hook_specific_output=hso)
