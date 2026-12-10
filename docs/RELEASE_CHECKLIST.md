# Release Checklist — finefettle

Mechanical steps for cutting a PyPI release. Steps 1–4 happen on a release
branch; 5–8 after it lands on main. Every step is evidence-checked, not
assumed.

## 1. Content freeze

- [ ] `CHANGELOG.md` `Unreleased` section finalized and renamed to the
      version + date.
- [ ] Every change to a default, or to how policy layers resolve, has an
      "Upgrade note" entry in the changelog that says what changed and how to
      keep the previous behaviour, or states that there is no opt-out.
- [ ] The release is a milestone in
      [Phase E](engagement/TODO.md#sequencing-decision-2026-12-03) or a defect
      or security patch release.
- [ ] Behaviour that newly blocks has shipped advisory or in shadow for one
      release before it enforces, from R2a onward. TR-1 to TR-4 and E4a repair
      enforcing checks that failed open or could not converge; they ship in R1
      as defect corrections and are listed in the upgrade notes instead.
- [ ] No version is assigned to an unreleased milestone. R1, R2a and R2b receive
      version numbers only at release time.

## 2. Quality gates on the release branch

- [ ] Full test suite green (`uv run pytest tests/ -q`).
- [ ] `uv run ruff check fettle tests` clean.
- [ ] `uv run fettle check --changed` clean.
- [ ] Completion evidence valid (`uv run fettle completion validate`).
- [ ] The shared commit-condition check passes: authored release notes exist;
      versions agree across `pyproject.toml`, `fettle/__init__.py`, and
      `CITATION.cff`; and the dated matching top `CHANGELOG.md` heading names
      that version. A top `Unreleased` heading makes these release-only
      conditions not applicable in ordinary CI. A tag-triggered release supplies
      its expected version, so `Unreleased` can never bypass these conditions.
- [ ] The shared production preflight passes. CI and `release.yml` both invoke
      `scripts/release_preflight.sh` with a fresh isolated `FETTLE_STATE_DIR`
      and unique assessment ID. The script resolves one strict effective
      policy into a complete capsule in a separate ephemeral root before
      `fettle assurance begin`, then
      keeps that capsule unchanged through full verification, security review,
      ledger anchoring, and production Assurance. Do not unset
      `FETTLE_POLICY_CAPSULE` between those stages.
- [ ] Host evidence is current: every host the release calls verified has an
      observation less than 90 days old at the tag. A host without one is
      listed as unverified and does not block. Claude Code, Codex CLI, and
      OpenCode have fresh passing R1 evidence; Gemini CLI is unverified.
      `release.yml` validates the candidate report in the `host-evidence` job;
      `publish` depends on that job, so stale or incomplete required evidence
      blocks publication.

## 3. Land via PR

- [ ] PR opened; **post-approval pushes: verify `headRefOid` on the PR
      matches the branch tip before relying on auto-merge.** Squash merges
      capture whatever the PR head was when checks finished — late pushes
      silently miss the cut (this stranded #15/#18's tails on 2026-08-24).
- [ ] If `mergeStateStatus` is `DIRTY`/`BLOCKED`: merge main into the
      branch and resolve — GitHub skips ALL checks on unmergeable PRs, so
      "no checks reported" means fix mergeability first, not retry.
- [ ] Squash-merged. Verify `origin/main` contains the release-commit
      content (`git show origin/main:CHANGELOG.md | head`).

## 4. Rehearse the exact merged commit without publication authority

- [ ] Record the full merged `main` SHA. Dispatch
      `.github/workflows/release-rehearsal.yml` with that immutable SHA, not a
      branch name or tag.
- [ ] Confirm all three jobs pass: shared production preflight, shared
      candidate build/install checks, and installed-host evidence validation.
      The rehearsal workflow has only `contents: read`; it has no OIDC,
      package/release write permission, PyPI environment, publish action, tag
      push, attestation, or release-creation step.
- [ ] Record the complete GitHub-hosted preflight duration. The current
      30-minute timeout is a provisional safety bound. Before publication,
      replace it with the measured complete duration plus the agreed operating
      margin in CI, release, and rehearsal together.
- [ ] Do not create, move, or delete a release tag until this exact-commit
      rehearsal passes.

## 5. Tag and publish

- [ ] Reconfirm the shared commit-condition check passed on the exact merged
      commit before creating the tag.
- [ ] `git tag v<X.Y.Z> origin/main && git push origin v<X.Y.Z>` — the
      `release.yml` workflow builds the wheel, generates SLSA provenance +
      CycloneDX SBOM, and publishes via PyPI Trusted Publishing.
- [ ] Watch the release workflow to completion; confirm the **publish job**
      succeeded (not just build).
- [ ] Confirm the new version is live on pypi.org/project/finefettle.

## 6. Post-release

- [ ] GitHub About/description refreshed if positioning changed.
- [ ] `docs/plan-index.md` next-actions still accurate.
- [ ] Announcement draft (README loop link + changelog anchor).

## Hazard notes

- **Never run `mutmut apply` on a working tree you will later `git add -A`**
  — an applied-but-unreverted mutant corrupted committed code for two
  releases' worth of survivor data (2026-08-25). Use a scratch checkout.
- **Lint autofixes must never touch `examples/` violating fixtures** —
  they are intentional (see improvement-plan hazard note).
- **Version strings live in exactly two places** (pyproject, `__init__`)
  plus test fixtures that derive from `fettle.__version__` — never
  hand-copy into new locations.
