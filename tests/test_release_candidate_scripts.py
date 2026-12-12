"""Parity contracts for release and no-publish rehearsal candidate checks."""

from pathlib import Path


ROOT = Path(__file__).parent.parent
WHEEL_VERIFIER = ROOT / "scripts" / "verify_release_wheel.sh"


def test_candidate_script_covers_build_installs_and_host_artifact():
    script = (ROOT / "scripts" / "release_candidate.sh").read_text(encoding="utf-8")
    normalized = " ".join(script.replace("\\\n", " ").split())

    assert "python -m pytest tests/" in script
    assert "fettle completion validate" in script
    assert "python -m build" in script
    assert "RUN_ROOT=$(mktemp -d" in script
    assert "trap 'rm -rf \"$RUN_ROOT\"' EXIT" in script
    assert "dist/*.whl" in script
    assert 'cp scripts/verify_release_wheel.sh artifact-contract/' in script
    assert (
        'bash artifact-contract/verify_release_wheel.sh "$WHEEL" "$RUN_ROOT/smoke" '
        "artifact-contract/wheel.sha256"
    ) in normalized
    assert '"${WHEEL}[all]"' in script
    assert "pipx install" in script
    assert "installed_artifact_canary" in script
    assert "dist/*.tar.gz" in script
    assert "cyclonedx-py environment" in script


def test_shared_wheel_verifier_installs_dependencies_and_runs_public_command():
    script = WHEEL_VERIFIER.read_text(encoding="utf-8")

    assert '"$VENV/bin/pip" install --quiet "$WHEEL"' in script
    assert "--no-deps" not in script
    assert 'PYTHON=${PYTHON:-python}' in script
    assert '"$PYTHON" -m venv "$VENV"' in script
    assert "EXPECTED=$(awk 'NF {print $1; exit}' \"$DIGEST\")" in script
    assert "sha256sum -c -" in script
    assert 'PATH="$VENV/bin:$PATH" "$VENV/bin/fettle" --version' in script
    assert 'PATH="$VENV/bin:$PATH" "$VENV/bin/fettle" demo' in script


def test_host_validator_uses_candidate_contract():
    script = (ROOT / "scripts" / "validate_candidate_host_evidence.sh").read_text(
        encoding="utf-8",
    )

    assert "python -S -" in script
    assert "validate_candidate_evidence" in script
    assert 'Path("artifact-contract/candidate.json")' in script
    assert "if not result.ok" in script
