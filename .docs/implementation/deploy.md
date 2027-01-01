# Deploy

Image, Kubernetes profiles in this repository, and the GitHub workflows.

Cluster desired state that Flux applies lives in `red-rover-gitops` `platform/instances/harness.yaml`. Local apply uses `deploy/local`. This repository's review profile sets `TOKEN_AUDIENCE=agent-harness` on all six processes. GitOps currently sets that variable on registry, session, orchestrator, and worker. Control and eval in GitOps omit `TOKEN_AUDIENCE` and use the Settings default `agent-harness`.

## Image

`docker/Dockerfile`:

- Base `python:3.12-slim-bookworm`
- Build arg and env `HUB_CATALOG_COMMIT`
- Copies `pyproject.toml`, `README.md`, `src`, hub registry to `/app/registry`, `evals`, `.docs`
- `pip install .`
- User `65534:65534`
- Entrypoint `python -m redrover_harness`
- Default command `control`
- Port 8080

The hub catalog is a named build context `hub-registry`. `.dockerignore` excludes tests, deploy, workflows, and `.hub`.

## Shared pod shape on the review profile

Each process has its own ServiceAccount. Token automount is false. Node selector `workload: app`. Run as user and group 65534, non-root, RuntimeDefault seccomp. Drop all capabilities, no privilege escalation, read-only root, emptyDir `/tmp`. Listen 8080. Readiness `/readyz`. Liveness `/healthz`. ClusterIP Service on 8080. Label `app.kubernetes.io/part-of: harness`. Image `red-rover/harness:pin-at-release`. One replica. Comment: workers scale later with KEDA. This repository has no ScaledObject.

| Process | Argument | Component label | Requests |
| --- | --- | --- | --- |
| `harness` | `control` | `harness-control` | 100m CPU, 256Mi |
| `registry` | `registry` | `harness-registry` | 50m CPU, 128Mi |
| `session` | `session` | `harness-session` | 50m CPU, 128Mi |
| `orchestrator` | `orchestrator` | `harness-orchestrator` | 50m CPU, 128Mi |
| `worker` | `worker` | `harness-worker` | 100m CPU, 256Mi |
| `eval` | `eval` | `harness-eval` | 50m CPU, 128Mi |

PodMonitor `harness` scrapes `/metrics` on port `http` for `app.kubernetes.io/part-of: harness`.

## Review environment by process

### harness control

| Env | Value |
| --- | --- |
| `STORE_BACKEND` | `clickhouse` |
| `REQUIRE_AUTH` | `true` |
| `GATEWAY_URL` | `http://semantic-gateway.foundations.svc:8080` |
| `DOCUMENT_HUB_URL` | `http://document-hub.foundations.svc:4177` |
| `LITELLM_URL` | `http://litellm.foundations.svc:4000` |
| `REGISTRY_URL` | `http://registry.foundations.svc:8080` |
| `SESSION_URL` | `http://session.foundations.svc:8080` |
| `EVAL_URL` | `http://eval.foundations.svc:8080` |
| `CLICKHOUSE_HOST` | `clickhouse-data.data.svc.cluster.local` |
| `CLICKHOUSE_USER` | `agents_reader` |
| `CLICKHOUSE_PASSWORD` | Secret `clickhouse-users` key `agents_reader` |
| `ENVIRONMENT_ID` | ConfigMap `harness` key `environmentId` |
| `ISSUER_URL` | ConfigMap `harness` key `issuerUrl` |
| `JWKS_URL` | ConfigMap `harness` key `jwksUrl` |
| `TOKEN_AUDIENCE` | `agent-harness` |
| `RBAC_URL` | ConfigMap `harness` key `rbacUrl` |

`LITELLM_API_KEY` is not set on the review control or worker. Local profiles set it from Secret `litellm`.

### registry, session, orchestrator

All three set `STORE_BACKEND=clickhouse`, `REQUIRE_AUTH=true`, host `clickhouse-data.data.svc.cluster.local`, user `agents_writer`, password key `agents_writer`, `ISSUER_URL`, `JWKS_URL`, `TOKEN_AUDIENCE=agent-harness`, and `RBAC_URL`. Orchestrator also sets `SESSION_URL=http://session.foundations.svc:8080`.

### worker

No ClickHouse settings and no `STORE_BACKEND`. Sets `REQUIRE_AUTH=true`, gateway, document hub, LiteLLM, `SESSION_URL`, `MCP_BASE_URL=http://mcp.acme.svc:8080`, `ISSUER_URL`, `JWKS_URL`, `TOKEN_AUDIENCE=agent-harness`, and `RBAC_URL`.

### eval

| Env | Value |
| --- | --- |
| `STORE_BACKEND` | `clickhouse` |
| `REQUIRE_AUTH` | `true` |
| `HARNESS_URL` | `http://harness.foundations.svc:8080` |
| `GATEWAY_URL` | `http://semantic-gateway.foundations.svc:8080` |
| `CLICKHOUSE_HOST` | `clickhouse-data.data.svc.cluster.local` |
| `CLICKHOUSE_USER` | `evals_writer` |
| `ENVIRONMENT_ID` | ConfigMap `harness` key `environmentId` |
| `ISSUER_URL` | ConfigMap `harness` key `issuerUrl` |
| `JWKS_URL` | ConfigMap `harness` key `jwksUrl` |
| `TOKEN_AUDIENCE` | `agent-harness` |
| `RBAC_URL` | ConfigMap `harness` key `rbacUrl` |

