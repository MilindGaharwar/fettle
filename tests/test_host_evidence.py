import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from fettle.host_evidence import import_observations


NOW = datetime(2026, 12, 5, tzinfo=UTC)
REQUIRED = ("codex-cli",)
UNVERIFIED = ("claude-code", "gemini-cli", "opencode")


def _write_observation(directory, host, *, observed_at=None, state="pass"):
    observed_at = observed_at or (NOW - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    (directory / f"{host}.json").write_text(json.dumps({
        "schema_version": "1",
        "host": host,
        "state": state,
        "observed_at": observed_at,
        "host_version": "1.2.3",
        "reference": "docs/uat/host-observation-runbook.md",
    }))


def test_import_writes_complete_canonical_document(tmp_path):
    source = tmp_path / "observations"
    source.mkdir()
    for host in REQUIRED:
        _write_observation(source, host)
    output = tmp_path / "installed-host-evidence.json"

    accepted = import_observations(source, output, now=NOW)

    document = json.loads(output.read_text())
    assert accepted == REQUIRED
    blocked = {
        "state": "blocked", "observed_at": None, "host_version": "unverified",
        "reference": "docs/uat/host-observation-runbook.md",
    }
    assert all(document["hosts"][host] == blocked for host in UNVERIFIED)
    assert document["hosts"]["codex-cli"]["state"] == "pass"


def test_cli_reports_imported_and_unverified_hosts(tmp_path, capsys):
    from fettle.cli import cmd_host_evidence

    source = tmp_path / "observations"
    source.mkdir()
    _write_observation(source, "codex-cli")

    cmd_host_evidence(SimpleNamespace(
        input=str(source), output=str(tmp_path / "installed-host-evidence.json"),
    ))

    assert capsys.readouterr().out == (
        "host evidence imported: codex-cli; UNVERIFIED: "
        "claude-code, gemini-cli, opencode\n"
    )


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda source: (source / "codex-cli.json").unlink(), "codex-cli: observation is missing"),
        (lambda source: _write_observation(source, "codex-cli", state="failed"), "state must be pass"),
        (lambda source: _write_observation(source, "codex-cli", observed_at="2026-08-01T00:00:00Z"), "stale"),
        (lambda source: _write_observation(source, "codex-cli", observed_at="2026-12-06T00:00:00Z"), "future"),
    ],
)
def test_rejected_import_preserves_existing_output(tmp_path, mutation, message):
    source = tmp_path / "observations"
    source.mkdir()
    for host in REQUIRED:
        _write_observation(source, host)
    mutation(source)
    output = tmp_path / "installed-host-evidence.json"
    output.write_bytes(b"existing evidence\n")

    with pytest.raises(ValueError, match=message):
        import_observations(source, output, now=NOW)

    assert output.read_bytes() == b"existing evidence\n"


def test_import_rejects_unknown_fields_and_duplicate_keys(tmp_path):
    source = tmp_path / "observations"
    source.mkdir()
    for host in REQUIRED:
        _write_observation(source, host)
    (source / "codex-cli.json").write_text(
        '{"schema_version":"1","host":"codex-cli","host":"codex-cli",'
        '"state":"pass","observed_at":"2026-12-04T00:00:00Z",'
        '"host_version":"1","reference":"evidence.txt"}'
    )

    with pytest.raises(ValueError, match="duplicate JSON key"):
        import_observations(source, tmp_path / "output.json", now=NOW)


@pytest.mark.parametrize("host", UNVERIFIED)
def test_import_accepts_optional_observation_from_another_machine(tmp_path, host):
    source = tmp_path / "observations"
    source.mkdir()
    for required_host in REQUIRED:
        _write_observation(source, required_host)
    _write_observation(source, host)

    output = tmp_path / "output.json"
    accepted = import_observations(source, output, now=NOW)

    assert accepted == tuple(item for item in ("claude-code", "codex-cli", "gemini-cli", "opencode") if item in {host, "codex-cli"})
    assert json.loads(output.read_text())["hosts"][host]["state"] == "pass"


@pytest.mark.parametrize("observed_at", ["2026-12-04Z", "2026-12-04 00:00:00Z", "not-a-time"])
def test_import_rejects_noncanonical_timestamp(tmp_path, observed_at):
    source = tmp_path / "observations"
    source.mkdir()
    for host in REQUIRED:
        _write_observation(source, host)
    _write_observation(source, "codex-cli", observed_at=observed_at)

    with pytest.raises(ValueError, match="UTC RFC 3339 instant"):
        import_observations(source, tmp_path / "output.json", now=NOW)


def test_import_rejects_oversized_observation_without_replacing_output(tmp_path):
    source = tmp_path / "observations"
    source.mkdir()
    for host in REQUIRED:
        _write_observation(source, host)
    (source / "codex-cli.json").write_bytes(b" " * (64 * 1024 + 1))
    output = tmp_path / "output.json"
    output.write_bytes(b"existing\n")

    with pytest.raises(ValueError, match="under 64 KiB"):
        import_observations(source, output, now=NOW)

    assert output.read_bytes() == b"existing\n"


@pytest.mark.parametrize(
    "reference",
    (
        "/Users/owner/observation.txt", "~/observation.txt", "$HOME/observation.txt",
        "docs/../home.txt", "docs/Users/owner/observation.txt",
        r"docs\Users\owner\observation.txt",
    ),
)
def test_import_rejects_non_repository_document_reference(tmp_path, reference):
    source = tmp_path / "observations"
    source.mkdir()
    for host in REQUIRED:
        _write_observation(source, host)
    document = json.loads((source / "codex-cli.json").read_text())
    document["reference"] = reference
    (source / "codex-cli.json").write_text(json.dumps(document))

    with pytest.raises(ValueError, match="repository-relative document path"):
        import_observations(source, tmp_path / "output.json", now=NOW)
