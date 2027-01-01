# Q12 group 1 Fable adversarial review and supervisory report

Date: 2026-12-21
Candidate: `d45e3bded22a01a4a9970abe10210fb9e017fe81`
Candidate tree: `8db3ba558c6d6e013f533e044888e86103cb382e`
Baseline: `38dc370bb624ccb4b3be5b35a4cf6f4d3c966f45`
Review status: **RETURN FOR PREPARATION REWORK**

Follow-up status: rework authored and locally verified after this return. A
second Fable review remains unavailable: one request timed out without review
text and one bounded retry returned no visible text. Both are non-pass, no third
request was made, and no Fable approval is claimed. This report preserves the
original return and appends the remediation rather than rewriting the earlier
verdict.

## Executive result

Fable performed a no-stake adversarial review from a sanitized description
after the user approved the service's 30-day data-retention policy. No
repository file, path, credential, raw tool output, or private context was sent.
Fable was advisory only. Every accepted finding below was reproduced against
the exact candidate tree by the author; Fable's response is not independent
exact-tree verification.

The candidate remains safe as inert baseline material: it changes no product
code, does not execute any corpus shell string, and makes no behavior-acceptance
claim. It is not yet strong enough to be the frozen regression contract for a
future Q12 implementation. Its structural test permits corpus weakening, and
its observable is a per-function baseline decision rather than the future
reporting-only installed-hook outcome required by the queue.

Supervisory recommendation: retain the local commit as preparation history,
but do not call it preparation-approved, independently reviewed, or ready to
drive implementation. Revise it only while Q12 remains preparation-only. Do not
add guard behavior until Q5 and Q9 merge.

## Scope and method

Fable received only:

- the three Q12 queue acceptance clauses;
- the stated 50-row corpus composition;
- a description of the two static tests and synthetic-token materialization;
- the passing and explicitly non-passing evidence categories; and
- a request for concrete defects, severity, rationale, and reproducible checks.

The author then ran bounded read-only or temporary-copy checks against the
candidate. No hosted workflow was rerun, no shell string from the corpus was
executed, and no candidate file was changed during adjudication.

## Acceptance-clause assessment

> no command that was blocked becomes allowed

**Not proved now, as expected for preparation. Preparation coverage is
partial.** The fixture records seven baseline blocks, including three rows in
`existing_guard_decision`, but the structural test does not pin all six rows in
that class or require its block/advisory composition. A post-change differential
through the effective installed path remains necessary.

> each newly recognised command is reported as would-block and not blocked

**Not proved and not yet representable by this fixture.** The fixture records
only `allow`, `advisory`, and `block` baseline decisions. It has no expected
post-change observable, reporting output, permission decision, or exit status.
This is appropriate as a baseline capture but insufficient as the future
acceptance oracle. Q5 and Q9 are still unmerged, so their exact reporting-only
contract must not be invented on this branch.

> a list of ordinary commands stays allowed

**Observed on the exact baseline but structurally under-pinned.** All nine
current ordinary rows are unique and observed `allow`. The structural test
requires only seven ordinary rows and does not require ordinary rows to be
`allow`, so a weakened fixture can still pass that test.

## Confirmed findings

### F1 — Structural test permits corpus weakening

Severity: **High**
Fable references: A1, part of E1
Disposition: **Confirmed**

The record says the fixture contains 50 rows: five retained gaps, 30 retained
reads, six existing decisions, and nine ordinary controls. The structural test
does not require total `50`, exactly six existing decisions, exactly nine
ordinary controls, unique command strings, or the class-to-decision invariants.

Reproductions on the exact candidate:

| Temporary mutation | Structural result |
|---|---|
| Delete two ordinary controls, leaving seven | Passed |
| Keep only one of six existing guard decisions | Passed |
| Relabel an existing `block` as `ordinary_control` | Passed |
| Duplicate a command while retaining unique IDs | Passed |
| Delete all six existing guard rows | Rejected only because the allowed class set became incomplete |

Required correction before preparation approval:

- pin total rows and exact class counts;
- require unique commands as well as unique IDs;
- require every `ordinary_control` baseline decision to be `allow`; and
- pin the intended baseline decision distribution for regression-control rows.

### F2 — Future would-block acceptance has no oracle

Severity: **High**
Fable references: B1, C2, E1
Disposition: **Confirmed, with scope qualification**

The baseline fixture intentionally has no `expected_after` or installed-hook
observable. Therefore it cannot by itself prove that a newly recognized command
is reported as would-block, remains unblocked, and exits as required.

This is not a reason to invent Q5/Q9 output before those dependencies merge.
The preparation revision should instead add an explicit future-oracle slot or a
separate pending contract whose values are derived from merged Q5/Q9 semantics.
That contract must fail on current main for exactly the intended newly
recognized rows and must execute the composed installed path after behavior is
built.

### F3 — Baseline provenance is a pinned assertion, not an independent capture

