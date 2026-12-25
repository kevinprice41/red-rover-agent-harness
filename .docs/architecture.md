# Architecture

The harness runs one job for one caller. The planner produces a workflow from registered capabilities, pins that workflow into an execution plan, and the harness executes the plan in a sandbox. Product facts stay in the domain service. Asserted knowledge stays in hub documents. A conclusion about a generation stays in ClickHouse `knowledge`. The harness reads those stores and leaves authorship with the processes that already own them.

![Harness processes](visuals/processes.svg)

## 1. Authority

| Store | Holds | Written by | A reader treats it as |
| --- | --- | --- | --- |
| Capability registry | Tools, scripts, agents, step types, workflows, skills, contracts, libraries, `codeMode` items, and their versions | Registry publisher, after a reviewed promotion | The permitted working set for a run |
| Document lake | Hub files a run may propose | Product document service, after the run’s write is accepted | The bytes a later generation will cite |
| ClickHouse `loom` and `knowledge` | Asserted graph and derived findings | Projector and semantic runtime | Knowledge the planner and the worker may read through the gateway |
| ClickHouse `agents` | Sessions, turns, plan revisions, checkpoints, session facts, registry metadata | Session service and the registry process | What this caller and this namespace already did in a run, plus the published capability digest |
| ClickHouse `evals` | Evaluation definitions, executions, pin sets, and case scores | Evaluation service | What this environment scored for a pin set |
| Domain service | Current product records | The domain writer | The fact a tool result returns |
| JetStream stream `RUN` | Step dispatch and completion | Control plane and workers | The lease a worker holds. The durable plan is the session revision |
| Environment bucket `agents/` | Registry documents, OpenAPI contracts, library packages, script source, large tool payloads, evaluation fixtures | Registry publisher, session service, and the evaluation job | Bytes a digest or a checkpoint names. Hub documents stay on the document prefixes |

A tool result exists because a domain API or an MCP server returned it. A hub edge exists because a document says so. A session fact exists because a run recorded it, with the hub ids and the generation it cited. A caller answer is a session fact with `source: caller-input`. The three stay distinguishable.

The harness registry and the graph registry hold different objects. A factory `Workflow` such as `WF-ENHANCEMENT` is a hub document in `sdlc`. A hub `Agent`, `Skill`, `Component`, or `Capability` is a graph registry entry. A harness workflow such as `{workflow}@{version}` is an executable registry object. The planner queries the graph registry through the gateway, then pins harness versions. The object the orchestrator executes is the pinned harness workflow, or a plan the planner built for this goal. `harnessId` on the hub record is the join.

## 2. Callers

| Caller | Where it runs | What it asks the harness for |
| --- | --- | --- |
| Factory workbench | Namespace `apps` | A run against one namespace and one generation. The goal and the published registry decide which factory workflow is pinned. When the run waits, the workbench posts the caller’s answer |
| Product BFF | Namespace `apps` | An assistant turn. `POST /api/assistant/turns` starts the run and streams status. A waiting turn is resumed with the caller’s answer |
| Evaluation caller | Namespace `agents` | `/v1/evals` to publish a definition, start an execution against fixtures and a staging model alias, and read scores. Each case uses the run contract, including a wait for caller input |
| Local admin console | red-rover-local | The same `/v1` routes a system caller uses, including the waiting form |

The harness stays on cluster DNS. The control plane is `harness.agents.svc:8080`. The BFF and the workbench are the product callers. Evaluation callers use `/v1/evals` on that same control plane. The evaluation service is `eval.agents.svc:8080`.

A caller presents a bearer token from realm `red-rover`. The control plane checks the issuer, the environment claim, and that the token’s allowed namespaces include the namespace on the run. It binds the delegated caller, the namespace, the generation, the permitted tools, and the trace context to the job. Tokens are not written to logs, to session rows, or to audit rows.

## 3. Processes

| Process | Reads | Writes |
| --- | --- | --- |
| Control plane | Caller token, registry, session status, caller input | Session row through the session service, dispatch, streamed status, resume of a waiting run |
| Capability registry | Promoted capability documents | `agents.registry` and `agents/registry/` at publication. Run time is read-only |
| Planner | Registry, gateway, session memory for this caller | Dial the request namespace, then one execution plan revision on the session |
| Orchestrator | The pinned plan, step results | Step events, checkpoints through the session service |
| Worker | Plan step, capability credential, generated clients | Tool calls, model calls, script output |
| Session service | Session id, caller scope | `agents` rows and `agents/` objects |
| Evaluation service | Definitions, fixtures, executions, case runs through the control plane | `evals` rows and evaluation lifecycle audit |
| LiteLLM | Model alias, guardrail, budget | Usage audit. No prompt store in this profile |

The gateway remains the only supported knowledge read. The document service remains the only supported hub write. A worker reaches product facts through MCP on a `tool` step, and through generated BFF and domain libraries on a script. The domain service authorizes with Cedar. The harness selects the tool or the library. Cedar allows or denies the product record.

The library generator is a publication job. It reads a pinned OpenAPI 3.1 document and a library profile, then writes the Python client package, the signature catalog, and the digest the registry publisher records.

