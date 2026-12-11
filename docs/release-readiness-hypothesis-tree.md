# Hypothesis Tree: Restore Release Readiness Without Weakening Assurance

**Objective:** make release preflight and no-publish rehearsal pass on one exact
commit while preserving every production Assurance criterion.

**First bad commit:** `c9196056d4a1c60bd39d0898f882edce66d62a9f`

## Root

- **ROOT [ACTIVE]:** one repository-owned sequence can produce complete,
  policy-consistent release evidence in non-hook CI and block publication on any
  non-pass.
  - **H1 [CONFIRMED]:** the existing workflow changes effective policy between
    verification and Assurance.
    - Prediction: `c919605^` passes behavior with a valid verify artifact, while
      `c919605` reports `wrong_policy` under the same capsule-unset transition.
    - Evidence: bounded historical producer/consumer replay returned
      `behavior=PASS` at `6e46475` and `behavior=UNKNOWN (wrong_policy)` at
      `c919605`.
    - Constraint: repair the producer sequence; never accept evidence across
      policy digests.
  - **H2 [CONFIRMED]:** non-hook release CI has no accepted policy-start evidence
    producer.
    - Prediction: fresh non-hook state passes policy integrity before TR-2 and
      reports no session-start evidence at TR-2.
    - Evidence: bounded replay returned `policy_integrity=PASS` at `6e46475` and
      `UNKNOWN (no session-start policy evidence)` at `c919605`.
    - Constraint: do not fabricate a dispatcher event or post-hoc JSON file.
  - **H3 [CONFIRMED]:** a capsule containing the strict fully resolved policy is
    stable.
    - Prediction: policy digest before capsule creation equals policy digest after
      exporting that capsule.
    - Evidence: both digests were
      `fccaf6304859378c0d8d02f57eb4f0335c3faea032044e7055b719781d542ec7`.
  - **H4 [PENDING]:** an explicit canonical non-hook assessment-start artifact,
    produced before all assessed evidence under isolated state, can satisfy the
    same integrity claim without weakening hook-session validation.
    - Falsified if missing, malformed, stale, wrong-root, wrong-source,
      wrong-policy, conflicting, or post-hoc evidence can pass.
    - Reviewer constraints: begin only in a truly empty non-hook session; never
      overwrite or back-fill; bind exact commit, policy, assessment and distinct
      producer; expose the producer; require start-before-verification under the
      same policy; reject reverse order, policy drift, second begin and stale
      earlier-run state.
  - **H5 [PENDING]:** one unified script can be shared by CI, release, and
    no-publish rehearsal without inline commit-judgeable gate duplication.
    - Falsified if parsed workflow tests find a release/rehearsal path that omits
      or reimplements the script, or if either path can continue after non-pass.
    - Constraint: parsed rehearsal workflow evidence must prove absence of every
      publish permission and mechanism, not merely absence of the PyPI step.
  - **H6 [PENDING]:** a measured GitHub-hosted run supports a timeout with useful
    headroom.
    - Falsified if the complete measured sequence approaches or exceeds the
      proposed timeout, or if only local timing is available.

## Adviser Pre-mortem

Independent review identified these dominant failure modes:

1. fixing only the capsule mismatch while leaving policy-start evidence absent;
2. writing start evidence after verification;
3. synthesizing a hook event rather than defining a trusted non-hook producer;
4. reusing stale or concurrent state;
5. anchoring the ledger before all intended records exist;
6. testing workflow substrings instead of executing the extracted sequence;
7. giving rehearsal publish permissions or assessing a checkout other than the
   named commit; and
8. moving the tag before exact-commit rehearsal succeeds.

The accepted design must make each item structurally impossible or retain a
negative test that fails closed.
