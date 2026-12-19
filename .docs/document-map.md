# Document map

```mermaid
flowchart TB
  Hub[".docs/README.md"]
  Arch["architecture.md"]
  Comp["composition.md"]
  Know["knowledge.md"]
  Run["runtime.md"]
  App["application.md"]
  Ops["operations.md"]
  Local["operations/local.md"]
  Deploy["operations/deploy.md"]
  Vis["visuals/"]

  Hub --> Arch
  Arch --> Comp
  Comp --> Know
  Know --> Run
  Run --> App
  App --> Ops
  Ops --> Local
  Ops --> Deploy
  Hub --> Vis
```

| Document | What it decides |
| --- | --- |
| [README.md](README.md) | What the harness is, and the reading order |
| [architecture.md](architecture.md) | Authority, callers, processes, tenancy |
| [composition.md](composition.md) | How a plan is built from registered components |
| [knowledge.md](knowledge.md) | Gateway reads, planning citations, session memory |
| [runtime.md](runtime.md) | Dispatch, sandbox, model calls, placement |
| [application.md](application.md) | `/v1` routes, configuration, refusals |
| [operations.md](operations.md) | Identity, audit, evaluation, first install |
| [operations/local.md](operations/local.md) | Local control plane and validator |
| [operations/deploy.md](operations/deploy.md) | Image promotion and GitOps |
| [visuals/](visuals/README.md) | Shared drawings |
| [plan.md](plan.md) | Migration from the Darkfield agents design |

Implementation sits beside the docs:

```text
src/redrover_harness/     processes
registry/                 seed capabilities
app/                      validator UI
deploy/                   image and manifests
```
