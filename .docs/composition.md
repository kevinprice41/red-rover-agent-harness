# Composition

A run is built from the domain up. Each layer names only the layer beneath it. The planner’s output is one execution plan whose references are pinned versions. The narrative’s inventory review is the teaching example. Red Rover’s first product examples are storefront offer lookup and intake recovery.

![Composition stack](visuals/composition.svg)

## 1. Domain

Catalog, inventory, storefront, and intake services own the product records. A harness capability does not store a second copy of `OFF-01` or `drf_01`. The MCP server generated from the domain OpenAPI is the tool surface. The BFF remains the page-shaped read the experience uses.

| Context | Service | Example records | MCP server |
| --- | --- | --- | --- |
| `storefront` | `storefront` | Product `P-100`, variant `SKU-01`, offer `OFF-01` | `storefront-mcp` |
| `intake` | `intake` | Draft `drf_01`, application `app_01` | `intake-mcp` |

Knowledge about those records — which requirement a flow satisfies, which specification a symbol implements — is the hub generation. The domain service does not serve that chain. The gateway does.

Local mode uses fixture envelopes for those records so a run can complete before MCP is on the cluster.

## 2. Tools and scripts

A tool makes one scoped call. A script composes registered calls into a repeatable calculation.

| Kind | Name | Contract |
| --- | --- | --- |
| MCP tool | `offer.read`, `draft.read`, `variant.lookup` | Input schema from the MCP catalog. Result is the entity envelope or the problem JSON |
| Gateway tool | `get_context`, `coverage`, `get_validation`, `get_neighborhood` | Read-only. Generation pinned on the run |
| Document tool | `document.propose` | Hands a hub document to the product document service. The service validates and writes |
| Experience tool | `experience.select` | Returns `{ component, version, entityId }` for the BFF. No props authored by the model |
| Script | `compare_stock` | Approved library. Imports only the clients named on the run |

A script runs in the sandbox. Intermediate rows stay in the container. The agent receives the returned value or an execution error. A script that references a client the run did not name fails to load.

Tool names are stable. Versions pin the schema. A plan that says `offer.read` without a version is refused at pin time. The registry resolves `offer.read@1.2.0`.

## 3. Agents

Each agent has one responsibility and an explicit set of permitted tools and scripts.

| Agent | Job | Typical tools |
| --- | --- | --- |
| Catalog resolver | Identify the product, variant, or offer the caller named | `variant.lookup`, `offer.read`, `get_context` |
| Inventory analyst | Explain a stock or availability gap | `stock.read`, `compare_stock` |
| Recovery assistant | Say where the caller left off, under ownership rules | `draft.read`, `get_context` |
| Research agent | Cite sources for a discovery question | `get_context`, `document.propose` |

The catalog of factory roles in the narrative — research, analysis, coding, review, release — is a set of registry agents. This design does not give each role its own runtime. The shared contract is the run: identity, generation, allow-list, sandbox, audit.

An agent definition names:

- `id` and `version`
- permitted tools and scripts, by pinned id
- skills that enhance it
- model alias
- output schema
- human gates, if the job can propose a write that needs an owner

An agent may not call a tool outside that set. The orchestrator enforces the set. The MCP server enforces it again.

## 4. Step types

A workflow step is one of five types. The type is the component the harness uses to construct a workflow.

| Type | Does | Completes when |
| --- | --- | --- |
| `think` | Asks the model, with skill text and cited context, for a judgment or a selection | The output matches the step schema |
| `condition` | Evaluates a declared predicate on prior step output | The branch is chosen. No model call |
| `tool` | Invokes one pinned tool or script | The tool returns, or the error is recorded |
| `agent` | Hands a sub-goal to one pinned agent | The agent returns its output schema |
| `replan` | Asks the planner for a new plan revision | A new revision is stored, or the run fails closed |

`think` and `agent` may call LiteLLM. `tool` may not. `condition` may not. `replan` may call the planner, which may call the gateway and the model. A step that needs a person — schema acceptance, production promotion, an exceptional customer action — is a `condition` whose true branch waits on a human gate recorded on the session.

## 5. Workflows

A workflow is a named, versioned plan for one job. Multiple workflows reuse the same agents, tools, and step types.

```text
storefront.offer-review@1
  resolve  tool     variant.lookup@1.0.0
  read     tool     offer.read@1.2.0
  explain  agent    inventory.analyst@1.1.0

intake.recovery-review@1
  load     tool     draft.read@1.0.0
  context  tool     get_context@1
  decide   agent    recovery.assistant@1.0.0
  present  tool     experience.select@1
```

