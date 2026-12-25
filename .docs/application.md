# Harness control plane

The application interface on the agent harness is the control plane. The factory workbench, the product BFF, evaluation jobs, and other cluster callers use it to start a run, read status, resolve a capability, and inspect a session. The browser UI in this repository is a validator of that service. It is not the contract other processes depend on.

![Assistant turn](visuals/run-path.svg)

## 1. Callers

| Caller | Uses the service for |
| --- | --- |
| Factory workbench | Start a factory run against one namespace and one generation. Resume a waiting run with the caller’s answer |
| Product BFF | Start an assistant turn and stream status. Resume a waiting turn with the caller’s answer |
| Evaluation job | `/v1/evals` to publish a definition, start an execution, and read scores. Each case still uses the run contract |
| Validator UI | Exercise the same `/v1` routes a system caller uses, including the waiting form |

The service runs in namespace `agents`. Cluster callers use `harness.agents.svc:8080`. There is no public ingress.

## 2. Contract

The official routes are under `/v1`.

| Method | Path | Does |
| --- | --- | --- |
| `GET` | `/healthz` | Live |
| `GET` | `/readyz` | Store, registry, and evaluation service reachable |
| `GET` | `/metrics` | Prometheus scrape |
| `GET` | `/v1/status` | Environment, store, gateway, LiteLLM, registry digest, namespaces, workflows, codeMode items, library generator version, pinned contract digests |
| `POST` | `/v1/registry` | Capabilities visible in the request `scope`. Optional `kind` on the body filters the harness registry by capability kind |
| `POST` | `/v1/registry/search` | Search capability descriptions inside `scope`. Body carries `query` |
| `POST` | `/v1/registry/dial` | Close `scope` into visible registry items, tools, skills, collections from those items, and the knowledge queries the run may make |
| `POST` | `/v1/registry/resolve` | Resolve a pinned ref, or align a workflow or agent when `align` is true |
| `GET` | `/v1/registry/{id}?version=` | One capability, including a `codeMode` item’s APIs and skills, a contract digest, a library signature catalog, or a script source digest |
| `POST` | `/v1/runs` | Accept a run. Returns `202` with `run_id` and the pinned plan. Execution continues in the background. Body: `scope`, `goal`, optional `workflow` or `codeMode`, `sessionId`, `input`. Generation may sit on `scope` or on the body |
| `GET` | `/v1/runs` | Runs for this caller |
| `GET` | `/v1/runs/{runId}` | Status, plan, checkpoints, output, and `progress`. A waiting run includes `waiting` |
| `GET` | `/v1/runs/{runId}/events` | Live step status stream. Replays from `Last-Event-ID` or `after`, then follows. Includes narration `text`, model `thought`, `input.requested`, and `input.received` |
| `POST` | `/v1/runs/{runId}/cancel` | Cancel the run |
| `POST` | `/v1/runs/{runId}/input` | Record caller input for a waiting run and resume. Returns `202` |
| `POST` | `/v1/runs/{runId}/gates` | Same input contract, kept for callers that already post a gate decision |
| `GET` | `/v1/sessions/{sessionId}` | Session, turns, plans, and facts for this caller, including `caller-input` facts |
| `POST` | `/v1/evals` | Publish an evaluation definition, cases, and fixtures. A change is a new version |
| `GET` | `/v1/evals` | Definitions visible in the request namespace |
| `GET` | `/v1/evals/{id}?version=` | One definition and its cases |
| `POST` | `/v1/evals/{id}/runs` | Start an execution. Body: `scope`, optional `version`, optional `candidate` pin |
| `GET` | `/v1/evals/runs` | Executions for this caller |
| `GET` | `/v1/evals/runs/{evalRunId}` | Status, pin set, aggregate score, and case results |
| `GET` | `/v1/evals/runs/{evalRunId}/cases` | Per-case run ids, assertions, and metrics |
| `GET` | `/v1/evals/runs/{evalRunId}/cases/{caseId}` | One case result and the harness run it drove |
| `POST` | `/v1/evals/runs/{evalRunId}/cancel` | Cancel the execution |
| `POST` | `/v1/evals/compare` | Compare two executions of the same definition. Both pin sets must be complete |

`GET /api/docs/*` serves the design documentation to the validator. System callers do not need it.

### Scope

A run plans over `scope`. The official object is:

```json
{
  "namespace": "{namespace}",
  "generation": 42
}
```

`namespace` is the product identity, such as `product-a`. The caller token must include that namespace. `generation` is the published hub projection the run pins. When the caller omits generation, the control plane asks the gateway for the current pointer.

The harness contract does not take `productId`. Knowledge reads still go to the semantic gateway, which names the same identity `productId`. The harness maps namespace onto that field.

Registry list, search, and dial take the same `scope` object in a POST body. Dial closes the namespace into the capability items whose `scope` is empty or equal to that namespace. Collections come from the pinned agent or workflow. Graph-registry kinds such as `component` belong on a later `query_registry` call, after the plan is pinned.

```bash
curl -s http://127.0.0.1:8080/v1/registry \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a"}}'

curl -s http://127.0.0.1:8080/v1/registry/dial \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a","generation":42}}'
```

### Start a run

