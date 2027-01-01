# Processes

CLI entry, FastAPI apps, health, and readiness.

## CLI

`src/redrover_harness/cli.py`:

```text
red-rover-harness {all,control,registry,session,orchestrator,worker,eval} [--host HOST] [--port PORT]
```

The process argument is required. Host and port override Settings. Telemetry setup uses service name `harness-<process>` before uvicorn starts.

## Shared health routes

Every app mounts:

| Route | Behavior |
| --- | --- |
| `GET /healthz` | `{"status":"ok","process":"<role>"}`. Increments `harness_http_requests_total` |
| `GET /readyz` | 200 `ready` or 503 `not-ready`. Sets `harness_ready` |
| `GET /metrics` | Prometheus payload |

OpenAPI docs URLs are disabled (`docs_url=None`, `redoc_url=None`).

## Readiness by process

| Process | Ready when |
| --- | --- |
| `all`, `control` | `store.ping()` and `registry.ping()` and `evals.ping()` |
| `registry` | Registry has at least one capability |
| `session` | Store ping |
| `orchestrator` | Store ping |
| `worker` | Registry ping |
| `eval` | Eval store ping and at least one definition |

Control readiness therefore depends on the evaluation backend. On the review profile, control uses `RemoteEvaluationClient`, whose ping is `GET {EVAL_URL}/readyz`. Eval readiness requires definitions loaded from `EVAL_DIR`. The image copies `evals/` to `/app/evals`.

Registry ping is false when the catalog directory is empty or missing. Local source default points at the sibling hub checkout. The image requires the hub build context.

ClickHouse ping runs `SELECT 1`. Failure returns not-ready.

## Control app

`control_app` stores the harness on `app.state`. Process `all` also mounts `GET /catalog-receipt`, which refreshes the registry and returns `packageDigest` plus `HUB_CATALOG_COMMIT`.

Control mounts status, registry, runs, sessions, evaluations, and docs routes. See [http.md](http.md).

## Registry app

Authenticates when `REQUIRE_AUTH=true` and binds caller access. Refresh on list. Returns digest, scope, and capabilities. Search, dial, and resolve match the control registry operations except list omits `packageDigest`. Access filtering hides capabilities the caller cannot read.

## Session app

Authenticates when `REQUIRE_AUTH=true`. `GET /v1/sessions/{session_id}` requires the same caller and `read` on the session scope. Missing session is 404. Response includes session, turns, plans, facts, and `checkpoints: []`. Control session reads include turns, plans, and facts, and do not include checkpoints.

## Worker app

Mounts unauthenticated catalog receipt. `POST /v1/steps` authenticates when `REQUIRE_AUTH=true`, expects `step`, `run`, and optional `prior`, copies the caller token onto the run when missing, then calls `harness.worker.execute`. Control does not call this route on the run path.

## Orchestrator app

Health, ready, and metrics only. No run loop. Cluster orchestrator pods do not execute plans.

## Eval app

Health plus the same `/v1/evals` routes as control. No run routes. Case execution uses in-process `start_run` unless `HARNESS_URL` is set and process is `eval`.

## Catalog receipt

Returned body:

```json
{"packageDigest": "sha256:…", "hubCommit": "<HUB_CATALOG_COMMIT or empty>"}
```

Mounted on process `all` and on the worker. Review and local worker Deployments can serve it. Control Deployments with argument `control` do not.
