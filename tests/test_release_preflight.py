"""Executable contract for the unified release preflight script."""

import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "release_preflight.sh"
CONDITIONS = 'python -m fettle.release_conditions "${RELEASE_CONDITION_ARGS[@]}"'
HISTORY_REPLAY = "FETTLE_REQUIRE_RELEASE_HISTORY=1 python -m pytest"


def test_preflight_keeps_one_policy_context_for_all_producers():
    script = SCRIPT.read_text(encoding="utf-8")

    assert "load_config(\".\", strict=True)" in script
    assert "write_capsule(policy" in script
    assert 'export FETTLE_POLICY_CAPSULE' in script
    assert "env -u FETTLE_POLICY_CAPSULE" not in script
    assert script.index("FETTLE_POLICY_CAPSULE=$(FETTLE_STATE_DIR=") < script.index(
        'fettle assurance begin --session "$ASSESSMENT_ID"'
    )
    assert script.index("assurance begin") < script.index("fettle verify --full")
    assert script.index("fettle verify --full") < script.index("fettle.security_review")
    assert script.index("fettle.security_review") < script.index("fettle ledger anchor")
    assert script.index("fettle ledger anchor") < script.index(
        "fettle assurance --policy production --json"
    )


def test_preflight_owns_commit_conditions_and_type_ratchet_before_assurance():
    script = SCRIPT.read_text(encoding="utf-8")
    type_ratchet = "python -m fettle.quality_ratchet types --policy .github/quality-ratchet.json"

    assert script.count(CONDITIONS) == 1
    assert script.count(HISTORY_REPLAY) == 1
    assert "test_real_release_history_replays_incident_and_repair" in script
    assert script.count(type_ratchet) == 1
    assert (
        script.index(HISTORY_REPLAY)
        < script.index(CONDITIONS)
        < script.index(type_ratchet)
        < script.index("assurance begin")
    )


def test_preflight_requires_fresh_explicit_state_and_assessment_identity():
    script = SCRIPT.read_text(encoding="utf-8")

    assert "ASSESSMENT_ID=$1" in script
    assert 'FETTLE_STATE_DIR must name a fresh isolated state root' in script
    assert 'FETTLE_STATE_DIR must be empty before release preflight' in script
    assert 'export FETTLE_ASSESSMENT_ID="$ASSESSMENT_ID"' in script
    assert "FETTLE_ASSESSMENT_NONCE" in script
    assert "unset FETTLE_SESSION_ID" not in script
    assert "unset CLAUDE_SESSION_ID" not in script
    assert "unset OPENCODE_SESSION_ID" not in script


def test_suite_does_not_inherit_release_assessment_context():
    assert {
        "FETTLE_STATE_DIR",
        "FETTLE_POLICY_CAPSULE",
        "FETTLE_ASSESSMENT_ID",
        "FETTLE_ASSESSMENT_NONCE",
    }.isdisjoint(os.environ)


def _run_preflight(
    tmp_path: Path, *, failing_stage: str = "", release_version: str = "",
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    commands = tmp_path / "bin"
    commands.mkdir()
    log = tmp_path / "calls.log"
    python = commands / "python"
    python.write_text(
        "#!/usr/bin/env bash\n"
        "if [[ \"$*\" == *secrets.token_hex* ]]; then printf '%064d\\n' 0; "
        "elif [[ \"$*\" == *pytest* || \"$*\" == *fettle.release_conditions* || \"$*\" == *fettle.quality_ratchet* ]]; "
        "then printf '%s\\n' \"$*\" >> \"$CALLS_LOG\"; "
        "else printf '/tmp/policy-capsule.json\\n'; fi\n",
        encoding="utf-8",
    )
    fettle = commands / "fettle"
    fettle.write_text(
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' \"$*\" >> {log!s}\n"
        f"if [[ \"$*\" == \"{failing_stage}\" ]]; then exit 17; fi\n",
        encoding="utf-8",
    )
    python.chmod(0o755)
    fettle.chmod(0o755)
    env = {
        "PATH": f"{commands}:{os.environ['PATH']}",
        "FETTLE_STATE_DIR": str(tmp_path / "state"),
        "CALLS_LOG": str(log),
    }
    if release_version:
        env["RELEASE_VERSION"] = release_version
    result = subprocess.run(
        ["bash", str(SCRIPT), "release-test"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, calls


def test_preflight_executes_all_stages_in_order(tmp_path):
    result, calls = _run_preflight(tmp_path)

    assert result.returncode == 0, result.stderr
    assert calls == [
        "-m pytest tests/test_release_conditions.py -q -k test_real_release_history_replays_incident_and_repair",
        "-m fettle.release_conditions --root .",
        "-m fettle.quality_ratchet types --policy .github/quality-ratchet.json",
        "assurance begin --session release-test --root . --json",
        "verify --full",
        "ledger anchor",
        "assurance --policy production --json",
    ]


def test_preflight_forwards_tag_release_version_to_shared_condition_check(tmp_path):
    result, calls = _run_preflight(tmp_path, release_version="1.15.0")

    assert result.returncode == 0, result.stderr
    assert calls[1] == "-m fettle.release_conditions --root . --expected-version 1.15.0"


def test_preflight_stops_after_failure_and_closes_visible_stage(tmp_path):
    result, calls = _run_preflight(tmp_path, failing_stage="verify --full")

    assert result.returncode == 17
    assert calls == [
        "-m pytest tests/test_release_conditions.py -q -k test_real_release_history_replays_incident_and_repair",
        "-m fettle.release_conditions --root .",
        "-m fettle.quality_ratchet types --policy .github/quality-ratchet.json",
        "assurance begin --session release-test --root . --json",
        "verify --full",
    ]
    assert "Verify full behavior failed" in result.stderr
    assert result.stdout.count("::endgroup::") == 5
