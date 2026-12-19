# Agent harness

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
| [knowledge.md](knowledge.md) | How a run reads the graph, how planning uses it, and where session memory lives |
| [runtime.md](runtime.md) | Control plane, dispatch, sandbox, code mode, and model calls |
| [application.md](application.md) | The `/v1` contract a workbench, a BFF, or the validator UI calls |
| [operations.md](operations.md) | Identity, Bedrock, telemetry, audit of a run, evaluation, and the first install |
| [operations/local.md](operations/local.md) | Run the control plane and the validator against the seed registry |
| [operations/deploy.md](operations/deploy.md) | Image, GitHub Actions, and EKS promotion |

Namespace `agents` holds the control plane, the registry, the session service, the orchestrator, and the workers. LiteLLM stays in `inference`. The semantic gateway stays in `knowledge`. The product document service stays in `apps`.

## What a first reader should keep

| Idea | Meaning |
| --- | --- |
| One job, one caller | A run names one product, one generation, and one identity |
| Pin before dispatch | Every capability on the plan has a version. Search hits are not executed |
| Three memories | Knowledge, the plan, and the session stay on different write paths |
| Selection, not props | The agent returns `{ component, version, entityId }`. The BFF loads the entity |
| No public ingress | Callers are in-cluster. The validator UI is how a person checks the service |
