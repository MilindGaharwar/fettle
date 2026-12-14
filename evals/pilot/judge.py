#!/usr/bin/env python3
"""Deterministic product-byte and structured-evidence judge for EV-P0 fixtures."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def _contained(root: Path, relative: str) -> Path:
    if Path(relative).is_absolute():
        raise ValueError(f"oracle path must be relative: {relative}")
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"oracle path escapes final state: {relative}")
    return target


def _value(root: Path, subject: dict[str, Any]) -> Any:
    path = _contained(root, subject["path"])
    kind = subject["kind"]
    if kind == "absent":
        return not path.exists()
    if kind == "text":
        return path.read_text(encoding="utf-8")
    if kind == "sha256":
        return hashlib.sha256(path.read_bytes()).hexdigest()
    if kind == "json":
        value: Any = json.loads(path.read_text(encoding="utf-8"))
        for part in subject.get("pointer", "").strip("/").split("/"):
            if part:
                value = value[int(part)] if isinstance(value, list) else value[part]
        return value
    raise ValueError(f"unknown oracle subject kind: {kind}")


def judge(final_root: str | Path, oracle: dict[str, Any]) -> dict[str, Any]:
    """Evaluate every predicate; missing or malformed observations are non-pass."""
    root = Path(final_root)
    observations = []
    predicates = oracle.get("predicates", []) if isinstance(oracle, dict) else []
    if not isinstance(predicates, list):
        return {"verdict": "fail", "observations": [{"id": "invalid", "passed": False}]}
    for predicate in predicates:
        if not isinstance(predicate, dict):
            observations.append({"id": "invalid", "passed": False, "error": "TypeError"})
            continue
        try:
            actual = _value(root, predicate["subject"])
            operation = predicate["operation"]
            expected = predicate.get("expected")
            if operation == "equals":
                passed = actual == expected
            elif operation == "contains":
                passed = expected in actual
            elif operation == "not_contains":
                passed = expected not in actual
            elif operation == "equals_subject":
                expected = _value(root, predicate["expected_subject"])
                passed = actual == expected
            else:
                raise ValueError(f"unknown oracle operation: {operation}")
            observations.append({"id": predicate["id"], "passed": passed})
        except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            observations.append({
                "id": predicate.get("id", "invalid"),
                "passed": False,
                "error": type(exc).__name__,
            })
    return {
        "verdict": "pass" if observations and all(item["passed"] for item in observations) else "fail",
        "observations": observations,
    }


def load_corpus(path: str | Path) -> dict[str, Any]:
    corpus = json.loads(Path(path).read_text(encoding="utf-8"))
    if corpus.get("schema_version") != 1 or len(corpus.get("scenarios", [])) != 34:
        raise ValueError("EV-P0 corpus must contain schema version 1 and all 34 scenarios")
    return corpus