ConfigMap `harness` and Secret `clickhouse-users` are not defined in this repository.

## Local profile

Five ServiceAccounts and Deployments. No eval. Image `red-rover/harness:local`, `imagePullPolicy: IfNotPresent`. No node selector and no resource requests. Control Service is LoadBalancer `8080`.

Every local process sets `OTEL_EXPORTER_OTLP_ENDPOINT=http://collector-gateway.observability.svc:4317` and `OTEL_SERVICE_NAME=harness-<role>`.

Every local process sets `REQUIRE_AUTH=false`. Local manifests do not set `ISSUER_URL`, `JWKS_URL`, `TOKEN_AUDIENCE`, or `RBAC_URL`.

Local control: ClickHouse `agents_writer`, `REQUIRE_AUTH=false` in the manifest, gateway, hub, LiteLLM, LiteLLM key, registry URL, session URL, `ENVIRONMENT_ID=acme-primary`. No `EVAL_URL`, so evaluations run in the control process. `red-rover-local/scripts/up.sh` later sets `REQUIRE_AUTH=true` plus issuer, JWKS, RBAC URL, and audience `agent-harness`.

Local worker: `REQUIRE_AUTH=false`, gateway, hub, LiteLLM, LiteLLM key, session URL. No MCP URL, so domain tools use fixtures.

`scripts/local-build.sh` defaults cluster name `red-rover` and image `red-rover/harness:local`. Registry context defaults to `../red-rover-hub/corpus/registry`. After apply it restarts harness, registry, session, orchestrator, and worker.

## Workflows

### CI

Pull request and push to `main`. Checks out hub catalog at `vars.HUB_REGISTRY_REF` or `main` using `secrets.HUB_READ_TOKEN` or `github.token`. Sets `REGISTRY_DIR` to that checkout. Installs `.[dev]`, runs ruff, pytest, and `scripts/check-manifests.py`. Then builds `linux/arm64` image `red-rover/harness:ci` without pushing.

### Release

Tag `v*`. GitHub Environment `{CLIENT_ID}-{ENVIRONMENT_ID}`. Pytest, assume `vars.AWS_ROLE_ARN`, push `harness-<tag>` and `harness-<sha>` to `vars.ECR_REGISTRY` / `vars.ECR_REPOSITORY`. Release does not pass `HUB_CATALOG_COMMIT`.

### Promote

Push to `main`, tag `v*`, or workflow dispatch. Dispatch requires `environment`. Same checks as CI. Builds with `HUB_CATALOG_COMMIT`, tags `harness-<sha>-<hubCommit>`, resolves the digest, fails the scan gate when CRITICAL or HIGH counts are non-zero, then runs `scripts/promote-gitops.py`.

The promote script clones `GITOPS_REPOSITORY`, rewrites every `image:` line in `platform/instances/harness.yaml` to `{IMAGE}@{DIGEST}`, requires at least five replacements, commits branch `promote-harness-<digest prefix>`, and opens a pull request to `main`. It never receives a kubeconfig.

Dispatch accepts `hub_ref` and required `environment`. A hub catalog commit can be promoted by dispatching `promote.yaml` with that `hub_ref`. The image stamps the resolved hub SHA in `HUB_CATALOG_COMMIT`. After rollout, `GET /catalog-receipt` on process `all` or the worker returns `packageDigest` and `hubCommit`.

### GitHub Environment

Release and promote use Environment `{CLIENT_ID}-{ENVIRONMENT_ID}`. The workflows read:

| Name | Kind | Used by |
| --- | --- | --- |
| `HUB_REGISTRY_REF` | variable | CI, release, promote. Default `main` |
| `HUB_READ_TOKEN` | secret | Hub checkout. Falls back to `github.token` |
| `CLIENT_ID` | variable | Environment name and promote script |
| `ENVIRONMENT_ID` | variable | Environment name and promote script |
| `AWS_ROLE_ARN` | variable | Release and promote OIDC assume |
| `AWS_REGION` | variable | Release and promote |
| `ECR_REGISTRY` | variable | Release |
| `ECR_REPOSITORY` | variable | Release and promote |
| `GITOPS_REPOSITORY` | variable | Promote |
| `GITOPS_TOKEN` | secret | Promote pull request |

Promote reads the ECR registry from the login action output. Release reads `vars.ECR_REGISTRY`.

## Manifest check

`scripts/check-manifests.py` reads `deploy/kustomize/base/*.yaml` only. It requires `kind:`, rejects the leftover prior-product name, requires `semantic-gateway.foundations.svc:8080` and `litellm.foundations.svc:4000` in `workloads.yaml`, and requires the Dockerfile. Local manifests are not parsed. Current result: `parsed 2 manifests`.
