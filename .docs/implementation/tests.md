# Tests

Pytest suite under `tests/`. `conftest.py` builds Settings with `ENVIRONMENT_ID=local`, memory store, auth off, empty Exa key, and `EVAL_DIR` pointing at repo `evals`. Registry uses the Settings default, the sibling hub checkout.

Current run of `.venv/bin/pytest -q`: 110 passed.

## Coverage by file

| File | What it proves |
| --- | --- |
| `test_runs.py` | `product.review@1` returns selection CMP-01 / rec_01 and citations. Discovery goal selects `factory.discovery@1`, waits, resumes, searches the web, and previews the discovery collections. `factory.design@1` and `factory.architecture@1` preview their stage collections. Coverage plan cites FLOW-01. Generation 99 fails before dispatch. Another caller cannot read the session |
| `test_http.py` | Health, status, 202 start, wait to completed, progress, SSE contains `step.started` and `step.completed`, registry lists `product.review`. Unpinned `product.review` is 400 |
| `test_auth.py` | Signed RS256 token with audience `agent-harness` and `products: [product-a]` can authorize product-a and not product-b |
| `test_access.py` | Unsigned token is 401. Runner lists product agents and not factory agents. Nested deny hides one agent. Split registry requires a bearer. Status omits capability ids. Denied document collections return empty bodies |
| `test_claims.py` | Signed token HTTP list hides factory design. Status omits `workflows` and `codeModes`. Named factory workflow is 403. Allowed agent plan keeps granted tools and skills. Nested deny hides one product agent. Split registry requires a bearer. Hub and gateway calls forward the caller token. Denied evidence collection is omitted from plan reads and `query_stage` |
| `test_registry.py` | Resolve requires a version. Align `product.review@1` pins `record.read@1.0.0` and skill order. Product-a list hides `item.read`. Factory stage agents, tools, skills, and collections. `query-registry@1` and `ask-user@1` are on the product review plan |
| `test_codemode.py` | Inventory code-mode item, libraries, signatures, workflow pin, standalone and workflow runs return `ITEM-01`, composer agent generates the same result, goal selects `product-b.inventory@1`, published `compare_inventory` reports empty, local model failure still completes, `import httpx` is refused, HTTP code-mode run completes |
| `test_evals.py` | Seeded evaluations hide across namespaces. Product review scores 1.0 and writes eval audit plus `run.accept`. Discovery evaluation waits and resumes. Inventory evaluation matches the fixture. Compare reports pass rates. Publish without version fails. Eval process with ClickHouse settings keeps `MemoryStore` for runs |
| `test_input.py` | Product review does not ask. Discovery wait prompt is specific. Input writes a caller-input fact. A synthetic workflow gate parks and resumes. HTTP input route resumes. Model `needsInput` questions become the wait prompt |
| `test_design.py` | `factory.design@2` reads requirement, design system, and one supporting document, proposes one authored document, and returns only accepted documents. A mismatched `documentTypes` list fails before Hub |
| `test_delivery.py` | Generic preview, declared type writes, receipt checks, Graph publication reads, `requiresDelivery`, `writesAccepted`, and auth-on write and token forward |
| `test_web.py` | Fixture search and fetch, Exa body mapping, live search uses the key, private and non-http URLs fail, web code-mode item and published collect script, discovery still searches the web and previews writes |
| `test_progress.py` | Async HTTP run emits narration and completes progress. Python `start_run` still waits. Thoughts redact secrets and stay off audit |
| `test_knowledge.py` | Fixture registry query, `registry.query` tool, ontology read of RecordOwner, foundation ontology propose refused |
| `test_produced_plan.py` | Goal-only discovery plan is produced and does not gain workspace tools. Product review does not gain workspace tools. Workspace goal selects `workspace.agent@1.0.0` and runs the four plan-step tools. Allow-list refuses `workspace.patch@1` on a product review plan |

## Current check results

| Check | Result |
| --- | --- |
| `.venv/bin/pytest -q` | 110 passed |
| `python3 scripts/check-manifests.py` | parsed 2 manifests |
| `.venv/bin/ruff check src tests scripts` | passed |

CI runs ruff before pytest.

## What the suite does not cover

- ClickHouse read or write against a live server
- Live JWKS fetch or live RBAC `GET /v1/subjects/{sub}/access`
- Split-process HTTP among control, session, orchestrator, and worker. Split registry 401 is covered
- `REGISTRY_URL`, `SESSION_URL`, or `NATS_URL`
- Review-profile `agents_reader` inserts
- Live gateway, document hub, LiteLLM, or MCP. Token forward to stub gateway and hub is covered. Fixture Graph reads cannot establish delivery `verified`
- Restart recovery, partial-batch retry, and exactly-once Hub writes
- Image build or GitOps promotion
