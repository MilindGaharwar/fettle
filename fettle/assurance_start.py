"""Canonical non-hook start evidence for one isolated Assurance assessment."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

from fettle import __version__
from fettle.config import load_config, state_root
from fettle.evidence import EvidenceArtifact, EvidenceValidationContext, Validity, validate_artifact
from fettle.source_snapshot import working_snapshot

PRODUCER_ID = "fettle.assurance.begin"
EVIDENCE_FILENAME = "assessment-start.evidence.json"
ASSESSMENT_ENV = "FETTLE_ASSESSMENT_ID"
ASSESSMENT_NONCE_ENV = "FETTLE_ASSESSMENT_NONCE"
_HOOK_SESSION_ENV = ("FETTLE_SESSION_ID", "CLAUDE_SESSION_ID", "OPENCODE_SESSION_ID")


def _now() -> datetime:
    return datetime.now(UTC)


def _json_digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _producer_digest() -> str:
    return "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _safe_assessment_id(assessment_id: str) -> str:
    if not assessment_id or len(assessment_id.encode("utf-8")) > 128:
        raise ValueError("assessment session must contain 1-128 UTF-8 bytes")
    safe = "".join(
        character for character in assessment_id if character.isalnum() or character in "-_"
    )
    if safe != assessment_id:
        raise ValueError("assessment session may contain only letters, numbers, '-' and '_'")
    return safe


def assessment_start_path(assessment_id: str) -> Path:
    """Return the canonical path without creating the assessment directory."""
    return state_root() / _safe_assessment_id(assessment_id) / EVIDENCE_FILENAME


def assessment_root_is_isolated(
    assessment_id: str, *, before_begin: bool = False, begin_in_progress: bool = False,
) -> bool:
    """Return whether the canonical state root belongs only to this assessment."""
    assessment_id = _safe_assessment_id(assessment_id)
    root = state_root()
    if root.is_symlink():
        return False
    try:
        entries = list(root.iterdir())
    except FileNotFoundError:
        return before_begin
    except OSError:
        return False
    if before_begin:
        return not entries or (len(entries) == 1 and entries[0].name == assessment_id)
    if len(entries) != 1 or entries[0].name != assessment_id:
        return False
    session = entries[0]
    if session.is_symlink() or not session.is_dir():
        return False
    try:
        expected = {EVIDENCE_FILENAME}
        if begin_in_progress:
            expected.add(".assurance-begin.lock")
        return {entry.name for entry in session.iterdir()} == expected
    except OSError:
        return False


def _root_identity(root: Path) -> str:
    return "sha256:" + hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()


def _state_root_identity() -> str:
    root = state_root().resolve(strict=True)
    stat = root.stat()
    material = f"{root}\0{stat.st_dev}\0{stat.st_ino}".encode()
    return "sha256:" + hashlib.sha256(material).hexdigest()


def _assessment_nonce_digest() -> str:
    nonce = os.environ.get(ASSESSMENT_NONCE_ENV, "")
    if len(nonce) != 64 or any(character not in "0123456789abcdef" for character in nonce):
        raise ValueError(f"{ASSESSMENT_NONCE_ENV} must be a fresh 64-character lowercase hex value")
    return "sha256:" + hashlib.sha256(nonce.encode()).hexdigest()


def _source(root: Path) -> tuple[dict[str, str], str | None]:
    result = working_snapshot(str(root))
    if result.get("status") != "completed":
        return {}, str(result.get("message") or "cannot identify working source")
    snapshot = result["snapshot"]
    revision = _git_head(root)
    source = {"snapshot_digest": "sha256:" + snapshot["digest"]}
    if revision:
        source["revision"] = revision
    return source, None


def _git_head(root: Path) -> str:
    import subprocess

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD^{commit}"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def _open_session_directory(session: Path) -> int:
    """Open one real directory without following a replacement symlink."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(session, flags)
    except OSError as exc:
        if session.is_symlink():
            raise ValueError("assessment session must not be a symbolic link") from exc
        raise
    if session.is_symlink():
        os.close(descriptor)
        raise ValueError("assessment session must not be a symbolic link")
    return descriptor


