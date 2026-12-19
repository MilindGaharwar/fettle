# Mutation run cost measurement

Date: 2026-12-11  
Scope: retained GitHub and repository evidence only. No workflow was rerun.

## Evidence rule

`NP` means non-pass because the required field is absent from retained
evidence. No value is estimated from an adjacent field:

- aggregate `duration_ms` and `total_duration_ms` do not establish time split
  between baseline, killed mutants, and surviving mutants;
- line-range manifests do not establish how many generated mutants lie inside
  functions changed by the pull request; and
- mapped tests are retained for each survivor, but test-level execution timing
  is not.

“Scope mutants” is the aggregate terminal-outcome count. “Fresh dispatch”
excludes shards reused from earlier compatible successful runs. Run
`47984436362` freshly dispatched 171 unique shards and retried shard 80 after a
tool error.

## Last five code pull requests

| PR | Exact head | Mutation run | Attempt | Prepared scope | Fresh dispatch | Scope mutants | Fresh terminal mutants | Killed / survived / timeout / suspicious | Aggregate duration | Worker duration | Changed-function mutants | Baseline / killed / survivor time |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|
| #94 | `34d920fd86ac854b541b1d62317747ab2e02b70c` | [48684504448](https://github.com/MilindGaharwar/fettle/actions/runs/48684504448) | 1 | 256 | 26; 230 reused | 44,597 | 8,111 | 24,811 / 19,721 / 61 / 4 | 10,264,197 ms | 490,495,061 ms | **NP** | **NP** |
| #91 | `0201405e5b509b7943753874d531d1bf6cd266a8` | [48208439320](https://github.com/MilindGaharwar/fettle/actions/runs/48208439320) | 1 | 0; engine files excluded | 0 | 0 | 0 | not applicable | N/A | N/A | **NP** | **NP** |
| #88 | `b1c6cd80e4d7b8347cbaf26d7114bdebe26f85a7` | [48282777050](https://github.com/MilindGaharwar/fettle/actions/runs/48282777050) | 1 | 256 | 256 | 44,025 | 44,025 | 24,444 / 19,513 / 62 / 6 | 9,785,561 ms | 478,523,889 ms | **NP** | **NP** |
| #86 | `aede7f069ee7a5190bb5ce1746296e86f976ea9f` | [47984436362](https://github.com/MilindGaharwar/fettle/actions/runs/47984436362) | 2 after attempt 1 | 256 | 171 plus one retry; 85 reused | 44,025 | 39,038 | 24,447 / 19,512 / 61 / 5 | 10,192,988 ms | 484,834,389 ms | **NP** | **NP** |
| #85 | `99583cfcc8ef63508490860f6a2c2fadf4d3980c` | [47453057695](https://github.com/MilindGaharwar/fettle/actions/runs/47453057695) | 1 | 256 | 0; 256 reused | 43,294 | 0 | 24,010 / 19,215 / 60 / 9 | 9,570,670 ms | 472,651,597 ms | **NP** | **NP** |

Aggregate outcomes include reused reports and describe the complete selected
evidence set, not only work executed in the named run.

## Changed production scope

| PR | Files selected by `prepare-changed.json` |
|---|---|
| #94 | `fettle/assurance.py`, `fettle/assurance_start.py`, `fettle/cli.py`, `fettle/release_conditions.py`, `fettle/verify_gate.py` |
| #91 | None; `fettle/mutation_test.py` and `fettle/staged_preflight.py` were excluded |
| #88 | `fettle/__init__.py` |
| #86 | `fettle/agents/opencode.py`, `fettle/bridge.py`, `fettle/cli.py`, `fettle/config.py`, `fettle/doctor.py`, `fettle/host_evidence.py`, `fettle/host_observation.py`, `fettle/init_cmd.py`, `fettle/installed_artifact_canary.py`, `fettle/installed_artifact_contract.py` |
| #85 | `fettle/policy_integrity.py`, `fettle/work_items.py` |

The manifests divide whole selected files into line ranges. They do not label
mutants as inside or outside definitions changed by the pull request, so they
cannot support Q22's replay prediction.

## Survivor-to-test evidence

Every retained survivor in the four applicable aggregates has a non-empty
`mapped_tests` list.