Severity: **Medium**
Fable reference: A2
Disposition: **Confirmed**

The test asserts a baseline commit string and replays current checkout
functions. It does not execute code from a clean archive of that baseline to
produce or independently verify the fixture. The candidate diff contains only
the fixture, test, and review record, so no product behavior changed, but that
does not establish how each golden decision was captured.

Required correction: provide a deterministic baseline-capture command or script
that runs from an exact clean baseline archive and compare its complete output
to the checked-in fixture. The capture must not silently rewrite expected
decisions.

### F4 — Single altered-decision contrast is too narrow

Severity: **Medium**
Fable reference: A3
Disposition: **Confirmed**

The executed contrast inverted one row and showed that exact-decision replay can
fail. It did not test row deletion, command edits, unknown seams, every decision
transition, or structural weakening. F1 demonstrates several weakening
mutations that the structural test accepts.

Required correction: add checked-in contract tests for the F1 mutations and
for malformed or unknown seam/class/decision values. Exhaustively mutating every
golden decision is optional if exact replay plus the structural invariants make
the same defect impossible.

### F5 — Synthetic-token materialization needs explicit integrity checks

Severity: **Medium**
Fable references: A4, D4
Disposition: **Confirmed in part**

The fixture contains two placeholder occurrences. Runtime materialization
produces two synthetic token-pattern occurrences and zero remaining
placeholders. The test does not assert those counts, so a future placeholder
rename could weaken the secret-bearing setup without a focused diagnostic.

Required correction: assert the exact placeholder count before materialization,
zero placeholders afterwards, and the expected synthetic-pattern count without
printing the materialized value. Keep failure output redacted.

### F6 — Secret-token ablation changes seven decisions and needs reason labels

Severity: **Medium**
Fable reference: B2
Disposition: **Confirmed, interpretation narrowed**

Replacing the synthetic credential content with benign text changed seven
secret-guard rows from `block` to `allow`: the two heredoc forms, `cd`, `pushd`,
and the three direct-reader controls. The remaining 23 retained-read rows stayed
`allow` under both contents.

This shows that current blocks arise from finding secret content at a resolved
path, while the allowed retained forms fail to resolve that path. That is the
intended baseline distinction, not proof that the corpus tests only token
matching. Still, the fixture does not state the reason for each decision.

Required correction: add a bounded reason/category field such as
`resolved_secret_path`, `unresolved_retained_form`, `control_plane_reference`,
or `ordinary`, and test the class-to-reason contract. Retain the benign-content
ablation as diagnostic evidence.

### F7 — Full composed and installed observables remain absent

Severity: **High for future acceptance; Medium for preparation**
Fable references: C1, C2, C3
Disposition: **Confirmed with a partial falsification**

Every row was replayed through the other of the two named seams. No non-owning
seam returned advisory or block, so there is no hidden cross-decision between
`config_protect` and `runtime_secret_guard` on this corpus.

That does not prove the effective dispatcher result. Other registered checks,
configuration loading, ordering, aggregation, timeout handling, transport
mapping, messages, and exit status remain outside the candidate test. The
candidate record already disclaims installed-hook evidence.

Required correction: for baseline provenance, add composed-dispatcher replay in
a clean baseline environment. For future behavior acceptance, use the installed
entry point in both launch modes and assert decision, permission mapping,
message, and exit status. A per-function corpus may remain as diagnostic detail
but cannot be the acceptance observable.

### F8 — Ordinary and bypass variants are too sparse for implementation defense

Severity: **Medium**
Fable reference: B4
Disposition: **Confirmed as a future-contract risk**

The five exact bypasses satisfy the queue's named inventory, but nine generic
ordinary controls do not systematically sit next to the syntax that future
recognition will broaden. An implementation can overfit the five literals or
false-block adjacent safe forms without this preparation detecting it.

Required correction: add benign near-neighbors for each bypass/read family and
bounded syntactic variants. Keep a separately sealed held-out subset if it can
be prepared by a party other than the future guard builder. Do not widen Q12
into Q12 shell-command families that the queue does not authorize.

### F9 — Strict completion and impact evidence remain non-pass

Severity: **Medium process blocker**
Fable reference: E3
Disposition: **Confirmed; already disclosed**

Strict completion fails on ten stale scope digests and reproduces on an exact
baseline archive. The ambient impact index is stale. Neither is candidate pass
evidence. The changed-file Fettle scan, lint, JSON validation, diff hygiene, and
hooks are hygiene evidence only; they do not prove Q12 properties.

## Findings not accepted as candidate defects

### N1 — Publishing the five bypasses newly creates a security disclosure

Fable reference: D3
Disposition: **Not reproduced as a new candidate disclosure**

The repository is public, but the five exact forms already appear on baseline
in `docs/engagement/TODO.md`, the changelog, and release notes. This candidate
does not newly disclose them. Their continued public availability is an owner
risk decision outside this preparation diff.

### N2 — Current replay reads user credentials or executes shell commands

