# Configuration

`Settings` in `src/redrover_harness/config.py`. Values come from the environment or a local `.env`. Extra keys are ignored. Field names accept the environment alias.

`CLIENT_ID` is loaded. No other source module reads `settings.client_id`.

## Process and listen

| Setting | Alias | Default | Read by |
| --- | --- | --- | --- |
| `environment_id` | `ENVIRONMENT_ID` | `local` | Auth environment check, session open, status, code-mode local fallback, registry live reload |
| `client_id` | `CLIENT_ID` | `local` | Loaded only |
| `listen_host` | `LISTEN_HOST` | `0.0.0.0` | CLI |
| `listen_port` | `LISTEN_PORT` | `8080` | CLI |
| `process` | `HARNESS_PROCESS` | `all` | CLI overwrites this from the process argument. Eval remote client, store selection, catalog receipt |
| `docs_root` | `DOCS_ROOT` | repo `.docs` | `/api/docs` |

The CLI sets `settings.process` from the process argument after `load_settings()`. Image `HARNESS_PROCESS` is not required. Kubernetes passes the role as the container argument.

## Catalog and evaluations

| Setting | Alias | Default | Read by |
| --- | --- | --- | --- |
| `registry_dir` | `REGISTRY_DIR` | `../red-rover-hub/corpus/registry` | Registry load. Image sets `/app/registry` |
| `eval_dir` | `EVAL_DIR` | repo `evals` | Evaluation reload. Image sets `/app/evals` |

Registry history: `REGISTRY_HISTORY_DIR`, or `<registry parent>/.hydration` when `ENVIRONMENT_ID=local` and `<registry parent>/registry-pages.json` exists. That live-reload path is the local catalog layout, not the default hub path.

## Stores

| Setting | Alias | Default | Read by |
| --- | --- | --- | --- |
| `store_backend` | `STORE_BACKEND` | `memory` | `open_store`, `open_eval_store` |
| `clickhouse_host` | `CLICKHOUSE_HOST` | empty | ClickHouse clients. Empty host keeps memory even if backend is `clickhouse` |
| `clickhouse_port` | `CLICKHOUSE_PORT` | `8123` | ClickHouse HTTP |
| `clickhouse_user` | `CLICKHOUSE_USER` | `agents_writer` | ClickHouse clients |
| `clickhouse_password` | `CLICKHOUSE_PASSWORD` | empty | ClickHouse clients |

`open_store` uses ClickHouse only when backend is `clickhouse`, host is set, and process is `all`, `control`, `registry`, `session`, `orchestrator`, or `worker`. Process `eval` always gets `MemoryStore` for the run store.

`open_eval_store` uses ClickHouse only when backend is `clickhouse`, host is set, and process is `eval` or `all`.

## Knowledge, documents, models, tools

| Setting | Alias | Default | Read by |
| --- | --- | --- | --- |
| `gateway_url` | `GATEWAY_URL` | empty | Knowledge. Empty uses fixtures |
| `document_hub_url` | `DOCUMENT_HUB_URL` | empty | Document and ontology proposals. Empty returns `accepted: false` |
| `litellm_url` | `LITELLM_URL` | empty | Models. Empty means `Models.configured` is false |
| `litellm_api_key` | `LITELLM_API_KEY` | empty | Optional LiteLLM bearer |
| `litellm_model` | `LITELLM_MODEL` | `decision` | Default model alias |
| `mcp_base_url` | `MCP_BASE_URL` | empty | Domain tools. Empty uses fixtures |
| `exa_api_key` | `EXA_API_KEY` | empty | Web search and fetch. Empty uses fixtures |
| `exa_base_url` | `EXA_BASE_URL` | `https://api.exa.ai` | Exa client |
| `bedrock_enabled` | `BEDROCK_ENABLED` | `true` | Think steps, some agent model steps, and code-mode generation |

## Service URLs

| Setting | Alias | Default | Current use |
| --- | --- | --- | --- |
| `eval_url` | `EVAL_URL` | empty | Control process only. When set, evaluations proxy to that URL |
| `harness_url` | `HARNESS_URL` | empty | Eval process only. When set, case runs post to the control plane |
| `registry_url` | `REGISTRY_URL` | empty | Loaded. No source module reads it |
| `session_url` | `SESSION_URL` | empty | Loaded. No source module reads it |
| `nats_url` | `NATS_URL` | empty | Loaded. No source module reads it |

## Auth

| Setting | Alias | Default | Read by |
| --- | --- | --- | --- |
| `require_auth` | `REQUIRE_AUTH` | `false` | `authenticate` |
| `issuer_url` | `ISSUER_URL` | empty | Required when auth is on. JWT `iss` must match |
| `token_audience` | `TOKEN_AUDIENCE` | `agent-harness` | JWT `aud` |
| `jwks_url` | `JWKS_URL` | empty | JWKS fetch. Empty uses `{issuer}/protocol/openid-connect/certs` |
| `rbac_url` | `RBAC_URL` | `http://rbac.foundations.svc:8080` | `GET /v1/subjects/{sub}/access` when auth is on |

When `REQUIRE_AUTH` is false, every caller is subject `local` with scope `*` and unrestricted access.

## Image and cluster values

Dockerfile sets `LISTEN_HOST`, `LISTEN_PORT`, `DOCS_ROOT=/app/.docs`, `REGISTRY_DIR=/app/registry`, `EVAL_DIR=/app/evals`, and optional `HUB_CATALOG_COMMIT`. `GET /catalog-receipt` returns `packageDigest` and `HUB_CATALOG_COMMIT`.

Review-profile processes read ConfigMap `harness` keys `environmentId`, `issuerUrl`, `jwksUrl`, and `rbacUrl`. Control and eval read `environmentId`. Every review process reads the issuer, JWKS, and RBAC keys. That ConfigMap is not in this repository. GitOps `environments/acme-primary/prerequisites/harness-config.yaml` currently sets `environmentId` to `acme-primary`, `issuerUrl` to `https://auth.primary.acme.platform.example/realms/red-rover`, `jwksUrl` to `http://keycloak.identity.svc:8080/realms/red-rover/protocol/openid-connect/certs`, and `rbacUrl` to `http://rbac.foundations.svc:8080`.

Review-profile ClickHouse passwords come from Secret `clickhouse-users`. That Secret is not in this repository.

## Process environment actually set by this repository

See [deploy.md](deploy.md) for the full per-process tables. Summary:

- Review control: ClickHouse `agents_reader`, `REQUIRE_AUTH=true`, `TOKEN_AUDIENCE=agent-harness`, issuer, JWKS, RBAC, gateway, hub, LiteLLM, registry URL, session URL, eval URL
- Review registry, session, orchestrator: ClickHouse `agents_writer`, `REQUIRE_AUTH=true`, `TOKEN_AUDIENCE=agent-harness`, issuer, JWKS, RBAC
- Review worker: `REQUIRE_AUTH=true`, `TOKEN_AUDIENCE=agent-harness`, issuer, JWKS, RBAC, gateway, hub, LiteLLM, session URL, MCP. No store backend
- Review eval: ClickHouse `evals_writer`, `REQUIRE_AUTH=true`, `TOKEN_AUDIENCE=agent-harness`, issuer, JWKS, RBAC, harness URL, gateway
- Local control: ClickHouse `agents_writer`, `REQUIRE_AUTH=false`, LiteLLM key, OTLP. No eval URL
- Local worker: `REQUIRE_AUTH=false`, gateway, hub, LiteLLM key, session URL. No MCP URL
