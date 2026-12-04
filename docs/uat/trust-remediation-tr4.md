# UAT Report: TR-4 First-Run Correctness

Date: 2026-12-04 (HL-17 returned-review repair)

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
| `sed`, glob, `~`, trailing separator, `grep`, newline, wrapper options, and attached input-redirection secret reads | Source plus installed plugin and bridge | Pass: each existing credential file is blocked without exposing its value |
| Reader names in quoted prose, `printf`, `echo`, Python text, and a `grep` pattern | Source | Pass: command-position controls remain allowed |
| Dry-run summary and scanner-failure summary | Source CLI | Pass: preview says no changes were made; an incomplete scan never says no issues were found |
| UNKNOWN verification recovery | Merged TR-3 tree, installed plugin and bridge | Pass: validated canonical UNKNOWN is advisory with recovery text in both modes; forged UNKNOWN without canonical evidence blocks |
| Returned S-1 environment-dump forms | Source plus installed plugin and bridge | Pass: separators, substitutions, wrappers, reserved words, redirection, newline, and shell `*c` recursion block |
| Returned S-2 malformed/read forms | Source plus installed plugin and bridge | Pass: attached redirection, malformed quotes after a real read, and nested shell reads block |
| Returned S-3 wrappers/copy forms | Source plus installed plugin and bridge | Pass: `time`, `nohup`, `exec`, and existing `cp` source operands block |
| Frozen `main@0297bf9` differential corpus | Source, fresh directory per command | Pass: 154 decisions retained; every baseline block is preserved except the explicit harmless false-block allowlist |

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
| Newline can hide a second reader command | Reproduced, fixed, and covered at source and through both installed launch modes |
| Quoted `;` can hide a reader or create a false reader command | Both reproduced; quote-aware segmentation now blocks the real read and allows quoted prose |
| `env` and `sudo -u` can hide command position | Reproduced, fixed with bounded wrapper normalization, and covered through installed modes |
| `grep` pattern can be mistaken for a file | Reproduced as a false block, fixed with reader-specific operand positions, and covered by a positive control |
| Attached and prefix input redirection can expose a credential file | Reproduced, fixed, and covered with a non-secret redirection control |
| Path-qualified readers, detached redirection, and `grep -e` / `sed -e` option forms bypass | Did not reproduce; each protected file blocked |
| Command substitution, backticks, wrappers, and reserved-word boundaries bypass | Reproduced, fixed, and covered; variable dataflow and brace expansion remain recorded for TR-6 |
| `cd sub && cat secrets.env` proves cwd tracking | Inconclusive because the same-named root fixture caused a conservative block; no cwd-tracking claim is made |

### Final post-rebase advisory

| Point | Tested outcome |
|---|---|
| Retained UAT may not survive the rebase | The TR-4 product commits replayed unchanged except for the required TR-3 UNKNOWN integration; fresh post-rebase owning tests cover the retained behaviors. |
| Missing, forged, stale, or tampered evidence may weaken enforcement | A 14-case installed and unit boundary matrix passed twice; genuine UNKNOWN stayed advisory, while invalid evidence remained non-pass. |
| Completion may accept missing or indeterminate required evidence | Twelve completion negative controls passed; missing, stale, contradictory, malformed, timed-out, or blocked required evidence did not derive complete. |
| Mutation timeout may hide weak decision tests | No mutation credit is claimed. The attempt was marked optional before it ran, and focused block/advisory decision regressions passed twice. |
| Baseline or warning identity may have drifted | `origin/main` still equals verified predecessor `0297bf9`; the full run reports 5,406 passed and 20 skipped; all three scan warning paths are outside the TR-4 range. |

## What this does and does not cover

This package covers the seven TR-4 findings, write-free first-run preview,
installed bounded command-position secret checks, and actionable UNKNOWN
guidance. It does not become a general shell interpreter. TR-6 retains variable
and positional dataflow, brace expansion, interpreter input, indirect execution,
directory-state tracking, producer flows, recursive reads, sed-script execution,
ANSI-C operands, and extended glob semantics. It does not change pytest discovery,
make unsupported config keys fatal, or distinguish corrupt trace storage from no
history. Browser, viewport, visual, performance, keyboard, and axe-core checks
are not applicable to this terminal and agent-hook package.

## Returned-review disposition

| Finding | Outcome |
|---|---|
| S-1 | fixed (`test_reviewer_returned_commands_are_blocked`, `test_registered_hook_commands_block_returned_parser_bypasses`) |
| S-2 | fixed (`test_reviewer_returned_commands_are_blocked`, including attached redirection and malformed input) |
| S-3 | fixed (`test_reviewer_returned_commands_are_blocked`, including wrappers and existing copy sources) |

Five sanitized Fable rounds were treated as hypotheses. Round 1 supplied 64
probes for the frozen corpus. Rounds 2–4 supplied 85 adjacent probes; every
proposal was reproduced, bounded misses were fixed, and out-of-contract forms
were recorded under TR-6. The self-contained round 5 returned `NO REQUESTS`.

## Decision

SHIP candidate. PR #82 merged with the exact tested tree, and the rebased
candidate created real canonical UNKNOWN evidence through both installed launch
modes. Each mode remained advisory during the compatibility window and named the
JUnit XML recovery action. The returned-review repair passes 496 owning tests and
the full repository run passes 5,534 tests with 20 skips. Merge remains under the
independent reviewer’s authority.
