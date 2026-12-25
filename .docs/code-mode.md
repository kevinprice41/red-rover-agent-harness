# Code mode

Code mode is how an agent composes application interfaces. A `codeMode` registry item names the APIs in scope and the skill the agent loads to generate a script. Those APIs resolve to pinned OpenAPI contracts and the Python libraries generated from those contracts. The agent generates a Python script for this goal. That script imports only the libraries named on the `codeMode` item. The sandbox executes the script. Intermediate rows stay in the container. The agent receives the returned value or an execution error.

This page is the hosted design of the narrative’s script path. Composition still names tools and scripts. Runtime still owns the sandbox. This page settles the `codeMode` registry item, the contracts, the libraries, agent script generation, and the checks a script must pass before it runs.

```mermaid
flowchart LR
  openapi["OpenAPI 3.1"] --> gen["Library generator"]
  gen --> lib["Python client library"]
  lib --> item["codeMode registry item"]
  skill["generate-script skill"] --> item
  item --> planner["Planner pins the item"]
  planner --> agent["Agent"]
  agent --> script["Generated Python script"]
  script --> sandbox["Sandbox"]
  sandbox --> apis["BFF and domain APIs"]
  sandbox --> result["Filtered result"]
```

## 1. What code mode is

A tool makes one scoped call. Code mode is the agent writing a script that composes those calls. The narrative’s inventory review is the teaching example: read the page, read the related stock, return the ids that match a predicate.

The primary path is agent generation. The planner pins a `codeMode` item. The orchestrator hands the worker the goal, that item, the OpenAPI schemas, the client-library signatures, and the `generate-script` skill. The agent generates or revises a Python script against those signatures. The sandbox runs it. The checkpoint stores the `codeMode` pin, the source digest, and the result.

| Path | Who writes the Python | Lifetime | How a plan names it |
| --- | --- | --- | --- |
| Generated script | The agent, for this goal, against the APIs on a `codeMode` item | Session artifact on this run | `code` step, an `agent` step whose agent names that item, or a run that names the item on its own |
| Published script | A later factory gate, from a generated script that proved reusable | Registry version. Immutable after publication | `tool` step, capability `{script}@{version}` |

A published script is reuse. The agent still generates scripts when the goal needs a composition the registry does not already pin. Both paths execute in the same sandbox, with the same import allow-list, the same delegated caller, and the same output schema check. Publication is what lets a later run pin a generated script. Until that gate, the source is a session artifact.

## 2. Application interfaces

A script talks to application interfaces. It does not open a socket, assemble a URL, or attach a bearer token.

| Interface | Contract | Python library | What a call returns |
| --- | --- | --- | --- |
| Domain service | Domain OpenAPI 3.1 for one bounded context | `domain.<context>` | The entity envelope or the problem JSON |
| Product BFF | BFF OpenAPI 3.1 for page-shaped reads | `bff.<product>` | The page document the experience already uses |
| Semantic gateway | Gateway OpenAPI for the reads in [knowledge.md](knowledge.md) | `knowledge` | The same envelopes the gateway tools return |
| Document service | Document-hub OpenAPI | `documents` | The write receipt. The hub schema still validates |
| Web research | Web OpenAPI for criteria search and fetch | `web` | Normalized hits or one fetched excerpt. The Exa key stays in the worker |

MCP remains the one-call tool surface. A `tool` step that names `inventory.read@1.0.0` still goes through MCP. A script that needs several reads, a join, or a filter uses the generated libraries. Cedar still decides on the domain route. The library presents the delegated caller. The script never sees the token.

The BFF library is the page-shaped read. The domain library is the record. A script may compose both, matching the narrative path: BFF page, domain rows, filtered result.

The web library is criteria search and fetch. A script may run several searches, drop weak hits, fetch the pages worth citing, and return `{ sources }`. Fetch goes through the pinned web client. The script still does not open a socket or set a provider URL.

Local mode uses fixture libraries with the same signatures. A fixture library returns the envelopes the seed tools already use, so a script can run before MCP and the domain OpenAPI are on the cluster.

## 3. OpenAPI to Python libraries

The library generator is deterministic. It reads a pinned OpenAPI 3.1 document and writes a Python package, a signature catalog, and examples. A model does not write the library.

```text
openapi.yaml  +  library profile
        │
        ▼
redrover-contracts emit-library
        │
        ├── python/domain/inventory/
        ├── signatures.json
        ├── examples.json
        └── digest
```

