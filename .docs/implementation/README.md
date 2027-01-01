# Agent harness implementation

Current state of `red-rover-agent-harness`, taken from source, tests, evaluation fixtures, deploy manifests, workflows, and scripts in this working tree. Prior design documents were not used as the source of truth.

The harness accepts a goal and a scope, plans from the capability registry, and runs the plan. One image starts one process: `all`, `control`, `registry`, `session`, `orchestrator`, `worker`, or `eval`.

Cluster GitOps lives in `red-rover-gitops`. This repository owns the process image, the `/v1` contract, the evaluation fixtures, and the review and local Kubernetes profiles.

## Pages

| Page | Contents |
| --- | --- |
| [architecture.md](architecture.md) | Process roles, in-process wiring, what the split HTTP surfaces actually do |
| [layout.md](layout.md) | Every root in the repository and what each file does |
| [config.md](config.md) | Every setting, default, and whether the run path reads it |
| [processes.md](processes.md) | CLI, each FastAPI app, health, and readiness |
| [http.md](http.md) | Every HTTP route, status code, and auth requirement |
| [auth.md](auth.md) | Caller tokens, JWKS verify, RBAC access, labels, and scope checks |
| [registry.md](registry.md) | Catalog load, digest, pin, dial, align, search, and live reload |
| [planner.md](planner.md) | Scope close, capability select, produced steps, citations |
| [runs.md](runs.md) | Control-plane run lifecycle, wait, cancel, ownership, and delivery |
| [orchestrator.md](orchestrator.md) | Step loop, checkpoints, gates, replan, and output |
| [worker.md](worker.md) | Step types, tool allow-list, agent writes, and local fallbacks |
| [tools.md](tools.md) | Every tool name the worker can invoke |
| [knowledge.md](knowledge.md) | Gateway path, local fixtures, and document proposals |
| [code-mode.md](code-mode.md) | Script generation, published scripts, libraries, and the AST sandbox |
| [session.md](session.md) | Sessions, turns, plans, facts, and checkpoints |
| [evals.md](evals.md) | Definitions, cases, scoring, compare, and the eval process |
| [store.md](store.md) | Memory and ClickHouse stores, tables, and hydrate behavior |
| [data.md](data.md) | Record shapes for runs, plans, events, registry items, and evaluations |
| [flows.md](flows.md) | Run, wait, evaluation, image build, and promotion flows |
| [local.md](local.md) | Source process, local cluster, catalog receipt, and checks |
| [deploy.md](deploy.md) | Image, local profile, review profile, CI, release, and GitOps promotion |
| [observability.md](observability.md) | Progress events, audit, Prometheus, and OTLP |
| [tests.md](tests.md) | What the pytest suite covers and the current check results |

## Logical breakdown

| Path | What it is |
| --- | --- |
| `src/redrover_harness/` | Control plane, registry, planner, session, orchestrator, worker, evaluations, tools, and stores |
| `evals/` | Three evaluation definitions, three cases, and three fixtures |
| `deploy/kustomize/base/` | Review Kubernetes profile: six processes in namespace `foundations` |
| `deploy/local/` | Local Kubernetes profile: five processes, LoadBalancer `8080`, no eval Deployment |
| `docker/Dockerfile` | `python:3.12-slim-bookworm` image. Hub catalog copied to `/app/registry` |
| `tests/` | Pytest suite. Current run: 110 passed |
| `.github/workflows/` | CI, release image publish, and GitOps promotion |
| `scripts/` | Local image build, GitOps pin script, and manifest parse check |
| `REGISTRY_DIR` | Executable catalog. Default `../red-rover-hub/corpus/registry`. Image path `/app/registry` |

`runtime.build_harness()` wires Registry, SessionService, Knowledge, Tools, Planner, Worker, Orchestrator, ControlPlane, CodeMode, and EvaluationService or RemoteEvaluationClient.

`all` and `control` both serve `control_app`. `GET /catalog-receipt` is mounted on `all` and on the worker process.

## How it works

