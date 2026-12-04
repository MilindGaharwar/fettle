"""Detect effective-policy changes during a hook session."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

from fettle.config import state_dir
from fettle.dispatcher_types import CheckResult
from fettle.trace import log_decision


def _digest(config: dict) -> str:
    return hashlib.sha256(
        json.dumps(config, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def status(session_id: str | None, config: dict) -> tuple[str, str, str, bool]:
    path = state_dir(session_id or "unknown") / "session-start.json"
    try:
        start = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        start = None
    current_gate = config.get("gates", {}).get("config_protect", {})
    current_enforces = bool(
        current_gate.get("enabled", False) and current_gate.get("mode") == "enforce"
    )
    if start is None:
        return "unknown", "", _digest(config), current_enforces
    before = start.get("policy_digest")
    after = _digest(config)
    start_enforces = bool(
        start.get("config_protect_enabled", False)
        and start.get("config_protect_mode") == "enforce"
    )
    if not isinstance(before, str) or not before:
        return "unknown", "", after, start_enforces or current_enforces
    return (
        "pass" if before == after else "changed",
        before,
        after,
        start_enforces or current_enforces,
    )


def _block_marker(session_id: str | None, current_digest: str) -> Path:
    return state_dir(session_id or "unknown") / f"policy-integrity-blocked-{current_digest}.json"


def _valid_session_id(session_id: str | None) -> bool:
    return bool(session_id) and all(character.isalnum() or character in "-_" for character in session_id)


def _read_marker(path: Path) -> dict:
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        details = os.fstat(descriptor)
        if not stat.S_ISREG(details.st_mode) or details.st_size > 256:
            raise OSError("policy-integrity block marker is not a bounded regular file")
        content = os.read(descriptor, 257)
        if len(content) > 256:
            raise OSError("policy-integrity block marker is too large")
        return json.loads(content.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError, TypeError) as exc:
        raise OSError("policy-integrity block marker is unavailable") from exc
    finally:
        os.close(descriptor)


def _record_first_block(session_id: str | None, current_digest: str) -> bool:
    """Return True only after durably recording the first block for this digest."""
    path = _block_marker(session_id, current_digest)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        try:
            existing = _read_marker(path)
        except OSError as exc:
            raise OSError("policy-integrity block marker is unavailable") from exc
        if existing != {"current_digest": current_digest}:
            raise OSError("policy-integrity block marker is invalid") from None
        return False
    except OSError:
        raise
    try:
        payload = (json.dumps({"current_digest": current_digest}) + "\n").encode()
        offset = 0
        while offset < len(payload):
            written = os.write(descriptor, payload[offset:])
            if written <= 0:
                raise OSError("policy-integrity block marker write made no progress")
            offset += written
        os.fsync(descriptor)
    except BaseException:
        os.close(descriptor)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    os.close(descriptor)
    return True


def _trace(ctx, decision: str, before: str, after: str) -> bool:
    return log_decision(
        hook="policy_integrity",
        status=decision,
        findings=[{
            "code": "POLICY_INTEGRITY_CHANGED",
            "detail": f"session_start_digest={before or 'unknown'} current_digest={after}",
            "blocking": decision == "block",
        }],
        session_id=ctx.session_id or "",
        root=str(ctx.cwd),
    )


def _discard_marker(session_id: str | None, current_digest: str) -> None:
    try:
        _block_marker(session_id, current_digest).unlink(missing_ok=True)
    except OSError:
        pass


def run_check(ctx):
    current, before, after, enforce = status(ctx.session_id, ctx.config)
    if current == "pass":
        return CheckResult.allow()
    message = (
        "Config protection: the effective policy changed during this session. "
        "The agent cannot accept this change. The repository owner must run "
        "`fettle config --explain` and start a new session to accept it."
        if current == "changed"
        else "Config protection: policy integrity evidence is unavailable. "
        "Run `fettle doctor`."
    )
    decision = "advisory"
    first_block_recorded = False
    valid_session = _valid_session_id(ctx.session_id)
    if enforce and ctx.input.raw.get("stop_hook_active") is not True:
        try:
            first_block_recorded = valid_session and _record_first_block(ctx.session_id, after)
            decision = "block" if first_block_recorded or not valid_session else "advisory"
        except OSError:
            decision = "block"
    try:
        traced = _trace(ctx, decision, before, after)
    except BaseException as exc:
        if first_block_recorded:
            _discard_marker(ctx.session_id, after)
        if not isinstance(exc, Exception):
            raise
        traced = False
    if first_block_recorded and not traced:
        _discard_marker(ctx.session_id, after)
    return CheckResult.block(message) if decision == "block" else CheckResult.advisory(message)
