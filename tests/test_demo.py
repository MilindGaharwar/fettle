import os
import shutil
import subprocess
import sys
from pathlib import Path

from fettle import demo
from fettle.quality_scan import ToolScanResult
from fettle.result import ResultStatus


EXPECTED_OUTPUT = """\
[1/4] VIOLATION INTRODUCED  demo_project/calculator.py:4

   2 |     try:
   3 |         return int(value)
   4 |     except Exception:
   5 |         return None

   Broad handler hides unexpected failures.

[2/4] VIOLATION DETECTED
   broad-except-no-reraise  demo_project/calculator.py:4
   Engine: Ruff (BLE001)

[3/4] REPAIR APPLIED

   -     except Exception:
   +     except ValueError:

[4/4] REPAIR INDEPENDENTLY VERIFIED
   Re-ran check: clean
   Re-ran tests: 4 passed

   An unexpected TypeError now surfaces instead of being silently swallowed.
"""


def test_demo_completes_with_stable_output(capsys):
    assert demo.run_demo() == 0
    assert capsys.readouterr().out == EXPECTED_OUTPUT


def test_demo_detection_comes_from_scan_engine(monkeypatch, capsys):
    calls = []

    def detect(target):
        calls.append(target)
        findings = (
            [{"file": str(target), "line": 4, "rule": "BLE001", "message": "broad exception"}]
            if "except Exception:" in Path(target).read_text()
            else []
        )
        status = ResultStatus.VIOLATION if findings else ResultStatus.PASS
        return ToolScanResult("ruff", status, findings)

    monkeypatch.setattr(demo, "execute_ruff", detect)

    assert demo.run_demo() == 0
    assert len(calls) == 2
    assert "Engine: Ruff (BLE001)" in capsys.readouterr().out


def test_demo_output_is_byte_identical_across_processes(tmp_path):
    command = [sys.executable, "-m", "fettle", "demo"]
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[1])}
    first = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, check=False, timeout=20)
    second = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, check=False, timeout=20)

    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout == EXPECTED_OUTPUT.encode()
    assert first.stderr == second.stderr == b""
    assert len(first.stdout.splitlines()) <= 30
    assert str(tmp_path).encode() not in first.stdout


def test_demo_explains_how_to_install_missing_git(tmp_path):
    empty_path = tmp_path / "bin"
    empty_path.mkdir()
    env = {**os.environ, "PATH": str(empty_path)}
    assert shutil.which("git", path=env["PATH"]) is None

    result = subprocess.run(
        [sys.executable, "-m", "fettle", "demo"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        check=False,
        timeout=20,
    )

    assert result.returncode == 1
    assert result.stdout == b""
    assert result.stderr == (
        b"fettle demo requires Git, but git was not found on PATH.\n"
        b"Install Git and rerun fettle demo:\n"
        b"  macOS: brew install git\n"
        b"  Debian/Ubuntu: sudo apt-get update && sudo apt-get install git\n"
        b"  Windows: winget install --id Git.Git -e\n"
    )


def test_demo_returns_nonzero_when_fixture_verification_fails(tmp_path, capsys):
    fixture = tmp_path / "fixture"
    shutil.copytree(Path(demo.__file__).parent / "_demo_fixture", fixture)
    tests = fixture / "test_calculator.py.txt"
    tests.write_text(
        tests.read_text(encoding="utf-8").replace(
            'self.assertEqual(parse_count("6"), 6)',
            'self.assertEqual(parse_count("6"), 7)',
        ),
        encoding="utf-8",
    )

    assert demo.run_demo(fixture) == 1
    assert capsys.readouterr().out.endswith(
        "[4/4] REPAIR NOT VERIFIED\n"
        "   Re-ran check: clean\n"
        "   Re-ran tests: failed\n"
    )


def test_demo_fixture_is_packaged_source():
    fixture = Path(demo.__file__).parent / "_demo_fixture"
    assert sorted(path.name for path in fixture.iterdir()) == [
        "calculator.py.txt", "test_calculator.py.txt",
    ]
