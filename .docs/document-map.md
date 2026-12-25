# Document map

```mermaid
flowchart TB
  Hub[".docs/README.md"]
  Arch["architecture.md"]
  Comp["composition.md"]
  Code["code-mode.md"]
  Know["knowledge.md"]
  Ont["ontology.md"]
  Run["runtime.md"]
  App["application.md"]
  Ops["operations.md"]
  Local["operations/local.md"]
  Deploy["operations/deploy.md"]
  Vis["visuals/"]

  Hub --> Arch
  Arch --> Comp
  Comp --> Code
  Code --> Know
  Know --> Ont
  Ont --> Run
  Run --> App
  App --> Ops
  Ops --> Local
  Ops --> Deploy
  Hub --> Vis
```

| Document | What it decides |
| --- | --- |
| [README.md](README.md) | What the harness is, and the reading order |
| [architecture.md](architecture.md) | Authority, callers, processes, namespace tenancy |
| [composition.md](composition.md) | How the planner produces a plan from a dialed namespace, including the `ask-user` skill, optional workflow gates, and optional registry tools |
| [code-mode.md](code-mode.md) | The `codeMode` registry item, OpenAPI libraries, agent script generation, sandbox checks |
| [knowledge.md](knowledge.md) | Gateway reads, planning citations, session memory, and caller-input facts |
| [ontology.md](ontology.md) | Ontology reads, product object proposals, and stage use |
| [runtime.md](runtime.md) | Dispatch, waiting and resume, sandbox, model calls, placement |
| [application.md](application.md) | `/v1` routes, request scope, caller input, configuration, refusals |
| [glossary.md](glossary.md) | Scope, namespace, dial, collections, and the other harness terms |
| [operations.md](operations.md) | Identity, audit, evaluation, first install |
| [operations/local.md](operations/local.md) | Local control plane and validator |
| [operations/deploy.md](operations/deploy.md) | Image promotion and GitOps |
| [visuals/](visuals/README.md) | Shared drawings |
| [plan.md](plan.md) | Migration from the Darkfield agents design |

Implementation sits beside the docs:

```text
src/redrover_harness/     processes
registry/                 seed capabilities
evals/                    seed evaluation definitions, cases, and fixtures
app/                      validator UI
deploy/                   image and manifests
```
