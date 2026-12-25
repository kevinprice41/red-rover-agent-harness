# Runtime

Design agents, coding agents, and the product assistant use this runtime. A run enters through the control plane with its own identity and permitted tools. JetStream dispatches the work. The worker executes inside the sandbox contract. Model calls leave through LiteLLM.

![Runtime layers](visuals/runtime-layers.svg)

The four layers are the narrative’s reference architecture, hosted on the Red Rover cluster.

## 1. Control plane

The control plane is the authenticated entry. Service `harness.agents.svc:8080`. The contract is [application.md](application.md).

| Surface | Behavior |
| --- | --- |
| Runs | Accept work from a factory workbench or the product BFF. Stream run status. Record caller input and resume a waiting run |
| Capability registry | Resolve permitted agents, tools, scripts, workflows, skills, contracts, libraries, `codeMode` items, and versions |
| Identity | Bind environment, namespace, caller claims, generation, and trace context to the job |

`POST /v1/runs` accepts the run and returns `202`. The body names `scope` (`namespace` and `generation`), the goal, and an optional workflow or `codeMode` item. When the caller omitted the generation, the control plane asks the gateway for the current pointer and pins that `projectionVersion`. It writes the session through the session service, asks the planner to dial the namespace, produce the workflow for this goal, and pin revision 1, then dispatches the first step in the background.

`GET /v1/runs/{runId}` returns status and a `progress` snapshot. A waiting run includes the `waiting` object: `needsInput`, `source`, `stepId`, `prompt`, and `questions`. `GET /v1/runs/{runId}/events` streams sequenced step status, including narration `text`, model `thought`, `input.requested`, and `input.received`. The BFF maps that stream onto the assistant turn. When the status is `waiting`, the BFF or the workbench posts the caller’s answer to `POST /v1/runs/{runId}/input`, which returns `202` and resumes. The control plane does not render A2UI. The BFF does.

A cancel sets the run to `cancelling`. The worker finishes or abandons the current attempt. The next `step.ready` is not published. Domain commits already accepted stay committed.

## 2. Messaging

Stream `RUN` is separate from stream `DOMAIN`. Domain events stay on the subjects the product already named. Run dispatch does not share those consumers.

| Event | Publisher | Consumer |
| --- | --- | --- |
| `run.accepted` | Control plane | Status stream, audit |
| `step.ready` | Control plane or orchestrator | Worker ScaledObject |
| `step.completed` | Worker | Orchestrator |
| `step.failed` | Worker | Orchestrator |
| `input.requested` | Orchestrator | Status stream, audit |
| `input.received` | Control plane | Status stream, audit |
| `run.completed` | Orchestrator | Control plane, BFF, audit |

Headers carry W3C `traceparent` and the run id. A retried delivery uses a span link, matching the cluster’s existing JetStream rule. Payload size stays under the 1 MiB `max_payload`. A larger tool result is an artifact key.

KEDA scales workers from `RUN` consumer lag. The ScaledObject lives in namespace `agents`, as the cluster catalog already reserved. Ack happens after the checkpoint write.

The review profile is one JetStream node. A three-node cluster waits on a third Availability Zone, the same constraint the data plane already records.

Local mode dispatches in process. The event names on `GET /v1/runs/{runId}/events` stay the same.

## 3. Orchestrator

The orchestrator loads the execution plan and hands the worker the step, the goal, the pinned OpenAPI schemas, and the client-library signatures the step may import. It does not call the model itself except when the step type is `think` and the review profile colocates that call in the worker. The worker is the process that holds the sandbox. The agent loads the `generate-script` skill on the pinned `codeMode` item and uses those signatures to generate or revise a script for this goal.

On `step.completed` the orchestrator writes the checkpoint through the session service, evaluates the next step, and either publishes `step.ready` or closes the run. A `condition` is evaluated in the orchestrator from checkpointed output.

When an `agent` or `think` step returns `needsInput`, the orchestrator writes a `waiting` checkpoint, publishes `input.requested`, and parks the run. The waiting step is not marked completed. The workbench or the BFF records the answer as a session fact with `source: caller-input`. The control plane publishes `input.received` and the orchestrator resumes from that step. A prior step whose checkpoint still has empty caller answers runs again so the recorded evidence matches the session.

A workflow gate uses the same park and the same resume. After the named step completes, or when a `condition` step declares `gate`, the orchestrator parks with `source: workflow` until the caller answers. The plan carries those gates. A plan with an empty `gates` list still waits when the agent asks.

Local mode loads the same `ask-user` skill. When LiteLLM is unset, the agent asks when required caller information is still missing from the run input, prior steps, and session facts. A run whose pinned context is enough completes.

Replan replaces the remaining steps. It does not re-dispatch a completed tool step.

## 4. Sandbox

Each attempt is one OpenShell sandbox. The cluster catalog already places OpenShell on a later platform tag: CRDs and the controller first, the gateway HelmRelease second, both mirrored to ECR. Namespace `agents` is already created.

| Contract | Value |
| --- | --- |
| Creation | Run id, attempt id, namespace, pinned image, entry point, resource limits, policy digest, deadline |
| Network | Supervisor allows only the capability endpoints on the run: MCP, BFF and domain APIs named by pinned libraries, web research, semantic gateway, LiteLLM, session service, NATS if the worker publishes, collector |
| Identity | Short-lived capability credential scoped to environment, namespace, sandbox, and permitted operations. No AWS key, no projected admin token |
| Persistence | Scratch in the sandbox. Durable output through the session service |
| Failure | Timeout reconciles against the run inventory before retry. Retry gets a new attempt id |