Local mode colocates these processes behind `python -m redrover_harness all`. Cluster mode runs each process from the same image.

## 4. Where the harness meets the narrative

The narrative builds an inventory review from the domain up: services, tools and scripts, agents, step types, workflows, skills, the registry, then the plan. Red Rover keeps that stack. The domain is the product’s bounded contexts. Code mode is the script path on that stack: a `codeMode` registry item names the APIs in scope and the skill used to generate scripts. OpenAPI contracts become Python libraries, and the agent generates a script that composes those libraries. The knowledge the planner consults is the hub generation served by the semantic gateway.

The harness does not hardcode those narrative stages. Published registry items carry the job. A seed registry may include factory workflows such as `factory.discovery`, `factory.design`, and `factory.architecture`. The planner pins one of them when the caller names it, or when the goal matches that item inside the dialed namespace.

| Published job | What that registry item does |
| --- | --- |
| `factory.discovery` | Researches the web, records caller answers when the agent asks, evaluates a codebase, and writes world, discovery, evidence, and requirement collections |
| `factory.design` | Reads world policies, requirements, and the design system. Writes the collections that agent declares |
| `factory.architecture` | Walks world policies, `conformsTo`, `usesTechnology`, the stack, and findings. Writes the collections that agent declares |
| Development | Coding agents receive the specification chain the engine already walks. An agent may name workspace and verify tools from the registry. Other agents do not receive those tools. An implementation and a verification are hub documents after the change lands |
| Release | Release agents read `shipsIn` and observations. The agent asks the caller when required information is still missing |
| Production assistant | The BFF starts a run with the caller’s tools. The agent selects a component and an entity id, or asks the caller when the turn cannot finish from the pinned context. The BFF fills props |

The factory `Workflow` is the SDLC lens on a domain operation. The harness workflow is a published recipe for one job. Both can name the same tool. The planner produces the plan for this goal. The orchestrator executes that produced plan.

## 5. Boundaries

| Boundary | What the platform does |
| --- | --- |
| Product facts | Domain service and MCP. The model’s message is a selection. The BFF loads the entity |
| Asserted edges | Document service write, then the projector. The harness does not insert a Loom row |
| Derived findings | Gateway read. A suggestion that a link is missing is a session fact or a finding the runtime already wrote. It is not published as an edge |
| Session memory | `agents` database. Citations use hub ids. Co-occurrence and alias folding stay out of the traceability graph |
| Policy enforcement | Cedar in the domain service. ODRL in the platform graph is data the planner may read. The harness does not interpret ODRL as a permit |
| Models | LiteLLM in `inference`. Workers have no `bedrock:InvokeModel`. The engine still does not call a model to assert an edge |
| Sandbox | OpenShell on a later tag. Until then, a restricted worker with no node identity, no AWS key, and no Kubernetes API token. Code mode runs here. Design is [code-mode.md](code-mode.md) |
| UI | Experience registry and A2UI. The agent names `component`, `version`, and `entityId`. Props come from the BFF |

## 6. Tenancy

One environment has one harness, one registry, and one `agents` database. The environment is the client install. A run names one namespace.

| Scope | Rule |
| --- | --- |
| Environment | Token environment claim matches this cluster |
| Namespace | Token scopes include the run’s namespace. A foundation-only token may start a factory read of platform documents and may not name a namespace |
| Generation | The run pins `projectionVersion`. A later pointer move does not rewrite a plan already dispatched |
| Session | Session rows carry `environment_id`, the namespace in `product_id`, `caller_sub`, and `session_id`. A read that omits the caller is rejected |
| Registry | A capability is visible when its `scope` is empty (platform) or equals the run’s namespace. A contract or library follows the same rule |

A query cannot name another namespace’s session, another namespace’s registry entries, or another environment’s org. The harness request names `scope.namespace`. The gateway request still names `productId`.

## 7. What the first install measures

The review profile runs one control-plane replica, one registry replica, one session-service replica, one orchestrator replica, one evaluation-service replica, and KEDA-scaled workers on the `RUN` consumer. OpenShell joins on the later platform tag the cluster catalog already names. Until that tag, the review still specifies the sandbox contract so the control plane, the registry, and the session store can be built against it.

A run that cannot pin every capability it names fails before dispatch. A plan that cites a generation the gateway cannot serve fails before dispatch. A worker that loses its lease retries with a new attempt id and the same step id. The previous attempt’s side effects are the domain service’s idempotency, not a second commit from the harness.

The first acceptance path is the assistant turn: the BFF starts a run with `scope.namespace`, the worker calls a product MCP tool, the agent returns `{ component, version, entityId }`, and the BFF emits A2UI. When that turn still needs information from the caller, the run waits and the BFF posts the answer to `/v1/runs/{runId}/input`. The first factory path is a planner that dials the namespace, reads `coverage` and `get_validation` at the current generation, and writes an execution plan whose steps cite those hub ids. A factory agent uses the same wait when it decides the goal still needs caller information.

![Assistant turn](visuals/run-path.svg)
