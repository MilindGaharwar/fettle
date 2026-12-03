---
fettle-work-item: v2
id: graph-repair-function-evidence
status: open
scope:
  - docs/backlog/graph-repair-function-evidence.md
  - docs/engagement/TODO.md
  - docs/plan-index.md
  - docs/ROADMAP.md
spec: change-integrity-implementation-plan
---

# Graph repair, then function-level evidence

Recorded 2026-12-03 from the
[independent review](../reviews/2026-12-03/independent-review.md). Proposed;
planning only. No implementation is authorised by this item. It is Phase E
items E11 and E12 in the [to-do list](../engagement/TODO.md).

## Why

Measured on `main` at `0297bf9`:

- `fettle graph impact` returned the same 376 nodes for three unrelated files.
  The default walk is undirected, so the answer does not depend on the change.
- The graph has 1,659 import edges, 2 `verifies` edges and no `implements`
  edge. All 47 work-item nodes have no edge.
- Modules that the dispatcher loads by name have no import edge from it.
- The build takes about 8 seconds for 1,055 edges. Most of that time
  recomputes one provider digest per edge.

The graph therefore gives no guidance today, and adding detail to it would
make it slower without making it more useful.

## Part 1: repair the file-level graph (E11)

In this order:

1. Compute the provider digest once per provider result. The graph digest must
   not change.
2. Resolve imports correctly: `from package import module`, relative imports,
   and modules loaded by name at a lower confidence. Report the provider as
   partial when a local import cannot be resolved. Add a regression showing no
   new block from `stop_quality_gate`, which reads the same import graph.
3. Read trace markers from the syntax tree, not from string matches. Exclude
   fixtures and examples. Join the test node and the module node of one file.
   Link work items to specs that exist.
4. Make the default `graph impact` a directed walk of dependents. Keep
   `--contextual` opt-in.

Done when: two unrelated files give different answers;
`fettle/dispatcher_registry.py` appears as a dependent of `fettle/tdd_gate.py`;
no test node comes from a fixture; the build is at least four times faster on
a pinned runner with an unchanged digest; and held-out recall and precision on
a corpus frozen beforehand meet a bar the owner sets beforehand.

## Part 2: function-level evidence, in shadow (E12)

Starts only after Part 1 is done. It is the new hypothesis that the
[contextual-impact plan](../contextual-impact-implementation-plan.md) requires,
and it needs its own plan, approval and a fresh corpus frozen before
implementation.

- A Python provider emits function and class nodes with `defines` edges,
  through the existing provider contract in `fettle/providers/base.py`, and is
  registered as the [behavior map](../behavior-map.md) describes.
- Edges from a test to the functions it executes come from recorded per-test
  coverage and are marked measured.
- Static `calls` edges are marked guessed. The dispatcher loads every gate by
  name, so a static resolver cannot see those calls.
- Every result is bound to the source snapshot digest. A stale or partial
  index is reported as unknown, never as no impact.
- The provider runs in shadow and feeds no gate and no test selection.

Promoted only if, on the frozen corpus, fewer tests are selected, no
regression is missed, and the cost per verified change falls.

## Out of scope

- A control-flow or data-flow engine.
- Any external indexer as an authority; see the
  [advisory code-intelligence evaluation](../advisory-code-intelligence-evaluation.md).
- Java, Rust and .NET. They stay parked until Part 2 passes for Python, a
  workspace adapter exists for the language, and demand is measured.
- Graph guidance before an edit, and Stop obligations from graph impact. Both
  wait for Part 1's recall result and a build that fits the hook budget.