def _write_first_artifact(session_descriptor: int, artifact: EvidenceArtifact) -> None:
    """Atomically link a complete artifact within the opened session directory."""
    temporary_name = f".assessment-start.{secrets.token_hex(16)}.tmp"
    temporary_descriptor = os.open(
        temporary_name,
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
        dir_fd=session_descriptor,
    )
    try:
        with os.fdopen(temporary_descriptor, "wb") as handle:
            handle.write(artifact.to_bytes())
            handle.flush()
            os.fsync(handle.fileno())
        os.link(
            temporary_name,
            EVIDENCE_FILENAME,
            src_dir_fd=session_descriptor,
            dst_dir_fd=session_descriptor,
            follow_symlinks=False,
        )
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temporary_name, dir_fd=session_descriptor)


def _artifact(root: Path, assessment_id: str) -> EvidenceArtifact:
    source, problem = _source(root)
    if problem:
        raise ValueError(problem)
    policy_digest = _json_digest(load_config(str(root), strict=True))
    observed_at = _now()
    return EvidenceArtifact.create(
        kind="fettle.assessment-start",
        producer={
            "id": PRODUCER_ID,
            "version": __version__,
            "implementation_digest": _producer_digest(),
        },
        result_state="pass",
        completeness="complete",
        trust_class="authoritative",
        source=source,
        policy_digest=policy_digest,
        scope_digest=_json_digest({"assessment_id": assessment_id}),
        observation_id="assessment-start-" + hashlib.sha256(
            f"{assessment_id}\0{observed_at.isoformat()}".encode()
        ).hexdigest()[:32],
        observed_at=observed_at.isoformat().replace("+00:00", "Z"),
        payload={
            "assessment_id": assessment_id,
            "assessment_nonce_digest": _assessment_nonce_digest(),
            "assessment_started_at": observed_at.isoformat().replace("+00:00", "Z"),
            "root_identity": _root_identity(root),
            "state_root_identity": _state_root_identity(),
        },
    )


def begin_assessment(root: Path, assessment_id: str) -> dict[str, str]:
    """Create one start artifact only in a truly isolated non-hook state root."""
    root = root.resolve()
    if not isinstance(assessment_id, str):
        return {"status": "refused", "message": "--session is required for assurance begin"}
    try:
        assessment_id = _safe_assessment_id(assessment_id)
    except ValueError as exc:
        return {"status": "refused", "message": str(exc)}
    if any(os.environ.get(name, "").strip() for name in _HOOK_SESSION_ENV):
        return {
            "status": "refused",
            "message": "assurance begin cannot run inside a governed hook session",
        }
    if not assessment_root_is_isolated(assessment_id, before_begin=True):
        return {
            "status": "refused",
            "message": "assurance begin requires an isolated state root",
        }
    session = state_root() / assessment_id
    session_descriptor: int | None = None
    session_created = False
    lock_created = False
    try:
        if session.is_symlink():
            return {
                "status": "refused",
                "message": "assessment session must not be a symbolic link",
            }
        try:
            session.mkdir(mode=0o700, parents=True, exist_ok=False)
            session_created = True
        except FileExistsError:
            pass
        session_descriptor = _open_session_directory(session)
        if os.listdir(session_descriptor):
            os.close(session_descriptor)
            session_descriptor = None
            return {"status": "refused", "message": "assessment session is not empty"}
        descriptor = os.open(
            ".assurance-begin.lock",
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
            dir_fd=session_descriptor,
        )
        lock_created = True
    except FileExistsError:
        if session_descriptor is not None:
            os.close(session_descriptor)
            session_descriptor = None
        return {"status": "refused", "message": "assessment session is not empty"}
    except ValueError as exc:
        if session_descriptor is not None:
            os.close(session_descriptor)
            session_descriptor = None
        return {"status": "refused", "message": str(exc)}
    except OSError as exc:
        if session_descriptor is not None:
            os.close(session_descriptor)
            session_descriptor = None
        return {"status": "tool_error", "message": f"cannot reserve assessment session: {exc}"}
    try:
        os.close(descriptor)
        if set(os.listdir(session_descriptor)) != {".assurance-begin.lock"}:
            return {"status": "refused", "message": "assessment session is not empty"}
        artifact = _artifact(root, assessment_id)
        destination = session / EVIDENCE_FILENAME
        _write_first_artifact(session_descriptor, artifact)
        if not assessment_root_is_isolated(assessment_id, begin_in_progress=True):
            with contextlib.suppress(OSError):
                os.unlink(EVIDENCE_FILENAME, dir_fd=session_descriptor)
            return {
                "status": "refused",
                "message": "assurance begin requires an isolated state root",
            }
        return {
            "status": "completed",
            "assessment_id": assessment_id,
            "producer": PRODUCER_ID,
            "path": str(destination),
            "policy_digest": artifact.policy_digest,
        }
    except (OSError, TypeError, ValueError) as exc:
        return {"status": "tool_error", "message": f"cannot create assessment start: {exc}"}
    finally:
        if session_descriptor is not None:
            if lock_created:
                with contextlib.suppress(OSError):
                    os.unlink(".assurance-begin.lock", dir_fd=session_descriptor)
            os.close(session_descriptor)
            if session_created:
                with contextlib.suppress(OSError):
                    session.rmdir()


