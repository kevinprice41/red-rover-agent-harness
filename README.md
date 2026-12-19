# Red Rover agent harness

Official repository for the Red Rover agent harness: the design of a run, the capability registry, session memory, and the control plane that manages the harness on the cluster.

A caller names a goal. The harness pins registered capabilities into an execution plan and runs that plan under the caller’s identity. Factory agents, coding agents, and the assistant inside a released product use the same harness. Knowledge stays in the [document hub](https://github.com/kevinprice41/red-rover-hub) and the [semantic knowledge engine](https://github.com/kevinprice41/red-rover-graph). The harness reads those stores. It does not author them.

![Harness layers](.docs/visuals/layers.svg)

## Start here

| If you need to… | Open |
| --- | --- |
| Understand the harness | [.docs/README.md](.docs/README.md) |
| See the drawings | [.docs/visuals/README.md](.docs/visuals/README.md) |
| Read the `/v1` contract | [.docs/application.md](.docs/application.md) |
| Run the service locally | [.docs/operations/local.md](.docs/operations/local.md) |
| Deploy to EKS | [.docs/operations/deploy.md](.docs/operations/deploy.md) |

## What lives here

| Path | Contents |
| --- | --- |
| [`.docs/`](.docs/) | Expanded design, drawings, and operator notes |
| [`src/redrover_harness/`](src/redrover_harness/) | Control plane, registry, session service, orchestrator, and worker |
| [`registry/`](registry/) | Seed capabilities for local work |
| [`app/`](app/) | Validator UI that calls `/v1` |
| [`deploy/`](deploy/) | Container image and Kubernetes manifests |
| [`.github/workflows/`](.github/workflows/) | Checks, image publish, and EKS promotion |

Cluster GitOps lives in `red-rover-gitops`. This repository owns the harness contract and the processes in namespace `agents`. The validator UI is how a person checks that service.
