# Agent harness

[Refresh the executable catalog and replay pinned runs](operations/local.md#catalog-refresh-and-replay).

The harness is how a Red Rover environment accepts a goal, builds a plan from registered components, and runs that plan under a caller’s identity. Factory agents, coding agents, and the assistant inside a released product use the same harness.

The concept is the agentic-harness chapter of the Red Rover design narrative. This folder is the hosted design of that concept on the cluster, the [document hub](https://github.com/kevinprice41/red-rover-hub), and the [semantic knowledge engine](https://github.com/kevinprice41/red-rover-graph).

![Harness layers](visuals/layers.svg)

```mermaid
flowchart LR
  callers["Factory workbench · product BFF"] --> control["Harness control plane"]
  control --> registry["Capability registry"]
  control --> planner["Planner"]
  planner --> gateway["Semantic gateway"]
  planner --> session["Session memory"]
  control --> bus["JetStream · RUN"]
  bus --> worker["Worker"]
  worker --> mcp["Product MCP"]
  worker --> gateway
  worker --> litellm["LiteLLM · Bedrock"]
  worker --> session
```

## Read in this order

| Document | What it settles |
| --- | --- |
| [architecture.md](architecture.md) | Authority, processes, callers, and what stays outside the harness |
| [composition.md](composition.md) | Domain, tools, agents, step types, workflows, skills, the registry, and the execution plan |
| [code-mode.md](code-mode.md) | The `codeMode` registry item, OpenAPI contracts, Python libraries, and agent-generated scripts |
| [knowledge.md](knowledge.md) | How a run reads the graph, how planning uses it, and where session memory lives |
| [ontology.md](ontology.md) | How a run reads the composed ontology and proposes product object versions |
| [runtime.md](runtime.md) | Control plane, dispatch, sandbox, code mode execution, and model calls |
| [application.md](application.md) | The `/v1` contract a workbench, a BFF, or the red-rover-local admin console calls |
| [glossary.md](glossary.md) | Scope, namespace, dial, collections, and the other harness terms |
| [operations.md](operations.md) | Identity, Bedrock, telemetry, audit of a run, evaluation, and the first install |
| [operations/local.md](operations/local.md) | Run the control plane with the hub registry |
| [operations/deploy.md](operations/deploy.md) | Image, GitHub Actions, and EKS promotion |

Namespace `agents` holds the control plane, the registry, the session service, the orchestrator, the evaluation service, and the workers. LiteLLM stays in `inference`. The semantic gateway stays in `knowledge`. The product document service stays in `apps`.

## What a first reader should keep

| Idea | Meaning |
| --- | --- |
| One job, one caller | A run names one namespace, one generation, and one identity |
| Scope then dial | The planner closes that namespace into the registry items the run may pin |
| Produce then pin | The planner produces the workflow for this goal, then pins every capability. Search hits are not executed |
| Optional tools | A tool is a registry component. An agent may name it. Other agents and workflows do not receive it |
| Query the graph registry | Agents discover components, agents, skills, and solutions through `query-registry` and `registry.query` |
| Code mode | A `codeMode` registry item names the APIs in scope and the skill used to generate scripts. The agent writes Python against those APIs |
| Three memories | Knowledge, the plan, and the session stay on different write paths |
| Selection, not props | The agent returns `{ component, version, entityId }`. The BFF loads the entity |
| Ask the caller | The platform skill `ask-user` is loaded on every plan. The agent decides when required information is missing, the run waits, and `POST /v1/runs/{runId}/input` records the answer. A workflow may add a gate on that same wait |
| No public ingress | Callers are in-cluster. The red-rover-local admin console is how a person checks the service |