| Input | Rule |
| --- | --- |
| OpenAPI document | Version 3.1. Every operation has an `operationId`. Request and response schemas are present |
| Library profile | Names the Python package, the module path, and the envelope type. Domain profiles emit `domain.<context>`. BFF profiles emit `bff.<product>` |
| Auth binding | The generated client takes no token argument. The runtime injects the delegated caller |
| Base URL | Bound at sandbox start from cluster DNS. The script cannot set it |

`operationId` becomes the method name. `inventory.readMany` becomes `domain.inventory.read_many`. Parameters become keyword arguments. Response schemas become typed envelopes. An operation with no `operationId`, an unresolved `$ref`, or a security scheme the runtime cannot bind fails the emit.

The signature catalog is what the orchestrator hands the worker:

```json
{
  "library": "domain.inventory@1.2.0",
  "openapiDigest": "sha256:…",
  "methods": [
    {
      "name": "read_many",
      "operationId": "inventory.readMany",
      "parameters": {"skus": "string[]"},
      "returns": "InventoryRow[]"
    }
  ]
}
```

The worker image, or the sandbox mount, contains the library versions the run pinned. A library the run did not name fails to load.

Defined libraries sit beside the generated clients. A defined library is a reviewed Python package the registry can pin: envelope helpers, unit conversion, a product-specific calculation that several scripts share. A defined library may import generated clients named on its allow-list. It may not import `httpx`, `boto3`, `socket`, or the harness control plane. Publication of a defined library is a registry version, the same as a generated client.

| Kind | Written by | Example |
| --- | --- | --- |
| Generated client | Library generator, from OpenAPI | `domain.inventory@1.2.0` |
| Defined library | Author, reviewed, then published | `product.inventory_units@1.0.0` |
| Runtime library | Harness image | `redrover.script` result helpers, clock, JSON |

The script generator is instructed to call these libraries. A generated script that issues HTTP itself fails the import check.

## 4. Generating scripts

The agent is the script generator. A factory build uses the same generator when the goal is a reusable calculation.

| Caller | When | Output |
| --- | --- | --- |
| Agent | An `agent` step whose agent names a `codeMode` item | A session artifact: source, APIs used, output schema |
| Factory build | A build run whose goal is a new published script | The same artifact, then sandbox evaluation, then a publication proposal |

The model receives:

- the goal and the step input
- the pinned `codeMode` item
- the signature catalogs and examples for the APIs on that item
- the defined libraries those APIs allow
- the `generate-script` skill named on that item, the platform skill `ask-user`, plus the agent’s other skills
- the output schema on the `codeMode` item

The model returns Python source. The runtime does not execute a completion that is not a script. The checker then walks the AST.

| Check | Passes when |
| --- | --- |
| Language | Python 3.12, matching the harness |
| Imports | Only modules on the run’s allow-list: pinned clients, defined libraries, `redrover.script`, and the stdlib subset `json`, `math`, `datetime`, `collections`, `itertools`, `functools`, `typing` |
| Names | No `eval`, `exec`, `open`, `compile`, `__import__`, `getattr` on modules, or `os` |
| Clients | Every attribute chain that names a library is on the allow-list. `domain.inventory.read_many` is allowed when that library is pinned. `domain.catalog` fails when it is not |
| Network | No URL, no host, no token literal |
| Output | The script defines `run(input)` or ends in a `return`. The value matches the step output schema |

A published script is checked at publication and again at load. A generated script is checked after the model returns and before the sandbox starts. A failed check is an execution error on the step. The run may `replan`. It does not fall back to unconstrained code.

Illustrative generated script, using the seed product’s inventory interface:

```python
from redrover.script import ScriptInput

def run(input: ScriptInput):
    page = bff.product.get_page(product_id=input.product_id)
    rows = domain.inventory.read_many(item_ids=page.item_ids)
    return [row.item_id for row in rows if row.units == 0]
```

This design hosts the narrative’s script path in Python so the generated libraries, the defined libraries, and the harness share one language.

Illustrative generated script for criteria web research:

```python
def run(input: ScriptInput):
    hits = web.search(
        query=input.goal,
        include_domains=input.include_domains,
        start_date=input.start_date,
        max_results=8,
    )
    sources = []
    for hit in hits:
        if not hit.url:
            continue
        page = web.fetch(url=hit.url)
        sources.append({"title": page.title, "url": page.url, "excerpt": page.excerpt, "kind": "web"})
    return {"sources": sources}
```

