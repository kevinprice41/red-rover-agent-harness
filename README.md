# Red Rover agent harness

Official repository for the Red Rover agent harness: the control plane, capability registry, session memory, orchestrator, worker, and evaluation service.

A caller names a goal and a scope. The scope is the namespace and the generation. The harness dials that namespace into the registry items the run may use, produces a workflow for that goal, pins those capabilities into an execution plan, and runs the plan under the caller’s identity. When a run still needs information from the caller, it waits and the same run continues after the caller posts the answer. Knowledge stays in the [document hub](https://github.com/kevinprice41/red-rover-hub) and the [semantic knowledge engine](https://github.com/kevinprice41/red-rover-graph).

## Start here

| If you need to… | Open |
| --- | --- |
| Understand the current harness | [.docs/implementation/README.md](.docs/implementation/README.md) |
| Read the `/v1` contract | [.docs/implementation/http.md](.docs/implementation/http.md) |
| Run the service locally | [.docs/implementation/local.md](.docs/implementation/local.md) |
| Build and deploy on the local cluster | `./scripts/local-build.sh` |
| Build, promote, or inspect cluster profiles | [.docs/implementation/deploy.md](.docs/implementation/deploy.md) |

## What lives here

| Path | Contents |
| --- | --- |
| [`.docs/`](.docs/) | Current-state implementation documentation |
| [`src/redrover_harness/`](src/redrover_harness/) | Control plane, registry, session service, orchestrator, worker, and evaluations |
| `REGISTRY_DIR` | Executable catalog supplied by the hub checkout at `../red-rover-hub/corpus/registry` |
| [`deploy/`](deploy/) | Kubernetes manifests |
| [`docker/Dockerfile`](docker/Dockerfile) | Process image |
| [`.github/workflows/`](.github/workflows/) | Checks, image publish, and GitOps promotion |

Cluster GitOps lives in `red-rover-gitops`. This repository owns the harness contract and the processes in namespace `agents`.
