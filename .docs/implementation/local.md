# Local run

How to start the harness from this working tree. Cluster apply for the laptop environment is `scripts/local-build.sh`. The full laptop stack is started from `red-rover-local`.

## Source process

Local source runs read `../red-rover-hub/corpus/registry` unless `REGISTRY_DIR` is set. Default listen port is `8080`.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m redrover_harness all --port 8080
```

Process `all` serves the full control API and `GET /catalog-receipt`. Auth is off unless `REQUIRE_AUTH=true`. When auth is on, set `ISSUER_URL`, and optionally `JWKS_URL`, `TOKEN_AUDIENCE`, and `RBAC_URL`. Store is memory unless `STORE_BACKEND=clickhouse` and `CLICKHOUSE_HOST` are set. Knowledge, domain tools, and web search use fixtures unless `GATEWAY_URL`, `MCP_BASE_URL`, or `EXA_API_KEY` are set.

When the graph gateway is already on `8080`, start the harness on another port:

```bash
export GATEWAY_URL=http://127.0.0.1:8081
.venv/bin/python -m redrover_harness all --port 8083
curl -s http://127.0.0.1:8083/catalog-receipt
```

`GET /v1/status` reports `gateway: true` when `GATEWAY_URL` is set.

## Call the control plane

`POST /v1/runs` returns `202`. Poll `GET /v1/runs/{runId}` or follow `GET /v1/runs/{runId}/events` until the run is `waiting`, `completed`, `failed`, or `cancelled`.

```bash
curl -s http://127.0.0.1:8080/v1/status
curl -s http://127.0.0.1:8080/v1/registry -H 'content-type: application/json' -d '{"scope":{"namespace":"product-a"},"kind":"workflow"}'
curl -s http://127.0.0.1:8080/v1/registry/dial -H 'content-type: application/json' -d '{"scope":{"namespace":"product-a","generation":42}}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a","generation":42},"workflow":"product.review@1","goal":"Say where caller-01 left off","input":{"recordId":"rec_01"}}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-b","generation":7},"codeMode":"product.inventory-compose@1.0.0","goal":"Return item ids whose units are zero"}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a","generation":42},"goal":"discover requirements for the owner open path"}'
```

A discovery goal currently returns `waiting`. Without `input.documentTypes`, the resumed run previews drafts and sends no Hub write. Resume the same run:

```bash
curl -s http://127.0.0.1:8080/v1/runs/{runId}/input \
  -H 'content-type: application/json' \
  -d '{"answer":"The owner still cannot finish the open path."}'
```

A declared write names `input.documentTypes`. After the run completes, `GET /v1/runs/{runId}/delivery?generation=` checks publication at a later generation. Fixture Graph reads cannot establish `verified`.

Evaluations on process `all`:

```bash
curl -s http://127.0.0.1:8080/v1/evals?namespace=product-a
curl -s http://127.0.0.1:8080/v1/evals/eval.product.review/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a","generation":42},"version":"1"}'
```

The red-rover-local console listens on `4180` and calls these same routes.

## Catalog refresh

Live reload is on only when `ENVIRONMENT_ID=local` and `registry-pages.json` exists beside the registry directory. The default hub path `../red-rover-hub/corpus/registry` does not enable that layout. History then lives in `REGISTRY_HISTORY_DIR`, or in `.hydration/catalogs.sqlite` next to the registry when live reload is on.

A plan stores `catalogDigest`. Pin of an unavailable digest fails. See [registry.md](registry.md).

## Local cluster

```bash
./scripts/local-build.sh
```

The script builds `red-rover/harness:local`, imports it into k3d cluster `red-rover`, applies `deploy/local`, and restarts the five local Deployments. Control is NodePort `30080`. The local profile has no eval Deployment. Evaluations run in the control process.

## Checks

```bash
.venv/bin/pytest -q
.venv/bin/ruff check src tests scripts
python3 scripts/check-manifests.py
```

Current results are in [tests.md](tests.md).