def validate_assessment_start(
    root: Path, assessment_id: str, policy_digest: str,
) -> tuple[Validity, EvidenceArtifact | None, str]:
    """Validate one exact assessment start against current source and policy."""
    try:
        if not assessment_root_is_isolated(assessment_id):
            return (
                Validity.UNAVAILABLE,
                None,
                "assessment requires an isolated state root",
            )
    except ValueError as exc:
        return Validity.MALFORMED, None, str(exc)
    try:
        path = assessment_start_path(assessment_id)
    except ValueError as exc:
        return Validity.MALFORMED, None, str(exc)
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return Validity.MISSING, None, "assessment start evidence is missing"
    except OSError:
        return Validity.UNAVAILABLE, None, "assessment start evidence is unavailable"
    if not assessment_root_is_isolated(assessment_id):
        return Validity.UNAVAILABLE, None, "assessment requires an isolated state root"
    source, problem = _source(root)
    if problem:
        return Validity.UNAVAILABLE, None, problem
    context = EvidenceValidationContext(
        kind="fettle.assessment-start",
        source_snapshot_digest=source["snapshot_digest"],
        source_revision=source.get("revision"),
        policy_digest=policy_digest,
        scope_digest=_json_digest({"assessment_id": assessment_id}),
        producer_id=PRODUCER_ID,
        producer_versions=frozenset({__version__}),
        producer_implementation_digest=_producer_digest(),
        recovery_action=f"fettle assurance begin --session {assessment_id}",
    )
    result = validate_artifact(content, context)
    if result.validity != Validity.VALID:
        reason = (
            "assessment start has wrong assessment identity"
            if result.validity == Validity.WRONG_SCOPE
            else f"assessment start evidence is {result.validity.value}"
        )
        return result.validity, None, reason
    try:
        from fettle.evidence import parse_artifact

        artifact = parse_artifact(content)
    except (TypeError, ValueError):
        return Validity.MALFORMED, None, "assessment start evidence is malformed"
    if artifact.payload.get("assessment_id") != assessment_id:
        return Validity.WRONG_SCOPE, None, "assessment start has wrong assessment identity"
    try:
        nonce_digest = _assessment_nonce_digest()
    except ValueError as exc:
        return Validity.WRONG_SCOPE, None, str(exc)
    if artifact.payload.get("assessment_nonce_digest") != nonce_digest:
        return Validity.WRONG_SCOPE, None, "assessment start has wrong run identity"
    if artifact.payload.get("root_identity") != _root_identity(root):
        return Validity.WRONG_SOURCE, None, "assessment start has wrong repository identity"
    try:
        state_identity = _state_root_identity()
    except OSError:
        return Validity.UNAVAILABLE, None, "assessment state root identity is unavailable"
    if artifact.payload.get("state_root_identity") != state_identity:
        return Validity.WRONG_SOURCE, None, "assessment start has wrong state root identity"
    if not assessment_root_is_isolated(assessment_id):
        return Validity.UNAVAILABLE, None, "assessment requires an isolated state root"
    return Validity.VALID, artifact, ""