```bash
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{
    "scope": { "namespace": "{namespace}", "generation": 42 },
    "workflow": "{workflow}@{version}",
    "goal": "{goal}",
    "input": { "entityId": "{entityId}" }
  }'
```

When the caller names only a goal, the planner dials the namespace, searches the closed working set, and produces the workflow for that goal. A matching registered workflow or `codeMode` item may be the recipe. The stored plan is the produced, pinned steps.

### Wait for caller input

When an agent decides the run still needs information, or a workflow gate is open, `GET /v1/runs/{runId}` returns `waiting`:

```json
{
  "status": "waiting",
  "waiting": {
    "needsInput": true,
    "source": "agent",
    "stepId": "decide",
    "prompt": "This run needs information from the caller to continue.",
    "questions": [
      {"id": "answer", "prompt": "This run needs information from the caller to continue."}
    ]
  }
}
```

`source` is `agent` when the step asked, and `workflow` when a declared gate paused the run. The caller posts the answer. The same run continues.

```bash
curl -s http://127.0.0.1:8080/v1/runs/{runId}/input \
  -H 'content-type: application/json' \
  -d '{
    "answer": "{answer}",
    "answers": { "answer": "{answer}" },
    "statement": "{answer}"
  }'
```

The control plane records the statement as a session fact with `source: caller-input` and resumes the waiting step. `POST /v1/runs/{runId}/gates` accepts the same body.

A completed assistant turn returns:

```json
{
  "status": "completed",
  "output": {
    "selection": {
      "component": "{component}",
      "version": "1.0.0",
      "entityId": "{entityId}"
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
| `EXA_API_KEY` | Exa Search and Contents. Empty locally uses web fixtures |
| `LIBRARY_DIR` | Generated and defined Python libraries. Empty locally uses fixture libraries with the seed signatures |
| `CONTRACT_DIR` | Pinned OpenAPI documents. Empty locally uses the seed contracts |
| `ENVIRONMENT_ID` | Environment claim the service checks |
| `ISSUER_URL` | Token issuer. Empty skips issuer comparison |
| `REQUIRE_AUTH` | When true, `/v1` expects a bearer token |
| `BEDROCK_ENABLED` | When false, `think`, model-backed `agent` steps, and code-mode script generation are refused. Published scripts may still run |
| `LISTEN_PORT` | Listen port. Default `8080` |
| `EVAL_DIR` | Seed evaluations. Default `evals/` |
| `EVAL_URL` | Evaluation service. Empty locally uses the in-process store |
| `HARNESS_URL` | Control plane the evaluation process calls to start case runs |

## 4. Authorization

The service checks that the token’s allowed namespaces include the namespace on the run. A token with no namespace may start a foundation-only factory read and may not name a namespace. A session read that names another caller is rejected. Tokens stay off logs.

In local mode `REQUIRE_AUTH` is false and the caller may start runs against the seed namespaces.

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
  Control->>Control: Check token, namespace, generation
  Control->>Session: Open session
  Control->>Registry: Dial scope
  Control->>Planner: Pin revision 1
  Planner->>Session: Store plan
  Control->>Worker: Execute pinned steps
  Worker->>Session: Checkpoint each step
  Worker-->>Control: needsInput when the agent asks
  Control-->>Caller: status waiting
  Caller->>Control: POST /v1/runs/{runId}/input
  Control->>Session: Fact source caller-input
  Control->>Worker: Resume the waiting step
  Control-->>Caller: Status and selection
```

A run stores a plan and checkpoints. It does not POST an edge to the gateway. It does not write a hub document unless a `document.propose` step succeeds at the product document service.

## 6. Cluster placement

Namespace `agents`. Restricted Pod Security. Service accounts `harness`, `registry`, `session`, `orchestrator`, and `worker`. The session service and the registry publisher may write ClickHouse `agents`. The worker has no AWS identity.

The control plane calls the registry and the session service on cluster DNS. The worker calls MCP, the semantic gateway, LiteLLM, and the session service. A script also calls the BFF and domain endpoints named by the libraries pinned on the run.

## 7. What the service refuses

| Request | Response |
| --- | --- |
| Start a run with a bad token | `401` or `403` |
| Send `productId` on the harness contract | Rejected. The body names `scope.namespace` |
| Name a namespace the token cannot read | Rejected |
| Name a workflow outside the dialed namespace | Rejected |
| Pin a capability without a version | Rejected |
| Generate a script with no pinned `codeMode` item | Rejected |
| Run a script that imports a library the run did not pin | Load fails |
| Cite a generation the gateway cannot serve | Rejected before dispatch |
| Read another caller’s session | Rejected |
| Post input when the run is not waiting | Rejected |
| Post input with an empty answer | Rejected |
| Write a Loom edge | No such API |
| Return props from `experience.select` | The selection is `component`, `version`, and `entityId` |

## 8. Validator

The browser UI calls the same `/v1` routes. It exists so a person can confirm scoped registry reads, a pinned run, checkpoints, script and library pins, the assistant selection, and a waiting run. The workflow list and the registry table close to the selected namespace. When status is `waiting`, the validator shows the questions and posts the answer to `/v1/runs/{runId}/input`. A green screen is not a substitute for the service contract. `pytest -q` exercises `/v1` directly. Code mode has no separate eval route. A candidate script is a run.