A revision is a new generation against the same pins. The previous source stays on the session. The checkpoint names the digest of the source that ran.

## 5. Registry objects

The capability registry already publishes tools, scripts, agents, workflows, and skills. Code mode adds the item that scopes generation, plus the contracts and libraries that item names.

| Kind | Holds | Publication |
| --- | --- | --- |
| `codeMode` | APIs in scope, the skill used to generate scripts, input schema, output schema | After the named contracts, libraries, and skills resolve |
| `contract` | OpenAPI document digest, capability `scope`, interface (`domain`, `bff`, `gateway`, `documents`) | After the product compiler emits the OpenAPI |
| `library` | Generated or defined Python package digest, signature catalog, import name, client allow-list | After emit or after review of a defined library |
| `script` | Source digest, input schema, output schema, library allow-list, language `python` | After sandbox evaluation |
| `skill` | Instruction text. `generate-script` is the skill a `codeMode` item names | Publication review |

A `codeMode` document names the working set for one generation job:

```json
{
  "id": "product.inventory-compose",
  "version": "1.0.0",
  "kind": "codeMode",
  "name": "Compose inventory",
  "description": "Generate a script over the product page and inventory APIs.",
  "scope": "product-b",
  "apis": [
    {
      "library": "bff.product@1.0.0",
      "contract": "bff.product.openapi@1.0.0"
    },
    {
      "library": "domain.inventory@1.2.0",
      "contract": "domain.inventory.openapi@1.2.0"
    }
  ],
  "skills": ["generate-script@1"],
  "inputSchema": {"namespace": "string"},
  "outputSchema": {"itemIds": "string[]"}
}
```

The generated BFF client still takes `product_id`. The runtime fills that argument from the run namespace.

`research.web-compose` is the matching item for public-source research. It names `web@1.0.0` and `web.openapi@1.0.0`.

`apis` is the closed set of application interfaces the generated script may call. Each entry pins the Python library and the OpenAPI contract that library was generated from. Align refuses a `codeMode` item whose library, contract, or skill is missing a version, or whose library digest does not match that contract.

`generate-script` is the skill that tells the agent how to write the script. Its text names the pinned signatures, requires imports from those libraries only, requires `run(input)`, and requires a return value that matches the output schema. The skill `enhances` the `codeMode` item. An agent that uses the item loads that skill with its other skills. Align also loads `ask-user` on the `codeMode` item. If generation still needs information from the caller, the agent asks through that skill and the run waits on the same input route.

```json
{
  "id": "generate-script",
  "version": "1",
  "kind": "skill",
  "name": "Generate script",
  "description": "Write a Python script against the APIs named on the pinned codeMode item.",
  "enhances": ["product.inventory-compose"],
  "text": "Generate one Python script for this goal. Import only the libraries on the pinned codeMode item. Call the methods in those signature catalogs. Define run(input) and return a value that matches the output schema. Do not open a socket, set a URL, or read a token."
}
```

A script document names:

```json
{
  "id": "compare_inventory",
  "version": "1.1.0",
  "kind": "script",
  "language": "python",
  "description": "Return item ids whose units are zero.",
  "scope": "product-b",
  "libraries": ["bff.product@1.0.0", "domain.inventory@1.2.0"],
  "inputSchema": {"namespace": "string", "itemIds": "string[]"},
  "outputSchema": {"itemIds": "string[]"},
  "sourceDigest": "sha256:…"
}
```

Source bytes live on `agents/registry/scripts/{id}@{version}.py`. The registry row stores the digest. Align walks `libraries` the same way it walks an agent’s tool list. A plan that names a script without pinning every library it imports is refused.

The hub `Script` document remains the design. `harnessId` joins `SCR-02` to `compare_inventory`. The hub contract text stays prose. The executable source stays in the harness registry.

An agent that generates scripts names the `codeMode` items it may use, by pinned id. The APIs on that item are the import allow-list. Those APIs must be a subset of the run’s permitted set. An agent may not import a library the item did not name. The orchestrator enforces the set. The sandbox loader enforces it again. An agent with no `codeMode` item stays on the one-call tool path.

