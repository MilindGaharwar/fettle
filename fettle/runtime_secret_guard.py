"""Fail-closed secret protection for agent tool boundaries."""

from __future__ import annotations

import base64
import binascii
import glob
import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

from fettle.dispatcher_types import CheckResult, HookContext


_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub PAT", re.compile(r"ghp_[A-Za-z0-9]{36}")),
    ("GitHub OAuth Token", re.compile(r"gho_[A-Za-z0-9]{36}")),
    ("GitHub App Token", re.compile(r"ghu_[A-Za-z0-9]{36}")),
    ("OpenAI/Anthropic Key", re.compile(r"sk-[A-Za-z0-9_-]{20,}")),
    ("GCP API Key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("Private Key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    (
        "Bearer Token",
        re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]{20,}"),
    ),
    (
        "Credential",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|token|api[_-]?key|auth[_-]?token|access[_-]?token)"
            r"\b\s*[=:]\s*['\"]?[^\s'\",;}]{8,}"
        ),
    ),
)
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{32,}={0,2}(?![A-Za-z0-9+/=])")
_READ_COMMANDS = frozenset({"cat", "grep", "head", "less", "more", "sed", "strings", "tail"})
_COMMAND_WRAPPERS = frozenset({"command", "env", "sudo", "xargs"})
_SUDO_OPTIONS_WITH_VALUE = frozenset({"-C", "-D", "-g", "-h", "-p", "-R", "-r", "-T", "-t", "-u"})
_INPUT_REDIRECTION = re.compile(r"^(?:\d*)<([^<].*)$")
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)


@dataclass(frozen=True)
class SecretLocation:
    source: str
    line: int
    credential_type: str


