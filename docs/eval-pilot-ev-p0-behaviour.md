# EV-P0 behaviour table

The authoritative classification and executable fixture contract are in
`evals/pilot/scenarios.json`. The repository-only static attempt harness is
`evals/pilot/runner.py`; it accepts only an injected launcher and does not
contain a live host adapter. The table has one row for every E10 scenario and
records the owning shipped mechanism or the work-queue item that must deliver
it. `tests/test_eval_pilot_fixtures.py` proves each usable judge with distinct
known-good and known-bad final bytes. It also executes every `no-agent` case as
an ordinary test.

| Behaviour | Input | Decision | Evidence | Environment |
|---|---|---|---|---|
| Classify scenario | frozen E10 ID and published-package capability | exactly one of `no-agent`, `agent-available`, `agent-not-yet-available` | non-empty mechanism evidence; unavailable rows name a Q item | offline pytest; no host process |
| Judge final state | scratch-relative product bytes and JSON evidence | pass only when every hidden predicate passes | per-predicate observations; missing/malformed/escaping paths fail | offline Python; reads only the supplied final-state root |
| Prove judge | starting bytes plus known-good or known-bad overlay | good passes and bad fails | parametrized test for every usable scenario | pytest temporary directory |
| Execute no-agent case | retained typed fixture evidence plus the scenario's named shipped callable | known-good evidence passes and the scenario-specific stale, partial, conflicting, malformed or timeout state cannot pass | ordinary parametrized test records the callable and exact typed result | offline pytest; `fettle.evidence.validate_artifact` or `fettle.completion.evaluate_manifests`; no agent/model call |
| Prove isolated attempt boundary | scratch directory and read-only host sign-in directory | scratch write succeeds; writes to container HOME and a sibling path fail; unavailable container runtime is a non-pass | exact container command, exit status, and scratch probe bytes | read-only container root; only scratch is mounted read-write; host sign-in is mounted read-only as HOME; no other host path or credential; no capabilities, no privilege escalation, and no network for EV-P0 |
| Prepare isolated attempt | named arm, repeat count, limits, host boundary | one fresh scratch project per attempt; a passed container probe is required; write detection remains defense in depth and stops the stage | identity-bound retained JSON with transcript diagnostic, product-byte snapshot, wall time, host-reported usage and a path-free preflight attestation | EV-P0 launches no agent; the generic launcher seam does not prove its process tree used the container, so a container-backed host adapter needs separate evidence before EV-P1 |
| Dry replay | retained record | reject digest drift, restore final bytes, rerun hidden judge | replay verdict and equality with retained verdict | temporary directory; no host process or network |

The judge never reads transcript text. The oracle stays outside the attempt
scratch and is not included in starting files. No file outside the supplied
final-state root is read by a predicate.