```json
{
  "id": "product.analyst",
  "version": "1.2.0",
  "kind": "agent",
  "tools": ["inventory.read@1.0.0", "registry.query@1"],
  "codeMode": ["product.inventory-compose@1.0.0"],
  "skills": ["cite-generation@1", "query-registry@1"],
  "modelAlias": "decision",
  "outputSchema": {"itemIds": "string[]"}
}
```

## 6. Execution

```mermaid
sequenceDiagram
  participant Orchestrator
  participant Worker
  participant Model
  participant Sandbox
  participant API
  Orchestrator->>Worker: Step, codeMode pin, signatures, generate-script
  alt Agent generates a script
    Worker->>Model: Goal, codeMode item, signatures, skills
    Model-->>Worker: Python source
    Worker->>Worker: AST check
  else Published script
    Worker->>Sandbox: Load source by digest
  end
  Worker->>Sandbox: Import allow-list, delegated caller
  Sandbox->>API: Library calls
  API-->>Sandbox: Envelopes
  Sandbox-->>Worker: Return value or error
  Worker->>Orchestrator: Checkpoint digest and result
```

The sandbox contract in [runtime.md](runtime.md) still holds. Code mode adds these bindings:

| Binding | Value |
| --- | --- |
| Entry | `run(input)` with the step input and the run’s namespace and generation |
| Imports | The pinned library packages, mounted read-only |
| Identity | Delegated caller injected into each client. No token in the script environment as a readable string the script can print |
| Network | Supervisor allows the BFF, domain, gateway, document, and web-research endpoints those libraries need. MCP stays on the tool path |
| Limits | CPU, memory, wall clock, and response bytes. A library call that exceeds the byte cap becomes an artifact key |
| Result | JSON matching the output schema. Intermediate envelopes stay in the sandbox |

Each library call is a `harness.script` child span and a `tool.call` audit line when the resource is an entity id or a hub id. The envelope body stays out of the audit row.

Until the OpenShell tag is installed, the review worker runs the same checker and the same libraries in process, with fixture or cluster APIs, and with no AWS identity. That stand-in is a build convenience. The contract the control plane stores is the sandbox contract.

A client the run did not name fails to load. A domain `403` or `409` is the problem JSON. The script may return that problem. The agent receives it. Cedar remains the permit.

## 7. Planning

The planner pins the `codeMode` item with the rest of the working set. Align walks that item to its APIs, contracts, libraries, `generate-script`, and `ask-user`.

| Plan field | Meaning |
| --- | --- |
| `codeMode` | Pinned `codeMode` items the run may use |
| `contracts` | OpenAPI pins named by those items and by published scripts |
| `libraries` | Python library pins named by those items and by published scripts |
| `scripts` | Published scripts on the plan |
| `skills` | Includes `ask-user`, and `generate-script` when a `codeMode` item is pinned |

The planner dials the request namespace first. When the caller names a workflow, align collects the `codeMode` items named on each agent, then the APIs and skills on those items. When the caller names only a goal, the planner searches `codeMode` items visible in that namespace, then pins. Search hits are not executed. A goal that needs a join, a filter, or a page-plus-record composition becomes an `agent` step whose agent names a matching `codeMode` item.

The generated script must satisfy the output schema on the `codeMode` item. Experience selection stays `{ component, version, entityId }`. A script may compute which entity id to select. It does not author props.

`replan` may add an agent step that names a `codeMode` item. It may not rewrite a script result already checkpointed.

## 8. Factory path

The harness is also the factory that extends the working set. Code mode adds two proposals to the table in [composition.md](composition.md):

| Proposal | Lands as | Gate |
| --- | --- | --- |
| New contract | `contract` object with OpenAPI digest | Product compiler emit |
| New library | `library` object with signature catalog | Emit check, or review for a defined library |
| New codeMode item | `codeMode` object with APIs in scope and `generate-script` | Align of contracts, libraries, and skills |
| New script | `script` object with library allow-list and source digest | Sandbox evaluation against fixtures |

A build run may take a product OpenAPI, emit the library, generate a candidate script for a named calculation, evaluate it, and propose publication. The proposal is a session artifact until the gate passes. The hub write of `SCR-*` is a `document.propose` after the harness publication, or a human authoring step. The projector publishes the next generation. The harness does not skip those steps.

Evaluation fixtures pin the OpenAPI digest, the library versions, the input, and the expected output. A script that calls a library the fixture did not name fails the Job.

