# Layout

Every root this repository currently contains, and what each file does.

```text
red-rover-agent-harness/
  README.md
  pyproject.toml
  .dockerignore
  docker/Dockerfile
  src/redrover_harness/
  evals/
  tests/
  deploy/kustomize/base/
  deploy/local/
  scripts/
  .github/workflows/
  .docs/
```

The executable catalog is not in this tree. Local source and tests read `../red-rover-hub/corpus/registry` unless `REGISTRY_DIR` is set. CI checks that catalog out to `.hub/corpus/registry`. The image copies it to `/app/registry`.

## Package

`pyproject.toml` names the package `red-rover-agent-harness` version `0.1.0`. Python `>=3.12`. Console script `red-rover-harness`. Pytest `pythonpath = ["src"]`. Ruff line length 160, select `E`, `F`, `I`, `UP`, `B`.

Runtime dependencies: FastAPI, uvicorn, pydantic, pydantic-settings, PyYAML, clickhouse-connect, boto3, PyJWT, httpx, prometheus-client, OpenTelemetry API/SDK/OTLP/FastAPI/logging.

`auth.py` imports PyJWT and uses `PyJWKClient` plus `jwt.decode`. `boto3` is declared. No source module imports it.

## Source modules

| File | Role |
| --- | --- |
| `__init__.py` | Package version `0.1.0` |
| `__main__.py` | `python -m redrover_harness` |
| `cli.py` | Process argument and uvicorn |
| `config.py` | Settings from environment and `.env` |
| `runtime.py` | `build_harness()` |
| `http.py` | FastAPI apps for every process |
| `control.py` | Run lifecycle, delivery read, and HTTP error mapping |
| `auth.py` | JWKS verify, RBAC access load, labels, and namespace authorization |
| `scope.py` | Scope parse. Rejects `productId` on the harness contract |
| `registry.py` | Catalog load, pin, dial, align, search |
| `planner.py` | Produce and pin a plan |
| `orchestrator.py` | Step loop |
| `worker.py` | One step |
| `tools.py` | Tool dispatch |
| `knowledge.py` | Gateway or fixtures |
| `document_context.py` | Design-agent document reads |
| `factory_docs.py` | Document proposal bodies |
| `delivery.py` | Write-batch and publication comparison |
| `codemode.py` | Generate or load a script and run it |
| `scripts.py` | AST check and in-process `exec` |
| `libraries.py` | `bff.product`, `domain.inventory`, `web` clients |
| `contracts.py` | OpenAPI 3.1 to library signatures |
| `models.py` | LiteLLM chat completions |
| `web.py` | Exa or fixture web search and fetch |
| `workspace.py` | In-memory run workspace |
| `session.py` | Session, turn, plan, fact, checkpoint writes |
| `store.py` | Memory and ClickHouse `agents` store |
| `eval_store.py` | Memory and ClickHouse `evals` store |
| `evals.py` | Evaluation service and remote client |
| `progress.py` | Caller-facing events and progress snapshot |
| `audit.py` | JSON audit lines on stdout |
| `metrics.py` | Prometheus counters and gauges |
| `telemetry.py` | Optional OTLP traces and logs |
| `ids.py` | Process-local counters `ses_01`, `run_01`, and UUID helper |

## Evaluations

| Path | Contents |
| --- | --- |
| `evals/definitions/eval.product.review.json` | `product.review@1`, scope `product-a` |
| `evals/definitions/eval.factory.discovery.json` | `factory.discovery@1`, wait and resume |
| `evals/definitions/eval.product-b.inventory.json` | `product-b.inventory@1`, scope `product-b` |
| `evals/cases/` | One case per definition |
| `evals/fixtures/` | Expected output fragments |

`EvaluationService.reload()` loads every JSON under `EVAL_DIR` whose document has `id` and `version`. Kind `evaluation`, `evaluationCase`, or `evaluationFixture` selects the store table.

## Tests

| File | Coverage |
| --- | --- |
| `tests/conftest.py` | Local settings, in-memory harness, HTTP wait helper |
| `tests/test_runs.py` | Product review, discovery wait, design and architecture preview, coverage plan, invisible generation, session ownership |
| `tests/test_http.py` | Control contract, SSE events, unpinned workflow rejected |
| `tests/test_auth.py` | Namespace scope on a signed token |
| `tests/test_access.py` | Unsigned token, registry filter, nested deny, split registry auth, status ids, document reads |
| `tests/test_claims.py` | Signed HTTP claims, plan intersection, token forward, denied collections |
| `tests/test_registry.py` | Version pin, align, foreign tools hidden, factory stages, query-registry skill |
| `tests/test_codemode.py` | Code-mode registry, inventory compose, published script, local model fallback, httpx import refused |
| `tests/test_evals.py` | Seed list, score, wait resume, inventory fixture, compare, publish version, eval process store |
| `tests/test_input.py` | Ask-user wait, workflow gate, input route, model question prompt |
| `tests/test_design.py` | `factory.design@2` document context and authored proposals |
| `tests/test_delivery.py` | Factory preview, receipts, publication reads, and declared handoff |
| `tests/test_web.py` | Fixture and live Exa mapping, private URL refuse, web code mode |
| `tests/test_progress.py` | Narration, SSE replay, thought redaction off audit |
| `tests/test_knowledge.py` | Fixture registry query, ontology read, foundation ontology refuse |
| `tests/test_produced_plan.py` | Produced plan, workspace plan steps, allow-list refuse |

## Deploy, image, scripts, workflows

| Path | Contents |
| --- | --- |
| `docker/Dockerfile` | Image build. User 65534. Copies hub catalog, evals, and `.docs` |
| `.dockerignore` | Excludes venv, git, caches, tests, deploy, workflows, `.hub` |
| `deploy/kustomize/base/kustomization.yaml` | Namespace `foundations`, resource `workloads.yaml` |
| `deploy/kustomize/base/workloads.yaml` | Six ServiceAccounts, six Deployments, six Services, PodMonitor |
| `deploy/local/kustomization.yaml` | Namespace `foundations`, resource `workloads.yaml` |
| `deploy/local/workloads.yaml` | Five processes, local image, LoadBalancer control Service, OTLP, no eval |
| `scripts/local-build.sh` | Build, apply local kustomize, restart five Deployments |
| `scripts/promote-gitops.py` | Clone GitOps, rewrite harness image pins, open a pull request |
| `scripts/check-manifests.py` | Parse base YAML, reject leftover name, require gateway and LiteLLM URLs |
| `.github/workflows/ci.yaml` | Lint, test, manifest check, arm64 image build |
| `.github/workflows/release.yaml` | Tag `v*`: pytest, push `harness-<tag>` and `harness-<sha>` |
| `.github/workflows/promote.yaml` | Test, push digest, scan gate, open GitOps pull request |

## Documentation tree

`.docs/implementation/` is the current-state set. `DOCS_ROOT` defaults to `.docs`. Control serves files under that root at `/api/docs` and `/api/docs/{path}`.
