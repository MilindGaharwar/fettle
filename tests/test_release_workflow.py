"""Release workflow invariants for fail-closed publication."""

from pathlib import Path
import os
import subprocess
import sys
import zipfile

import pytest
import yaml


WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "release.yml"
CI_WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "ci.yml"
REHEARSAL_WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "release-rehearsal.yml"
ROOT = Path(__file__).parent.parent
CANDIDATE_SCRIPT = ROOT / "scripts" / "release_candidate.sh"
PREFLIGHT_SCRIPT = ROOT / "scripts" / "release_preflight.sh"
EXACT_CI_SCRIPT = ROOT / "scripts" / "require_exact_ci.sh"

NODE24_ACTIONS = {
    "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
    "actions/setup-python": "5fda3b95a4ea91299a34e894583c3862153e4b97",
    "actions/upload-artifact": "043fb46d1a93c77aae656e7c1c64a875d1fc6a0a",
    "actions/download-artifact": "3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c",
}


def _workflow() -> str:
    return WORKFLOW.read_text()


def _artifact_scripts(step):
    run = step.get("run", "")
    return {
        token for token in (
            "artifact-contract/verify_release_wheel.sh",
            "artifact-contract/verify_installed_governance.sh",
        ) if token in run
    }


def _assert_public_package_execution_has_candidate_twins(workflow):
    candidate = workflow["jobs"]["candidate-canary"]
    public = workflow["jobs"]["public-canary"]
    assert candidate["container"] == public["container"]
    candidate_scripts = set().union(*(_artifact_scripts(step) for step in candidate["steps"]))
    exempt_public_steps = {"Download and verify public PyPI wheel"}
    execution_tokens = (
        "artifact-contract/", "pip install", "pipx install", "python -m fettle",
        "/fettle", "fettle demo", "installed_artifact_canary",
    )
    exempt_execution_tokens = (
        "verify_release_wheel.sh", "verify_installed_governance.sh", "pip install",
        "pipx install", "python -m fettle", "/fettle", "fettle demo",
        "installed_artifact_canary",
    )
    for step in public["steps"]:
        if "run" not in step:
            continue
        if step.get("name") in exempt_public_steps:
            assert not any(token in step["run"] for token in exempt_execution_tokens), (
                f"public retrieval/digest exemption executes package code: {step.get('name')}"
            )
            continue
        if not any(token in step["run"] for token in execution_tokens):
            continue
        scripts = _artifact_scripts(step)
        assert scripts, f"public package execution lacks a transferred script: {step.get('name')}"
        assert scripts <= candidate_scripts, (
            f"public package execution lacks a candidate twin: {step.get('name')}"
        )


def test_candidate_host_evidence_gate_precedes_publish():
    workflow = yaml.safe_load(_workflow())
    jobs = workflow["jobs"]

    assert jobs["candidate-canary"]["needs"] == "build"
    assert jobs["host-evidence"]["needs"] == "candidate-canary"
    assert jobs["publish"]["needs"] == "host-evidence"
    script = "\n".join(
        step.get("run", "") for step in jobs["host-evidence"]["steps"]
        if isinstance(step, dict)
    )
    assert "bash scripts/validate_candidate_host_evidence.sh" in script


