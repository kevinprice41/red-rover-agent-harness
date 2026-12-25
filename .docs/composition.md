# Composition

A run is built from the domain up. Each layer names only the layer beneath it. The planner’s output is one execution plan whose references are pinned versions.

![Composition stack](visuals/composition.svg)

## 1. Domain

The product’s domain services own the product records. A harness capability does not store a second copy of those records. The MCP server generated from the domain OpenAPI is the tool surface. The BFF remains the page-shaped read the experience uses. The same OpenAPI documents emit the Python libraries code mode imports. That path is [code-mode.md](code-mode.md).

| Context | Service | Records | MCP server |
| --- | --- | --- | --- |
| Product bounded context | The domain service for that context | The entities that service owns | The MCP server generated for that service |

Knowledge about those records — which requirement a specification specifies, which component an implementation implements — is the hub generation. The domain service does not serve that chain. The gateway does.

Local mode uses fixture envelopes for those records so a run can complete before MCP is on the cluster.

## 2. Tools and scripts

A tool makes one scoped call. A script composes registered calls into a repeatable calculation. Code mode is the runtime that executes those scripts.

| Kind | Name | Contract |
| --- | --- | --- |
| MCP tool | A tool from the product MCP catalog | Input schema from the MCP catalog. Result is the entity envelope or the problem JSON |
| Gateway tool | `get_context`, `coverage`, `get_validation`, `get_neighborhood`, `traverse`, `registry.query`, `registry.get`, `ontology.read` | Read-only. Generation pinned on the run. Registry tools call `query_registry` and `get_registry_entry`. `ontology.read` calls `get_ontology` |
| Document tool | `document.propose` | Hands a hub document to the product document service. The service validates and writes |
| Ontology tool | `ontology.propose` | Writes a new version of a product ontology object on the hub. The object version pins the versions it cites. Foundation ontology names stay immutable. See [ontology.md](ontology.md) |
| Workspace tool | `workspace.read`, `workspace.patch`, `workspace.diff` | One workspace call. Published as registry components. An agent may name them. A workflow that does not pin an agent with those tools does not receive them |
| Verify tool | `verify.run` | One named check against the run workspace. The outcome is deterministic |
| Experience tool | `experience.select` | Returns `{ component, version, entityId }` for the BFF. No props authored by the model |
| Caller-input tool | A tool with `collectsCallerInput`, such as `discovery.interview` | Records answers the caller already supplied. Empty answers stay empty until the agent asks and the caller replies |
| Web tool | `web.search`, `web.fetch` | Criteria search and one public-source fetch. Result is a normalized hit or excerpt with `kind: web` |
| Contract | A pinned OpenAPI 3.1 document | Domain, BFF, gateway, document service, or web research. Digest is the pin |
| Library | A generated client or a defined Python package | Signature catalog from the OpenAPI, or a reviewed package. Imports only the clients on its allow-list |
| Code mode | A `codeMode` registry item | APIs in scope, plus the skill used to generate scripts |
| Script | An approved Python script | Imports only the libraries named on the run. Source digest is pinned |

A script runs in the sandbox. Intermediate rows stay in the container. The agent receives the returned value or an execution error. A script that references a library the run did not name fails to load.

The planner pins a `codeMode` item. That item names the APIs in scope and the `generate-script` skill. Align also loads `ask-user`. The agent generates a script for this goal against those APIs. That source is a session artifact until a later publication. A published script is reuse of a generated script that passed evaluation. Both paths are [code-mode.md](code-mode.md).

Tool names are stable. Versions pin the schema. A plan that names a tool without a version is refused at pin time. The registry resolves the pinned tool version.

## 3. Agents

Each agent has one responsibility and an explicit set of permitted tools, scripts, and `codeMode` items.

| Agent | Job | Typical tools |
| --- | --- | --- |
| Product agent | Carry out one product job under the caller’s identity | Product MCP tools, `get_context` |
| Research agent | Cite sources for a discovery question | `get_context`, `document.propose` |
| Discovery agent | Research, interview, evaluate a codebase, and write requirements | `web.search`, `discovery.interview`, `code.evaluate`, `query_stage`, `ontology.read`, `ontology.propose`, `document.propose` |
| Design agent | Write flows and component contracts from requirements and the design system | `query_stage`, `get_document`, `registry.query`, `ontology.read`, `ontology.propose`, `document.propose` |
| Architecture agent | Write technical design from the stack, data models, and existing architecture | `query_stage`, `coverage`, `registry.query`, `ontology.read`, `ontology.propose`, `document.propose` |
| Factory agent | Run one published factory job against the pinned generation | Gateway tools, `document.propose` |
| Workspace agent | Optional. Read, edit, diff, and verify a run workspace | `workspace.read`, `workspace.patch`, `workspace.diff`, `verify.run` when that agent is published and pinned |

