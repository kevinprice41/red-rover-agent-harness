# Glossary

| Term | Meaning |
| --- | --- |
| Agent | A registry object with one responsibility and a closed tool set |
| Align | Resolve a workflow’s or an agent’s skills, tools, scripts, `codeMode` items, libraries, and agents into one closed set of pinned versions |
| Dial | Close a request scope into the capabilities, tools, skills, collections, and knowledge queries that namespace may use |
| Scope | The request identity a run plans over: `namespace` and `generation`. The harness does not take `productId` |
| Namespace | The product identity on a run, such as `product-a`. Token scopes must include it. The semantic gateway still names this `productId` on its own API |
| Capability scope | The `scope` field on a registry item. Empty means platform. A namespace value means that item is visible only inside that namespace |
| Collection | A hub document folder such as `requirements` or `product-design`. Agents and workflows declare the collections they may read and write. The caller does not name them on the run |
| Capability | A tool, script, agent, workflow, skill, contract, library, or `codeMode` item the registry can publish |
| Checkpoint | The stored result of one step, written before the worker acks |
| Code mode | The script path. A `codeMode` registry item names the APIs in scope and the skill used to generate scripts. The agent generates a Python script. The sandbox runs it |
| Contract | A pinned OpenAPI 3.1 document the library generator reads |
| Control plane | The authenticated `/v1` entry. Cluster service `harness.agents.svc:8080` |
| Defined library | A reviewed Python package a script may import, with the clients generated from OpenAPI |
| Execution plan | The workflow the planner produced for one run: pinned steps, generation, and citations |
| Produced workflow | The plan revision the planner built for this goal. A published workflow may be the recipe. The orchestrator executes the produced plan |
| Plan step tool | A registry tool with `planStep`. The planner adds it to a produced plan only when the pinned agent or workflow names it. `planOrder` sets the step order |
| Factory workflow | A hub document such as `WF-ENHANCEMENT`. Context for the planner. Not dispatched |
| Generated script | Python source the agent wrote for this goal. A session artifact until publication |
| Generation | The published hub projection the run pins as `projectionVersion` |
| Ontology object | One versioned product concept, class, predicate, or shape. A version pins the versions it cites |
| Foundation ontology | The factory contract for the pinned release. Agents read it and do not write it |
| Foundation view | Factory release documents and installed capabilities |
| World view | Client, industry, policy, organization, user, role, and permission documents layered on a product |
| Product view | Product intention: features, objectives, journeys, interactions, requirements, flows, discovery, and evidence |
| Design view | How the product is realized: decisions, specifications, components, and services |
| Runtime view | Implementations, verifications, releases, and observations |
| Harness workflow | A registry object such as `{workflow}@{version}`. A recipe the planner may start from. The orchestrator executes the produced plan |
| Ask user | The platform skill `ask-user@1`. Align loads it on every workflow, agent, and `codeMode` item. The agent uses it to decide when the run still needs information from the caller |
| Needs input | The step result `{ needsInput: true, questions: [...] }`. The orchestrator parks the run in `waiting` |
| Waiting | Run status while the harness holds a step until the caller posts the missing information |
| Caller input | The answer a waiting run records as a session fact with `source: caller-input` before it continues |
| Workflow gate | An optional pause a workflow declares on `gates` or on a step. It uses the same wait and input route as `ask-user` |
| Library | A pinned Python package: a generated client from OpenAPI, or a defined library |
| Run | One job for one caller, one namespace, and one generation |
| Evaluation | A versioned definition `{id}@{version}` whose cases are scoped harness runs |
| Evaluation execution | One scored kickoff of an evaluation against one pin set |
| Pin set | The versions an evaluation records together: namespace, generation, registry digest, capability versions, model alias, and fixture digest |
| Selection | `{ component, version, entityId }`. The BFF loads props |
| Session fact | A statement a run recorded. True of the session only, until a hub write publishes |
| Generate script | The skill a `codeMode` item names. It tells the agent how to write the Python script |
| Skill | Instruction text attached to a tool, agent, workflow, or `codeMode` item. Not a Loom edge |
