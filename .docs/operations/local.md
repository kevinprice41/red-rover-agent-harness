# Run the harness locally

The seed registry is `registry/`. The control plane listens on `8080`. The validator UI is a Vite app on `5178` that proxies `/v1` to the service.

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m redrover_harness all --port 8080
```

In another shell:

```bash
cd app
npm install
npm run dev
```

Call the service directly:

```bash
curl -s http://127.0.0.1:8080/v1/status
curl -s http://127.0.0.1:8080/v1/registry?kind=workflow
curl -s http://127.0.0.1:8080/v1/runs \
  -H 'content-type: application/json' \
  -d '{"productId":"intake-recovery","workflow":"intake.recovery-review@1","goal":"Say where usr_17 left off","generation":42,"input":{"draftId":"drf_01"}}'
```

Open `http://127.0.0.1:5178` to validate the same routes in the browser.

| Variable | Local default |
| --- | --- |
| `REGISTRY_DIR` | `registry` |
| `STORE_BACKEND` | `memory` |
| `GATEWAY_URL` | unset. Knowledge tools use fixtures |
| `LITELLM_URL` | unset. Agent steps use a deterministic selection |
| `REQUIRE_AUTH` | false |

## Live gateway

When the graph gateway is running:

```bash
export GATEWAY_URL=http://127.0.0.1:8081
.venv/bin/python -m redrover_harness all --port 8080
```

`GET /v1/status` should report `gateway: true`. Coverage and `get_context` then come from the published generation.

Checks:

```bash
.venv/bin/pytest -q
.venv/bin/ruff check src tests scripts
cd app && npm run typecheck && npm run build
```
