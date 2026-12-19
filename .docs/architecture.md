# Architecture

The harness runs one job for one caller. It composes registered capabilities into a workflow, pins that workflow into an execution plan, and executes the plan in a sandbox. Product facts stay in the domain service. Asserted knowledge stays in hub documents. A conclusion about a generation stays in ClickHouse `knowledge`. The harness reads those stores and leaves authorship with the processes that already own them.

![Harness processes](visuals/processes.svg)

## 1. Authority

| Store | Holds | Written by | A reader treats it as |
| --- | --- | --- | --- |
| Capability registry | Tools, scripts, agents, step types, workflows, skills, and their versions | Registry publisher, after a reviewed promotion | The permitted working set for a run |
| Document lake | Hub files a run may propose | Product document service, after the run’s write is accepted | The bytes a later generation will cite |
| ClickHouse `loom` and `knowledge` | Asserted graph and derived findings | Projector and semantic runtime | Knowledge the planner and the worker may read through the gateway |
| ClickHouse `agents` | Sessions, turns, plan revisions, checkpoints, session facts, registry metadata | Session service and the registry process | What this caller and this product already did in a run, plus the published capability digest |
| Domain service | Current product records | The domain writer | The fact a tool result returns |
| JetStream stream `RUN` | Step dispatch and completion | Control plane and workers | The lease a worker holds. The durable plan is the session revision |
| Environment bucket `agents/` | Registry documents, scripts, large tool payloads, evaluation fixtures | Registry publisher, session service, and the evaluation job | Bytes a digest or a checkpoint names. Hub documents stay on the document prefixes |

A tool result exists because a domain API or an MCP server returned it. A hub edge exists because a document says so. A session fact exists because a run recorded it, with the hub ids and the generation it cited. The three stay distinguishable.

The registry and the document hub hold different objects. A factory `Workflow` such as `WF-ENHANCEMENT` is a hub document in `sdlc`. It names the skills and tools a lifecycle stage may use, and it `targets` a domain operation. A harness workflow such as `intake.recovery-review@1` is a registry object. The planner may load the factory workflow as context. The object the orchestrator executes is the pinned harness workflow, or a plan the planner built for this goal.

## 2. Callers

| Caller | Where it runs | What it asks the harness for |
| --- | --- | --- |
| Factory workbench | Namespace `apps` | A discovery, design, architecture, build, or release run against one product and one generation |
| Product BFF | Namespace `apps` | An assistant turn. `POST /api/assistant/turns` starts the run and streams status |
| Evaluation job | Namespace `agents` | The same run contract, against fixtures and a staging model alias |
| Validator UI | This repository | The same `/v1` routes a system caller uses |

The harness stays on cluster DNS. The control plane is `harness.agents.svc:8080`. The BFF and the workbench are the product callers. Evaluation jobs start runs from inside `agents`.

A caller presents a bearer token from realm `red-rover`. The control plane checks the issuer, the environment claim, and that the token’s product scope includes the product on the run. It binds the delegated caller, the product, the generation, the permitted tools, and the trace context to the job. Tokens are not written to logs, to session rows, or to audit rows.

## 3. Processes

| Process | Reads | Writes |
| --- | --- | --- |
| Control plane | Caller token, registry, session status | Session row through the session service, dispatch, streamed status |
| Capability registry | Promoted capability documents | `agents.registry` and `agents/registry/` at publication. Run time is read-only |
| Planner | Registry, gateway, session memory for this caller | One execution plan revision on the session |
| Orchestrator | The pinned plan, step results | Step events, checkpoints through the session service |
| Worker | Plan step, capability credential, generated clients | Tool calls, model calls, script output |
| Session service | Session id, caller scope | `agents` rows and `agents/` objects |
| LiteLLM | Model alias, guardrail, budget | Usage audit. No prompt store in this profile |

The gateway remains the only supported knowledge read. The document service remains the only supported hub write. A worker reaches product facts through MCP, and the domain service authorizes with Cedar. The harness selects the tool. Cedar allows or denies the product record.

