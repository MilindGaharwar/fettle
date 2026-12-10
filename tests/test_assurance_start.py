"""Q1 scenarios for fail-closed non-hook Assurance assessment starts."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from fettle.assurance import build_assurance_record
from fettle.config import load_config, state_dir


@pytest.fixture(autouse=True)
def _outside_hook_session(monkeypatch):
    for name in ("FETTLE_SESSION_ID", "CLAUDE_SESSION_ID", "OPENCODE_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FETTLE_ASSESSMENT_NONCE", "a" * 64)


def _init_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(
        ["git", "-C", str(root), "config", "user.email", "test@fettle.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(root), "config", "user.name", "Fettle Test"], check=True,
    )
    (root / ".gitignore").write_text(".fettle/\n", encoding="utf-8")
    (root / "README.md").write_text("release candidate\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "candidate"], check=True)
    return root


def _write_verify(root: Path, monkeypatch: pytest.MonkeyPatch, assessment_id: str) -> None:
    from fettle.verify_gate import _capture_post_run_state, _capture_pre_run_state, _write_stamp

    monkeypatch.setenv("FETTLE_ASSESSMENT_ID", assessment_id)
    stamp = {
        "ok": True,
        "session_id": "",
        "head_sha": subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "result_state": "pass",
        "exit_code": 0,
        "command": "pytest -q",
        "argv": ["pytest", "-q"],
        "tests": {"collected": 1, "executed": 1, "passed": 1, "failed": 0, "errors": 0, "skipped": 0},
        "error": "",
        "scope": "full",
        "impacted": [],
    }
    _capture_pre_run_state(str(root), stamp)
    _capture_post_run_state(str(root), stamp)
    _write_stamp(str(root), stamp, load_config(str(root), strict=True))


@pytest.mark.parametrize(
    ("relative", "content"),
    (
        ("session-start.json", "{}\n"),
        ("edits.jsonl", "{}\n"),
        ("trace.jsonl", "{}\n"),
        ("prior.evidence.json", "{}\n"),
        ("nested/unknown-state", "retained\n"),
    ),
)
def test_begin_refuses_any_existing_session_state_without_changing_bytes(
    tmp_path, monkeypatch, relative, content,
):
    from fettle.assurance_start import begin_assessment

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    session = state_dir("release-1")
    existing = session / relative
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text(content, encoding="utf-8")
    before = {path.relative_to(session): path.read_bytes() for path in session.rglob("*") if path.is_file()}

    result = begin_assessment(root, "release-1")

    after = {path.relative_to(session): path.read_bytes() for path in session.rglob("*") if path.is_file()}
    assert result["status"] == "refused"
    assert "not empty" in result["message"]
    assert after == before


@pytest.mark.parametrize(
    ("relative", "content"),
    (
        ("hook-session/session-start.json", '{"policy_digest":"sha256:different"}\n'),
        ("session-start.json", '{"policy_digest":"sha256:different"}\n'),
        ("hook-session/session-start.json", "{malformed\n"),
        ("hook-session/edits.jsonl", "{}\n"),
        ("hook-session", None),
    ),
)
def test_begin_refuses_state_anywhere_in_root_without_changing_bytes(
    tmp_path, monkeypatch, relative, content,
):
    from fettle.assurance_start import assessment_start_path, begin_assessment

    state = tmp_path / "state"
    monkeypatch.setenv("FETTLE_STATE_DIR", str(state))
    root = _init_repo(tmp_path)
    existing = state / relative
    if content is None:
        existing.mkdir(parents=True)
    else:
        existing.parent.mkdir(parents=True, exist_ok=True)
        existing.write_text(content, encoding="utf-8")
    before = {
        path.relative_to(state): path.read_bytes()
        for path in state.rglob("*")
        if path.is_file()
    }

    result = begin_assessment(root, "release-1")

    after = {
        path.relative_to(state): path.read_bytes()
        for path in state.rglob("*")
        if path.is_file()
    }
    assert result["status"] == "refused"
    assert "isolated state root" in result["message"]
    assert after == before
    assert not assessment_start_path("release-1").exists()


def test_second_begin_refuses_and_preserves_original_artifact(tmp_path, monkeypatch):
    from fettle.assurance_start import assessment_start_path, begin_assessment

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)

    first = begin_assessment(root, "release-1")
    path = assessment_start_path("release-1")
    original = path.read_bytes()
    second = begin_assessment(root, "release-1")

    assert first["status"] == "completed"
    assert second["status"] == "refused"
    assert path.read_bytes() == original


def test_begin_refuses_session_symlink_without_touching_target(tmp_path, monkeypatch):
    from fettle.assurance_start import begin_assessment

    state = tmp_path / "state"
    target = tmp_path / "outside"
    state.mkdir()
    target.mkdir()
    marker = target / "owner-data"
    marker.write_text("keep\n", encoding="utf-8")
    (state / "release-1").symlink_to(target, target_is_directory=True)
    monkeypatch.setenv("FETTLE_STATE_DIR", str(state))
    root = _init_repo(tmp_path)

    result = begin_assessment(root, "release-1")

    assert result["status"] == "refused"
    assert "symbolic link" in result["message"]
    assert marker.read_text(encoding="utf-8") == "keep\n"
    assert sorted(path.name for path in target.iterdir()) == ["owner-data"]


def test_begin_refuses_session_replaced_by_symlink_during_reservation(tmp_path, monkeypatch):
    import fettle.assurance_start as assurance_start

    state = tmp_path / "state"
    target = tmp_path / "outside"
    state.mkdir()
    target.mkdir()
    marker = target / "owner-data"
    marker.write_text("keep\n", encoding="utf-8")
    monkeypatch.setenv("FETTLE_STATE_DIR", str(state))
    root = _init_repo(tmp_path)
    real_open = assurance_start._open_session_directory

    def replace_then_open(path: Path) -> int:
        path.rmdir()
        path.symlink_to(target, target_is_directory=True)
        return real_open(path)

    monkeypatch.setattr(assurance_start, "_open_session_directory", replace_then_open)

    result = assurance_start.begin_assessment(root, "release-1")

    assert result["status"] == "refused"
    assert "symbolic link" in result["message"]
    assert marker.read_text(encoding="utf-8") == "keep\n"
    assert sorted(path.name for path in target.iterdir()) == ["owner-data"]


def test_begin_refuses_and_cleans_up_when_foreign_state_appears_during_reservation(
    tmp_path, monkeypatch,
):
    import fettle.assurance_start as assurance_start

    state = tmp_path / "state"
    monkeypatch.setenv("FETTLE_STATE_DIR", str(state))
    root = _init_repo(tmp_path)
    real_open = assurance_start._open_session_directory

    def contaminate_then_open(path: Path) -> int:
        foreign = state / "hook-session" / "session-start.json"
        foreign.parent.mkdir()
        foreign.write_text('{"policy_digest":"sha256:different"}\n', encoding="utf-8")
        return real_open(path)

    monkeypatch.setattr(assurance_start, "_open_session_directory", contaminate_then_open)

    result = assurance_start.begin_assessment(root, "release-1")

    assert result["status"] == "refused"
    assert "isolated state root" in result["message"]
    assert not (state / "release-1").exists()
    assert (state / "hook-session" / "session-start.json").is_file()


@pytest.mark.parametrize(
    "variable", ("FETTLE_SESSION_ID", "CLAUDE_SESSION_ID", "OPENCODE_SESSION_ID"),
)
def test_begin_refuses_governed_hook_session(tmp_path, monkeypatch, variable):
    from fettle.assurance_start import assessment_start_path, begin_assessment

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv(variable, "governed-session")
    root = _init_repo(tmp_path)

    result = begin_assessment(root, "release-1")

    assert result["status"] == "refused"
    assert "governed hook session" in result["message"]
    assert not assessment_start_path("release-1").exists()


def test_begin_cli_requires_explicit_session(tmp_path, monkeypatch, capsys):
    from fettle.cli import main

    monkeypatch.setattr(
        "sys.argv", ["fettle", "assurance", "begin", "--root", str(_init_repo(tmp_path))],
    )

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 2
    assert "--session is required" in capsys.readouterr().out


def test_assurance_accepts_start_before_verify_and_reports_distinct_producer(
    tmp_path, monkeypatch,
):
    from fettle.assurance_start import PRODUCER_ID, begin_assessment

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "release-1")["status"] == "completed"
    _write_verify(root, monkeypatch, "release-1")

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "PASS"
    assert dimension["producer"] == PRODUCER_ID
    assert PRODUCER_ID != "fettle.dispatcher.session-start"
    assert any(item["path"].endswith("assessment-start.evidence.json") for item in dimension["evidence"])


@pytest.mark.parametrize(
    ("relative", "content"),
    (
        ("hook-session/session-start.json", '{"policy_digest":"sha256:different"}\n'),
        ("session-start.json", '{"policy_digest":"sha256:different"}\n'),
        ("hook-session/session-start.json", "{malformed\n"),
        ("hook-session/edits.jsonl", "{}\n"),
        ("hook-session", None),
    ),
)
def test_assurance_returns_unknown_when_foreign_state_appears_after_begin(
    tmp_path, monkeypatch, relative, content,
):
    from fettle.assurance_start import begin_assessment

    state = tmp_path / "state"
    monkeypatch.setenv("FETTLE_STATE_DIR", str(state))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "release-1")["status"] == "completed"
    _write_verify(root, monkeypatch, "release-1")
    foreign = state / relative
    if content is None:
        foreign.mkdir(parents=True)
    else:
        foreign.parent.mkdir(parents=True, exist_ok=True)
        foreign.write_text(content, encoding="utf-8")

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "UNKNOWN"
    assert dimension["reason"] == "assessment requires an isolated state root"


def test_assurance_returns_unknown_when_foreign_state_appears_during_validation(
    tmp_path, monkeypatch,
):
    import fettle.assurance_start as assurance_start

    state = tmp_path / "state"
    monkeypatch.setenv("FETTLE_STATE_DIR", str(state))
    root = _init_repo(tmp_path)
    assert assurance_start.begin_assessment(root, "release-1")["status"] == "completed"
    _write_verify(root, monkeypatch, "release-1")
    real_source = assurance_start._source

    def contaminate_during_validation(repository: Path):
        result = real_source(repository)
        foreign = state / "hook-session" / "session-start.json"
        foreign.parent.mkdir()
        foreign.write_text('{"policy_digest":"sha256:different"}\n', encoding="utf-8")
        return result

    monkeypatch.setattr(assurance_start, "_source", contaminate_during_validation)

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "UNKNOWN"
    assert dimension["reason"] == "assessment requires an isolated state root"


def test_verify_with_assessment_id_and_missing_nonce_names_nonce(tmp_path, monkeypatch):
    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("FETTLE_ASSESSMENT_NONCE")
    root = _init_repo(tmp_path)

    _write_verify(root, monkeypatch, "release-1")

    stamp = json.loads((root / ".fettle" / "verify.json").read_text(encoding="utf-8"))
    assert stamp["ok"] is False
    assert stamp["canonical_evidence_error"] == "unavailable"
    assert "FETTLE_ASSESSMENT_NONCE" in stamp["error"]


def test_human_assurance_output_names_assessment_start_producer(tmp_path, monkeypatch, capsys):
    from argparse import Namespace

    from fettle.assurance_start import PRODUCER_ID, begin_assessment
    from fettle.cli import cmd_assurance

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "release-1")["status"] == "completed"
    _write_verify(root, monkeypatch, "release-1")

    cmd_assurance(Namespace(root=str(root), json=False, policy=None, assurance_action=None))

    output = capsys.readouterr().out
    assert "policy_integrity" in output
    assert f"Producer: {PRODUCER_ID}" in output


def test_assurance_rejects_start_after_verification(tmp_path, monkeypatch):
    import fettle.assurance_start as assurance_start

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    _write_verify(root, monkeypatch, "release-1")
    future = datetime.now(UTC) + timedelta(hours=1)
    monkeypatch.setattr(assurance_start, "_now", lambda: future)
    assert assurance_start.begin_assessment(root, "release-1")["status"] == "completed"

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "UNKNOWN"
    assert "must precede verification" in dimension["reason"]


def test_policy_integrity_rejects_tampered_verification_time(tmp_path, monkeypatch):
    from fettle.assurance_start import begin_assessment
    from fettle.evidence import canonical_json, parse_artifact

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "release-1")["status"] == "completed"
    _write_verify(root, monkeypatch, "release-1")
    path = root / ".fettle" / "verify-evidence.json"
    evidence = json.loads(path.read_text(encoding="utf-8"))
    evidence["payload"]["verification_observed_at"] = "2099-01-01T00:00:00Z"
    path.write_text(canonical_json(evidence), encoding="utf-8")

    with pytest.raises(ValueError, match="digest does not match content"):
        parse_artifact(path.read_bytes())
    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "UNKNOWN"
    assert "canonical verification evidence is" in dimension["reason"]


def test_assurance_rejects_policy_change_between_begin_and_verify(tmp_path, monkeypatch):
    from fettle.assurance_start import begin_assessment
    from fettle.policy_capsule import write_capsule

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "release-1")["status"] == "completed"
    changed = load_config(str(root), strict=True)
    changed["gates"]["lint"]["mode"] = "enforce"
    capsule_state = tmp_path / "capsule-state"
    monkeypatch.setenv("FETTLE_STATE_DIR", str(capsule_state))
    capsule = write_capsule(changed, {"actor": "test", "workflow": "release"})
    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv(
        "FETTLE_POLICY_CAPSULE",
        str(capsule),
    )
    _write_verify(root, monkeypatch, "release-1")

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "FAIL"
    assert "policy changed" in dimension["reason"]


def test_assurance_rejects_start_from_earlier_assessment_run(tmp_path, monkeypatch):
    from fettle.assurance_start import assessment_start_path, begin_assessment

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "earlier-run")["status"] == "completed"
    stale = assessment_start_path("earlier-run").read_bytes()
    assessment_start_path("earlier-run").unlink()
    assessment_start_path("earlier-run").parent.rmdir()
    current = assessment_start_path("current-run")
    current.parent.mkdir(parents=True)
    current.write_bytes(stale)
    _write_verify(root, monkeypatch, "current-run")

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "UNKNOWN"
    assert "assessment identity" in dimension["reason"]


def test_assurance_rejects_stale_same_id_evidence_without_original_run_nonce(
    tmp_path, monkeypatch,
):
    from fettle.assurance_start import begin_assessment

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "release-1")["status"] == "completed"
    _write_verify(root, monkeypatch, "release-1")
    monkeypatch.setenv("FETTLE_ASSESSMENT_NONCE", "b" * 64)

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "UNKNOWN"
    assert "run identity" in dimension["reason"]


def test_assurance_rejects_start_transplanted_to_another_state_root(tmp_path, monkeypatch):
    from fettle.assurance_start import assessment_start_path, begin_assessment

    first_state = tmp_path / "state-one"
    monkeypatch.setenv("FETTLE_STATE_DIR", str(first_state))
    root = _init_repo(tmp_path)
    assert begin_assessment(root, "release-1")["status"] == "completed"
    transplanted = assessment_start_path("release-1").read_bytes()
    _write_verify(root, monkeypatch, "release-1")

    second_state = tmp_path / "state-two"
    monkeypatch.setenv("FETTLE_STATE_DIR", str(second_state))
    destination = assessment_start_path("release-1")
    destination.parent.mkdir(parents=True)
    destination.write_bytes(transplanted)

    dimension = build_assurance_record(str(root))["record"]["dimensions"]["policy_integrity"]

    assert dimension["status"] == "UNKNOWN"
    assert "state root identity" in dimension["reason"]


def test_start_artifact_binds_commit_policy_and_non_hook_producer(tmp_path, monkeypatch):
    from fettle.assurance_start import PRODUCER_ID, assessment_start_path, begin_assessment
    from fettle.evidence import parse_artifact

    monkeypatch.setenv("FETTLE_STATE_DIR", str(tmp_path / "state"))
    root = _init_repo(tmp_path)

    result = begin_assessment(root, "release-1")
    artifact = parse_artifact(assessment_start_path("release-1").read_bytes())
    head = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    assert result["status"] == "completed"
    assert artifact.producer["id"] == PRODUCER_ID
    assert artifact.source["revision"] == head
    assert artifact.policy_digest.startswith("sha256:")
    assert artifact.payload["assessment_id"] == "release-1"
    assert artifact.payload["root_identity"].startswith("sha256:")
    assert artifact.payload["state_root_identity"].startswith("sha256:")
