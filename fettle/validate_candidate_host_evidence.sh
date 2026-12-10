#!/usr/bin/env bash
set -euo pipefail

# -S proves this gate imports from the clean checkout without site packages or
# an install step; the validator and its imported contract are stdlib-only.
python -S - <<'PY'
from pathlib import Path

from fettle.installed_artifact_contract import validate_candidate_evidence

result = validate_candidate_evidence(Path("artifact-contract/candidate.json"))
if not result.ok:
    raise SystemExit("candidate host evidence failed: " + "; ".join(result.errors))
print("candidate host evidence passed; claims:", result.claims)
PY
