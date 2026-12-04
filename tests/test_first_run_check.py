"""TR-4 first-run CLI output contracts."""

import argparse

import pytest

from fettle import cli


def test_check_prints_ruff_findings_before_missing_semgrep(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fettle.quality_scan.scan_project", lambda *_args, **_kwargs: {
        "findings": [{
            "severity": "warning", "file": "app.py", "line": 3,
            "code": "BLE001", "message": "Do not catch blind exception",
        }],
        "tool_errors": [{"tool": "semgrep", "message": "semgrep not found"}],
    })
    args = argparse.Namespace(
        all=False, changed=False, root=None, boundaries=False, fix=False,
        json=False, baseline=False, junit=None,
    )

    with pytest.raises(SystemExit) as exc:
        cli.cmd_check(args)

    captured = capsys.readouterr()
    assert exc.value.code == 2
    combined = captured.out + captured.err
    assert combined.index("BLE001") < combined.index("semgrep not found")


def test_check_does_not_claim_no_issues_when_required_scanner_fails(
    tmp_path, monkeypatch, capsys,
):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("fettle.quality_scan.scan_project", lambda *_args, **_kwargs: {
        "findings": [],
        "tool_errors": [{"tool": "semgrep", "message": "semgrep failed"}],
    })
    args = argparse.Namespace(
        all=False, changed=False, root=None, boundaries=False, fix=False,
        json=False, baseline=False, junit=None,
    )

    with pytest.raises(SystemExit) as exc:
        cli.cmd_check(args)

    captured = capsys.readouterr()
    assert exc.value.code == 2
    assert "No issues found" not in captured.out
    assert "Scan incomplete" in captured.err
