"""Reporting-only mutation runner timing plugin tests."""

import json

from fettle import mutation_timing


def test_timing_plugin_appends_elapsed_record_without_changing_exit_status(tmp_path, monkeypatch):
    ledger = tmp_path / "timing.jsonl"
    monkeypatch.setenv("FETTLE_MUTATION_TIMING_LEDGER", str(ledger))
    monkeypatch.setattr(mutation_timing.time, "monotonic_ns", lambda: 1_000_000_000)
    mutation_timing.pytest_sessionstart(None)
    monkeypatch.setattr(mutation_timing.time, "monotonic_ns", lambda: 1_025_000_000)

    result = mutation_timing.pytest_sessionfinish(None, 1)

    assert result is None
    record = json.loads(ledger.read_text())
    assert record["schema_version"] == "1"
    assert record["duration_ms"] == 25
    assert record["exit_code"] == 1


def test_timing_plugin_write_failure_does_not_change_test_verdict(tmp_path, monkeypatch):
    monkeypatch.setenv("FETTLE_MUTATION_TIMING_LEDGER", str(tmp_path / "missing/timing.jsonl"))
    monkeypatch.setattr(mutation_timing.time, "monotonic_ns", lambda: 1)
    mutation_timing.pytest_sessionstart(None)

    assert mutation_timing.pytest_sessionfinish(None, 0) is None