Local mode colocates these processes behind `python -m redrover_harness all`. Cluster mode runs each process from the same image.

## 4. Where the harness meets the narrative

The narrative builds an inventory review from the domain up: services, tools and scripts, agents, step types, workflows, skills, the registry, then the plan. Red Rover keeps that stack. The domain is the product’s bounded contexts. The knowledge the planner consults is the hub generation served by the semantic gateway.

| Narrative stage | What the harness does |
| --- | --- |
| Discovery | Research, analysis, and product-context agents run as registry agents. A published brief is a hub write through the document service |
| Product design | Design agents read flows and component contracts through the gateway. A flow document is the write |
| Architecture | Architecture agents walk `conformsTo`, `runsOn`, and findings. A decision or specification is the write |
| Development | Coding agents receive the specification chain the engine already walks. A code symbol and a test are hub documents after the change lands |
| Release | Release agents read `shipsIn` and signals. Promotion stays a human gate |
| Production assistant | The BFF starts a run with the caller’s tools. The agent selects a component and an entity id. The BFF fills props |

The factory `Workflow` is the SDLC lens on a domain operation. The harness workflow is the executable recipe for one job in that stage. Both can name the same tool. Only the harness workflow is dispatched.

## 5. Boundaries

| Boundary | What the platform does |
| --- | --- |
| Product facts | Domain service and MCP. The model’s message is a selection. The BFF loads the entity |
| Asserted edges | Document service write, then the projector. The harness does not insert a Loom row |
| Derived findings | Gateway read. A suggestion that a link is missing is a session fact or a finding the runtime already wrote. It is not published as an edge |
| Session memory | `agents` database. Citations use hub ids. Co-occurrence and alias folding stay out of the traceability graph |
| Policy enforcement | Cedar in the domain service. ODRL in the world graph is data the planner may read. The harness does not interpret ODRL as a permit |
| Models | LiteLLM in `inference`. Workers have no `bedrock:InvokeModel`. The engine still does not call a model to assert an edge |
| Sandbox | OpenShell on a later tag. Until then, a restricted worker with no node identity, no AWS key, and no Kubernetes API token |
| UI | Experience registry and A2UI. The agent names `component`, `version`, and `entityId`. Props come from the BFF |

## 6. Tenancy

One environment has one harness, one registry, and one `agents` database. The environment is the client install. A run names one product.

| Scope | Rule |
| --- | --- |
| Environment | Token environment claim matches this cluster |
| Product | Token product scope includes the run’s product. A foundation-only token may start a factory read of world documents and may not name a product namespace |
| Generation | The run pins `projectionVersion`. A later pointer move does not rewrite a plan already dispatched |
| Session | Session rows carry `environment_id`, `product_id`, `caller_sub`, and `session_id`. A read that omits the caller is rejected |
| Registry | A capability is visible when its product scope is empty (platform) or equals the run’s product |

A query cannot name another product’s session, another product’s registry entries, or another environment’s org.

## 7. What the first install measures

The review profile runs one control-plane replica, one registry replica, one session-service replica, one orchestrator replica, and KEDA-scaled workers on the `RUN` consumer. OpenShell joins on the later platform tag the cluster catalog already names. Until that tag, the review still specifies the sandbox contract so the control plane, the registry, and the session store can be built against it.

A run that cannot pin every capability it names fails before dispatch. A plan that cites a generation the gateway cannot serve fails before dispatch. A worker that loses its lease retries with a new attempt id and the same step id. The previous attempt’s side effects are the domain service’s idempotency, not a second commit from the harness.

The first acceptance path is the assistant turn: the BFF starts a run, the worker calls `draft.read` or `offer.read`, the agent returns `{ component, version, entityId }`, and the BFF emits A2UI. The first factory path is a planner that reads `coverage` and `get_validation` for `intake-recovery` at the current generation and writes an execution plan whose steps cite those hub ids.

![Assistant turn](visuals/run-path.svg)