The catalog of factory roles in the narrative — research, analysis, coding, review, release — is a set of registry agents. This design does not give each role its own runtime. The shared contract is the run: identity, generation, allow-list, sandbox, audit.

An agent definition names:

- `id` and `version`
- `scope`: empty for a platform agent, or the namespace that may pin it
- permitted tools and scripts, by pinned id
- permitted `codeMode` items, by pinned id, when the agent generates scripts
- skills that enhance it
- `collections.read` and `collections.write`: the hub folders this agent may use
- `writes`, when the agent proposes documents into those write collections
- `match`: phrases the planner may use when a goal names no workflow
- model alias
- output schema

An agent may not call a tool outside that set. The worker enforces the plan allow-list. The MCP server enforces it again. An agent that generates a script may use only a `codeMode` item on its definition, and may import only the APIs that item names. The sandbox loader enforces that set again.

## 4. Step types

A workflow step is one of six types. The type is the component the harness uses to construct a workflow.

| Type | Does | Completes when |
| --- | --- | --- |
| `think` | Asks the model, with skill text and cited context, for a judgment or a selection | The output matches the step schema, or the step waits for caller input |
| `condition` | Evaluates a declared predicate on prior step output. A step that names `gate` waits for caller input first | The branch is chosen, or the run waits. No model call |
| `tool` | Invokes one pinned tool or script | The tool returns, or the error is recorded |
| `code` | Pins one `codeMode` item, generates a script, and runs it | The script returns the item’s output schema, or the error is recorded |
| `agent` | Hands a sub-goal to one pinned agent | The agent returns its output schema, or the step waits for caller input |
| `replan` | Asks the planner for a new plan revision | A new revision is stored, or the run fails closed |

`think`, `agent`, and `code` may call LiteLLM. `tool` may not. `condition` may not. `replan` may call the planner, which may call the gateway and the model. A `code` step names a `codeMode` item, loads `generate-script`, generates or revises a script against the APIs on that item, then runs that script in the sandbox. An `agent` whose definition names a `codeMode` item does the same. A run may name a `codeMode` item on its own; the planner builds a one-step `code` plan. A `tool` step that names a published script runs the pinned source and does not call the model.

An `agent` or `think` step decides whether the run still needs information from the caller. That decision uses the platform skill `ask-user`. The default path is the agent. A workflow may also declare a gate when that workflow itself must pause.

## 5. Caller input

Caller input is a harness capability. The agent asks when the goal cannot be finished from the pinned context, prior steps, and session memory. The wait is general. A workflow adds a gate only when that workflow itself must pause.

```mermaid
sequenceDiagram
  participant Agent
  participant Orchestrator
  participant Session
  participant Caller
  Agent->>Orchestrator: needsInput and questions
  Orchestrator->>Session: Checkpoint the step as waiting
  Orchestrator-->>Caller: status waiting
  Caller->>Orchestrator: POST /v1/runs/{runId}/input
  Orchestrator->>Session: Fact source caller-input
  Orchestrator->>Agent: Resume the same step with those answers
```

The step result that requests input looks like this:

```json
{
  "needsInput": true,
  "source": "agent",
  "stepId": "decide",
  "prompt": "This run needs information from the caller to continue.",
  "questions": [
    {"id": "answer", "prompt": "What information does this run still need?"}
  ]
}
```

The orchestrator parks the run in `waiting`. The waiting step stays open. The caller posts the answer. The control plane records a turn and a session fact with `source: caller-input`, then the orchestrator resumes from that step. After the answers exist, a prior step that recorded empty caller answers runs again so the recorded evidence matches the session.

A tool may declare `collectsCallerInput`. That flag tells the local agent path that the job can gather caller answers. The agent still decides whether those answers are required. The interview tool on a discovery workflow is one such collector. The wait itself is the agent’s `ask-user` decision.

A workflow extends the same wait when the workflow itself must pause:

```json
{
  "gates": [
    {
      "id": "confirm",
      "after": "decide",
      "prompt": "Confirm before presenting the selection.",
      "questions": [{"id": "answer", "prompt": "Confirm before presenting the selection."}]
    }
  ]
}
```