def test_candidate_host_evidence_validator_imports_without_site_packages():
    result = subprocess.run(
        [
            sys.executable, "-S", "-c",
            "from fettle.installed_artifact_contract import validate_candidate_evidence",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        env={"PATH": os.environ.get("PATH", "")},
    )

    assert result.returncode == 0, result.stderr


def test_host_observation_script_is_packaged_for_installed_cli():
    project = __import__("tomllib").loads((ROOT / "pyproject.toml").read_text())

    assert "observe_host.sh" in project["tool"]["setuptools"]["package-data"]["fettle"]


def test_repository_actions_use_immutable_node24_pins():
    action_files = [ROOT / "action.yml", *(ROOT / ".github" / "workflows").glob("*.yml")]
    contents = "\n".join(path.read_text(encoding="utf-8") for path in action_files)

    for action, sha in NODE24_ACTIONS.items():
        references = [line for line in contents.splitlines() if f"uses: {action}@" in line]
        assert references
        assert all(f"uses: {action}@{sha}" in line for line in references)


def test_release_preflight_blocks_build_and_publish():
    workflow = _workflow()

    assert "preflight:" in workflow
    assert "Verify exact commit CI succeeded" in workflow
    assert 'scripts/require_exact_ci.sh "$TARGET_SHA"' in workflow
    assert "head_sha=$TARGET_SHA" in EXACT_CI_SCRIPT.read_text(encoding="utf-8")
    assert "CONCLUSION" in EXACT_CI_SCRIPT.read_text(encoding="utf-8")
    assert "build:\n    needs: preflight" in workflow
    assert "candidate-canary:\n    needs: build" in workflow
    assert "host-evidence:\n    needs: candidate-canary" in workflow
    assert "publish:\n    needs: host-evidence" in workflow
    assert "public-canary:\n    needs: publish" in workflow
    assert "release:\n    needs: public-canary" in workflow


def test_release_prerequisites_are_checked_before_publication():
    workflow = _workflow()
    preflight = PREFLIGHT_SCRIPT.read_text(encoding="utf-8")

    assurance_check = workflow.index("Verify production Assurance policy")
    publish = workflow.index("pypa/gh-action-pypi-publish")
    assert assurance_check < workflow.index("  build:") < publish
    assert workflow.index("pytest==9.1.1", assurance_check) < workflow.index(
        "scripts/release_preflight.sh", assurance_check,
    )
    assert "fettle assurance begin" in preflight
    assert "fettle verify --full" in preflight
    assert "python -m fettle.security_review --path . --json" in preflight
    assert "fettle ledger anchor" in preflight
    assert "fettle assurance --policy production --json" in preflight


def test_commit_judgeable_release_conditions_exist_only_in_shared_preflight():
    release = _workflow()
    ci = CI_WORKFLOW.read_text(encoding="utf-8")
    rehearsal = REHEARSAL_WORKFLOW.read_text(encoding="utf-8")
    preflight = PREFLIGHT_SCRIPT.read_text(encoding="utf-8")
    shared_check = 'python -m fettle.release_conditions "${RELEASE_CONDITION_ARGS[@]}"'

    assert preflight.count(shared_check) == 1
    assert "scripts/release_preflight.sh" in release
    assert "scripts/release_preflight.sh" in ci
    assert "scripts/release_preflight.sh" in rehearsal
    for forbidden in (
        "Verify authored release notes",
        'test -f "docs/engagement/${GITHUB_REF_NAME}-release-notes.md"',
        "Missing authored release notes",
        "CITATION.cff",
        "CHANGELOG.md",
        "fettle/__init__.py",
    ):
        assert forbidden not in release

    workflow = yaml.safe_load(release)
    run_steps = {
        step["name"]: step["run"]
        for step in workflow["jobs"]["preflight"]["steps"]
        if "run" in step
    }
    assert set(run_steps) == {
        "Verify tag matches package version",
        "Verify production Assurance policy",
        "Verify exact commit CI succeeded",
    }
    assert "scripts/release_preflight.sh" in run_steps["Verify production Assurance policy"]
    assert "scripts/require_exact_ci.sh" in run_steps["Verify exact commit CI succeeded"]
    assert "GITHUB_REF_NAME" in run_steps["Verify tag matches package version"]


def test_release_checklist_names_every_shared_commit_condition():
    checklist = (ROOT / "docs" / "RELEASE_CHECKLIST.md").read_text(encoding="utf-8")

    assert "shared commit-condition check" in checklist
    assert "authored release notes" in checklist
    assert "versions agree across `pyproject.toml`, `fettle/__init__.py`, and" in checklist
    assert "`CITATION.cff`" in checklist
    assert "dated matching top `CHANGELOG.md` heading" in checklist


def test_release_and_main_rehearsal_share_exact_commit_ci_check():
    release = _workflow()
    rehearsal = REHEARSAL_WORKFLOW.read_text(encoding="utf-8")

    assert EXACT_CI_SCRIPT.exists()
    assert 'scripts/require_exact_ci.sh "$TARGET_SHA" --require-main' in release
    assert 'scripts/require_exact_ci.sh "$EXPECTED_SHA" --if-main' in rehearsal
    assert "head_sha=$TARGET_SHA" in EXACT_CI_SCRIPT.read_text(encoding="utf-8")
    assert "branch=main" in EXACT_CI_SCRIPT.read_text(encoding="utf-8")
    assert '.head_branch == "main"' in EXACT_CI_SCRIPT.read_text(encoding="utf-8")
    assert 'merge-base --is-ancestor "$TARGET_SHA" refs/remotes/origin/main' in (
        EXACT_CI_SCRIPT.read_text(encoding="utf-8")
    )


def _exact_ci_repository(tmp_path: Path) -> tuple[Path, str, str]:
    repository = tmp_path / "repo"
    repository.mkdir()
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    subprocess.run(
        ["git", "-C", str(repository), "config", "user.email", "test@fettle.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repository), "config", "user.name", "Fettle Test"],
        check=True,
    )
    (repository / "candidate").write_text("first\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "candidate"], check=True)
    subprocess.run(["git", "-C", str(repository), "commit", "-qm", "first"], check=True)
    first = subprocess.check_output(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True,
    ).strip()
    (repository / "candidate").write_text("second\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "commit", "-qam", "second"], check=True)
    second = subprocess.check_output(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True,
    ).strip()
    return repository, first, second


def test_exact_ci_rejects_commit_not_contained_in_main(tmp_path):
    repository, main_commit, audit_only_commit = _exact_ci_repository(tmp_path)
    subprocess.run(
        ["git", "-C", str(repository), "update-ref", "refs/remotes/origin/main", main_commit],
        check=True,
    )

    result = subprocess.run(
        ["bash", str(EXACT_CI_SCRIPT), audit_only_commit, "--require-main"],
        cwd=repository,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "is not contained in current main" in result.stderr


def test_exact_ci_checks_older_commit_still_contained_in_advanced_main(tmp_path):
    repository, candidate_commit, advanced_main = _exact_ci_repository(tmp_path)
    subprocess.run(
        ["git", "-C", str(repository), "update-ref", "refs/remotes/origin/main", advanced_main],
        check=True,
    )
    commands = tmp_path / "bin"
    commands.mkdir()
    gh = commands / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        "cat <<'JSON'\n"
        '{"id":1,"status":"completed","conclusion":"success",'
        '"html_url":"https://example.invalid/run/1","head_branch":"main"}\n'
        "JSON\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{commands}:{os.environ['PATH']}",
        "GH_TOKEN": "test-token",
        "GITHUB_REPOSITORY": "owner/repository",
    }

    result = subprocess.run(
        ["bash", str(EXACT_CI_SCRIPT), candidate_commit, "--if-main"],
        cwd=repository,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "Exact commit CI succeeded" in result.stdout


def test_rehearsal_passes_candidate_version_to_shared_release_conditions():
    rehearsal = REHEARSAL_WORKFLOW.read_text(encoding="utf-8")

    assert "RELEASE_VERSION=$(python -c" in rehearsal
    assert "export RELEASE_VERSION" in rehearsal
    assert 'bash scripts/release_preflight.sh "rehearsal-' in rehearsal


def test_release_and_rehearsal_share_type_ratchet_through_preflight():
    ratchet = "python -m fettle.quality_ratchet types --policy .github/quality-ratchet.json"
    preflight = PREFLIGHT_SCRIPT.read_text(encoding="utf-8")

    assert ratchet in preflight
    assert ratchet not in _workflow()
    assert ratchet not in REHEARSAL_WORKFLOW.read_text(encoding="utf-8")


def test_release_rehearsal_has_no_publish_authority_or_mechanism():
    workflow_text = REHEARSAL_WORKFLOW.read_text(encoding="utf-8")
    workflow = yaml.load(workflow_text, Loader=yaml.BaseLoader)

    assert workflow["on"]["workflow_dispatch"]
    assert workflow.get("permissions") == {"actions": "read", "contents": "read"}
    allowed_actions = {
        f"actions/checkout@{NODE24_ACTIONS['actions/checkout']}",
        f"actions/setup-python@{NODE24_ACTIONS['actions/setup-python']}",
        f"actions/upload-artifact@{NODE24_ACTIONS['actions/upload-artifact']}",
        f"actions/download-artifact@{NODE24_ACTIONS['actions/download-artifact']}",
    }
    for job in workflow["jobs"].values():
        assert job.get("permissions", workflow["permissions"]) == workflow["permissions"]
        assert "environment" not in job
        for step in job["steps"]:
            if "uses" in step:
                assert step["uses"] in allowed_actions
            sensitive = {
                key: value
                for key, value in step.get("env", {}).items()
                if key.upper().endswith(("TOKEN", "PASSWORD", "SECRET", "API_KEY"))
            }
            assert sensitive in ({}, {"GH_TOKEN": "${{ github.token }}"})
    assert "environment" not in workflow_text
    assert "id-token: write" not in workflow_text
    assert "packages: write" not in workflow_text
    assert "contents: write" not in workflow_text
    assert "pypa/gh-action-pypi-publish" not in workflow_text
    assert "gh release" not in workflow_text
    assert "git push" not in workflow_text
    assert "publish" not in {name.lower() for name in workflow["jobs"]}
    assert "RELEASE_VERSION: 1.15.0" not in workflow_text
    assert "tomllib.load(open('pyproject.toml','rb'))['project']['version']" in workflow_text


def test_release_candidate_runs_on_minimum_supported_python():
    workflow = _workflow()

    build = workflow[workflow.index("  build:"):workflow.index("  publish:")]
    assert 'python-version: "3.11"' in build


def test_release_tests_exact_wheel_through_pipx_and_retains_digest():
    workflow = _workflow()
    build = workflow[workflow.index("  build:"):workflow.index("  publish:")]
    candidate = CANDIDATE_SCRIPT.read_text(encoding="utf-8")

    assert "pipx==1.7.1" in build
    assert "scripts/release_candidate.sh" in build
    assert 'pipx install "$WHEEL"' in candidate
    assert '"$RUN_ROOT/bin/fettle" demo' in candidate
    assert 'sha256sum "$WHEEL"' in candidate
    assert "name: artifact-contract" in build
    assert "fettle.installed_artifact_canary" in candidate
    assert "cd /tmp" in candidate
    assert '--output "$GITHUB_WORKSPACE/artifact-contract/candidate.json"' in candidate
    assert "relative_to(Path('$RUN_ROOT/pipx/venvs/finefettle').resolve())" in candidate


def test_built_wheel_contains_installed_hook_and_demo_assets(tmp_path):
    wheels = list((Path(__file__).parent.parent / "dist").glob("finefettle-*.whl"))
    if not wheels:
        return
    with zipfile.ZipFile(max(wheels, key=lambda path: path.stat().st_mtime_ns)) as archive:
        names = set(archive.namelist())
    assert "fettle/_bridge/subagent_inject.js" in names
    assert "fettle/_demo_fixture/calculator.py.txt" in names
    assert "fettle/_demo_fixture/test_calculator.py.txt" in names
    assert "fettle/observe_host.sh" in names
    assert "fettle/host_observation.py" in names


def test_sdist_smoke_runs_demo():
    candidate = CANDIDATE_SCRIPT.read_text(encoding="utf-8")
    assert '"$RUN_ROOT/sdist-smoke/bin/fettle" demo' in candidate


def test_release_smokes_complete_default_install_and_all_compatibility_extra():
    workflow = _workflow()
    build = workflow[workflow.index("  build:"):workflow.index("  publish:")]
    candidate = CANDIDATE_SCRIPT.read_text(encoding="utf-8")
    normalized_candidate = " ".join(candidate.replace("\\\n", " ").split())

    assert "scripts/release_candidate.sh" in build
    assert (
        'bash artifact-contract/verify_release_wheel.sh "$WHEEL" "$RUN_ROOT/smoke" '
        "artifact-contract/wheel.sha256"
    ) in normalized_candidate
    assert "import playwright, pytest, yaml" in candidate
    assert "bindir = Path('$RUN_ROOT/smoke/bin')" in candidate
    assert "('fettle', 'mutmut', 'ruff', 'semgrep')" in candidate
    assert '"${WHEEL}[all]"' in candidate
    assert "import fettle.evals_runner, playwright, pytest, yaml" in candidate
    assert "bindir = Path('$RUN_ROOT/all-smoke/bin')" in candidate
    assert "('deptry', 'mutmut', 'pre-commit', 'pyright', 'ruff', 'semgrep')" in candidate


def test_public_canary_verifies_digest_and_installed_behavior():
    workflow = _workflow()
    canary = workflow[workflow.index("  public-canary:"):workflow.index("  release:")]

    assert "pip download" in canary
    assert "sha256sum -c" in canary
    assert "artifact-contract/verify_installed_governance.sh" in canary
    assert '"$PUBLIC_WHEEL" public artifact-contract/public.json' in canary
    assert "pipx install" not in canary
    assert "fettle.installed_artifact_canary" not in canary
    assert "name: public-artifact-contract" in canary
    assert "name: candidate-canary-contract" in canary
    assert "artifact-contract/candidate-canary.json" in canary
    assert "actions/checkout" not in canary


def test_public_canary_runs_demo_in_clean_container_with_git():
    workflow = _workflow()
    canary = workflow[workflow.index("  public-canary:"):workflow.index("  release:")]
    normalized_canary = " ".join(canary.replace("\\\n", " ").split())

    assert "container: python:3.11-slim" in canary
    assert "apt-get install --yes --no-install-recommends git" in canary
    assert (
        'bash artifact-contract/verify_release_wheel.sh "$PUBLIC_WHEEL" '
        "/tmp/public-smoke artifact-contract/wheel.sha256"
    ) in normalized_canary
    assert "pip install --quiet --no-deps" not in canary
    assert "package_count={len(packages)}" not in canary
    assert "demo_exit_code=$DEMO_EXIT" not in canary


def test_publish_verifies_downloaded_wheel_before_irreversible_publication():
    workflow = yaml.safe_load(_workflow())
    publish = workflow["jobs"]["publish"]
    steps = publish["steps"]
    downloads = {
        step.get("with", {}).get("name"): step.get("with", {}).get("path")
        for step in steps if step.get("uses", "").startswith("actions/download-artifact@")
    }
    verify_index = next(
        index for index, step in enumerate(steps)
        if step.get("name") == "Verify transferred candidate wheel digest"
    )
    publish_index = next(
        index for index, step in enumerate(steps)
        if step.get("uses", "").startswith("pypa/gh-action-pypi-publish@")
    )

    assert downloads == {"dist": "dist/", "artifact-contract": "artifact-contract/"}
    assert verify_index < publish_index
    assert "sha256sum -c -" in steps[verify_index]["run"]
    assert "verify_release_wheel.sh" not in steps[verify_index]["run"]


def test_publish_keeps_oidc_permission_but_never_installs_or_executes_package_code():
    publish = yaml.safe_load(_workflow())["jobs"]["publish"]

    assert publish["permissions"] == {"id-token": "write"}
    run_scripts = "\n".join(step.get("run", "") for step in publish["steps"])
    assert "sha256sum -c -" in run_scripts
    for forbidden in (
        "pip install", "pipx install", "python -m fettle", "/fettle", "fettle demo",
        "verify_release_wheel.sh",
    ):
        assert forbidden not in run_scripts


def test_rehearsal_verifies_uploaded_candidate_artifacts_after_transfer():
    workflow = yaml.safe_load(REHEARSAL_WORKFLOW.read_text(encoding="utf-8"))
    job = workflow["jobs"]["candidate-canary"]
    steps = job["steps"]
    downloads = {
        step.get("with", {}).get("name"): step.get("with", {}).get("path")
        for step in steps if step.get("uses", "").startswith("actions/download-artifact@")
    }
    verify = next(step for step in steps if step.get("name") == "Verify transferred candidate wheel")

    assert job["needs"] == "build"
    assert downloads == {
        "rehearsal-dist-${{ inputs.commit }}": "dist/",
        "rehearsal-artifact-contract-${{ inputs.commit }}": "artifact-contract/",
    }
    assert "artifact-contract/verify_release_wheel.sh" in verify["run"]
    assert "artifact-contract/wheel.sha256" in verify["run"]
    governance = next(
        step for step in steps if step.get("name") == "Canary installed governance from candidate wheel"
    )
    assert "artifact-contract/verify_installed_governance.sh" in governance["run"]
    upload = next(
        step for step in steps
        if step.get("with", {}).get("name") == "rehearsal-candidate-canary-contract-${{ inputs.commit }}"
    )
    assert upload["with"]["path"] == "artifact-contract/candidate-canary.json"
    assert workflow["jobs"]["host-evidence"]["needs"] == "candidate-canary"


def test_candidate_canary_matches_release_container_script_and_step_order():
    release = yaml.safe_load(_workflow())["jobs"]["candidate-canary"]
    rehearsal = yaml.safe_load(REHEARSAL_WORKFLOW.read_text(encoding="utf-8"))["jobs"][
        "candidate-canary"
    ]

    assert release["container"] == rehearsal["container"] == "python:3.11-slim"
    assert release.get("permissions") == rehearsal.get("permissions") == {
        "actions": "read", "contents": "read",
    }
    assert [step.get("name", step.get("uses")) for step in release["steps"]] == [
        step.get("name", step.get("uses")) for step in rehearsal["steps"]
    ]
    release_git = next(step for step in release["steps"] if step.get("name") == "Install Git")
    rehearsal_git = next(step for step in rehearsal["steps"] if step.get("name") == "Install Git")
    assert release_git["run"] == rehearsal_git["run"]
    release_verify = next(
        step for step in release["steps"] if step.get("name") == "Verify transferred candidate wheel"
    )
    rehearsal_verify = next(
        step for step in rehearsal["steps"] if step.get("name") == "Verify transferred candidate wheel"
    )
    assert release_verify["run"] == rehearsal_verify["run"]


def test_public_package_execution_has_same_container_and_candidate_script_twins():
    _assert_public_package_execution_has_candidate_twins(yaml.safe_load(_workflow()))


def test_unmatched_new_public_package_step_fails_parity_contract():
    workflow = yaml.safe_load(_workflow())
    workflow["jobs"]["public-canary"]["steps"].append({
        "name": "Unmatched public package execution",
        "run": "python -m fettle --version",
    })

    with pytest.raises(AssertionError, match="lacks a transferred script"):
        _assert_public_package_execution_has_candidate_twins(workflow)


def test_public_download_digest_exemption_cannot_hide_package_execution():
    workflow = yaml.safe_load(_workflow())
    download = next(
        step for step in workflow["jobs"]["public-canary"]["steps"]
        if step.get("name") == "Download and verify public PyPI wheel"
    )
    download["run"] += "\npython -m fettle --version\n"

    with pytest.raises(AssertionError, match="exemption executes package code"):
        _assert_public_package_execution_has_candidate_twins(workflow)


def test_every_nonpublishing_release_job_and_step_has_rehearsal_counterpart():
    release = yaml.safe_load(_workflow())["jobs"]
    rehearsal = yaml.safe_load(REHEARSAL_WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    publish_only_jobs = {"publish", "public-canary", "release"}
    publish_only_steps = {
        ("preflight", "Verify tag matches package version"),
        ("preflight", "Verify exact commit CI succeeded"),
        (
            "build",
            "actions/attest-build-provenance@e8998f949152b193b063cb0ec769d69d929409be",
        ),
    }

    def signature(step):
        if "uses" in step:
            return ("uses", step["uses"])
        scripts = tuple(
            token for token in (
                "scripts/release_preflight.sh",
                "scripts/release_candidate.sh",
                "scripts/validate_candidate_host_evidence.sh",
                "artifact-contract/verify_release_wheel.sh",
                "artifact-contract/verify_installed_governance.sh",
            ) if token in step.get("run", "")
        )
        return ("run-script", scripts) if scripts else ("run", step.get("name"))

    for job_name, release_job in release.items():
        if job_name in publish_only_jobs:
            continue
        assert job_name in rehearsal
        assert release_job.get("container") == rehearsal[job_name].get("container")
        assert release_job["runs-on"] == rehearsal[job_name]["runs-on"]
        rehearsal_signatures = [signature(step) for step in rehearsal[job_name]["steps"]]
        cursor = 0
        for step in release_job["steps"]:
            allowlist_key = step.get("uses") if "uses" in step else step.get("name")
            if (job_name, allowlist_key) in publish_only_steps:
                continue
            wanted = signature(step)
            cursor = rehearsal_signatures.index(wanted, cursor) + 1


def test_ci_exposes_one_stable_required_check():
    workflow = CI_WORKFLOW.read_text()

    assert "  required:\n" in workflow
    assert "name: CI required" in workflow
    assert (
        "needs: [lint, test, coverage, shallow-full-suite, real-history-replay, "
        "windows-bridge, linux-wheel, completion-strict, release-preflight]"
    ) in workflow
    assert "if: always()" in workflow
    assert "LINT_RESULT: ${{ needs.lint.result }}" in workflow
    assert "TEST_RESULT: ${{ needs.test.result }}" in workflow
    assert "COVERAGE_RESULT: ${{ needs.coverage.result }}" in workflow
    assert "SHALLOW_FULL_SUITE_RESULT: ${{ needs.shallow-full-suite.result }}" in workflow
    assert "REAL_HISTORY_REPLAY_RESULT: ${{ needs.real-history-replay.result }}" in workflow
    assert "WINDOWS_BRIDGE_RESULT: ${{ needs.windows-bridge.result }}" in workflow
    assert "LINUX_WHEEL_RESULT: ${{ needs.linux-wheel.result }}" in workflow
    assert "COMPLETION_RESULT: ${{ needs.completion-strict.result }}" in workflow
    assert "RELEASE_PREFLIGHT_RESULT: ${{ needs.release-preflight.result }}" in workflow
    assert workflow.count('!= "success"') == 9


def test_ci_pushes_delivery_branch_and_verifies_every_checkout_identity():
    workflow = CI_WORKFLOW.read_text()
    parsed = yaml.load(workflow, Loader=yaml.BaseLoader)
    checkout = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
    default_identity_script = """actual_head="$(git rev-parse HEAD)"
if [ "$actual_head" != "$GITHUB_SHA" ]; then
  echo "::error::Checked out $actual_head instead of immutable event SHA $GITHUB_SHA"
  exit 1
fi
"""
    container_identity_script = """if [ -z "${GITHUB_WORKSPACE:-}" ] || [ ! -d "$GITHUB_WORKSPACE" ]; then
  echo "::error::GITHUB_WORKSPACE must identify an existing directory"
  exit 1
fi
actual_head="$(git -C "$GITHUB_WORKSPACE" -c safe.directory="$GITHUB_WORKSPACE" rev-parse HEAD)"
if [ "$actual_head" != "$EXPECTED_SHA" ]; then
  echo "::error::Checked out $actual_head instead of immutable event SHA $EXPECTED_SHA"
  exit 1
fi
"""
    checkout_jobs = {
        "lint", "typecheck", "test", "coverage", "windows-bridge", "linux-wheel",
        "completion-strict", "release-preflight",
    }

    assert parsed["on"]["push"]["branches"] == [
        "main", "audit/hardening-integration-20261005",
    ]
    assert "pull_request" in parsed["on"]
    for job_name in checkout_jobs:
        steps = parsed["jobs"][job_name]["steps"]
        checkout_index = next(i for i, step in enumerate(steps) if step.get("uses") == checkout)
        identity_index = next(
            i for i, step in enumerate(steps)
            if step.get("name") == "Verify exact event commit"
        )
        assert identity_index == checkout_index + 1
        assert steps[identity_index]["shell"] == "bash"
        expected_script = (
            container_identity_script if job_name == "linux-wheel" else default_identity_script
        )
        assert steps[identity_index]["run"] == expected_script
        if job_name == "linux-wheel":
            assert steps[identity_index]["env"] == {"EXPECTED_SHA": "${{ github.sha }}"}
        else:
            assert "env" not in steps[identity_index]

    linux_steps = parsed["jobs"]["linux-wheel"]["steps"]
    install_index = next(
        i for i, step in enumerate(linux_steps)
        if step.get("name") == "Install checkout prerequisite"
    )
    checkout_index = next(i for i, step in enumerate(linux_steps) if step.get("uses") == checkout)
    assert install_index < checkout_index
    assert "apt-get install -yq --no-install-recommends git" in linux_steps[install_index]["run"]


def _run_linux_wheel_identity_step(workspace: str, expected_sha: str) -> subprocess.CompletedProcess:
    workflow = yaml.load(CI_WORKFLOW.read_text(), Loader=yaml.BaseLoader)
    step = next(
        step for step in workflow["jobs"]["linux-wheel"]["steps"]
        if step.get("name") == "Verify exact event commit"
    )
    env = os.environ.copy()
    env.update(GITHUB_WORKSPACE=workspace, EXPECTED_SHA=expected_sha)
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", step["run"]],
        check=False,
        capture_output=True,
        env=env,
        text=True,
    )


def test_linux_wheel_identity_step_accepts_exact_repository_head(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "ci@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "CI"], check=True)
    (tmp_path / "subject.txt").write_text("subject\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "subject.txt"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qm", "subject"], check=True)
    head = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    result = _run_linux_wheel_identity_step(str(tmp_path), head)

    assert result.returncode == 0, result.stderr


def test_linux_wheel_identity_step_rejects_wrong_expected_sha(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "ci@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "CI"], check=True)
    (tmp_path / "subject.txt").write_text("subject\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "subject.txt"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qm", "subject"], check=True)

    result = _run_linux_wheel_identity_step(str(tmp_path), "0" * 40)

    assert result.returncode != 0
    assert "instead of immutable event SHA" in result.stdout + result.stderr


def test_linux_wheel_identity_step_rejects_invalid_workspace(tmp_path):
    for workspace in ("", str(tmp_path / "missing")):
        result = _run_linux_wheel_identity_step(workspace, "0" * 40)

        assert result.returncode != 0
        assert "GITHUB_WORKSPACE must identify an existing directory" in result.stdout + result.stderr


def test_linux_wheel_identity_step_propagates_git_failure(tmp_path):
    result = _run_linux_wheel_identity_step(str(tmp_path), "0" * 40)

    assert result.returncode != 0
    assert "not a git repository" in result.stderr


def test_ci_runs_acceptance_jobs_before_strict_completion_can_pass():
    workflow = CI_WORKFLOW.read_text()
    test_job = workflow[workflow.index("  test:"):workflow.index("  coverage:")]
    strict_job = workflow[
        workflow.index("  completion-strict:"):workflow.index("  required:")
    ]

    assert "fettle completion validate --checkpoint" in test_job
    assert "fettle completion validate\n" in strict_job
    assert "--checkpoint" not in strict_job
    assert "needs:" not in strict_job
    assert "needs:" not in workflow[
        workflow.index("  windows-bridge:"):workflow.index("  linux-wheel:")
    ]
    assert "needs:" not in workflow[
        workflow.index("  linux-wheel:"):workflow.index("  completion-strict:")
    ]


def test_precommit_uses_checkpoint_but_release_remains_strict():
    precommit = (ROOT / ".pre-commit-config.yaml").read_text()
    release = WORKFLOW.read_text()
    candidate = CANDIDATE_SCRIPT.read_text(encoding="utf-8")

    assert "completion validate --checkpoint" in precommit
    assert "scripts/release_candidate.sh" in release
    assert "fettle completion validate\n" in candidate
    assert "completion validate --checkpoint" not in release
    assert "completion validate --checkpoint" not in candidate


def test_ci_runs_blocking_windows_bridge_publication_uat():
    workflow = CI_WORKFLOW.read_text()
    windows = workflow[workflow.index("  windows-bridge:"):workflow.index("  required:")]

    assert "runs-on: windows-latest" in windows
    assert '"fettle python"' in windows
    assert "$env:LOCALAPPDATA" in windows
    assert "fettle init --dry-run --json" in windows
    assert "fettle init --json" in windows
    assert "fettle doctor --json" in windows
    assert 'from fettle.bridge import bridge_dir; print(bridge_dir())' in windows
    assert 'Write-Host ($doctor | ConvertTo-Json -Depth 6)' in windows
    assert '$doctor.checks | Where-Object { $_.name -eq "bridge" -and $_.ok }' in windows
    assert "$doctorExit = $LASTEXITCODE" in windows
    assert "$recoveredExit = $LASTEXITCODE" in windows
    assert '$LASTEXITCODE -ne 0 -or -not ($doctor.checks' not in windows
    assert '$LASTEXITCODE -ne 0 -or -not ($recovered.checks' not in windows
    assert "          exit 0" in windows
    assert 'Add-Content (Join-Path $bridgeVersion "opencode\\fettle.ts")' in windows
    assert "fettle demo" in windows


def test_ci_runs_blocking_linux_pipx_container_uat():
    workflow = CI_WORKFLOW.read_text()
    linux = workflow[workflow.index("  linux-wheel:"):workflow.index("  required:")]

    assert "container: python:3.12-slim" in linux
    assert "apt-get install -yq --no-install-recommends git" in linux
    assert linux.index("apt-get install -yq --no-install-recommends git") < linux.index(
        "/tmp/bin/fettle demo || exit 1"
    )
    assert "pipx install dist/*.whl" in linux
    assert "/tmp/bin/fettle demo || exit 1" in linux
    assert "/tmp/bin/fettle init --json" in linux
    assert "steps['opencode']['status'] == 'created'" in linux
    assert "validate_bridge().ok" in linux
