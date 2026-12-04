"""Fail-closed secret protection for agent tool boundaries."""

from __future__ import annotations

import base64
import binascii
import glob
import os
import re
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
_COMMAND_WRAPPERS = frozenset({"command", "env", "exec", "nohup", "sudo", "time", "xargs"})
_SUDO_OPTIONS_WITH_VALUE = frozenset({"-C", "-D", "-g", "-h", "-p", "-R", "-r", "-T", "-t", "-u"})
_WRAPPER_OPTIONS_WITH_VALUE = {
    "env": frozenset({"-C", "--chdir", "-S", "--split-string", "-u", "--unset"}),
    "exec": frozenset({"-a"}),
    "sudo": _SUDO_OPTIONS_WITH_VALUE,
    "xargs": frozenset({"-a", "--arg-file", "-d", "--delimiter", "-E", "--eof", "-I", "--replace", "-L", "--max-lines", "-n", "--max-args", "-P", "--max-procs", "-s", "--max-chars"}),
}
_RESERVED_WORDS = frozenset({"!", "do", "elif", "else", "if", "then", "until", "while"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)
_DEFERRED_ENV_EXPANSION = re.compile(r"\$(?:env\b|\{env(?:\W|$))")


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


def _shell_segments(command: str) -> list[list[str]]:
    """Tokenize bounded shell segments, retaining useful words after malformed quotes."""
    segments: list[list[str]] = []
    words: list[str] = []
    word: list[str] = []
    quote = ""
    escaped = False
    output_redirect = False
    redirect_has_text = False
    grouping_depth = 0

    def finish_word() -> None:
        if word and not output_redirect:
            words.append("".join(word))
        word.clear()

    def finish_segment() -> None:
        finish_word()
        if words:
            segments.append(words.copy())
        words.clear()

    index = 0
    while index < len(command):
        char = command[index]
        if escaped:
            if not output_redirect:
                word.append(char)
            escaped = False
            index += 1
            continue
        if char == "\\" and quote != "'":
            escaped = True
            index += 1
            continue
        if quote:
            if char == quote:
                quote = ""
            elif quote == '"' and command.startswith("$(", index):
                finish_segment()
                quote = ""
                grouping_depth += 1
                index += 2
                continue
            elif quote == '"' and char == "`":
                finish_segment()
                quote = ""
                index += 1
                continue
            elif not output_redirect:
                word.append(char)
            index += 1
            continue
        if char in {"'", '"'}:
            quote = char
            index += 1
            continue
        if char == "#" and (index == 0 or command[index - 1].isspace()):
            finish_segment()
            while index < len(command) and command[index] != "\n":
                index += 1
            output_redirect = False
            continue
        if command.startswith("$(", index):
            finish_segment()
            output_redirect = False
            redirect_has_text = False
            grouping_depth += 1
            index += 2
            continue
        if char == "`":
            finish_segment()
            output_redirect = False
            redirect_has_text = False
            index += 1
            continue
        if char in "({" and not word:
            finish_segment()
            output_redirect = False
            redirect_has_text = False
            grouping_depth += 1
            index += 1
            continue
        if (
            char == ")"
            and (grouping_depth or not word or (words and words[0] == "case"))
        ) or (char == "}" and grouping_depth):
            finish_segment()
            output_redirect = False
            redirect_has_text = False
            grouping_depth = max(0, grouping_depth - 1)
            index += 1
            continue
        if char in ";&|\n":
            finish_segment()
            output_redirect = False
            index += 1
            continue
        if char == ">":
            if word and all(part.isdigit() for part in word):
                word.clear()
            else:
                finish_word()
            output_redirect = True
            redirect_has_text = False
            index += 1
            if index < len(command) and command[index] == ">":
                index += 1
            if index < len(command) and command[index] == "&":
                index += 1
                while index < len(command) and command[index].isdigit():
                    index += 1
                output_redirect = False
            continue
        if char == "<":
            finish_word()
            output_redirect = False
            redirect_has_text = False
            index += 1
            read_write = index < len(command) and command[index] == ">"
            if read_write:
                index += 1
            heredoc = index < len(command) and command[index] == "<"
            while heredoc and index < len(command) and command[index] == "<":
                index += 1
            if heredoc:
                output_redirect = True
            else:
                words.append("<")
            continue
        if char.isspace():
            finish_word()
            if not output_redirect or redirect_has_text:
                output_redirect = False
                redirect_has_text = False
        elif not output_redirect:
            word.append(char)
        else:
            redirect_has_text = True
        index += 1
    finish_segment()
    return segments


def _reader_operands(words: list[str]) -> list[str]:
    """Return possible file operands for one reader invocation."""
    command_name = Path(words[0]).name
    if command_name not in {"grep", "sed"}:
        return [word for word in words[1:] if not word.startswith("-")]

    file_options: list[str] = []
    positional: list[str] = []
    explicit_expression = False
    options_with_value = frozenset({"-A", "-B", "-C", "-d", "-D", "-m", "--after-context", "--before-context", "--context", "--devices", "--directories", "--max-count"})
    index = 1
    while index < len(words):
        word = words[index]
        if word == "--":
            positional.extend(words[index + 1 :])
            break
        if word in {"-f", "--file"} and index + 1 < len(words):
            file_options.append(words[index + 1])
            explicit_expression = True
            index += 2
            continue
        if word.startswith("--file="):
            file_options.append(word.split("=", 1)[1])
            explicit_expression = True
            index += 1
            continue
        if word.startswith("-f") and len(word) > 2:
            file_options.append(word[2:])
            explicit_expression = True
            index += 1
            continue
        if word.startswith("-") and not word.startswith("--") and "f" in word[1:]:
            file_options.append(words[index + 1])
            explicit_expression = True
            index += 2
            continue
        if word in {"-e", "--regexp", "--expression"} and index + 1 < len(words):
            explicit_expression = True
            index += 2
            continue
        if word.startswith(("--regexp=", "--expression=")):
            explicit_expression = True
            index += 1
            continue
        if word.startswith("-e") and len(word) > 2:
            explicit_expression = True
            index += 1
            continue
        if word.startswith("-") and not word.startswith("--") and "e" in word[1:]:
            explicit_expression = True
            if word.endswith("e") and index + 1 < len(words):
                index += 2
            else:
                index += 1
            continue
        option_name = word.split("=", 1)[0]
        if option_name in options_with_value:
            index += 1 if "=" in word else 2
            continue
        if word.startswith("-"):
            index += 1
            continue
        positional.append(word)
        index += 1
    if positional and not explicit_expression:
        positional.pop(0)
    return [*file_options, *positional]


def _input_redirections(words: list[str]) -> tuple[list[str], list[str]]:
    """Separate bounded input-redirection targets from command words."""
    command_words: list[str] = []
    targets: list[str] = []
    index = 0
    while index < len(words):
        if words[index] == "<" and index + 1 < len(words):
            targets.append(words[index + 1])
            index += 2
            continue
        command_words.append(words[index])
        index += 1
    return command_words, targets


def _unwrap_command(words: list[str]) -> list[str]:
    """Remove bounded command wrappers and their options."""
    words = words.copy()
    while words and (_ASSIGNMENT.match(words[0]) or words[0] in _RESERVED_WORDS or Path(words[0]).name in _COMMAND_WRAPPERS):
        if _ASSIGNMENT.match(words[0]) or words[0] in _RESERVED_WORDS:
            words.pop(0)
            continue
        wrapper = Path(words.pop(0)).name
        original = words.copy()
        if wrapper == "command" and words and words[0] in {"-v", "-V"}:
            return []
        if wrapper == "env" and words and words[0] in {"--help", "--version"}:
            return []
        while words and (words[0].startswith("-") or (wrapper == "env" and _ASSIGNMENT.match(words[0]))):
            option = words.pop(0)
            option_name = option.split("=", 1)[0]
            if option_name in _WRAPPER_OPTIONS_WITH_VALUE.get(wrapper, ()) and "=" not in option and words:
                words.pop(0)
        if wrapper == "env" and not words:
            return ["env", *original]
    return words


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
    words_by_segment = _shell_segments(command)
    paths: list[Path] = []
    for words in words_by_segment:
        command_words, redirections = _input_redirections(words)
        paths.extend(_existing_paths(redirections, cwd))
        normalized = _unwrap_command(command_words)
        if not normalized:
            continue
        command_name = Path(normalized[0]).name
        if command_name in {"bash", "sh", "zsh"}:
            for index, option in enumerate(normalized[1:-1], start=1):
                if option.startswith("-") and not option.startswith("--") and "c" in option[1:]:
                    nested = next((word for word in normalized[index + 1 :] if word != "--" and not word.startswith("-")), None)
                    if nested is not None:
                        paths.extend(_shell_paths(nested, cwd))
                    break
            continue
        if command_name in _READ_COMMANDS:
            paths.extend(_existing_paths(_reader_operands(normalized), cwd))
        elif command_name == "cp":
            paths.extend(_existing_paths(command_words[1:], cwd))
    return paths


def _environment_dump(command: str) -> bool:
    """Return whether any bounded shell segment dumps the environment."""
    if _DEFERRED_ENV_EXPANSION.search(command):
        return True
    for segment in _shell_segments(command):
        command_words, _redirections = _input_redirections(segment)
        words = _unwrap_command(command_words)
        if not words:
            continue
        command_name = Path(words[0]).name.lower()
        if command_name in {"bash", "sh", "zsh"}:
            for index, option in enumerate(words[1:-1], start=1):
                if option.startswith("-") and not option.startswith("--") and "c" in option[1:]:
                    nested = next((word for word in words[index + 1 :] if word != "--" and not word.startswith("-")), None)
                    if nested is not None and _environment_dump(nested):
                        return True
                    break
            continue
        operands = words[1:]
        if command_name in {"env", "printenv"}:
            return True
        if (
            (command_name == "export" and operands == ["-p"])
            or (command_name == "set" and not operands)
            or (command_name == "declare" and operands in (["-p"], ["-x"]))
        ):
            return True
    return False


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