A `condition` step may also name `gate` and `prompt`. After that step, or after the named `after` step, the orchestrator parks the run with `source: workflow`. The caller uses the same input route. Gates stay optional. A workflow that omits them still carries `ask-user`.

## 6. Workflows

A workflow is a named, versioned plan for one job. Multiple workflows reuse the same agents, tools, and step types.

```text
{workflow}@{version}
  load     tool     {mcpTool}@{version}
  context  tool     get_context@1
  registry tool     registry.query@1
  decide   agent    {agent}@{version}
  present  tool     experience.select@1
```

A later workflow reuses the same agent by pinned reference. Reuse is a pinned reference, not a copy of the agent body.

A workflow document in the registry names:

- `id@version`
- input schema
- ordered steps, each with a type and a pinned capability
- skills that enhance the workflow
- optional `gates`, each with `id`, `after`, `prompt`, and `questions`, when the workflow itself must wait for caller input
- optional step `gate` and `prompt` on a `condition` step
- `scope`: empty for a platform workflow, or the namespace that may pin it
- `match`: phrases the planner may use when a goal names no workflow
- the factory `Workflow` hub id it implements, when the job is a published factory recipe
- output schema

The factory document `WF-ENHANCEMENT` stays in the hub. Its body lists skills and tools, and it `targets` a domain operation. The planner reads that document through the gateway when the goal is an enhancement. The executable object is still a harness workflow, pinned.

Publication of a workflow version is immutable. A change is a new version. A run that started on `@1` finishes on `@1`.

## 7. Skills

A skill is instructions attached to a tool, a workflow, or an agent. Two relations cover the narrative.

| Relation | Meaning | Example |
| --- | --- | --- |
| `enhances` | Attach instruction text to one capability | Cite the observation behind each finding |
| `references` | Import other skills in a declared order | Load a prerequisite skill before the skill that uses it |

Skill text is loaded into the model context for `think` and `agent` steps. It is not a tool, and it is not an edge in `loom`. A skill may cite a hub id the author must follow, such as `foundation:ADR-OWNERSHIP`. The citation is an instruction. The gateway read is what retrieves the rule.

`query-registry` is the skill that tells an agent to discover components, agents, skills, and solutions from the graph registry before it selects one. The skill text names `registry.query`. The tool calls the gateway. The hub ids on that result are citations. The harness registry still pins the executable version.

`generate-script` is the skill a `codeMode` item names. It tells the agent to write one Python script against the APIs on that item, import only those libraries, define `run(input)`, and return a value that matches the item’s output schema. Align loads `generate-script` whenever it pins the `codeMode` item.

`ask-user` is a platform skill. Align loads it on every workflow, agent, and `codeMode` item. A workflow does not have to name the skill.

```json
{
  "id": "ask-user",
  "version": "1",
  "kind": "skill",
  "name": "Ask the caller",
  "description": "Ask the caller for information the run still needs, then continue from those answers.",
  "text": "If the goal cannot be completed from the pinned context, prior steps, and session memory, ask the caller for the missing information. Return needsInput with the questions. Do not invent the missing facts. Ask only when the missing information is required to finish the job. After the caller answers, continue from those answers."
}
```

The skill text is loaded into the model context with the other skills on the plan. The agent returns `needsInput` only when the missing information is required to finish the job.

Skills are versioned. The registry aligns a workflow’s skill list, then the agents’ lists, then the `codeMode` items’ lists, then the tools’ lists, and concatenates `references` before `enhances` on the same object. A cycle in `references` refuses publication.

## 8. Registry

The harness registry is the executable working set a run may use, including the UI an agent can present. The graph registry is the published generation of components, agents, skills, and solutions. A run queries the graph registry, then pins harness versions.

| Operation | Result |
| --- | --- |
| List | Capabilities visible in the request namespace. `POST /v1/registry` |
| Search | Candidate capabilities by meaning, filtered to that namespace. `POST /v1/registry/search` |
| Dial | Close the request namespace into visible items, tools, skills, collections from those items, and knowledge queries. `POST /v1/registry/dial` |
| Align | Skills, dependencies, and permissions resolved into one closed set. Align accepts a workflow or an agent |
| Resolve by name | `{workflow}@{version}` and every referenced version pinned |
| Experience registry | Versioned component schemas and catalog ids the agent may select |

