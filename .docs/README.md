# Agent harness documentation

Current-state documentation for this repository. Pages are taken from source, tests, evaluation fixtures, deploy manifests, workflows, and scripts.

| If you need to… | Open |
| --- | --- |
| Understand the current harness | [Implementation](implementation/README.md) |
| See how the pieces fit | [Architecture](implementation/architecture.md) |
| See every file in the tree | [Layout](implementation/layout.md) |
| Look up a setting | [Config](implementation/config.md) |
| See each process | [Processes](implementation/processes.md) |
| Read the `/v1` contract | [HTTP](implementation/http.md) |
| See caller tokens | [Auth](implementation/auth.md) |
| See catalog load, dial, and pin | [Registry](implementation/registry.md) |
| See how a plan is produced | [Planner](implementation/planner.md) |
| Start, wait, resume, or cancel a run | [Runs](implementation/runs.md) |
| See the step loop | [Orchestrator](implementation/orchestrator.md) |
| See step execution | [Worker](implementation/worker.md) |
| Look up a tool | [Tools](implementation/tools.md) |
| See gateway and fixture reads | [Knowledge](implementation/knowledge.md) |
| See script generation and the sandbox | [Code mode](implementation/code-mode.md) |
| See session records | [Session](implementation/session.md) |
| See evaluations | [Evaluations](implementation/evals.md) |
| See memory and ClickHouse | [Store](implementation/store.md) |
| Look up record shapes | [Data](implementation/data.md) |
| See run, evaluation, and promotion flows | [Flows](implementation/flows.md) |
| Run the service locally | [Local](implementation/local.md) |
| Build, promote, or inspect cluster profiles | [Deploy](implementation/deploy.md) |
| See progress, audit, metrics, and OTLP | [Observability](implementation/observability.md) |
| See what the tests cover | [Tests](implementation/tests.md) |

## Layout

```text
.docs/
  implementation/     current state of the repository
  tech-design/        sequenced enhancement history
```
