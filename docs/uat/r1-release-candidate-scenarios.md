# R1 Release Candidate Acceptance Scenarios

Status: acceptance contract for the local v1.15.0 source candidate. These
scenarios authorize preparation and review only. They do not authorize a push,
merge, tag, pull request, release, upload, or publication. `PRE-REVIEW READY`
is the highest state the preparing agent may assert; repository content and
locally produced evidence cannot grant approval.

## Candidate identity

Given the owner selected `1.15.0` for the first release
When the release candidate is built from a clean tracked tree
Then `python -m fettle --version`, installed package metadata, and
`pyproject.toml` report exactly `1.15.0` and exit zero. Near matches such as a
`v` prefix, prerelease, development, or local-version suffix are non-pass.

Given `1.15.0` has not been tagged or published
When a reader opens the README, changelog, citation, roadmap, or release dry run
Then each current-status statement distinguishes the `1.15.0` source candidate
from latest published `1.14.0`, and no release date or publication claim is
invented.

## Required local evidence

Given the final candidate tree and a fresh state root for each command
When the owner runs the full test suite, Ruff, changed-file Fettle scan, and
strict completion validation
Then every command exits zero, the full suite reports no failures, and skipped
tests remain reported rather than hidden or reclassified. Zero collected tests,
unexpected deselection, a timeout, interruption, contradictory output, missing
base reference, or a vacuous changed-file scan is non-pass. Ruff lint is the
required Ruff gate; this contract does not relabel it as a format check.

Given a wheel built from that same clean tracked tree
When it is installed in isolation and the installed-artifact canary runs
Then package and bridge versions are exactly `1.15.0`, registration and
transport probes pass for all four supported host adapters, and the wheel
digest, source commit, and source tree are retained outside the tracked tree.
The installed wheel is the file whose SHA-256 is retained. The canary clears
source-import paths and editable-install influence; importing from the checkout
or a different build is non-pass. A skipped, credential-blocked, missing, or
failed canary leg does not count as a run or pass. Gemini's canary pass does not
promote its live-host status.

Given candidate evidence is about to run
When source identity is checked
Then `HEAD`, `HEAD^{tree}`, the expected `origin/main`, index and tracked worktree
state match the recorded inputs, no tracked path carries `assume-unchanged` or
`skip-worktree`, build output is written outside the checkout, and the wheel
input manifest contains no untracked or ignored source. A clean final tree may
have a different commit identity only when the evidence records that exact
commit as well as the identical tree.

Given any tracked file changes after that wheel or full-suite evidence is
captured
When readiness is evaluated
Then the earlier evidence is stale and cannot establish candidate readiness.
Missing, malformed, partial, conflicting, or mismatched commit, tree, wheel, or
command evidence is also non-pass. Evidence timestamps describe observation
time only and are never represented as the release date.

## Host truth and known limitations

Given the candidate canary passes registration and transport probes
When live-host status is reported
Then Claude Code, Codex CLI, and OpenCode may use their retained fresh live
observations, while Gemini CLI remains explicitly live-unverified; a canary
pass alone never upgrades live-host status.

Given clone-mode duplicate Claude hook registration remains recorded under
TR-9
When the R1 candidate is reviewed
Then the known limitation is disclosed without claiming invocation cardinality
from trace cardinality, and no TR-9 behavior change is included. The disclosure
must remain in the R1 UAT report and TR-9 record and must not say the issue is
fixed or mitigated.

## Owner boundary

Given every pre-tag checklist obligation above passes
When the candidate reaches pre-review
Then the agent may print `PRE-REVIEW READY` for the exact commit and tree, but
must not push until the reviewer returns `PRE-REVIEW PASSED` for that tree.
The ready line is a report, not an approval record, and cannot be derived from a
tracked checkbox, commit message, local tag, or agent-produced approval file.

Given the exact candidate tree is later authorized and pushed
When the release pull request is opened
Then checks and review may proceed, while merge, tag creation, release workflow
execution, publication, and post-release claims remain owner or reviewer
actions.

Given the candidate is not yet published
When documentation describes user choices
Then installing or continuing to use published `1.14.0`, reading the candidate
diff, and declining the candidate remain allowed; preparation adds no new
runtime block or default-mode change relative to the merged pre-candidate tree,
apart from the explicit version and candidate-documentation surfaces. Current
documentation must not claim `1.15.0` is released, available on PyPI, or
installable from a published `1.15.0` tag or index.

## Verdict expression

Given all required evidence is complete and consistent
When candidate readiness is evaluated
Then each underlying command exits zero and the preparing agent may emit the
exact ready line naming the candidate commit and tree.

Given any required criterion is not a pass
When candidate readiness is evaluated
Then no ready line is emitted, the criterion is reported as non-pass with its
recovery boundary, and no partial verdict such as `PASS WITH WARNINGS` replaces
the missing success evidence.
