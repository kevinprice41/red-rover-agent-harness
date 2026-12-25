# Operations

A run is an application event the cluster can already see: identity at the edge, a decision in the domain service, a model call at LiteLLM, a generation at the gateway. This document adds the harness’s own identity, audit, telemetry, evaluation, and the install order on the observability stack the cluster already runs.

## 1. Identity

Keycloak realm `red-rover` remains the broker. The BFF exchanges the caller’s token for the audiences the run needs. The control plane verifies issuer, audience, expiry, environment, and that the token includes the run namespace before it writes a session.

| Hop | Token |
| --- | --- |
| Browser to BFF | Caller access token, audience `bff` |
| BFF to control plane | Same caller, audience `harness` |
| Worker to MCP | Delegated caller, audience of the domain service |
| Script library to BFF or domain | Same delegated caller. The generated client attaches it. The script does not |
| Worker to semantic gateway | Caller token, namespace mapped to gateway `productId`, generation on the call |
| Worker to LiteLLM | Workload identity of the worker plus run id. The caller is an attribute, not a Bedrock principal |
| LiteLLM to Bedrock | `model-gateway` Pod Identity. Application profile ARN. Guardrail |

The delegated caller is what Cedar sees. A worker token that names only the harness is refused by the domain service. When a run needs information from the caller, the answer is a session fact with `source: caller-input`. A workflow gate uses the same fact.

Capability credentials for OpenShell are short-lived and audience-bound. They are not written to Git, labels, or telemetry.

## 2. Bedrock

The tenant Bedrock stack already creates the runtime and control-plane endpoints, the gateway role, the application inference profiles, the environment guardrail, and the invocation log group. The harness uses that path. It does not add a second invoke role.

| Control | Where it is enforced |
| --- | --- |
| Who may invoke | Only the Bedrock gateway role on service account `model-gateway` in `inference` |
| Which model | Alias resolved at LiteLLM to a listed profile |
| Content filters | Environment guardrail, strength from the deployment record |
| Geography | On-demand profile in the workload Region, unless the record asked for a cross-Region boundary |
| Private path | Bedrock interface endpoints. NAT is not a Bedrock path |
| Spend | Synchronous budget at LiteLLM. Account budget alarm remains the notify path |
| Content | Invocation logs follow the Bedrock stack’s retention. LiteLLM’s audit line omits prompts and completions |

A worker that attempts `bedrock-runtime` directly fails the endpoint policy and the network policy. That denial is an acceptance check before the first tenant run.

When the deployment record lists `bedrock` as off, the harness control plane refuses `think` and `agent` steps that require a model. Tool-only workflows may still run.

## 3. Telemetry

The four signals stay the cluster’s signals. The harness exports OTLP to `collector-gateway.observability.svc:4317`.

| Signal | Harness use |
| --- | --- |
| Trace | Spans `harness.run`, `harness.plan`, `harness.step`, `harness.tool`, `harness.script`, `harness.model`. Child of the BFF or workbench span |
| Log | Structured line with run id, step id, attempt id, namespace. No tokens, no prompts, no tool payloads |
| Metric | Run duration, queue lag, step failures, sandbox start, LiteLLM throttle, gateway `hydration.bound` as seen by the worker |
| Audit | Section 4 |

Span attributes that are allowed: `red-rover.run_id`, `red-rover.step_id`, `red-rover.namespace`, `red-rover.generation`, `red-rover.capability`, `red-rover.decision`. Span attributes that are refused: bearer token, prompt, completion, entity field values.

JetStream headers carry `traceparent`. The collector drops `authorization` headers, as it already does. Exemplars on the run-duration histogram open the Tempo trace.

An investigator pivots from a run id in Loki to the Tempo trace, then to the audit row.

ClickHouse `telemetry` still holds the 10 percent sample. A harness log is sampled like any other operational log. An audit line is not sampled.

## 4. Audit of agent execution

A log record is an audit row when it carries `red-rover.record=audit`. The collector writes those records to database `audit` and also to Loki. The harness sets the attribute. The collector does not infer it.

| Producer | Action | Attributes kept | Left out |
| --- | --- | --- | --- |
| Control plane | `run.accept`, `run.deny`, `run.cancel` | subject, actor, namespace, run id, decision, policy version (registry digest) | Token |
| Evaluation service | `eval.publish`, `eval.accept`, `eval.case.start`, `eval.score`, `eval.complete`, `eval.cancel` | actor, eval run id, case run id, evaluation version, namespace, generation, registry digest, decision | Token, prompt, completion, fixture body |
| Orchestrator | `step.dispatch`, `input.requested`, `input.received` | run id, step id, capability, decision | Step payload |
| Worker | `tool.call` | run id, tool, resource when the resource is a hub id or entity id, decision | Envelope body |
| Worker | `script.run` | run id, script digest, libraries used, decision | Source, intermediate rows, envelope body |
| Document service, on `document.propose` | `document.write` | subject, actor, hub id, version id, decision | Markdown body |
| LiteLLM | model usage | model id, tokens, latency, throttle, client, namespace, run id | Prompt and completion |
| Domain service | `authorize` | The attributes the storage design already lists | Request bodies |
| Semantic runtime | `reconcile` | Unchanged. The decision observer still ignores this action | Document bodies |