`POST /v1/runs` authenticates the caller, loads RBAC access when auth is required, closes the scope, opens or reuses a session, plans, stores the plan, and returns `202`. Execution continues on a daemon thread inside the same process.

```mermaid
sequenceDiagram
  participant Client
  participant Control as Control plane
  participant Planner
  participant Registry
  participant Orch as Orchestrator thread
  participant Worker
  Client->>Control: POST /v1/runs
  Control->>Control: verify token and load access
  Control->>Planner: plan goal and scope
  Planner->>Registry: refresh, pin, dial, align, intersect access
  Control-->>Client: 202 run snapshot
  Control->>Orch: start thread
  loop each plan step
    Orch->>Worker: execute step
  end
```

Planning refreshes the registry, pins a catalog digest, dials the closed scope, aligns a named workflow or searches from the goal, intersects the aligned set with caller access, then produces steps, tools, gates, and citations.

Worker step types: `tool`, `code`, `agent`, `think`, `condition`, `replan`. A step that needs caller input parks the run as `waiting`. `POST /v1/runs/{runId}/input` and `POST /v1/runs/{runId}/gates` both record the answer and dispatch the run again.

The Kubernetes split deploys registry, session, orchestrator, worker, and eval as separate processes. The run path still plans and executes inside the control process. Control does not call `REGISTRY_URL`, `SESSION_URL`, or the worker `POST /v1/steps` route. `NATS_URL` is unused.

## Data and dependencies

| Store | Current behavior |
| --- | --- |
| Runs, sessions, plans, events | Memory by default. ClickHouse database `agents` when `STORE_BACKEND=clickhouse` and the process is not `eval` |
| Evaluations | Memory, or ClickHouse database `evals` when the process is `eval` or `all` |
| Registry | JSON and Python files from `REGISTRY_DIR` |
| Knowledge | Semantic gateway `POST /v1/tools/{tool}` when `GATEWAY_URL` is set; otherwise in-process fixtures for `product-a` and `product-b`. Caller token is forwarded |
| Documents | Hub `PUT /v1/documents` and `PUT /v1/ontology` when `DOCUMENT_HUB_URL` is set. Caller token is forwarded |
| Access | RBAC `GET /v1/subjects/{sub}/access` when `REQUIRE_AUTH=true` |
| Domain facts | MCP `POST /{namespace}-mcp/tools/{name}` when `MCP_BASE_URL` is set; otherwise fixtures |
| Models | LiteLLM `POST /v1/chat/completions` |
| Web | Exa when `EXA_API_KEY` is set; otherwise fixtures |

## Checks

Current working tree:

- `ruff check src tests scripts` passes
- `pytest -q` passes 110 tests
- `python3 scripts/check-manifests.py` parses 2 files under `deploy/kustomize/base/`
- CI also builds the `linux/arm64` image
- Release publishes to ECR on `v*` tags
- Promote opens a GitOps pull request that pins `platform/instances/harness.yaml`

## Current limits

- Run execution is in-process on control. Daemon threads hold live runs.
- Control is not safe to scale horizontally while runs live on those threads.
- The orchestrator process serves probes only. It has no authenticated `/v1` routes.
- `GET /v1/status` and `GET /catalog-receipt` stay unauthenticated.
- The daemon thread that executes a run does not bind caller access. Planning on the request path does. Factory writes then use the plan write list and forward the run token to Hub.
- A partial factory batch can leave accepted documents in Hub. Delivery reports that state and does not roll those writes back.
- Fixture Graph reads cannot establish delivery `verified`.
- `boto3` is a declared dependency and is unused. The worker has no AWS identity.
- Review-profile control uses ClickHouse user `agents_reader` while `ClickHouseStore` inserts.
- Review-profile worker sets `MCP_BASE_URL`. This repository has no MCP Deployment. GitOps also has no MCP Deployment.
- Review and local profiles set `DOCUMENT_HUB_URL`. This repository has no document-hub Deployment.
- `promote-gitops.py` requires at least five `image:` lines. The current GitOps harness manifest has six, including eval. The script rewrites every `image:` line.
- Local build restarts five Deployments and does not restart eval. The local profile has no eval Deployment.
