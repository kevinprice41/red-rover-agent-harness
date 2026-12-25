# Agent harness migration plan

This repository is the official home of the Red Rover agent harness. The source of the design is Darkfield `.docs/design/agents`. Graph and document hub already moved the same way: expand the design, put the cluster service in the official repository, and leave GitOps as the desired state.

## Outcome

A reader can open this repository and understand the harness without the Darkfield tree. A caller can start, watch, wait for caller input, resume, and cancel a run through the control plane on the cluster. A person can validate that same `/v1` contract in the browser.

| Surface | Address |
| --- | --- |
| Control plane | `harness.agents.svc:8080` |
| Capability registry | `registry.agents.svc:8080` |
| Session service | `session.agents.svc:8080` |
| Semantic gateway | `semantic-gateway.knowledge.svc:8080` |
| Product document service | `document-hub.apps.svc:4177` |
| LiteLLM | `litellm.inference.svc:4000` |

## Work

1. Migrate the six Darkfield agent documents into `.docs/`, rewrite them for Red Rover names, and expand each page so a first reader can follow it.
2. Add drawings for authority, composition, the run path, the three memories, runtime layers, namespace `agents`, and the deploy path.
3. Build the harness processes from one `linux/arm64` image: control plane, registry, session service, orchestrator, and the review worker.
4. Publish the `/v1` contract the factory workbench and the product BFF call, including `POST /v1/runs/{runId}/input` for a waiting run, plus a validator UI that uses those same routes.
5. Add CI, image promotion, and GitOps desired state for namespace `agents`, ClickHouse database `agents`, and the network-policy follow-ons.
6. Point the Darkfield agents folder at this repository.

## First install slice

The review profile runs one control-plane replica, one registry replica, one session-service replica, one orchestrator replica, and KEDA-scaled review workers. OpenShell stays on the later platform tag. Until that tag, the worker is a restricted Deployment with the same allow-list and the same absence of AWS credentials.

Local mode uses an in-memory session store, the seed registry, and fixture tools. Cluster mode uses ClickHouse `agents`, JetStream stream `RUN`, the semantic gateway, and LiteLLM.

## Out of this slice

- Installing OpenShell CRDs and the OpenShell gateway
- A public harness ingress
- Writing Loom edges, hub documents, or domain records from the harness
- Storing prompts, completions, or bearer tokens on session rows
- OpenShell isolation for generated scripts. Until that tag, the review worker runs the same checker and libraries in process

## Code mode

The harness seeds `product.inventory-compose@1.0.0`, generates a script against the named APIs, and runs that script as a standalone `codeMode` run, as a `code` step on `product-b.inventory@1`, or as an `agent` step on `product-b.compose@1`.
