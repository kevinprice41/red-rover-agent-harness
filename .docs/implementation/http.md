# HTTP

Every route currently served. Control, registry, session, worker, and eval routes that take `authorization` call `authenticate`. When `REQUIRE_AUTH=true`, a missing or invalid bearer is 401. Local default `REQUIRE_AUTH=false` accepts those routes without a token.

Error mapping in `control.http_error`:

| Exception | Status |
| --- | --- |
| `AuthError` | Its status, 401, 403, or 503 |
| `SessionError` | 403 |
| `KeyError` | 404 |
| `PlanError`, `RegistryError`, `CodeModeError`, `ScriptError`, `ScopeError`, `EvalError`, `ValueError` | 400 |
| Anything else | 500 |

## Unauthenticated on control

| Route | Behavior |
| --- | --- |
| `GET /healthz` | Liveness |
| `GET /readyz` | Readiness |
| `GET /metrics` | Prometheus |
| `GET /v1/status` | Service snapshot. No caller check |
| `GET /api/docs` | Lists design-era `.docs` pages |
| `GET /api/docs/{path}` | Reads a file under `DOCS_ROOT`. `..` is 400. Missing file is 404. SVG is `image/svg+xml`, otherwise `text/plain` |
| `GET /catalog-receipt` | Process `all` only |

`GET /v1/status` returns `service`, `environmentId`, `store`, `gateway`, `litellm`, `registryDigest`, `libraryGenerator` (`1`), and `contractDigests`. It omits `namespaces`, `workflows`, `codeModes`, and capability ids.

## Registry on control

All of these authenticate and bind caller access. List, search, dial, resolve, and get then hide capabilities the caller cannot read.

| Route | Behavior |
| --- | --- |
| `POST /v1/registry` | Refresh, parse scope, authorize, list. `include_all` when namespace and refs are empty. Returns digest, packageDigest, scope, capabilities |
| `POST /v1/registry/search` | Query from `query`, `q`, or scope query |
| `POST /v1/registry/dial` | Dial scope, optional `ref` |
| `POST /v1/registry/resolve` | Resolve `ref`. `align: true` returns the aligned pin set. Scope is authorized only when `scope` is present |
| `GET /v1/registry/{capability_id}?version=` | With version, resolve `id@version`. Without version, return `get(id)` minus `_source` |

A capability name without a version fails resolve and align. Listed capabilities include the computed `labels`.

## Runs on control

| Route | Status | Behavior |
| --- | --- | --- |
| `POST /v1/runs` | 202 | `start_run(..., wait=False)` |
| `GET /v1/runs` | 200 | Caller's runs |
| `GET /v1/runs/{run_id}` | 200 | Public run |
| `GET /v1/runs/{run_id}/delivery` | 200 | Publication check. Query `generation` is required. Authenticates and binds access |
| `GET /v1/runs/{run_id}/events` | 200 SSE | `after` query or `Last-Event-ID`. `follow` default true |
| `POST /v1/runs/{run_id}/cancel` | 200 | Cancel if not already terminal |
| `POST /v1/runs/{run_id}/input` | 202 | Resume a waiting run |
| `POST /v1/runs/{run_id}/gates` | 202 | Same handler as input |
| `GET /v1/sessions/{session_id}` | 200 | Session, turns, plans, facts |

Python `ControlPlane.start_run` defaults `wait=True` and blocks up to 60 seconds. HTTP always uses `wait=False`. Start binds caller access for planning.

### SSE

The stream yields `id: <seq>` and `data: <json>`. If follow is true and no events arrive, it waits up to 15 seconds. After 40 idle loops it stops. When the run is terminal and no leftover events remain, it stops. `follow=false` stops when no events remain after the cursor.

### Start body

Required: `goal`. Scope from `scope` object or string. Optional `generation`, `sessionId`, `workflow`, `codeMode`, `input`, `requiresDelivery`. `input.documentTypes` selects generic factory writes. `productId` or `product_id` on the body is rejected: `scope is required; productId is not part of the harness contract`.

## Evaluations on control and eval

| Route | Behavior |
| --- | --- |
| `POST /v1/evals` | Publish definition, optional cases and fixtures |
| `GET /v1/evals?namespace=&generation=` | List definitions visible to the namespace |
| `POST /v1/evals/list` | Same list from a scope body |
| `GET /v1/evals/runs` | Caller's executions |
| `POST /v1/evals/compare` | Baseline and candidate execution ids |
| `GET /v1/evals/runs/{eval_run_id}` | Execution plus cases |
| `GET /v1/evals/runs/{eval_run_id}/cases` | Case results |
| `GET /v1/evals/runs/{eval_run_id}/cases/{case_id}` | One case result |
| `POST /v1/evals/runs/{eval_run_id}/cancel` | Mark cancelled if not terminal |
| `GET /v1/evals/{evaluation_id}?version=` | Definition and cases |
| `POST /v1/evals/{evaluation_id}/runs` | Start and score. Runs in the request handler |

Start evaluation returns 200 with the finished execution. It does not return 202.

On the review profile, control `EVAL_URL` makes these routes proxy to the eval process. The eval process requires the same bearer token when `REQUIRE_AUTH=true`.

## Split process routes

| Process | Route | Auth |
| --- | --- | --- |
| registry | `POST /v1/registry` | authenticate when `REQUIRE_AUTH=true` |
| registry | `POST /v1/registry/search` | authenticate when `REQUIRE_AUTH=true` |
| registry | `POST /v1/registry/dial` | authenticate when `REQUIRE_AUTH=true` |
| registry | `POST /v1/registry/resolve` | authenticate when `REQUIRE_AUTH=true` |
| session | `GET /v1/sessions/{session_id}` | authenticate when `REQUIRE_AUTH=true` |
| worker | `GET /catalog-receipt` | none |
| worker | `POST /v1/steps` | authenticate when `REQUIRE_AUTH=true` |

Split registry list returns digest, scope, and capabilities. It omits `packageDigest`. Worker `POST /v1/steps` copies the caller token onto the run when the body run has no token.

Review-profile registry, session, orchestrator, worker, and eval all set `REQUIRE_AUTH=true`. Local profile processes set `REQUIRE_AUTH=false`.

## Docs index currently listed

`/api/docs` returns the implementation pages under `implementation/`. A client can request any existing path under `DOCS_ROOT`.
