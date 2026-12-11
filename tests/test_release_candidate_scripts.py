"""Parity contracts for release and no-publish rehearsal candidate checks."""

from pathlib import Path


ROOT = Path(__file__).parent.parent


def test_candidate_script_covers_build_installs_and_host_artifact():
    script = (ROOT / "scripts" / "release_candidate.sh").read_text(encoding="utf-8")

    assert "python -m pytest tests/" in script
    assert "fettle completion validate" in script
    assert "python -m build" in script
    assert "RUN_ROOT=$(mktemp -d" in script
    assert "trap 'rm -rf \"$RUN_ROOT\"' EXIT" in script
    assert "dist/*.whl" in script
    assert '"${WHEEL}[all]"' in script
    assert "pipx install" in script
    assert "installed_artifact_canary" in script
    assert "dist/*.tar.gz" in script
    assert "cyclonedx-py environment" in script


def test_host_validator_uses_candidate_contract():
    script = (ROOT / "scripts" / "validate_candidate_host_evidence.sh").read_text(
        encoding="utf-8",
    )

    assert "python -S -" in script
    assert "validate_candidate_evidence" in script
    assert 'Path("artifact-contract/candidate.json")' in script
    assert "if not result.ok" in script
