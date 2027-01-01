# Evaluations

Definitions, cases, fixtures, executions, scoring, and compare.

## Load

On construction, `EvaluationService.reload` reads every JSON under `EVAL_DIR`. Documents need `id` and `version`. Kind selects definition, case, or fixture. Digest excludes `digest` and `published_at`.

Current fixtures:

| Evaluation | Scope | Case | Assertions |
| --- | --- | --- | --- |
| `eval.product.review@1` | `product-a` | selection | outputSchema, toolChosen `experience.select@1`, cites FLOW-01, generationPinned, noLoomWrite |
| `eval.factory.discovery@1` | `product-a` | wait | waitResume, toolChosen `web.search@1`, generationPinned, noLoomWrite |
| `eval.product-b.inventory@1` | `product-b` | zero units | fixtureOutput `{itemIds:["ITEM-01"]}`, importAllowList, generationPinned, noLoomWrite |

Each definition targets one workflow ref, model alias `staging`, and `minPassRate` 1.0. Discovery case supplies one caller input. The seeded Discovery case still scores wait and resume. It does not assert Hub acceptance.

## Publish

`POST /v1/evals` requires kind `evaluation`, id, and version. Cases and fixtures in the body are published first. Republishing the same id and version with a different digest is refused. Audit `eval.publish`.

## List and get

A definition with empty scope is visible to every list. A definition with a scope is visible only when the request namespace matches. List with a namespace authorizes that namespace and `read` on the scope labels. Get authorizes the definition scope and `read` when present and returns the definition plus resolved cases.

## Start

Start parses scope, authorizes the namespace, authorizes `run` on the scope labels, binds caller access, loads the definition, checks definition scope against the request namespace, pins generation, and refuses a generation above the served generation.

Pins recorded:

- namespace, generation
- `factoryRelease` `2026.12`
- `platformRevision` `env-184`
- registry digest from `Registry.digest()`
- evaluation ref and digest
- model alias, default `staging`
- fixture digest over sorted fixture digests
- candidate from the request

Execution id is `evr_NN`. Status moves `accepted` → `running` → `scoring` → `completed` or `failed`. Audit: `eval.accept`, `eval.case.start`, `eval.score`, `eval.complete`.

Start runs every case in the request handler and returns the finished execution.

## Case run

The case `run` body is copied and scope is replaced with the execution scope. A candidate object with `ref` overrides `workflow`.

If process is `eval` and `HARNESS_URL` is set, the case posts to the control plane and polls until `waiting`, `completed`, `failed`, or `cancelled`, timeout 300 seconds. Otherwise it calls in-process `start_run`.

If the run is `waiting` and the case has `callerInput`, the first answer is posted to input. If the case has no caller input, the case is scored immediately and fails `waitResume`.

## Assertions

A case passes only when every assertion passes and the run status is `completed`.

| Kind | Pass rule |
| --- | --- |
| `outputSchema` | Every schema key exists on output, including dotted paths |
| `toolChosen` | Capability is in plan steps or plan skills |
| `cites` | Hub id, with `{namespace}` replaced, is in plan or output citations |
| `fixtureOutput` | Expected fixture object is contained in `output.result` or output |
| `waitResume` | No caller input and completed, or caller input, waited, and completed |
| `writesAccepted` | Rebuilds expected run-owned ids from case targets and scores `accepted` only when the named step has a complete versioned Hub batch. Independent of `waitResume` |
| `generationPinned` | Plan or run generation equals execution generation |
| `noLoomWrite` | Always passes. Detail `writes: []` |
| `importAllowList` | Step `libraries` are a subset of plan libraries |
| other | Fails as unknown assertion |

Case metrics store `durationMs` 0, plan step count, and timestamps. Execution metrics store pass rate, passed, total, and summed duration.

## Compare

Requires two owned executions of the same evaluation id and complete pins: generation, registry digest, and fixture digest. Returns pin differences and pass-rate and status differences.

## Cancel

Cancel marks a non-terminal execution `cancelled`. It does not cancel the underlying case run.

## Remote client

When control has `EVAL_URL` and process `control`, every evaluation method is an HTTP call to the eval service. The caller token is forwarded. Timeout 300 seconds. Ready is eval `/readyz`.

Eval process store is ClickHouse `evals` on the review profile. Control process eval store stays in memory because `open_eval_store` uses ClickHouse only for `eval` and `all`. Control does not need that store when it proxies.