A capability is visible when its `scope` is empty or equals the run namespace. Search uses capability descriptions and `match` phrases. Align walks `references`, the tool allow-list, the `codeMode` items on each agent, and the APIs and skills on those items. Resolve by name is the path a dispatched run uses. A run does not search at step time.

Collections on a dial result come from the pinned agent or workflow. They name hub folders such as `requirements` and `product-design`. They are capability metadata. The caller does not send them on `scope`.

The experience registry stays the design-system registry. The harness registry stores the catalog ids and component versions an agent is allowed to name. It does not store Zod props or compiled React.

Publication writes a capability document to the registry store and records the digest. The review profile keeps those documents on the environment bucket under `agents/registry/`. Local mode reads the hub checkout’s `corpus/registry/` executable catalog.

## 9. Planning

The planner turns an authorized working set into one execution plan.

```json
{
  "planId": "pln_01",
  "revision": 1,
  "goal": "{goal}",
  "scope": {"namespace": "{namespace}", "generation": 42},
  "generation": 42,
  "projectionVersion": 42,
  "workflow": "{workflow}@{version}",
  "steps": [
    {"id": "load", "type": "tool", "capability": "{mcpTool}@{version}"},
    {"id": "context", "type": "tool", "capability": "get_context@1"},
    {"id": "registry", "type": "tool", "capability": "registry.query@1"},
    {"id": "decide", "type": "agent", "capability": "{agent}@{version}"},
    {"id": "present", "type": "tool", "capability": "experience.select@1"}
  ],
  "skills": ["ask-user@1", "cite-generation@1", "query-registry@1"],
  "gates": [],
  "codeMode": [],
  "contracts": [],
  "libraries": [],
  "scripts": [],
  "citations": [
    "doc:product:{namespace}:FLOW-01",
    "doc:foundation:2026.12:ADR-OWNERSHIP"
  ]
}
```

New plans pin the Hub executable package as `catalogDigest`. Workers use the catalog selected by that plan revision. See [catalog refresh and replay](operations/local.md#catalog-refresh-and-replay).

The plan carries the goal, the ordered steps, the pinned references, the generation, the `codeMode` pins, the contract and library pins, the optional workflow gates, and the hub ids the planner used. It does not carry document bodies. A worker that needs Markdown calls `get_document` at the pinned generation. A worker that runs a script loads library packages by digest.

The planner dials the request namespace first. When the caller names a workflow or `codeMode` item, the planner resolves that name inside the dialed set, aligns skills, and pins. When the caller names only a goal, the planner searches the dialed set, reads the gateway for coverage and findings, and produces the workflow for this goal. Search uses the goal text against capability descriptions and `match` phrases. A published workflow is a recipe the planner may start from. The produced plan is what the orchestrator executes. The constructed plan is stored as a revision with pinned ids. The orchestrator does not execute an unpinned search hit.

A tool whose registry document sets `planStep` is included as a step on the produced plan when the pinned agent or workflow names that tool. `planOrder` on that tool sets the step order. Publishing the tool does not add it to every plan. `product.review` stays on its own steps. An agent that names a `planStep` tool gets that step when the planner produces the plan.

The harness has no built-in discovery, design, or architecture stage. Those jobs are published workflows and agents. A goal that matches `factory.design` pins that workflow because the registry says so.

`replan` writes revision `n+1` on the same `planId`. Completed steps stay completed. The new revision may add steps. It may not rewrite a tool result already checkpointed.

## 10. Building new components

The harness is also the factory that extends the working set. A build run may propose:

| Proposal | Lands as | Gate |
| --- | --- | --- |
| New MCP tool | Domain compiler emit, then registry publication | Contract review |
| New contract | OpenAPI digest pinned as a `contract` object | Product compiler emit |
| New library | Generated client or defined Python package | Emit check, or review for a defined library |
| New codeMode item | APIs in scope and the `generate-script` skill | Align of contracts, libraries, and skills |
| New script | Script object with a library allow-list and source digest | Sandbox evaluation |
| New agent | Agent definition with a closed tool set | Evaluation fixtures |
| New workflow | Workflow version assembled from existing step types | Evaluation fixtures |
| New skill | Skill document | Publication review |
| New hub document | Document service write | Hub schema. Caller input when the writing agent asked for it |

A proposal is a session artifact until its gate passes. Publication is what makes the next run able to pin it. The projector is what makes a hub write visible as knowledge. The harness does not skip either step.
