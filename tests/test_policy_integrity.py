"""E4a — policy-integrity Stop convergence contracts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from fettle.config import state_dir
from fettle.dispatcher_types import HookContext, HookInput
from fettle.edit_journal import record_session_start
from fettle.policy_integrity import run_check


def _digest(config: dict) -> str:
    return hashlib.sha256(
        json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _config(mode: str = "enforce", lint_mode: str = "advisory") -> dict:
    return {"gates": {
        "config_protect": {"enabled": True, "mode": mode},
        "lint": {"enabled": True, "mode": lint_mode},
    }}


def _context(root: Path, session: str, config: dict, *, active: bool = False) -> HookContext:
    return HookContext(
        HookInput("Stop", None, {}, root, session, {"stop_hook_active": active}),
        config,
        root,
        0.0,
        999999999.0,
    )


def _start(root: Path, session: str, config: dict, *, mode: str = "enforce") -> None:
    record_session_start(
        session,
        root,
        _digest(config),
        config_protect_enabled=True,
        config_protect_mode=mode,
    )


def test_l1_unchanged_enforced_policy_allows_stop(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    config = _config()
    _start(root, "l1", config)

    result = run_check(_context(root, "l1", config))

    assert result.decision.value == "allow"
    assert result.message is None


def test_l2_l3_l4_changed_digest_blocks_once_then_advises(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    _start(root, "l234", original)

    first = run_check(_context(root, "l234", changed))
    active = run_check(_context(root, "l234", changed, active=True))
    repeated = run_check(_context(root, "l234", changed))

    assert first.decision.value == "block"
    assert active.decision.value == "advisory"
    assert repeated.decision.value == "advisory"
    assert first.message.startswith("Config protection:")
    assert "effective policy changed during this session" in first.message
    assert "agent cannot accept" in first.message
    assert "`fettle config --explain`" in first.message
    assert "start a new session" in first.message
    assert active.message == repeated.message == first.message


def test_l3_active_first_stop_does_not_consume_the_block(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    _start(root, "l3-active-first", original)

    active = run_check(_context(root, "l3-active-first", changed, active=True))
    inactive = run_check(_context(root, "l3-active-first", changed))

    assert active.decision.value == "advisory"
    assert inactive.decision.value == "block"


def test_l5_each_new_changed_digest_blocks_once(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    second = _config(lint_mode="enforce")
    third = {**second, "extra": "third-digest"}
    _start(root, "l5", original)

    assert run_check(_context(root, "l5", second)).decision.value == "block"
    assert run_check(_context(root, "l5", second)).decision.value == "advisory"
    assert run_check(_context(root, "l5", third)).decision.value == "block"
    assert run_check(_context(root, "l5", third)).decision.value == "advisory"


def test_l6_restored_policy_allows_without_message(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    _start(root, "l6", original)
    run_check(_context(root, "l6", _config(lint_mode="enforce")))

    restored = run_check(_context(root, "l6", original))

    assert restored.decision.value == "allow"
    assert restored.message is None


@pytest.mark.parametrize("record", ("missing", "unreadable"))
def test_l7_unavailable_start_evidence_blocks_once_without_creating_it(
    tmp_path, monkeypatch, record,
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    config = _config()
    start = state_dir(f"l7-{record}") / "session-start.json"
    if record == "unreadable":
        start.write_text("not json", encoding="utf-8")

    first = run_check(_context(root, f"l7-{record}", config))
    repeated = run_check(_context(root, f"l7-{record}", config))

    assert first.decision.value == "block"
    assert repeated.decision.value == "advisory"
    assert first.message.startswith("Config protection:")
    assert "policy integrity evidence is unavailable" in first.message
    assert "`fettle doctor`" in first.message
    if record == "missing":
        assert not start.exists()
    else:
        assert start.read_text(encoding="utf-8") == "not json"


def test_l8_advisory_mode_advises_on_every_changed_stop(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config(mode="advisory")
    changed = _config(mode="advisory", lint_mode="enforce")
    _start(root, "l8", original, mode="advisory")

    assert run_check(_context(root, "l8", changed)).decision.value == "advisory"
    assert run_check(_context(root, "l8", changed)).decision.value == "advisory"


def test_l9_every_changed_decision_traces_gate_and_both_digests(tmp_path, monkeypatch):
    state = tmp_path / "state"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    _start(root, "l9", original)

    run_check(_context(root, "l9", changed))
    run_check(_context(root, "l9", changed))

    entries = [json.loads(line) for line in (state / "fettle" / "trace.jsonl").read_text().splitlines()]
    assert [entry["hook"] for entry in entries] == ["policy_integrity", "policy_integrity"]
    assert [entry["status"] for entry in entries] == ["block", "advisory"]
    expected = f"session_start_digest={_digest(original)} current_digest={_digest(changed)}"
    assert all(entry["findings"][0]["detail"] == expected for entry in entries)


def test_l10_marker_write_failure_blocks_unless_stop_is_already_active(
    tmp_path, monkeypatch,
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    _start(root, "l10", original)

    def fail_open(*_args, **_kwargs):
        raise OSError("state unavailable")

    monkeypatch.setattr("fettle.policy_integrity.os.open", fail_open)

    assert run_check(_context(root, "l10", changed)).decision.value == "block"
    assert run_check(_context(root, "l10", changed, active=True)).decision.value == "advisory"


def test_l10_invalid_existing_marker_remains_a_block(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    _start(root, "l10-invalid", original)
    marker = state_dir("l10-invalid") / f"policy-integrity-blocked-{_digest(changed)}.json"
    marker.write_text("partial", encoding="utf-8")

    result = run_check(_context(root, "l10-invalid", changed))

    assert result.decision.value == "block"


def test_l10_first_block_trace_failure_does_not_consume_the_block(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    _start(root, "l10-trace", original)
    monkeypatch.setattr("fettle.policy_integrity._trace", lambda *_args: False)

    first = run_check(_context(root, "l10-trace", changed))
    second = run_check(_context(root, "l10-trace", changed))

    assert first.decision.value == "block"
    assert second.decision.value == "block"


def test_l10_trace_interrupt_propagates_without_consuming_the_block(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    session = "l10-trace-interrupt"
    _start(root, session, original)

    def interrupt(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr("fettle.policy_integrity._trace", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run_check(_context(root, session, changed))
    marker = state_dir(session) / f"policy-integrity-blocked-{_digest(changed)}.json"
    assert not marker.exists()

    monkeypatch.undo()
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert run_check(_context(root, session, changed)).decision.value == "block"


@pytest.mark.parametrize("failure", ("write", "fsync"))
@pytest.mark.parametrize("active", (False, True))
def test_l10_write_phase_failure_is_bounded_and_leaves_no_marker(
    tmp_path, monkeypatch, failure, active,
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    session = f"l10-{failure}-{active}"
    _start(root, session, original)

    def fail(*_args, **_kwargs):
        raise OSError("state unavailable")

    monkeypatch.setattr(f"fettle.policy_integrity.os.{failure}", fail)
    result = run_check(_context(root, session, changed, active=active))
    marker = state_dir(session) / f"policy-integrity-blocked-{_digest(changed)}.json"

    assert result.decision.value == ("advisory" if active else "block")
    assert not marker.exists()


@pytest.mark.parametrize("session", (None, "", "../shared", "a/b", "a\\b"))
def test_invalid_session_id_never_converges_through_shared_state(
    tmp_path, monkeypatch, session,
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    changed = _config(lint_mode="enforce")

    first = run_check(_context(root, session, changed))
    second = run_check(_context(root, session, changed))

    assert first.decision.value == "block"
    assert second.decision.value == "block"


def test_non_regular_existing_marker_remains_a_block(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    original = _config()
    changed = _config(lint_mode="enforce")
    _start(root, "l10-symlink", original)
    marker = state_dir("l10-symlink") / f"policy-integrity-blocked-{_digest(changed)}.json"
    target = marker.with_name("forged.json")
    target.write_text(json.dumps({"current_digest": _digest(changed)}), encoding="utf-8")
    marker.symlink_to(target)

    result = run_check(_context(root, "l10-symlink", changed))

    assert result.decision.value == "block"