`red-rover.actor` is the delegated caller. `red-rover.subject` is the run or the domain subject the tool named. When a tool call’s resource is a hub id, the decision observer can record `red-rover:observedDecision` the same way it does for a domain authorize line. The harness does not write `knowledge.observations`.

Audit rows follow the 90-day ClickHouse TTL and the daily Parquet export to `audit/parquet/`. Session rows follow the same window so a run and its audit line expire together.

An investigator reconstructs a run in this order: audit rows by run id, Tempo trace, session checkpoints, gateway reads at the pinned generation, domain audit for the same trace id. No one of those stores is a complete copy of the others.

## 5. Evaluation

A harness release is evaluated before its registry digest is promoted. Callers publish definitions, start executions, and read scores on `/v1/evals`. The evaluation service stores those records. Each case is a scoped harness run. Case-run interactions stay on audit and session rows. Evaluation lifecycle actions `eval.publish`, `eval.accept`, `eval.case.start`, `eval.score`, and `eval.complete` extend that audit trail with `evalRunId`.

| Path | What it proves |
| --- | --- |
| `/v1/evals` execution | Versioned fixtures. Staging model alias. Isolated tool fixtures. Output schema and tool choice. A failed assertion fails the execution |
| Recorded run | One synthetic assistant turn and one factory plan against a non-production namespace generation. A factory run that still needs caller information waits, then completes after the case posts `/v1/runs/{runId}/input` |
| Script fixture | Pinned OpenAPI digest, library versions, input, and expected output. A script that imports a library the fixture omitted fails the case |

Fixtures pin the cases, the model alias, the skill versions, and the workflow revision. The evaluation service uses the same control plane contract as a caller. It does not call LiteLLM from its own identity.

LangSmith, MLflow, and an external experiment tracker stay off this profile. Traces already land in Tempo.

Promotion of a capability version is a registry publication after the Job succeeds. Promotion of a worker image is the existing GitHub Actions path: digest pin, tenant pull request, Flux apply.

## 6. Failure and recovery

| Failure | Run | Caller sees |
| --- | --- | --- |
| Token rejected | No session | `401` or `403` |
| Capability missing | `failed` before dispatch | The unresolved name |
| Gateway generation invisible | `failed` before dispatch | The generation |
| Worker lease lost | Retry, new attempt id | Status `running` |
| Domain `409` | Checkpoint the problem JSON. Plan may `replan` | The conflict |
| LiteLLM throttle | Capped retry before any token is streamed to the caller | Delay, then failure |
| Agent asks for caller input | `waiting`. Checkpoint retained | The questions. Resume with `POST /v1/runs/{runId}/input` |
| Guardrail block | Step `failed` | The guardrail’s blocked message, no completion |
| Session service down | Worker does not ack | Redelivery |
| OpenShell create timeout | Reconcile inventory, then retry | Status `running` or `failed` |

Velero already includes namespace `agents`. Session durability is ClickHouse `BACKUP` of database `agents` plus the environment bucket. Hub knowledge restore stays the lake rebuild the engine already documents.

## 7. First install

The cluster review already leaves namespace `agents` and the KEDA JetStream scaler in place. This design adds the harness processes on a platform tag after the knowledge gateway and LiteLLM are Ready.

| Order | Work | Done when |
| --- | --- | --- |
| 1 | ClickHouse users `agents_writer` and `agents_reader`, database `agents` | Session insert succeeds. `knowledge_reader` has no grant on `agents` |
| 2 | Session service, registry, planner, control plane, orchestrator in `agents` | `POST /v1/runs` with a bad token fails. A good token writes a session. A published workflow resolves by name |
| 3 | Network policy follow-ons in [runtime.md](runtime.md) | Worker reaches MCP, gateway, LiteLLM, session service, and the BFF when a pinned library names that read. Worker cannot reach Bedrock or ClickHouse |
| 4 | Stream `RUN` and the KEDA ScaledObject | A published `step.ready` starts a worker |
| 5 | Evaluation Job and the assistant-turn fixture | The product MCP tool returns an envelope. The BFF emits A2UI from `{ component, version, entityId }` |
| 6 | Seed `codeMode` item, `generate-script`, `ask-user`, contracts, libraries, and `compare_inventory` as Python | The registry returns `product.inventory-compose` with its APIs and skill. Align loads `ask-user@1`. A published script returns filtered ids. A script that imports `httpx` fails to load |
| 7 | OpenShell tag | Sandbox policy allows only the run’s capability endpoints. Direct Bedrock from the sandbox fails |
| 8 | Factory planner fixture | Plan revision cites `coverage` hub ids at the pinned generation. No Loom write occurs. A run that still needs caller information returns `waiting` and completes after the input route |

AWS follow-ons: the worker uses no Pod Identity. The session service and the registry publisher need S3 on `agents/` of the environment bucket, through the gateway endpoint, with roles scoped to `agents/sessions/` and `agents/registry/`. ClickHouse access stays on those services’ Kubernetes secrets. Document writes still enter through the product document service.

## 8. What stays out

| Item | Where it stays |
| --- | --- |
| Account CloudTrail, GuardDuty, Security Hub | The stores the tenant platform already named |
| Hub Markdown | Document buckets |
| Asserted and derived graph | `loom` and `knowledge` |
| Product rows | Domain store |
| Prompts and completions | Out of Loki, out of `audit`, out of session rows |
| Public harness ingress | None. Callers are in-cluster |
