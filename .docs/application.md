# Harness control plane

The application interface on the agent harness is the control plane. The factory workbench, the product BFF, evaluation jobs, and other cluster callers use it to start a run, read status, resolve a capability, and inspect a session. The browser UI in this repository is a validator of that service. It is not the contract other processes depend on.

![Assistant turn](visuals/run-path.svg)

## 1. Callers

| Caller | Uses the service for |
| --- | --- |
| Factory workbench | Start a factory run against one product and one generation |
| Product BFF | Start an assistant turn and stream status |
| Evaluation job | The same run contract against fixtures |
| Validator UI | Exercise the same `/v1` routes a system caller uses |

The service runs in namespace `agents`. Cluster callers use `harness.agents.svc:8080`. There is no public ingress.

## 2. Contract

The official routes are under `/v1`.

| Method | Path | Does |
| --- | --- | --- |
| `GET` | `/healthz` | Live |
| `GET` | `/readyz` | Store and registry reachable |
| `GET` | `/metrics` | Prometheus scrape |
| `GET` | `/v1/status` | Environment, store, gateway, LiteLLM, registry digest, workflows |
| `GET` | `/v1/registry` | Capabilities visible to the caller’s product scope |
| `GET` | `/v1/registry/search?q=` | Search descriptions |
| `POST` | `/v1/registry/resolve` | Resolve a pinned ref, or align a workflow when `align` is true |
| `GET` | `/v1/registry/{id}?version=` | One capability |
| `POST` | `/v1/runs` | Create a run. Body: `productId`, `goal`, optional `workflow`, `generation`, `sessionId`, `input` |
| `GET` | `/v1/runs` | Runs for this caller |
| `GET` | `/v1/runs/{runId}` | Status, plan, checkpoints, output |
| `GET` | `/v1/runs/{runId}/events` | Step status stream |
| `POST` | `/v1/runs/{runId}/cancel` | Cancel the run |
| `POST` | `/v1/runs/{runId}/gates` | Record a human-gate session fact |
| `GET` | `/v1/sessions/{sessionId}` | Session, turns, plans, and facts for this caller |

`GET /api/docs/*` serves the design documentation to the validator. System callers do not need it.

### Start a run

```bash
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{
    "productId": "intake-recovery",
    "workflow": "intake.recovery-review@1",
    "goal": "Say where usr_17 left off on intake-recovery",
    "generation": 42,
    "input": { "draftId": "drf_01" }
  }'
```

A completed assistant turn returns:

```json
{
  "status": "completed",
  "output": {
    "selection": {
      "component": "RecoveryCard",
      "version": "1.0.0",
      "entityId": "drf_01"
    }
  }
}
```

## 3. Configuration

| Variable | Role |
| --- | --- |
| `REGISTRY_DIR` | Seed registry. Default `registry/` |
| `STORE_BACKEND` | `memory` locally, `clickhouse` in cluster |
| `CLICKHOUSE_HOST` | ClickHouse in namespace `data` |
| `GATEWAY_URL` | Semantic gateway. Empty locally uses fixtures |
| `DOCUMENT_HUB_URL` | Product document service for `document.propose` |
| `LITELLM_URL` | LiteLLM. Empty locally uses a deterministic selection |
| `MCP_BASE_URL` | Product MCP. Empty locally uses fixture envelopes |
| `ENVIRONMENT_ID` | Environment claim the service checks |
| `ISSUER_URL` | Token issuer. Empty skips issuer comparison |
| `REQUIRE_AUTH` | When true, `/v1` expects a bearer token |
| `BEDROCK_ENABLED` | When false, `think` and model-backed `agent` steps are refused |
| `LISTEN_PORT` | Listen port. Default `8080` |

## 4. Authorization

The service checks the same product scope the gateway checks. A token with no product scope may start a foundation-only factory read and may not name a product. A session read that names another caller is rejected. Tokens stay off logs.

In local mode `REQUIRE_AUTH` is false and the caller may start runs against the seed products.

## 5. Write path

```mermaid
sequenceDiagram
  participant Caller
  participant Control
  participant Registry
  participant Planner
  participant Session
  participant Worker
  Caller->>Control: POST /v1/runs
  Control->>Control: Check token, product, generation
  Control->>Session: Open session
  Control->>Registry: Align workflow
  Control->>Planner: Pin revision 1
  Planner->>Session: Store plan
  Control->>Worker: Execute pinned steps
  Worker->>Session: Checkpoint each step
  Control-->>Caller: Status and selection
```

A run stores a plan and checkpoints. It does not POST an edge to the gateway. It does not write a hub document unless a `document.propose` step succeeds at the product document service.

## 6. Cluster placement

Namespace `agents`. Restricted Pod Security. Service accounts `harness`, `registry`, `session`, `orchestrator`, and `worker`. The session service and the registry publisher may write ClickHouse `agents`. The worker has no AWS identity.

The control plane calls the registry and the session service on cluster DNS. The worker calls MCP, the semantic gateway, LiteLLM, and the session service.

## 7. What the service refuses

| Request | Response |
| --- | --- |
| Start a run with a bad token | `401` or `403` |
| Name a product the token cannot read | Rejected |
| Pin a capability without a version | Rejected |
| Cite a generation the gateway cannot serve | Rejected before dispatch |
| Read another caller’s session | Rejected |
| Write a Loom edge | No such API |
| Return props from `experience.select` | The selection is `component`, `version`, and `entityId` |

## 8. Validator

The browser UI calls the same `/v1` routes. It exists so a person can confirm registry reads, a pinned run, checkpoints, and the assistant selection. A green screen is not a substitute for the service contract. `pytest -q` exercises `/v1` directly.
