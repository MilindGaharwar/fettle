"""Reporting-only pytest timing hook for mutation test-runner invocations."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path


_started_ns: int | None = None


def pytest_sessionstart(session) -> None:
    """Start the elapsed clock without changing test collection or execution."""
    del session
    global _started_ns
    _started_ns = time.monotonic_ns()


def pytest_sessionfinish(session, exitstatus) -> None:
    """Append one bounded record; inability to report never changes pytest's verdict."""
    del session
    ledger = os.environ.get("FETTLE_MUTATION_TIMING_LEDGER")
    if not ledger or _started_ns is None:
        return
    record = {
        "schema_version": "1",
        "invocation_id": uuid.uuid4().hex,
        "duration_ms": max(0, round((time.monotonic_ns() - _started_ns) / 1_000_000)),
        "exit_code": int(exitstatus),
    }
    try:
        descriptor = os.open(Path(ledger), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(descriptor, (json.dumps(record, separators=(",", ":")) + "\n").encode())
        finally:
            os.close(descriptor)
    except (OSError, TypeError, ValueError):
        # This channel is reporting-only. The parent marks absent evidence indeterminate.
        return
