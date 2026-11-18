# UAT Report: TR-4 First-Run Correctness

Date: 2026-11-18 (local checkpoint; TR-3 merge still pending)

## User flow

A first-time operator previews setup without writes, runs the offline demo,
checks environment health, and explains prior hook decisions. An installed
agent hook allows ordinary commands but blocks reads that expose credentials.
When verification is unknown, Stop remains advisory for the compatibility
window and names the JUnit recovery action.

## Scenarios tested

| Scenario | Runtime | Result |
|---|---|---|
| Profile dry-run, with and without `--force` | Source CLI, isolated project/home/state | Pass: whole-tree SHA-256 remained byte-identical |
| Dry-run in a read-only project | Source CLI | Pass: exit 0 and no file created |
| Invalid profile traversal | Source CLI | Pass: argparse rejects the value with exit 2 |
| Offline demo from a fresh wheel in an empty directory | Built wheel, fresh environment | Pass: Ruff BLE001 detected and four tests passed |
| Parent Ruff policy ignores BLE001 | Built wheel | Pass: bundled production policy still detects BLE001 |
| Explain with missing, empty, malformed, non-object, invalid UTF-8, or directory trace | Source CLI | Pass: no crash; valid entries before a truncated line remain visible |
| Missing or malformed configuration | First-run commands | Pass for claimed behavior: doctor is degraded for malformed TOML; init previews remain write-free; demo and explain remain usable |
| Ruff finding plus missing or broken Semgrep | Source CLI/engine | Pass: Ruff findings remain visible and aggregate status is non-pass |
| Ordinary `env`, `/usr/bin/env`, heredoc apostrophe, and missing Read target | Installed plugin and bridge | Pass: allowed in both launch modes |
| Secret read followed by malformed shell comment | Source, installed plugin and bridge | Pass after adversarial fix: blocked without exposing the credential |
| UNKNOWN verification recovery | Disposable exact PR #82 integration tree | Source-level pass: valid canonical UNKNOWN is advisory with recovery text; forged UNKNOWN without canonical evidence blocks |

## Adversarial review

The external advisory received only a sanitized behavior summary after explicit
30-day-retention consent. Each response was treated as a hypothesis.

| Point | Outcome |
|---|---|
| Unbalanced comment can defeat `cat <secret>` parsing | Reproduced, fixed, and covered through both installed modes |
| `sudo cat`, `xargs cat`, and nested `bash -c` bypass | Did not reproduce; each blocked |
| Python stdin redirection can read a secret | Reproduced; not covered by TR-4's command-position reader scope; owned by TR-6 |
| Copy then read a not-yet-existing target bypasses scanning | Did not reproduce; the existing source operand is scanned and blocks |
| Synthetic token text in a commit message or fixture is blocked | Reproduced; intentional credential-pattern boundary, not a false block claimed by TR-4 |
| Dry-run writes caches, backups, or outside paths | Did not reproduce; whole-tree digests, read-only directory, and profile validation passed |
| Explain crashes on unusual trace bytes/shapes | Did not reproduce; malformed records are ignored and valid preceding records remain |
| Parent Ruff policy suppresses demo detection | Did not reproduce from the fresh wheel |
| Broken Semgrep discards Ruff findings | Did not reproduce; Ruff findings and Semgrep tool error are both retained |
| Doctor accepts semantically unsupported keys | Warning reproduced, but the suggested keys are not schema settings; no claimed malformed-TOML behavior is defeated |
| Adapter ignores a configured Ruff executable | Not applicable: the delta binds bundled Ruff policy and does not claim an executable setting |
| Forged UNKNOWN weakens enforce mode | Reproduced on the TR-2-only branch shape; falsified on an exact PR #82 integration tree because canonical evidence is required |
| Stale JUnit can create UNKNOWN/pass | Existing TR-3 regression proves stale counts remain UNKNOWN; no stale pass reproduced |
| Malformed config lets `check` exit 0 after a warning | Reproduced limitation; not changed by TR-4 and listed below |
| Malformed and absent traces share one empty state | Reproduced limitation; TR-4 prevents the crash but does not add corruption diagnostics |

## What this does and does not cover

This package covers the seven TR-4 findings, write-free first-run preview,
installed command-position secret checks, and actionable UNKNOWN guidance. It
does not implement TR-6's general shell data-flow guard, change pytest
discovery, make unsupported config keys fatal, or distinguish corrupt trace
storage from no history. Browser, viewport, visual, performance, keyboard, and
axe-core checks are not applicable to this terminal and agent-hook package.

## Decision

FIX FIRST at this checkpoint. Local first-run and adversarial scenarios pass,
but the authoritative branch cannot prove canonical UNKNOWN behavior until PR
#82 is merged and its tree identity is verified. After that rebase, both
installed launch modes must create real canonical UNKNOWN evidence and display
the recovery text before the decision can become SHIP.
