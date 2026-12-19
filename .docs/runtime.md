# Runtime

Design agents, coding agents, and the product assistant use this runtime. A run enters through the control plane with its own identity and permitted tools. JetStream dispatches the work. The worker executes inside the sandbox contract. Model calls leave through LiteLLM.

![Runtime layers](visuals/runtime-layers.svg)

The four layers are the narrative’s reference architecture, hosted on the Red Rover cluster.

## 1. Control plane

The control plane is the authenticated entry. Service `harness.agents.svc:8080`. The contract is [application.md](application.md).

| Surface | Behavior |
| --- | --- |
| Runs | Accept work from a factory workbench or the product BFF. Stream run status |
| Capability registry | Resolve permitted agents, tools, scripts, workflows, skills, and versions |
| Identity | Bind environment, product, caller claims, generation, and trace context to the job |

`POST /v1/runs` creates the run. The body names the product, the optional workflow, the goal, and the generation. When the caller omitted the generation, the control plane asks the gateway for the current pointer and pins that `projectionVersion`. It writes the session through the session service, asks the planner for revision 1, and publishes `step.ready` for the first step.

`GET /v1/runs/{runId}` returns status. `GET /v1/runs/{runId}/events` streams step status. The BFF maps that stream onto the assistant turn. The control plane does not render A2UI. The BFF does.

A cancel sets the run to `cancelling`. The worker finishes or abandons the current attempt. The next `step.ready` is not published. Domain commits already accepted stay committed.

## 2. Messaging

Stream `RUN` is separate from stream `DOMAIN`. Domain events stay on the subjects the product already named. Run dispatch does not share those consumers.

| Event | Publisher | Consumer |
| --- | --- | --- |
| `run.accepted` | Control plane | Status stream, audit |
| `step.ready` | Control plane or orchestrator | Worker ScaledObject |
| `step.completed` | Worker | Orchestrator |
| `step.failed` | Worker | Orchestrator |
| `run.completed` | Orchestrator | Control plane, BFF, audit |

Headers carry W3C `traceparent` and the run id. A retried delivery uses a span link, matching the cluster’s existing JetStream rule. Payload size stays under the 1 MiB `max_payload`. A larger tool result is an artifact key.

KEDA scales workers from `RUN` consumer lag. The ScaledObject lives in namespace `agents`, as the cluster catalog already reserved. Ack happens after the checkpoint write.

The review profile is one JetStream node. A three-node cluster waits on a third Availability Zone, the same constraint the data plane already records.

Local mode dispatches in process. The event names on `GET /v1/runs/{runId}/events` stay the same.

## 3. Orchestrator

The orchestrator loads the execution plan and hands the worker the step, the goal, the pinned schemas, and the client-library signatures the step may import. It does not call the model itself except when the step type is `think` and the review profile colocates that call in the worker. The worker is the process that holds the sandbox.

On `step.completed` the orchestrator writes the checkpoint through the session service, evaluates the next step, and either publishes `step.ready` or closes the run. A `condition` is evaluated in the orchestrator from checkpointed output. A human gate parks the run in `waiting` until the workbench or the BFF records the owner’s decision as a session fact.

Replan replaces the remaining steps. It does not re-dispatch a completed tool step.

## 4. Sandbox

Each attempt is one OpenShell sandbox. The cluster catalog already places OpenShell on a later platform tag: CRDs and the controller first, the gateway HelmRelease second, both mirrored to ECR. Namespace `agents` is already created.

| Contract | Value |
| --- | --- |
| Creation | Run id, attempt id, product, pinned image, entry point, resource limits, policy digest, deadline |
| Network | Supervisor allows only the capability endpoints on the run: MCP, semantic gateway, LiteLLM, session service, NATS if the worker publishes, collector |
| Identity | Short-lived capability credential scoped to environment, product, sandbox, and permitted operations. No AWS key, no projected admin token |
| Persistence | Scratch in the sandbox. Durable output through the session service |
| Failure | Timeout reconciles against the run inventory before retry. Retry gets a new attempt id |

The worker image contains the orchestrated agent runtime and the generated clients. It does not contain domain databases, model weights, or registry write credentials.

Code mode is the narrative’s script path. The runtime loads the approved libraries and executes the script with scoped API access.

```javascript
const page = await bff.storefront.getProduct({ productId });
const stock = await domain.inventory.readMany({ skus: page.variantSkus });
return stock.filter(row => row.units === 0).map(row => row.sku);
```

The path is script, supported clients, BFF and domain APIs, filtered result. Intermediate rows stay in the container. The agent receives the returned list or an execution error. A client the run did not name fails to load.

Until the OpenShell tag is installed, a review worker runs as a restricted Deployment in `agents` with the same allow-list and the same absence of AWS credentials. That stand-in is a build convenience. The contract the control plane stores is the sandbox contract.

## 5. Product calls

Facts come from MCP. The worker calls `storefront-mcp` or `intake-mcp` on port 8080 in `apps`. The MCP server checks the run’s capability set, exchanges or forwards the delegated token, and calls the domain route. Cedar decides. The tool result is the envelope.

Knowledge comes from `semantic-gateway.knowledge.svc:8080`. The worker presents the run’s token. The gateway’s product and generation checks apply.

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

LiteLLM emits the usage audit the storage design already requires: model id, token counts, latency, throttle, client, product. Prompts and completions stay out of that log and out of Loki. The run id joins that line so an investigator can place the invocation on the step.

Budgets and rate limits are enforced at LiteLLM, synchronously. A budget alarm on the account is not the enforcement.

Local mode uses a deterministic agent selection so the assistant-turn fixture can run without LiteLLM. Cluster mode sets `LITELLM_URL`.

## 7. Run states

| State | Meaning |
| --- | --- |
| `accepted` | Identity and product scope passed. Plan not yet pinned |
| `planned` | Revision 1 stored |
| `running` | A step is leased |
| `cancelling` | Caller cancelled. The current attempt finishes or is abandoned |
| `waiting` | Human gate |
| `replanning` | `replan` in progress |
| `completed` | Output schema satisfied |
| `failed` | Fail closed. Checkpoint retained |
| `cancelled` | Caller cancelled |

A failed run does not publish a hub document. A completed run may still have produced no document. The assistant turn usually completes with a selection. A factory run completes with a proposal, a gate, or a write receipt.

## 8. Placement

![Namespace agents](visuals/namespace.svg)

| Workload | Namespace | Scale |
| --- | --- | --- |
| Control plane, registry, planner, session service, orchestrator | `agents` | One replica in the review profile |
| Workers | `agents` | KEDA on `RUN` lag |
| OpenShell gateway and controller | `openshell-system`, later tag | Platform |
| LiteLLM | `inference` | Existing gateway |
| Semantic gateway | `knowledge` | Existing |
| MCP, BFF, document service | `apps` | Existing |
| JetStream, ClickHouse | `data` | Existing |

Network policy already allows `agents` to `apps:8080`, `inference:4000`, `data:4222`, `observability:4317`, and `knowledge:8080`. Follow-ons for this design: session service to ClickHouse `8123`/`9000`, workers to the session service and the control plane inside `agents`, registry publisher to `agents/registry/` on the S3 gateway, and session artifacts to `agents/sessions/`. Default deny in `agents` stays.
