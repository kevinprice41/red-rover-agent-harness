# Run the harness locally

See [Verify factory document delivery](document-delivery.md) for scoped draft writes and published reads.

Local source runs read `../red-rover-hub/corpus/registry/`. Set `REGISTRY_DIR` for a different checkout. The local image build takes a snapshot of the same directory. The control plane listens on `8080`. The local console runs from red-rover-local on port 4180.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m redrover_harness all --port 8080
```

Call the service directly:

```bash
curl -s http://127.0.0.1:8080/v1/status
curl -s http://127.0.0.1:8080/v1/registry -H 'content-type: application/json' -d '{"scope":{"namespace":"product-a"},"kind":"workflow"}'
curl -s http://127.0.0.1:8080/v1/registry -H 'content-type: application/json' -d '{"kind":"script"}'
curl -s http://127.0.0.1:8080/v1/registry -H 'content-type: application/json' -d '{"scope":{"namespace":"product-b"},"kind":"codeMode"}'
curl -s http://127.0.0.1:8080/v1/registry/dial -H 'content-type: application/json' -d '{"scope":{"namespace":"product-a","generation":42}}'
curl -s http://127.0.0.1:8080/v1/registry/search -H 'content-type: application/json' -d '{"scope":{"namespace":"product-a"},"query":"design flow"}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a","generation":42},"workflow":"product.review@1","goal":"Say where caller-01 left off","input":{"recordId":"rec_01"}}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-b","generation":7},"codeMode":"product.inventory-compose@1.0.0","goal":"Return item ids whose units are zero"}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-b","generation":7},"workflow":"product-b.inventory@1","goal":"Compose inventory"}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-b","generation":7},"workflow":"product-b.compose@1","goal":"Compose inventory"}'
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a","generation":42},"goal":"discover requirements for the owner open path"}'
curl -s http://127.0.0.1:8080/v1/evals?namespace=product-a
curl -s http://127.0.0.1:8080/v1/evals/eval.product.review/runs \
  -H 'content-type: application/json' \
  -d '{"scope":{"namespace":"product-a","generation":42},"version":"1"}'
```

`POST /v1/runs` returns `202`. Poll `GET /v1/runs/{runId}` or follow `GET /v1/runs/{runId}/events` until the run is `waiting` or terminal. The planner produces the workflow for a goal-only run and pins it. The platform skill `ask-user` is loaded on every plan. A product review completes when the pinned context is enough. A discovery run returns `waiting` when the agent still needs information from the caller. The same run continues after the caller posts the answer. Workspace and verify tools are registry components. A run receives them only when the pinned agent names them:

```bash
curl -s http://127.0.0.1:8080/v1/runs/{runId}/input \
  -H 'content-type: application/json' \
  -d '{"answer":"The owner still cannot finish the open path."}'
```

Open `http://127.0.0.1:4180` to validate the same routes in the browser. Start the discovery goal, confirm the run is `waiting`, enter the answer, and confirm the same run completes.

| Variable | Local default |
| --- | --- |
| `REGISTRY_DIR` | `../red-rover-hub/corpus/registry` for source runs, `/app/registry` in the image |
| `EVAL_DIR` | `evals` |
| `STORE_BACKEND` | `memory` |
| `GATEWAY_URL` | unset. Knowledge tools use fixtures |
| `LITELLM_URL` | unset in process-local tests. The local cluster sets `http://litellm.inference.svc:4000`. Code mode uses the fixture script when that gateway cannot generate |
| `EXA_API_KEY` | unset. `web.search` and `web.fetch` use fixtures. Set the key to call Exa Search and Contents |
| `REQUIRE_AUTH` | false |

## Live gateway

When the graph gateway is running:

```bash
export GATEWAY_URL=http://127.0.0.1:8081
.venv/bin/python -m redrover_harness all --port 8080
```

`GET /v1/status` should report `gateway: true`. Coverage, `get_context`, and `registry.query` then come from the published generation.

Checks:

```bash
.venv/bin/pytest -q
.venv/bin/ruff check src tests scripts
```

## Local cluster

`scripts/local-build.sh` builds `red-rover/harness:local`, imports it into the k3d cluster named `red-rover`, and applies `deploy/local`. That overlay runs the harness processes in namespace `agents` against local ClickHouse, the semantic gateway, the document hub, and LiteLLM in `inference`. Local `all` mode colocates evaluations on the control plane.

The full laptop environment is started from `red-rover-local`.

## Catalog refresh and replay

A local Hub checkout is recognized by `registry-pages.json` next to the `registry/` directory. On new plans, registry listing and receipt checks, the harness checks the catalog for changed files. It builds a candidate, resolves libraries and checks references before switching the active snapshot. Existing version strings are opaque. Publish changed behavior or script bytes under a new reference. A duplicate or conflicting reference fails the candidate load.

The plan's `catalogDigest` pins the exact package, including JSON descriptors, OpenAPI files and Python sources. A worker uses the pinned script bytes. Local snapshots and immutable reference digests live in `.hydration/catalogs.sqlite` alongside the Hub registry. Set `REGISTRY_HISTORY_DIR` for another persistent location. A waiting run needs its original catalog after a process restart. Keep that directory across restarts and grant access only to the harness. Older plans without a catalog digest retain their previous behavior.

When running the graph on 8080, start the all-in-one harness on a separate port:

```bash
.venv/bin/python -m redrover_harness all --port 8083
curl -s http://127.0.0.1:8083/catalog-receipt
```

The receipt includes `packageDigest` and, for a promoted image, `hubCommit`. The existing registry `digest` describes the resolved registry view. A checkout hash, a published Hub page and a graph generation each provide different evidence from the worker receipt.