Fable reference: D2
Disposition: **Not reproduced**

The test creates synthetic files below pytest's temporary directory and passes
commands as strings to Python check functions. No corpus shell command is
executed. Path resolution for the observed secret rows is rooted at that
temporary directory. A future hardening test may trap subprocess and out-of-root
file access, but no current evidence shows an external credential read.

### N3 — Every environment variant is required for this inert direct-function test

Fable reference: D1
Disposition: **Deferred to the owning runtime boundary**

Empty-home, symlinked temporary-root, parallel, clean-wheel, and both-launch-mode
checks are required when the installed boundary becomes the claimed observable.
The present candidate claims only deterministic direct-function baseline replay.
Its record already says installed evidence is absent.

### N4 — Add expected-after values now

Fable reference: B1
Disposition: **Do not encode dependency behavior prematurely**

The need for a future oracle is confirmed, but exact messages and reporting-only
outcomes depend on unmerged Q5 and Q9. Preparation may define the field shape
and pending invariants; it must not claim concrete dependency behavior as if it
were current main.

### N5 — Advisory-to-allow is outside all regression obligations

Fable reference: B3
Disposition: **Narrowed**

The queue explicitly says no command that was *blocked* becomes allowed, so its
literal first clause does not mention advisories. However, the three current
advisories are intentionally included as existing guard decisions and should be
pinned by the preparation contract. Any future advisory-to-allow change must be
reported in the complete differential and justified rather than silently
laundered through fixture refresh.

## Exact-tree evidence summary

| Check | Result | Meaning |
|---|---|---|
| Required pre-work ancestry | `0` | Candidate descends from current `origin/main` |
| Project version | `1.15.0` | Expected release line |
| Focused static replay | 2 passed | Existing fixture and structural checks pass |
| Altered one-decision contrast | Expected failure | Exact replay can detect one changed decision |
| F1 temporary weakening probes | Four unsafe weakenings passed | Structural contract is insufficient |
| Cross-run through the other named seam | 0 non-allow results | No two-seam decision conflict found |
| Benign-token ablation | 7 block-to-allow changes | Resolved-path decisions depend on secret content |
| Candidate product-code diff | None | No runtime behavior changed |
| Changed-file Fettle scan and Ruff | Passed | Hygiene only |
| Strict completion | Non-pass | Ten inherited stale scope digests |
| Ambient impact query | Non-pass | Index stale |
| Independent exact-tree review | Not performed | Fable saw sanitized description only |

## Required rework order

1. Pin the exact corpus structure and class/decision invariants (F1).
2. Add decision reasons and synthetic-materialization integrity checks (F5, F6).
3. Add a reproducible exact-baseline capture and composed baseline replay (F3,
   F7).
4. Define—but do not prematurely populate—the future reporting-only oracle
   owned by merged Q5/Q9 behavior (F2).
5. Add bounded near-neighbors and weakening contrasts without expanding beyond
   Q12 group-one scope (F4, F8).
6. Re-run focused tests, exact-baseline differential, clean-environment and
   installed boundaries when applicable, canonical Fettle scan, strict
   completion, and independent exact-tree review.

## Remediation authored after the return

The follow-up candidate keeps the original 50 inventory rows and adds ten
ordinary near-neighbors. It makes these preparation-only changes:

- pins exact total and per-class counts, unique IDs and command strings, and
  class/decision/reason invariants;
- records both owning-seam and effective composed baseline decisions;
- rejects row deletion, duplicate commands and IDs, class, reason, or owning-seam
  relabeling, an ordinary block, and premature future-oracle population;
- asserts exactly two synthetic placeholders become exactly two materialized
  token patterns, with none left unresolved;
- adds reason categories and retains the benign-content ablation result;
- captures all 60 effective decisions through the source-tree dispatcher;
- supplies a history-required utility that archives exact baseline commit
  `38dc370`, proves the subprocess imports from that archive, pins tree
  `f0f15b9`, and reproduces canonical capture digest `3a4f829`; and
- records the future installed-path oracle as pending on Q5 and Q9, with no
  invented expected outcome.

The composed capture sends each command as JSON hook data. It never invokes a
shell with that command. Unrelated optional gates are disabled in the synthetic
capture configuration so the observation remains bounded to group one. Full
installed launch-mode behavior, future messages, permission mapping and exit
status remain future acceptance evidence after Q5/Q9 merge.

## Supervisory decision

The original supervisory decision remains **RETURN FOR PREPARATION REWORK** for
tree `8db3ba5`. The follow-up closes the reproduced author-checkable defects and
is **AUTHOR PREPARATION READY, SECOND FABLE REVIEW UNAVAILABLE**. It needs a new
tree identity and independent exact-tree review before it can be called
preparation-approved. Do not use it as authorization to implement or as proof
of any Q12 behavior acceptance clause. Q12 behavior remains blocked until Q5
reporting-only mode and Q9 message standard merge. PR #105 continues to own the
advisory-matrix lane.
