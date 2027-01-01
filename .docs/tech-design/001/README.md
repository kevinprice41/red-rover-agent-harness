# 001 Agent and registry claim filtering

| Field | Value |
| --- | --- |
| sequence | `001` |
| date | 2027-01-01 |
| title | Agent and registry claim filtering |
| supersedes | none |
| baseline | [`.docs/implementation/`](../../implementation/README.md) |
| repository | `red-rover-agent-harness` |
| status | implemented |

Repository history: [`../README.md`](../README.md).

## Requirements artifacts

- User request, 2027-01-01: limit harness agents and registry components with labels and JWT claims
- User clarification, 2027-01-01: a run plans over the agent metadata scope intersected with the caller’s RBAC access
- Foundation Structure tab of [`red-rover-foundation/.docs/red-rover-foundation.drawio`](/Users/kevinprice41/Development/RedRover/red-rover-foundation/.docs/red-rover-foundation.drawio): client applications reach only agents built for their products
- Hub companion design [`red-rover-hub/.docs/tech-design/001/`](/Users/kevinprice41/Development/RedRover/red-rover-hub/.docs/tech-design/001/design.md)
- RBAC companion design [`red-rover-rbac/.docs/tech-design/001/`](/Users/kevinprice41/Development/RedRover/red-rover-rbac/.docs/tech-design/001/design.md)
- Current harness auth, HTTP, and registry pages under [`.docs/implementation/`](../../implementation/README.md)

## Documents

| Document | Contents |
| --- | --- |
| [design.md](design.md) | Harness JWT verification, capability labels, plan-set intersection, tests, lint |
| [plan.md](plan.md) | Execution order for this design |

Companion enhancements for the same change:

- `red-rover-rbac/.docs/tech-design/001/`
- `red-rover-hub/.docs/tech-design/001/`
- `red-rover-graph/.docs/tech-design/001/`
- `red-rover-gitops/.docs/tech-design/003/`
- `red-rover-local/.docs/tech-design/003/`

This repository owns harness token verification and RBAC-filtered agent, registry, run, and evaluation access.
