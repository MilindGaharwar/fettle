"""Commit-judgeable release conditions shared by CI, rehearsal, and release."""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import re
import sys
import tomllib

import yaml


_HEADING = re.compile(r"^##\s+(?P<name>Unreleased|v(?P<version>\d+\.\d+\.\d+))(?:\s+.*)?$")
_RELEASE_DATE = re.compile(r"^\*\*Released (?P<date>\d{4}-\d{2}-\d{2})\*\*$")


def _top_heading(changelog: str) -> tuple[str, str | None]:
    for line in changelog.splitlines():
        match = _HEADING.fullmatch(line.strip())
        if match:
            return match.group("name"), match.group("version")
        if line.startswith("## "):
            raise ValueError("top CHANGELOG.md heading is not Unreleased or vX.Y.Z")
    raise ValueError("CHANGELOG.md has no top version heading")


def _module_version(content: str) -> str:
    tree = ast.parse(content, filename="fettle/__init__.py")
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets):
            value = ast.literal_eval(node.value)
            if isinstance(value, str):
                return value
    raise ValueError("fettle/__init__.py has no literal __version__")


def _read_regular(root: Path, relative: str) -> str:
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{relative} must be a regular in-tree file")
    return path.read_text(encoding="utf-8")


def check_release_conditions(root: Path, expected_version: str = "") -> tuple[bool, str]:
    """Check release-only repository facts, or pass for an Unreleased heading."""
    root = root.resolve()
    try:
        changelog = _read_regular(root, "CHANGELOG.md")
        heading, version = _top_heading(changelog)
    except (OSError, ValueError) as exc:
        return False, str(exc)
    if heading == "Unreleased":
        if expected_version:
            return False, f"expected released changelog heading v{expected_version}, found Unreleased"
        return True, "release conditions not applicable: top changelog heading is Unreleased"
    assert version is not None
    if expected_version and version != expected_version:
        return False, f"expected released changelog heading v{expected_version}, found v{version}"

    problems: list[str] = []
    notes = root / "docs" / "engagement" / f"v{version}-release-notes.md"
    notes_relative = f"docs/engagement/v{version}-release-notes.md"
    if notes.is_symlink():
        problems.append(f"{notes_relative} must be a regular in-tree file")
    elif not notes.is_file():
        problems.append(f"missing authored release notes: {notes_relative}")
    try:
        pyproject = tomllib.loads(_read_regular(root, "pyproject.toml"))
        project_version = str(pyproject["project"]["version"])
        module_version = _module_version(_read_regular(root, "fettle/__init__.py"))
        citation = yaml.safe_load(_read_regular(root, "CITATION.cff"))
        citation_version = str(citation.get("version", "")) if isinstance(citation, dict) else ""
        citation_date = str(citation.get("date-released", "")) if isinstance(citation, dict) else ""
    except (OSError, KeyError, TypeError, ValueError, SyntaxError, yaml.YAMLError) as exc:
        problems.append(f"cannot read release versions: {exc}")
        project_version = module_version = citation_version = citation_date = ""
    versions = {
        "pyproject.toml": project_version,
        "fettle/__init__.py": module_version,
        "CITATION.cff": citation_version,
        "CHANGELOG.md": version,
    }
    if len(set(versions.values())) != 1:
        detail = ", ".join(f"{path}={value or '<missing>'}" for path, value in versions.items())
        problems.append(f"version disagreement: {detail}")
    top_section = changelog.split("\n## ", maxsplit=2)[1] if "\n## " in changelog else ""
    release_dates = [
        match.group("date")
        for line in top_section.splitlines()
        if (match := _RELEASE_DATE.fullmatch(line.strip()))
    ]
    if not release_dates or release_dates[0] != citation_date:
        problems.append(
            "dated top changelog heading must include a Released YYYY-MM-DD line "
            "matching CITATION.cff date-released"
        )
    if problems:
        return False, "\n".join(problems)
    return True, f"release conditions passed for v{version}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--expected-version", default="")
    args = parser.parse_args(argv)
    passed, message = check_release_conditions(args.root, args.expected_version)
    print(message, file=sys.stdout if passed else sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