`storefront.offer-review` and a later `storefront.availability` workflow reuse the catalog resolver. Reuse is a pinned reference, not a copy of the agent body.

A workflow document in the registry names:

- `id@version`
- input schema
- ordered steps, each with a type and a pinned capability
- skills that enhance the workflow
- the factory `Workflow` hub id it implements, when the job is an SDLC stage
- output schema

The factory document `WF-ENHANCEMENT` stays in the hub. Its body lists skills and tools, and it `targets` a domain operation. The planner reads that document through the gateway when the goal is an enhancement. The executable object is still a harness workflow, pinned.

Publication of a workflow version is immutable. A change is a new version. A run that started on `@1` finishes on `@1`.

## 6. Skills

A skill is instructions attached to a tool, a workflow, or an agent. Two relations cover the narrative.

| Relation | Meaning | Example |
| --- | --- | --- |
| `enhances` | Attach instruction text to one capability | Cite the stock observation behind each finding |
| `references` | Import other skills in a declared order | Normalize units before assessing stock |

Skill text is loaded into the model context for `think` and `agent` steps. It is not a tool, and it is not an edge in `loom`. A skill may cite a hub id the author must follow, such as `foundation:ADR-OWNERSHIP`. The citation is an instruction. The gateway read is what retrieves the rule.

Skills are versioned. The registry aligns a workflow’s skill list, then the agents’ lists, then the tools’ lists, and concatenates `references` before `enhances` on the same object. A cycle in `references` refuses publication.

## 7. Registry

The registry is the working set a run may use, including the UI an agent can present.

| Operation | Result |
| --- | --- |
| Search | Candidate capabilities by meaning, filtered to the caller’s product scope |
| Align | Skills, dependencies, and permissions resolved into one closed set |
| Resolve by name | `intake.recovery-review@1` and every referenced version pinned |
| Experience registry | Versioned component schemas and catalog ids the agent may select |

Search uses capability descriptions. Align walks `references` and the tool allow-list. Resolve by name is the path a dispatched run uses. A run does not search at step time.

The experience registry stays the design-system registry. The harness registry stores the catalog ids and component versions an agent is allowed to name. It does not store Zod props or compiled React.

Publication writes a capability document to the registry store and records the digest. The review profile keeps those documents on the environment bucket under `agents/registry/`. Local mode reads [`registry/`](../registry/).

## 8. Planning

The planner turns an authorized working set into one execution plan.

```json
{
  "planId": "pln_01",
  "revision": 1,
  "goal": "Say where usr_17 left off on intake-recovery",
  "productId": "intake-recovery",
  "generation": 42,
  "projectionVersion": 42,
  "workflow": "intake.recovery-review@1",
  "steps": [
    {"id": "load", "type": "tool", "capability": "draft.read@1.0.0"},
    {"id": "context", "type": "tool", "capability": "get_context@1"},
    {"id": "decide", "type": "agent", "capability": "recovery.assistant@1.0.0"},
    {"id": "present", "type": "tool", "capability": "experience.select@1"}
  ],
  "skills": ["cite-generation@1", "owner-only-resume@1"],
  "citations": [
    "doc:product:intake-recovery:FLOW-03",
    "doc:foundation:2026.12:ADR-OWNERSHIP"
  ]
}
```

The plan carries the goal, the ordered steps, the pinned references, the generation, and the hub ids the planner used. It does not carry document bodies. A worker that needs Markdown calls `get_document` at the pinned generation.

When the caller names a workflow, the planner resolves that name, aligns skills, checks the allow-list against the caller, and pins. When the caller names only a goal, the planner searches, reads the gateway for coverage and findings, and constructs a plan from registered step types. The constructed plan is still stored as a revision with pinned ids. The orchestrator does not execute an unpinned search hit.

`replan` writes revision `n+1` on the same `planId`. Completed steps stay completed. The new revision may add steps. It may not rewrite a tool result already checkpointed.

## 9. Building new components

The harness is also the factory that extends the working set. A build run may propose:

| Proposal | Lands as | Gate |
| --- | --- | --- |
| New MCP tool | Domain compiler emit, then registry publication | Contract review |
| New script | Script object with a client allow-list | Sandbox evaluation |
| New agent | Agent definition with a closed tool set | Evaluation fixtures |
| New workflow | Workflow version assembled from existing step types | Evaluation fixtures |
| New skill | Skill document | Publication review |
| New hub document | Document service write | Hub schema and, when required, a human owner |

A proposal is a session artifact until its gate passes. Publication is what makes the next run able to pin it. The projector is what makes a hub write visible as knowledge. The harness does not skip either step.