def _matches(text: str) -> list[tuple[str, int, int, int]]:
    matches: list[tuple[str, int, int, int]] = []
    for credential_type, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            matches.append((credential_type, line, match.start(), match.end()))

    for encoded in _BASE64.finditer(text):
        try:
            decoded = base64.b64decode(encoded.group(0), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        decoded_matches = _matches_without_base64(decoded)
        if decoded_matches:
            credential_type = f"Base64-encoded {decoded_matches[0][0]}"
            line = text.count("\n", 0, encoded.start()) + 1
            matches.append((credential_type, line, encoded.start(), encoded.end()))
    return sorted(matches, key=lambda item: (item[2], item[0]))


def _matches_without_base64(text: str) -> list[tuple[str, int, int, int]]:
    matches: list[tuple[str, int, int, int]] = []
    for credential_type, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            matches.append((credential_type, line, match.start(), match.end()))
    return matches


def find_secret_locations(text: str, source: str) -> list[SecretLocation]:
    """Return value-free locations for credentials found in text."""
    return [
        SecretLocation(source=source, line=line, credential_type=credential_type)
        for credential_type, line, _start, _end in _matches(text)
    ]


def redact_secrets(text: str) -> str:
    """Replace detected credential spans, including encoded credentials."""
    redacted = text
    for _kind, _line, start, end in reversed(_matches(text)):
        redacted = redacted[:start] + "***REDACTED***" + redacted[end:]
    return redacted


def _scan_file(path: Path) -> list[SecretLocation]:
    if not path.is_file():
        return []
    return find_secret_locations(path.read_text(encoding="utf-8", errors="replace"), str(path))


def _block(location: SecretLocation) -> CheckResult:
    message = (
        f"Blocked secret access: {location.credential_type} at "
        f"{location.source}:{location.line}. Use a scoped non-secret source."
    )
    return CheckResult.block(message)


def _shell_segments(command: str) -> list[str]:
    """Split commands at unquoted shell separators without interpreting shell state."""
    segments: list[str] = []
    start = 0
    quote = ""
    escaped = False
    index = 0
    while index < len(command):
        char = command[index]
        if escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif quote:
            if char == quote:
                quote = ""
        elif char in {"'", '"'}:
            quote = char
        elif char == "#" and (index == 0 or command[index - 1].isspace()):
            command = command[:index]
            break
        elif char == "\n" or char in ";&|":
            segments.append(command[start:index])
            if index + 1 < len(command) and command[index + 1] == char:
                index += 1
            start = index + 1
        index += 1
    segments.append(command[start:])
    return segments


def _reader_operands(words: list[str]) -> list[str]:
    """Return possible file operands for one reader invocation."""
    command_name = Path(words[0]).name
    operands = [word for word in words[1:] if not word.startswith("-")]
    if command_name in {"grep", "sed"} and operands:
        operands.pop(0)
    return operands


def _unwrap_command(words: list[str]) -> list[str]:
    """Remove bounded command wrappers and their options."""
    while words and (_ASSIGNMENT.match(words[0]) or Path(words[0]).name in _COMMAND_WRAPPERS):
        if _ASSIGNMENT.match(words[0]):
            words.pop(0)
            continue
        wrapper = Path(words.pop(0)).name
        while words and (words[0].startswith("-") or (wrapper == "env" and _ASSIGNMENT.match(words[0]))):
            option = words.pop(0)
            if wrapper == "sudo" and option in _SUDO_OPTIONS_WITH_VALUE and words:
                words.pop(0)
    return words


def _input_redirections(words: list[str]) -> tuple[list[str], list[str]]:
    """Separate bounded file-input redirections from simple-command words."""
    command_words: list[str] = []
    targets: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word in {"<", "0<"} and index + 1 < len(words):
            targets.append(words[index + 1])
            index += 2
            continue
        match = _INPUT_REDIRECTION.match(word)
        if match:
            targets.append(match.group(1))
        else:
            command_words.append(word)
        index += 1
    return command_words, targets


def _existing_paths(operands: list[str], cwd: Path) -> list[Path]:
    paths: list[Path] = []
    for word in operands:
        expanded = os.path.expanduser(word.replace("$PWD", str(cwd)).replace("${PWD}", str(cwd)))
        expanded = os.path.expandvars(expanded)
        pattern = Path(expanded)
        pattern = pattern if pattern.is_absolute() else cwd / pattern
        matches = glob.glob(str(pattern))
        paths.extend(Path(value) for value in matches or [str(pattern)] if Path(value).is_file())
    return paths


def _shell_paths(command: str, cwd: Path) -> list[Path]:
    segments = _shell_segments(command)
    words_by_segment: list[list[str]] = []
    try:
        words_by_segment = [shlex.split(segment) for segment in segments if segment.strip()]
    except ValueError:
        return []
    paths: list[Path] = []
    for words in words_by_segment:
        words, redirections = _input_redirections(words)
        paths.extend(_existing_paths(redirections, cwd))
        for index, word in enumerate(words[:-1]):
            if Path(word).name in {"bash", "sh", "zsh"} and words[index + 1] == "-c":
                if index + 2 < len(words):
                    paths.extend(_shell_paths(words[index + 2], cwd))
        words = _unwrap_command(words)
        if not words or Path(words[0]).name not in _READ_COMMANDS:
            continue
        paths.extend(_existing_paths(_reader_operands(words), cwd))
    return paths


def _environment_dump(command: str) -> bool:
    """Return whether a parseable shell command dumps the environment."""
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if not words:
        return False
    command_name = Path(words[0]).name.lower()
    if command_name in {"bash", "sh", "zsh"} and len(words) >= 3 and words[1] == "-c":
        return _environment_dump(words[2])
    if command_name == "sudo" and words:
        command_name = Path(words.pop(0)).name.lower()
    while words and _ASSIGNMENT.match(words[0]):
        words.pop(0)
    if not words:
        return False
    command_name = Path(words.pop(0)).name.lower()
    if command_name == "printenv":
        return True
    if command_name == "env":
        while words and (words[0].startswith("-") or _ASSIGNMENT.match(words[0])):
            words.pop(0)
        return not words or words[0] in {"|", ";", "&&", "||", "&"}
    return (
        (command_name == "export" and words == ["-p"])
        or (command_name == "set" and not words)
        or (command_name == "declare" and words in (["-p"], ["-x"]))
    )


def _input_paths(ctx: HookContext) -> list[Path]:
    paths: list[Path] = []
    for key in ("file_path", "path", "notebook_path"):
        value = ctx.tool_input.get(key)
        if not isinstance(value, str) or not value:
            continue
        path = Path(value)
        paths.append(path if path.is_absolute() else ctx.cwd / path)
    return paths


def run_check(ctx: HookContext) -> CheckResult:
    """Deny tool requests that could expose a detected credential."""
    try:
        tool_name = ctx.tool_name or ""
        if tool_name == "Read" or "read" in tool_name.lower():
            targets = _input_paths(ctx)
            if not targets:
                raise ValueError("read request has no path")
            for target in targets:
                findings = _scan_file(target)
                if findings:
                    return _block(findings[0])
            return CheckResult.allow()

        if ctx.tool_name == "Bash":
            command = ctx.tool_input.get("command")
            if not isinstance(command, str):
                raise ValueError("shell request has no command")
            if _environment_dump(command):
                return _block(SecretLocation("<environment>", 1, "Environment credential dump"))
            inline = find_secret_locations(command, "<command>")
            if inline:
                return _block(inline[0])
            for path in _shell_paths(command, ctx.cwd):
                findings = _scan_file(path)
                if findings:
                    return _block(findings[0])
        elif tool_name.startswith("mcp__"):
            inline = find_secret_locations(str(ctx.tool_input), "<tool-input>")
            if inline:
                return _block(inline[0])
            for path in _input_paths(ctx):
                findings = _scan_file(path)
                if findings:
                    return _block(findings[0])
        return CheckResult.allow()
    except Exception:  # noqa: BLE001 - this security boundary must fail closed
        return CheckResult.block(
            "Secret protection failed closed; the tool was not run. Run `fettle doctor` and retry."
        )