| PR | Survivors | Survivor/test associations | Distinct tests | Canonical survivor/test-list SHA-256 |
|---|---:|---:|---:|---|
| #94 | 19,721 | 91,447 | 208 | `af5d9a8d4bd896a8e916c5d43c1a25e0408354c44c7fdb9567364cfa6ae8216d` |
| #91 | N/A | N/A | N/A | N/A |
| #88 | 19,513 | 88,152 | 206 | `989f1b07ac9730da1b3a90987c444d8d4c7ac750e9b3251806b204d75dd78208` |
| #86 | 19,512 | 88,150 | 206 | `821ef668cc495b8f8542bc3d2f57832e547f179184741b0c61b61eae514ea5f4` |
| #85 | 19,215 | 83,810 | 204 | `afc3fed0c9d4b868600381dbbf81eed70ae2dfaea711228790d3a6887b4fc846` |

This establishes configured survivor-to-test associations. It does not provide
per-test elapsed time or line coverage.

## Saving bounds

| Item | Supported range | Status |
|---|---|---|
| Q19 | **0 to 8h25m06s wall time**; separately, up to **478,523,889 ms worker duration** per qualifying edit. PR #88 changed both `fettle/__init__.py` and `pyproject.toml`, so this is an upper bound, not a point estimate. | Bounded |
| Q20 | Existing cross-run reuse does not establish compatible passing shards from an earlier failed run of the same PR. | **NP** |
| Q21 | Survivor mappings lack line coverage and phase timing. Survivor fraction does not establish runtime savings. | **NP** |
| Q22 | Retained reports lack mutant counts inside changed definitions. | **NP** |

## Artifact identities

| Run | Aggregate `mutation-report.json` SHA-256 |
|---:|---|
| 48684504448 | `bb577a1360ef302a6b2b5aeead02d446c4e1d1dc0b84bc104ac6d7165a616de4` |
| 48208439320 | `ec39a7249ffaa51d61182fe26340829c02c221f53869e8e7eb0a6a5c65574094` |
| 48282777050 | `a147ab8031e1dda5483c9db783c077fbfcc6b74efa7341f5ecfb8cde29c4d4fe` |
| 47984436362 | `2354faa9171de73dc1ab805ebfd8ea1b8c0983610339102c1b712272085360ea` |
| 47453057695 | `1bb489ddb7cd68d5e82828fbf3f6900c251c701c8db06309586b21b047115ef7` |

## Decision

Q18 is a truthful measurement **non-pass** for changed-function counts and
phase timing. The retained evidence identifies what future runs must retain,
but it is insufficient for reviewer acceptance of Q18 figures for Q22. Q22
remains blocked.

## Accepted supplemental generation (2026-12-13)

The original retained-evidence result above is unchanged. To close its named
changed-function gap, an authorized, sequential, no-test generation replay used
fresh mutmut state for each exact head and a 30-minute per-head bound. An
independent reviewer accepted the resulting canonical mutant lists and their
AST-derived changed-definition projections for Q22 design:

| PR | Exact head | Changed-file mutants | Changed-definition mutants | Elapsed | Canonical mutant-list SHA-256 |
|---|---|---:|---:|---:|---|
| #94 | `34d920fd86ac854b541b1d62317747ab2e02b70c` | 5,451 | 1,807 | 831.843 s | `f2ddfb4dad99763c3774f4e80c41c0304b63494e078cb350691ffe6f8c4acb92` |
| #91 | `0201405e5b509b7943753874d531d1bf6cd266a8` | 0 | 0 | 0.146 s | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |
| #88 | `b1c6cd80e4d7b8347cbaf26d7114bdebe26f85a7` | 7 | 0 | 0.832 s | `9d0f96125cb692dc9f7458ddf138ff130be2b1d4b20d18fc4d71573b0c2b869f` |
| #86 | `aede7f069ee7a5190bb5ce1746296e86f976ea9f` | 6,718 | 2,218 | 858.138 s | `5219b0fc61a2c0994b535e370a2c03fb1ca5b4503cd6d6d31470b929d76b62b9` |
| #85 | `99583cfcc8ef63508490860f6a2c2fadf4d3980c` | 340 | 116 | 17.801 s | `e63f2a164fd10712c45ae8d4efa6c2b54fee3d8c603d865a4ae0051c3824f331` |

All five heads used requirements digest
`c00bd24f7b87c160202ad3b3b2f14f7521ea4e88582d032a7805a584f69e9d46`
and runner `python -c pass`; no project tests ran. Exit 2 with a complete cache
and canonical list is generation-complete. PR #91 selected no production file,
so mutmut was not launched and its `null` exit is the intentional zero-scope
sentinel. Raw cache databases were replaced between heads and are not retained;
that is a provenance limit, not evidence for later terminal outcomes.

The independent review accepted these five figures for Q22. It did not convert
the unavailable phase timing above into a pass, and the generated lists do not
claim killed, survived, timeout, or suspicious outcomes.