The worker image contains the orchestrated agent runtime and the generated clients. It does not contain domain databases, model weights, or registry write credentials.

Code mode is the narrative’s script path. The agent generates a Python script against the approved libraries. The runtime loads those libraries and executes the script with scoped API access. Library generation from OpenAPI, agent script generation, and the import checks are [code-mode.md](code-mode.md).

```python
page = bff.product.get_page(product_id=product_id)
rows = domain.inventory.read_many(item_ids=page.item_ids)
return [row.item_id for row in rows if row.units == 0]
```

The path is script, supported clients, BFF and domain APIs, filtered result. Intermediate rows stay in the container. The agent receives the returned list or an execution error. A library the run did not name fails to load. The script never sets a base URL and never reads the delegated token.

Until the OpenShell tag is installed, a review worker runs as a restricted Deployment in `agents` with the same allow-list and the same absence of AWS credentials. That stand-in is a build convenience. The contract the control plane stores is the sandbox contract.

## 5. Product calls

Facts on a `tool` step come from MCP. The worker calls the product MCP server on port 8080 in `apps`. The MCP server checks the run’s capability set, exchanges or forwards the delegated token, and calls the domain route. Cedar decides. The tool result is the envelope.

Facts on a script come from the generated BFF and domain libraries. Those libraries call the same domain routes, and the BFF page reads, with the delegated caller. Cedar still decides. The library returns the envelope or the problem JSON.

Knowledge comes from `semantic-gateway.knowledge.svc:8080`. The worker presents the run’s token. The harness maps the run namespace onto the gateway `productId`. The gateway’s namespace and generation checks apply.

Document proposals go to the product document service in `apps`. The harness records the accepted version id on the checkpoint. It does not wait for the projector to publish, unless the plan’s next step requires the new generation. A step that requires the new generation is a `condition` on `projectionVersion`.

Experience selection returns `{ component, version, entityId }`. If that object contains `price` or other props, the BFF discards them and loads the entity again.

## 6. Inference

```text
worker → inference client → LiteLLM → Bedrock application profile
```

LiteLLM is `litellm.inference.svc:4000`. The worker sends the model alias registered on the agent, the run id, and the assembled context. LiteLLM resolves the alias to the application inference profile, attaches the environment guardrail and published version, and invokes Bedrock with the `model-gateway` Pod Identity. The worker never sees the role.

| Call | Alias role |
| --- | --- |
| Choose the next step, or fill a `think` schema | Decision alias, the default chat profile |
| Embed a registry description | Embedding alias, when the registry indexes a new capability |
| Deeper reasoning on a factory grill or architecture review | Reasoning alias, when the deployment record listed a second model |

The review profile uses Bedrock on-demand profiles. It does not add a GPU pool or an in-cluster vLLM replica. The tenant platform already chose Bedrock, private endpoints, and the gateway role.

LiteLLM emits the usage audit the storage design already requires: model id, token counts, latency, throttle, client, namespace. Prompts and completions stay out of that log and out of Loki. The run id joins that line so an investigator can place the invocation on the step.

Budgets and rate limits are enforced at LiteLLM, synchronously. A budget alarm on the account is not the enforcement.

Local mode uses a deterministic agent selection so the assistant-turn fixture can run without LiteLLM. The same local path applies `ask-user`: the agent asks only when required caller information is missing. Cluster mode sets `LITELLM_URL`.

## 7. Run states

| State | Meaning |
| --- | --- |
| `accepted` | Identity and namespace scope passed. Plan not yet pinned |
| `planned` | Revision 1 stored |
| `running` | A step is leased |
| `cancelling` | Caller cancelled. The current attempt finishes or is abandoned |
| `waiting` | An agent asked for caller input, or a workflow gate is open. The run resumes on `POST /v1/runs/{runId}/input` |
| `replanning` | `replan` in progress |
| `completed` | Output schema satisfied |
| `failed` | Fail closed. Checkpoint retained |
| `cancelled` | Caller cancelled |

A failed run does not publish a hub document. A completed run may still have produced no document. The assistant turn usually completes with a selection. A factory run completes with a proposal, a wait for caller input, or a write receipt. A waiting run is still open. The caller resumes it. The wait is not a failure.

## 8. Placement

![Namespace agents](visuals/namespace.svg)

| Workload | Namespace | Scale |
| --- | --- | --- |
| Control plane, registry, planner, session service, orchestrator, evaluation service | `agents` | One replica in the review profile |
| Workers | `agents` | KEDA on `RUN` lag |
| OpenShell gateway and controller | `openshell-system`, later tag | Platform |
| LiteLLM | `inference` | Existing gateway |
| Semantic gateway | `knowledge` | Existing |
| MCP, BFF, document service | `apps` | Existing |
| JetStream, ClickHouse | `data` | Existing |

Network policy already allows `agents` to `apps:8080`, `inference:4000`, `data:4222`, `observability:4317`, and `knowledge:8080`. Follow-ons for this design: session service to ClickHouse `8123`/`9000`, workers to the session service and the control plane inside `agents`, workers to the product BFF when a pinned library names that read, registry publisher to `agents/registry/` on the S3 gateway, and session artifacts to `agents/sessions/`. Default deny in `agents` stays.
