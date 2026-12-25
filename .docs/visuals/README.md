# Visuals

These drawings are the shared pictures for the agent harness documentation. Design pages and operator notes link here so the same layout is not redrawn in five places.

| Drawing | Shows |
| --- | --- |
| [layers.svg](layers.svg) | Callers, control plane, registry, session memory, worker, and the stores the harness reads |
| [processes.svg](processes.svg) | Processes in namespace `agents` and the peers they call |
| [composition.svg](composition.svg) | Domain, tools, agents, step types, workflows, skills, registry, and the plan |
| [run-path.svg](run-path.svg) | The assistant turn from BFF to selection, including a wait for caller input |
| [memories.svg](memories.svg) | Knowledge, planning memory, and session memory |
| [ontology-sdlc.svg](ontology-sdlc.svg) | Discovery, design, and architecture reading and extending ontology objects |
| [runtime-layers.svg](runtime-layers.svg) | Control plane, messaging, execution, and inference |
| [namespace.svg](namespace.svg) | Restricted namespace `agents` and its peers |
| [deploy-path.svg](deploy-path.svg) | GitHub Actions, tenant ECR, GitOps digest pin, Flux, and private EKS |

Open a drawing from the page that uses it. The hub [README](../README.md) is the place to start.
