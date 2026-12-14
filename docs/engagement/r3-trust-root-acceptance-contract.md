# Release R3 (trust root) acceptance contract

Date: 2026-12-13. Written by the external reviewer. Stage 6 of the
[current plan](TODO.md#current-plan-2026-12-09) is authorised in principle
and starts from this contract; implementation still needs the owner's entry
in "Authorised now". Design: D-7 and work package TR-5 in the
[trust remediation plan](../trust-remediation-implementation-plan.md).
This contract adds checks; it changes none of that design.

## The property

A person who did not run the work can check that the Assurance Record for a
commit was produced by a verifier the change's author could not act as,
under policy the author could not weaken. Today every digest is unkeyed, so
a short script can produce a passing record.

## Threat model the acceptance is judged against

| Actor | Can | Must not be able to |
|---|---|---|
| The agent, in the author's account | Edit any file in the working tree, including policy, tests and evidence; run any command the author can | Produce an attestation that `attest verify` accepts at level A2 or above |
| A pull request | Change workflow files, policy, `allowed_signers`, tests | Be verified under its own version of policy or trust; obtain the signing key; lower the executed-test count unnoticed |
| A later process on the same machine | Read and replay earlier evidence and attestations | Have an attestation for commit X accepted for commit Y, another tree, another policy, or another repository |

Stated limits, which acceptance does not claim to remove: tests are project
code and can be made vacuous; a hostile child process on the same account
is out of scope; a compromised verifier key defeats the scheme until
rotated.

## Rollout steps and acceptance

Each step is its own pull request with its own pre-review.

### Step 1. Signing and verification, no behaviour change

- Round trip: sign, then verify, for a principal in the allowed list.
- Each of these fails verification, with a distinct reason: one byte of the
  statement changed; wrong namespace; principal not allowed; signature by an
  allowed principal over a different statement; wrong revision; wrong tree;
  wrong policy digest; level below the requirement; expired or not-yet-valid
  signer entry; a second signature block appended; a statement with
  duplicate or unknown fields.
- `ssh-keygen` missing or too old is a tool error and never a pass. The
  minimum OpenSSH version is stated and checked.
- Canonical form: the same statement serialises to the same bytes on Linux,
  macOS and Windows and on each supported Python version.
- Nothing existing changes: the evidence artifact schema is byte-identical,
  and a differential over the existing assurance corpus shows no changed
  verdict.

### Step 2. The verifier run and Fettle's own attestations, not required

- **Policy from the base.** With a working tree whose policy, trust table
  and `allowed_signers` are all weakened, verification uses the base
  revision's versions and reports the change as a policy change needing a
  human-signed approval. Tested for an added signer, a removed requirement,
  a lowered level, a changed test command and a deleted policy file.
- **Two jobs.** The job that runs project code holds no key; the job that
  holds the key runs no project code. The reviewer will try, in a fork-style
  pull request against a scratch repository: printing the key from a test;
  modifying the workflow to pass the key to the first job; making the
  second job execute a file from the pull request; poisoning the uploaded
  raw results (extra files, path traversal names, oversized input, a result
  claiming more tests than ran). Each must fail or be rejected.
- **Raw results are validated, not trusted.** The signing job recomputes
  what it signs from the raw results against base policy; a raw result
  whose snapshot digest does not match the clean checkout is rejected.
- **Executed-test floor.** A change that lowers the executed-test count
  below the base revision's is reported and needs a human-signed approval.
- Recipes for GitHub Actions and GitLab CI are executed in CI or in a
  recorded run, not only written.
- Fettle's own pull requests produce attestations as a non-required check
  for a stated period; every failure in that period is classified.

### Step 3. Levels, and the check required on Fettle's own main

- The Assurance Record states its level, A0 to A3, and a release policy can
  require a minimum.
- The audit's forgery script, and a second forgery written by the reviewer
  after reading the implementation, do not produce a record that
  `attest verify` accepts.
- Replay: an attestation for another commit, tree, policy digest or
  repository is rejected.
- **Acceptance of record:** Fettle's own `main` requires a verified A2
  attestation, enforced by branch protection, and a pull request that
  weakens trust policy cannot merge on its own attestation.
- Before the check becomes required: the owner approves; there is a
  documented, tested recovery for a lost or rotated verifier key and for an
  outage of the signing job, so that `main` cannot become unmergeable
  without the owner having a path out.

### Step 4. Human signatures, completion manifests and the ledger

- An unsigned override is advisory only; a signed one from an allowed human
  principal is honoured; one signed by the verifier principal is not.
- Completion: no manifests, or no required criteria, is not complete; the
  recorded revision must be a real commit; asserted text alone never
  completes a criterion.
- Ledger: truncation, a replaced history and a fabricated checkpoint are
  each detected against the last signed checkpoint.
- Work-item lifecycle integrity (the older open items folded into stage 6)
  is listed item by item with the test that closes each.

## Across all steps

- Every new command has a `--json` form whose shape is asserted from the
  installed package.
- Messages meet the message standard; a verification failure names what
  failed and who can fix it.
- No private key, token or signer identity appears in logs, records or test
  fixtures other than keys generated inside the test.
- The README sentences that depend on this work ("prove what passed before
  the change ships", "tamper-evident ledger", "missing evidence does not
  become success") are re-checked against what is then true.
- A second reviewer or an outside reader attempts the forgery in step 3
  before the check becomes required.

## What needs the owner

Authorising implementation; creating and holding the verifier and human
keys; repository secrets and branch protection; the decision to make the
check required; any release.
