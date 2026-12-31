# Planner

`Planner.plan` refreshes the registry, pins the catalog, and produces a plan. The returned plan includes `catalogDigest`.

## Inputs

Goal, closed scope, generation, optional workflow, optional codeMode, authorization, revision, and optional plan id. Control passes `workflow` and `codeMode` separately. The named ref is `codeMode or workflow`.

## Select

1. Dial the closed scope, with the named ref when present.
2. If a name was given, it must resolve inside `registry.list(scope)`. Otherwise `PlanError`.
3. If no name was given, select in this order:
   - first scope `refs` entry
   - search hits of kind `workflow`, `codeMode`, or `agent`. Hits are sorted by numeric version descending, then re-sorted by higher score, then workflow or codeMode before agent, then id. The second sort is stable, so version order remains among equal score, kind, and id
   - first visible dialed item of those kinds
4. No match is `no capability in the dialed scope matches this goal`.

Align failure becomes `PlanError`.

## Produced steps

Workflow steps keep `id`, `type`, and versioned `capability`. If the resolved capability kind is `codeMode`, the planned type becomes `code`. Optional step fields copied: `predicate`, `gate`, `prompt`, `after`, `choices`.

Tools on the aligned set with `planStep` true are inserted as type `tool` immediately before the first `agent` step. Step id is the tool id with `.` replaced by `_`. Sort is `planOrder` then id. Default `planOrder` is 1000. Tools already present as workflow steps are not inserted again.

Workspace tools currently set `planStep`. A goal that selects `workspace.agent@1.0.0` therefore plans `workspace.read`, `workspace.patch`, `workspace.diff`, and `verify.run` before the agent step. Product review does not gain those tools.

## Plan body

| Field | Source |
| --- | --- |
| `planId` | `pln_NN` unless a replan reuses the id |
| `revision` | 1, or previous plus one on replan |
| `goal`, `scope`, `generation` | Request |
| `projectionVersion` | Same as generation |
| `workflow`, `recipe` | Aligned `id@version` |
| `produced` | Always `true` |
| `steps` | Produced steps |
| `skills` | Aligned skill refs |
| `citations` | Coverage and registry query |
| `tools`, `codeMode`, `contracts`, `libraries`, `scripts` | Align |
| `collections` | Dial, then workflow, then first aligned agent |
| `queries` | Dial |
| `gates` | Workflow gates |
| `stage` | Workflow stage, else resolved item stage |
| `catalogDigest` | Pinned package digest |

## Citations

Citations call knowledge `coverage` and `query_registry` with gateway arguments for the scope and generation. Coverage `projectionVersion` must equal the requested generation or planning fails with `generation {n} is not served`. Other coverage or registry errors are ignored. Citations are the sorted unique set of coverage citations, unmet requirements, and registry entry ids.

Control also refuses a generation greater than `knowledge.current_generation` before planning, with `generation {n} is invisible`.
