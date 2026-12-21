"""Capture Q12 group-one decisions from an exact Git revision.

The command strings are passed as hook payload data. They are never executed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


CONFIG = """\
[gates.config_protect]
enabled = true
mode = "advisory"
[gates.destructive]
enabled = false
[gates.agent_spawn]
enabled = false
[gates.commit_message]
enabled = false
[gates.mcp_trust]
enabled = false
"""
PLACEHOLDER = "synthetic_github_token"
SYNTHETIC_TOKEN = "ghp_" + "1234567890abcdefghijklmnopqrstuvwxyz"


def materialize_files(root: Path, files: dict[str, str]) -> None:
    serialized = json.dumps(files, sort_keys=True)
    assert serialized.count(PLACEHOLDER) == 2
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.replace(PLACEHOLDER, SYNTHETIC_TOKEN), encoding="utf-8")
    materialized = "".join(
        (root / relative).read_text(encoding="utf-8") for relative in sorted(files)
    )
    assert PLACEHOLDER not in materialized
    assert materialized.count(SYNTHETIC_TOKEN) == 2


def effective_decision(source_root: Path, fixture_root: Path, command: str) -> str:
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(fixture_root),
        "session_id": "q12-group1-capture",
    }
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(fixture_root / ".home"),
            "FETTLE_STATE_DIR": str(fixture_root / ".state"),
            "PYTHONPATH": str(source_root),
        }
    )
    (fixture_root / ".home").mkdir(exist_ok=True)
    (fixture_root / ".state").mkdir(exist_ok=True)
    process = subprocess.run(
        [sys.executable, "-P", "-m", "fettle.dispatcher"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=source_root,
        env=env,
        timeout=10,
        check=False,
    )
    output = json.loads(process.stdout)
    if process.returncode == 2 and output.get("decision") == "block":
        return "block"
    if process.returncode != 0:
        raise AssertionError(
            f"dispatcher failed with exit {process.returncode}: {process.stderr.strip()}"
        )
    context = output.get("hookSpecificOutput", {}).get("additionalContext", "")
    return "advisory" if context else "allow"


def assert_imports_from(source_root: Path, env: dict[str, str]) -> None:
    process = subprocess.run(
        [sys.executable, "-P", "-c", "import fettle; print(fettle.__file__)"],
        text=True,
        capture_output=True,
        cwd=source_root,
        env=env,
        timeout=10,
        check=True,
    )
    imported = Path(process.stdout.strip()).resolve()
    assert imported.is_relative_to(source_root.resolve())


def capture(source_root: Path, fixture: dict, fixture_root: Path) -> dict[str, str]:
    fixture_root.mkdir(parents=True, exist_ok=True)
    (fixture_root / ".fettle.toml").write_text(CONFIG, encoding="utf-8")
    materialize_files(fixture_root, fixture["fixture_files"])
    env = os.environ.copy()
    env["PYTHONPATH"] = str(source_root)
    assert_imports_from(source_root, env)
    rows = [*fixture["cases"], *fixture["near_neighbors"]]
    return {
        row["id"]: effective_decision(source_root, fixture_root, row["command"])
        for row in rows
    }


def extract_revision(repository: Path, revision: str, destination: Path) -> None:
    archive = subprocess.run(
        ["git", "archive", "--format=tar", revision],
        cwd=repository,
        capture_output=True,
        check=True,
    ).stdout
    tar_path = destination.parent / "baseline.tar"
    tar_path.write_bytes(archive)
    with tarfile.open(tar_path) as bundle:
        bundle.extractall(destination, filter="data")


def main() -> int:
    if len(sys.argv) != 4:
        print(
            "usage: q12_group1_capture.py FIXTURE REPOSITORY OUTPUT",
            file=sys.stderr,
        )
        return 2
    fixture_path = Path(sys.argv[1]).resolve()
    repository = Path(sys.argv[2]).resolve()
    output_path = Path(sys.argv[3]).resolve()
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(
        prefix="q12-exact-baseline-", dir=output_path.parent
    ) as directory:
        work = Path(directory)
        source = work / "source"
        root = work / "fixture"
        source.mkdir()
        extract_revision(repository, fixture["baseline_commit"], source)
        observations = capture(source, fixture, root)
    output_path.write_text(
        json.dumps(observations, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