## 9. Control plane

Callers still start runs through `POST /v1/runs`. Code mode does not add a public script-eval route. A person or a factory job that wants a candidate script starts a run whose workflow is the build workflow.

Registry reads already return capabilities. After this design they also return `codeMode`, `contract`, and `library` kinds. A `codeMode` read includes the APIs in scope and the skills used to generate scripts. Source of a published script is a registry read of that version. Source of a generated script is a session artifact for this caller.

| Read | Result |
| --- | --- |
| `POST /v1/registry` with `scope` and `kind: "codeMode"` | Code-mode items visible to the request namespace, with APIs and skills |
| `POST /v1/registry` with `scope` and `kind: "contract"` | OpenAPI pins visible to the request namespace |
| `POST /v1/registry` with `scope` and `kind: "library"` | Library pins and signature catalogs |
| `GET /v1/registry/{id}?version=` | One `codeMode` item, contract, library, skill, or script, including digests |
| `GET /v1/runs/{runId}` | Checkpoints include the `codeMode` pin, script digest, APIs used, and the returned value or error |

`GET /v1/status` adds the library generator version and the set of pinned contract digests the seed registry holds.

## 10. What this design refuses

| Request | Response |
| --- | --- |
| Generate a script with no pinned `codeMode` item | Rejected |
| Generate a script against an API the `codeMode` item did not name | Load fails |
| Run a script that imports a library the run did not pin | Load fails |
| Generate a library from OpenAPI that has no `operationId` | Emit fails |
| Let a script set a base URL or read a bearer token | Refused at check and at sandbox bind |
| Execute JavaScript, shell, or a notebook as code mode | Refused. Code mode is Python against the pinned libraries |
| Publish a generated script without sandbox evaluation | Rejected |
| Treat a generated script as a registry capability on the next run | Rejected until publication |
| Call Bedrock, ClickHouse, or the Kubernetes API from a script | Network and identity refuse |
| Return product props from a script to the BFF | The BFF still loads the entity from the selection |

## 11. Implementation order

This page is the review design. Implementation follows the same slices the harness already uses: local seed first, cluster later, OpenShell on the later platform tag.

| Order | Work | Done when |
| --- | --- | --- |
| 1 | Seed `contract`, `library`, `generate-script`, and `product.inventory-compose` | Registry lists the `codeMode` item, its APIs, and the skill. Signature catalog matches the fixture methods |
| 2 | Deterministic library generator and fixture libraries with the same signatures | Emit from the seed OpenAPI reproduces the fixture digest |
| 3 | AST checker, `run(input)` loader, and published-script execution | `compare_inventory@1.1.0` runs as Python and returns the filtered ids. A script that imports `httpx` fails |
| 4 | Agent script generation from a pinned `codeMode` item | A goal that needs a join loads `generate-script`, generates a script against the named APIs, executes it, and checkpoints the digest. Local mode may use a deterministic script fixture when LiteLLM is unset |
| 5 | Build workflow, evaluation fixtures, publication proposal | A candidate script stays a session artifact until the Job succeeds |
| 6 | Cluster libraries call BFF and domain OpenAPI with the delegated caller | Cedar `403` is the problem JSON. The script cannot reach Bedrock |
| 7 | OpenShell tag | The same allow-list holds inside the sandbox. Direct sockets fail |

The review profile can complete orders 1 through 5 on the restricted worker. Orders 6 and 7 wait on product OpenAPI on the cluster and on the OpenShell tag.

## 12. Decisions for this review

| Decision | Proposal |
| --- | --- |
| Language | Python 3.12 for libraries and scripts |
| Contract source | OpenAPI 3.1 from the product compiler, pinned by digest |
| Library shape | Application modules (`domain.inventory.read_many`), generated from `operationId` |
| Defined libraries | Reviewed Python packages on the same allow-list as generated clients |
| MCP | One-call `tool` steps. Scripts use generated HTTP libraries under the delegated caller |
| Registry item | A `codeMode` object names the APIs in scope and the `generate-script` skill |
| Agent generation | The agent generates the script for this goal against the APIs and skill on that item |
| Step types | A `code` step names a `codeMode` item. An `agent` may also generate. A run may name the item on its own. A published script is reuse on a `tool` step |
| Publication | Generated source is a session artifact until sandbox evaluation and registry publication |
