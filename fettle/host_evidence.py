"""Strict import of bounded owner host observations."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fettle.installed_artifact_contract import load_capability_policy


SCHEMA_VERSION = "1"
HOST_ORDER = ("claude-code", "codex-cli", "gemini-cli", "opencode")
_FIELDS = {"schema_version", "host", "state", "observed_at", "host_version", "reference"}
_UTC_INSTANT = re.compile(
    r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z\Z"
)


def _validate_reference(value: str, expected_host: str) -> None:
    reference = Path(value)
    if reference.is_absolute() or value.startswith(("~", "$HOME", "${HOME}")):
        raise ValueError(f"{expected_host}: reference must be a repository-relative document path")
    home_parts = {"home", "users"}
    if (
        "\\" in value
        or ".." in reference.parts
        or not reference.parts
        or reference.parts[0] != "docs"
        or reference.suffix.lower() not in {".md", ".txt"}
        or any(part.lower() in home_parts for part in reference.parts)
    ):
        raise ValueError(f"{expected_host}: reference must be a repository-relative document path")


def _decode_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def _read_observation(path: Path, expected_host: str) -> dict[str, object]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise ValueError(f"{expected_host}: observation is missing ({path})") from exc
    if len(raw) > 64 * 1024 or raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"{expected_host}: observation must be canonical UTF-8 JSON under 64 KiB")
    try:
        document = json.loads(raw, object_pairs_hook=_decode_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{expected_host}: invalid observation JSON: {exc}") from exc
    if not isinstance(document, Mapping) or set(document) != _FIELDS:
        raise ValueError(f"{expected_host}: observation has missing or unknown fields")
    if document["schema_version"] != SCHEMA_VERSION or document["host"] != expected_host:
        raise ValueError(f"{expected_host}: observation identity is invalid")
    if document["state"] != "pass":
        raise ValueError(f"{expected_host}: state must be pass")
    for field in ("observed_at", "host_version", "reference"):
        value = document[field]
        if not isinstance(value, str) or not value.strip() or len(value.encode()) > 512:
            raise ValueError(f"{expected_host}: {field} must be non-empty bounded text")
    _validate_reference(str(document["reference"]), expected_host)
    observed_text = str(document["observed_at"])
    if not _UTC_INSTANT.fullmatch(observed_text):
        raise ValueError(f"{expected_host}: observed_at must be a UTC RFC 3339 instant")
    try:
        observed_at = datetime.fromisoformat(observed_text[:-1] + "+00:00")
    except ValueError as exc:
        raise ValueError(f"{expected_host}: observed_at must be a UTC RFC 3339 instant") from exc
    if observed_at.tzinfo is None:
        raise ValueError(f"{expected_host}: observed_at must be a UTC RFC 3339 instant")
    return dict(document)


def _write_json_atomic(path: Path, document: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def import_observations(
    input_directory: Path,
    output: Path,
    *,
    now: datetime | None = None,
) -> tuple[str, ...]:
    """Validate all required observations before atomically replacing output."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    policy = load_capability_policy()
    try:
        observed_files = {path.name for path in input_directory.iterdir() if path.is_file()}
    except FileNotFoundError as exc:
        raise ValueError(f"observation directory is missing ({input_directory})") from exc
    required_hosts = tuple(
        host for host in HOST_ORDER
        if policy.hosts[host].live_evidence == "required-for-claim"
    )
    expected_files = {f"{host}.json" for host in HOST_ORDER}
    json_files = {name for name in observed_files if name.endswith(".json")}
    unexpected = sorted(json_files - expected_files)
    if unexpected:
        raise ValueError("unexpected observation file(s): " + ", ".join(unexpected))
    hosts: dict[str, dict[str, object]] = {}
    supplied_hosts = tuple(
        host for host in HOST_ORDER if f"{host}.json" in observed_files
    )
    for host in HOST_ORDER:
        if host not in required_hosts and host not in supplied_hosts:
            continue
        observation = _read_observation(input_directory / f"{host}.json", host)
        observed_at = datetime.fromisoformat(str(observation["observed_at"])[:-1] + "+00:00")
        if observed_at > current:
            raise ValueError(f"{host}: observation is future-dated")
        maximum_age = timedelta(days=policy.hosts[host].live_evidence_max_age_days)
        if current - observed_at > maximum_age:
            raise ValueError(f"{host}: observation is stale (maximum {maximum_age.days} days)")
        hosts[host] = {key: observation[key] for key in (
            "state", "observed_at", "host_version", "reference",
        )}
    for host in HOST_ORDER:
        if host not in hosts:
            hosts[host] = {
                "state": "blocked",
                "observed_at": None,
                "host_version": "unverified",
                "reference": "docs/uat/host-observation-runbook.md",
            }
    ordered = {host: hosts[host] for host in HOST_ORDER}
    _write_json_atomic(output, {"schema_version": SCHEMA_VERSION, "hosts": ordered})
    return tuple(host for host in HOST_ORDER if host in hosts and hosts[host]["state"] == "pass")
