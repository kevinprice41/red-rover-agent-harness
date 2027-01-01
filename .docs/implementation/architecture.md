# Architecture

Current process model and in-process wiring. See [README.md](README.md) for the page index.

## Ownership

This repository owns the harness image, process entrypoints, `/v1` contract, evaluation fixtures, and the Kubernetes profiles under `deploy/`. Cluster apply lives in `red-rover-gitops`. The executable catalog lives in `red-rover-hub` under `corpus/registry`. Knowledge reads go to the semantic gateway in `red-rover-graph`. Document writes go to the document hub.

The worker comment in source says the worker has no AWS identity and does not write Loom. Document proposals go through `document.propose` to the hub.

## Process roles

`python -m redrover_harness <process>` starts one uvicorn app on `LISTEN_HOST`:`LISTEN_PORT`, default `0.0.0.0:8080`. The image entrypoint is `python -m redrover_harness`. The image default command is `control`.

| Process | App | What the HTTP surface does |
| --- | --- | --- |
| `all` | `control_app` | Full control API plus `GET /catalog-receipt` |
| `control` | `control_app` | Full control API. No catalog receipt |
| `registry` | `registry_app` | Registry list, search, dial, resolve. Authenticates when `REQUIRE_AUTH=true` |
| `session` | `session_app` | `GET /v1/sessions/{session_id}`. Authenticates when `REQUIRE_AUTH=true` |
| `orchestrator` | `orchestrator_app` | Health, ready, metrics only |
| `worker` | `worker_app` | Catalog receipt, health, `POST /v1/steps`. Steps authenticate when `REQUIRE_AUTH=true` |
| `eval` | `eval_app` | Evaluation routes only |

Every process still calls `build_harness()`. A registry pod therefore also constructs a store, planner, worker, and evaluation objects. Only the HTTP routes of that process are served.

## In-process wiring

```mermaid
flowchart TB
  HTTP[control_app]
  CP[ControlPlane]
  PL[Planner]
  REG[Registry]
  SES[SessionService]
  OR[Orchestrator]
  WK[Worker]
  TL[Tools]
  KN[Knowledge]
  CM[CodeMode]
  EV[EvaluationService or RemoteEvaluationClient]
  ST[Store]
  ES[Eval store]

  HTTP --> CP
  HTTP --> EV
  CP --> PL
  CP --> OR
  CP --> SES
  CP --> ST
  PL --> REG
  PL --> KN
  OR --> WK
  OR --> SES
  WK --> TL
  WK --> CM
  TL --> KN
  CM --> REG
  EV --> CP
  EV --> ES
```

`build_harness()`:

1. Opens the run store with `open_store`.
2. Loads the registry from `REGISTRY_DIR`.
3. Constructs Knowledge, Tools, Models, Libraries, Planner, Progress, and CodeMode.
4. Sets `tools.scripts` so named script tools `compare_inventory` and `collect_web_sources` run through `CodeMode.run_published`.
5. Constructs Worker, Orchestrator, and ControlPlane.
6. Opens the eval store. If `EVAL_URL` is set and the process is `control`, evaluations go through `RemoteEvaluationClient`. Otherwise `EvaluationService` runs cases in this process.

## What the cluster split actually does

Review and GitOps manifests start six Deployments from the same image:

```text
harness      args: control     EVAL_URL, REGISTRY_URL, SESSION_URL
registry     args: registry
session      args: session
orchestrator args: orchestrator
worker       args: worker      MCP_BASE_URL, GATEWAY_URL, LITELLM_URL
eval         args: eval        HARNESS_URL
```

Control sets `EVAL_URL`, so cluster evaluation HTTP on the control plane is a proxy to `http://eval.foundations.svc:8080`. The eval process sets `HARNESS_URL`, so case runs are `POST`ed to `http://harness.foundations.svc:8080/v1/runs` and then polled.

Control also sets `REGISTRY_URL` and `SESSION_URL`. No source module reads those settings. The orchestrator and worker manifests set `SESSION_URL`. The orchestrator process serves probes only. The worker process executes `POST /v1/steps` against its own in-process Worker. Control never posts to that route.

`NATS_URL` exists on Settings. No source module reads it. There is no JetStream consumer in this repository.

## Local single process

`python -m redrover_harness all` is the local source path. Tests build one in-memory harness. Evaluations run in the same process because `EVAL_URL` is empty. Knowledge, domain tools, and web search use fixtures unless the matching URL or key is set.

## External calls

| Dependency | Setting | Call |
| --- | --- | --- |
| Semantic gateway | `GATEWAY_URL` | `POST {GATEWAY_URL}/v1/tools/{tool}` timeout 10s |
| Document hub | `DOCUMENT_HUB_URL` | `PUT /v1/documents`, `PUT /v1/ontology`, `GET /v1/products/{namespace}` |
| LiteLLM | `LITELLM_URL` | `POST /v1/chat/completions` timeout 60s |
| MCP | `MCP_BASE_URL` | `POST {MCP_BASE_URL}/{namespace}-mcp/tools/{name}` or `platform-mcp` |
| Exa | `EXA_API_KEY`, `EXA_BASE_URL` | `POST /search` and `POST /contents` |
| ClickHouse | `CLICKHOUSE_HOST`:`CLICKHOUSE_PORT` | HTTP, default port 8123 |
| Eval service | `EVAL_URL` | Control proxy, timeout 300s |
| Control plane | `HARNESS_URL` | Eval process case runs, timeout 300s |
| JWKS | `JWKS_URL` or issuer certs path | Signing key for caller JWT when `REQUIRE_AUTH=true` |
| RBAC | `RBAC_URL` | `GET /v1/subjects/{sub}/access` when `REQUIRE_AUTH=true` |
| OTLP | `OTEL_EXPORTER_OTLP_ENDPOINT` | gRPC traces and logs, insecure |

Caller tokens are forwarded as `Authorization: Bearer …` on gateway, hub, MCP, and RBAC calls when the run stored a token.
