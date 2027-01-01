# Factory document delivery verification

## Requirements overview

A factory run can reach `completed` after Hub refuses every proposal. Discovery on Product A did that: the generic writer used `documentation/product/` where Hub accepts `documentation/products/`, and it wrote one draft for every permitted collection. Design’s authored writer already used the plural path. An operator could then start the next workflow against drafts that never landed, or against a later version of the same id.

Pull request 1 records that miss and proposes a delivery contract. This design takes that requirement onto current `main` after [`001`](../001/design.md):

1. Generic factory writes use the authored writer’s product paths and run-owned ids.
2. A generic run without `input.documentTypes` previews drafts and sends no Hub write.
3. A generic run that intends to write names distinct types from the agent write contract. Resume cannot change that selection.
4. Hub acceptance is a versioned receipt for the exact expected batch. `completed` stays the execution status.
5. Publication is a later Graph `get_document` read of those receipt versions. The read never repeats a write.
6. A consumer may declare `requiresDelivery` and plan only after that upstream batch verifies at the consumer’s generation.
7. `001` JWT verification, RBAC access, and label checks still decide who may run, write, and read.

The outcome is that a downstream run can rely on the exact document versions it needs. Hub still owns write eligibility. Graph still owns published generations.

Review decisions this design takes from the pull request:

| Question | Decision |
| --- | --- |
| Should generic runs default to preview? | Yes. Correcting the path alone would turn Discovery’s 17 permitted collections into 17 real writes. |
| Which workflows require a verified handoff? | None automatically. The consumer declares `requiresDelivery`. Factory Design and Architecture keep their current start contract. Evaluations keep wait and resume. |

## Current state

Baseline is `main` at `8a02d17`, after claim filtering. Implementation pages under [`.docs/implementation/`](../../implementation/README.md) describe that tree.

[`propose_documents`](../../../src/redrover_harness/factory_docs.py) writes one draft per agent write specification. Local ids increment from prior ids and Hub product listing. The key is `documentation/{corpus}/{namespace}/{collection}/{local}.md`. For a product run, `corpus` is `product`, so Discovery writes `documentation/product/product-a/requirements/REQ-02.md`.

[`propose_authored_documents`](../../../src/redrover_harness/factory_docs.py) already uses `documentation/products/{namespace}/{collection}/{local}.md` and `{prefix}-{uuid5}` ids. Factory Design `@2` is the authored path. Discovery `@1`, Design `@1`, and Architecture `@1` use the generic writer.

Hub [`PUT /v1/documents`](/Users/kevinprice41/Development/RedRover/red-rover-hub/app/src/server/service.ts) accepts a key only when `parseKey` returns a product address. `documentation/product/...` fails that check with HTTP 403. After Hub `001`, the same write also requires `write` on the document labels.

[`Tools._propose`](../../../src/redrover_harness/tools.py) returns `accepted: true` and the Hub JSON receipt on success. A missing hub URL returns `accepted: false`. HTTP errors currently raise. The generic writer catches that and records `accepted: false` with no `versionId`. The authored writer copies `receipt.versionId` when present.

[`Orchestrator._output`](../../../src/redrover_harness/orchestrator.py) marks the run `completed` when the last step finishes. Delivery is not a separate field. The Discovery wait case scores pause, resume, tool choice, generation pin, and `noLoomWrite`. It does not score Hub acceptance.

[`Knowledge._tool`](../../../src/redrover_harness/knowledge.py) raises `RuntimeError` on any gateway HTTP error. Fixture `get_document` returns markdown and collection. It does not return a Graph `record.anchor`.

After `001`, start, plan, Hub puts, and gateway reads forward the caller token. Plan write collections keep only names the caller may use. The worker still proposes from the agent write list.

On current `main`, a Product A Discovery run with Hub disconnected behaves as follows:

| Call | Result |
| --- | --- |
| `factory.discovery@1` after interview | `completed`. `written` has 17 collections. Keys use `documentation/product/product-a/...` |
| `factory.design@1` | `completed`. Writes `product-design` and `components` on the singular path |
| `factory.design@2` with a model | `completed`. Authored key uses `documentation/products/product-a/...` |
| `factory.architecture@1` | `completed`. Writes five architecture collections on the singular path |
| Hub put of `documentation/product/product-a/requirements/REQ-02.md` | HTTP 403 |
| `GET /v1/runs/{id}/delivery` | Route absent |

Pull request 1 is open against `24d165a`. GitHub reports it conflicting. Current `main` already replaced the design-era `.docs` pages, deployed the process split, and implemented `001`. The pull request’s extra page `.docs/operations/document-delivery.md` sits outside the sequence history. This enhancement records the requirement in `.docs/tech-design/002/` and leaves current-state pages for the implementation close-out.

```mermaid
flowchart TB
  Discovery["factory.discovery decide"]
  Generic["propose_documents"]
  Key["documentation/product/product-a/requirements/REQ-02.md"]
  Hub["Hub PUT /v1/documents"]
  Refuse["HTTP 403"]
  Done["run status completed"]
  Next["Design or Architecture starts"]

  Discovery --> Generic --> Key --> Hub --> Refuse
  Refuse --> Done --> Next
```

## Target delivery contract

Execution status and delivery status stay separate. A finished workflow is still `completed`. Delivery says whether the declared batch was previewed, refused, accepted, or published.

```mermaid
flowchart TB
  Start["POST /v1/runs"]
  Types{"generic writer and documentTypes?"}
  Preview["preview rows, no Hub write"]
  Select["select write specs for those types"]
  Author["propose_authored_documents"]
  Receipt["Hub receipt id, key, versionId"]
  WriteStatus["output.delivery at write time"]
  Read["GET /v1/runs/{id}/delivery?generation="]
  Graph["Graph get_document"]
  Match{"id, key, versionId, generation"}
  Verified["verified"]
  Hold["pending, rejected, mismatch, unverified"]

  Start --> Types
  Types -->|no| Preview --> WriteStatus
  Types -->|yes| Select --> Author --> Receipt --> WriteStatus
  WriteStatus --> Read --> Graph --> Match
  Match -->|all targets match| Verified
  Match -->|otherwise| Hold
```

```mermaid
sequenceDiagram
  participant Caller
  participant Control as harness control
  participant Worker
  participant Hub as document-hub
  participant Graph as semantic-gateway

  Caller->>Control: POST /v1/runs documentTypes Requirement
  Control->>Control: verify JWT, load RBAC, plan
  Control->>Worker: decide
  Worker->>Hub: PUT documentation/products/product-a/requirements/REQ-uuid.md
  Hub-->>Worker: key, versionId, document.id
  Worker-->>Control: expectedWrites and written
  Control-->>Caller: completed, delivery pending
  Caller->>Control: GET /v1/runs/{id}/delivery?generation=43
  Control->>Graph: get_document hubId generation 43
  Graph-->>Control: record.anchor key and versionId
  Control-->>Caller: verified or pending
```

```mermaid
sequenceDiagram
  participant Caller
  participant Control as harness control
  participant Source as source run
  participant Graph as semantic-gateway

  Caller->>Control: POST /v1/runs requiresDelivery run_01 generation 43
  Control->>Source: same caller and namespace
  Control->>Graph: get_document for each source receipt
  alt source batch verified at 43
    Control->>Control: plan and dispatch
  else unresolved
    Control-->>Caller: 400 delivery is not verified
  end
```

### Type selection

`input.documentTypes` is a non-empty list of distinct type names from the pinned agent `writes` list. The caller supplies no storage key, prefix, or collection. Unknown types, repeats, a non-list, or an empty list fail the step before any Hub request.

| Agent | Type | Collection | Prefix |
| --- | --- | --- | --- |
| `factory.discovery@1.0.0` | `Requirement` | `requirements` | `REQ` |
| `factory.discovery@1.0.0` | `SourceEvidence` | `evidence` | `SRC` |
| `factory.design@1.0.0` | `DesignFlow` | `product-design` | `FLOW` |
| `factory.design@2.0.0` | `DesignFlow` | `product-design` | `FLOW` |
| `factory.architecture@1.0.0` | `Decision` | `architecture` | `ADR` |
| `factory.architecture@1.0.0` | `Specification` | `specifications` | `SPEC` |

A selected collection must also be on the plan write list after `001` access filtering. A caller who cannot write `requirements` cannot deliver a Requirement even if the agent contract names that type.

Generic runs with no `documentTypes` still build one preview row per write specification. Those rows carry `preview: true`. `expectedWrites` is empty. `output.delivery.status` is `not_requested`. Existing tests that inspect `written` collections still see the same collection set.

Authored Design without `documentTypes` keeps writing the model batch. If `documentTypes` is present, the authored batch must match those types before the first write.

Resume may add answers. It may not add or change `documentTypes`.

### Keys and ids

Both writers assign ids with the authored rule:

```text
{prefix}-{uuid5(NAMESPACE_URL, "{namespace}/{run_id}/{created_at}/{index}")}
```

Keys are `documentation/products/{namespace}/{collection}/{localId}.md`. Hub ids are `doc:product:{namespace}:{localId}`. Sequential `REQ-02` ids and Hub product listing for next-id leave the generic path.

### Write-time delivery

The deciding step stores `expectedWrites` and `written`. Each written row that Hub accepts keeps `accepted: true`, `id`, `key`, and `versionId` from a receipt whose document id and key match the prepared target. A 4xx other than 408 is `accepted: false`. A timeout, transport error, or unusable receipt is `accepted: null`. The writer does not retry.

| Status | Meaning |
| --- | --- |
| `not_requested` | Generic preview. Start a run with `documentTypes` if drafts are needed. |
| `rejected` | At least one write was refused. Inspect the step. Reconcile any accepted rows before a later run. |
| `unverified` | Evidence is missing or unusable, including a timeout. |
| `mismatch` | The written set, id, or key differs from `expectedWrites`. |
| `pending` | Every expected target has a matching versioned receipt. Publication is still unread. |

`output.delivery` is that write-time snapshot. Only the later Graph read can return `verified`.

### Publication read

`GET /v1/runs/{run_id}/delivery?generation=` requires a generation later than the run pin. The caller must own the run. The control plane binds current access, then calls Graph `get_document` with the caller token for each written id.

Graph product reads already attach `generation` and `projectionVersion`. A missing record or a generation outside published history is HTTP 404. A label deny is HTTP 403. Delivery treats 404 as `pending` and 403 as `unverified`. Fixture reads without a Graph record stay `unverified`.

A target is published when the response generation equals the requested generation and `record.id`, `record.anchor.key`, and `record.anchor.versionId` equal the receipt. The run pin does not move. The read never proposes a document.

### Declared handoff

Top-level `requiresDelivery` names a source run id. Before planning, Harness checks the same caller and namespace and verifies that source batch at the consumer generation. An unresolved dependency fails the start with 400. The stored consumer run keeps `requiresDelivery`. Callers that need the handoff must declare it. Factory Design and Architecture do not gain an implicit dependency.

## Required changes

### `src/redrover_harness/delivery.py`

Add the comparison helpers. Keep them free of HTTP and store access.

```python
def assigned_id(run, namespace, prefix, index):
    key = f"{namespace}/{run['run_id']}/{run.get('created_at')}/{index}"
    return f"{prefix}-{uuid.uuid5(uuid.NAMESPACE_URL, key).int}"


def write_status(namespace, expected, written):
    """Return pending only for a complete versioned batch."""
    ...


def publication_status(response, row, generation):
    """Compare Graph generation and record.anchor with one receipt."""
    ...
```

`write_status` requires product ids and plural product keys for the run namespace. Any `accepted is False` is `rejected`. A missing version, a non-boolean `accepted`, or a receipt mismatch cannot become `pending`. Extra, missing, or duplicate written ids are `mismatch`.

### `src/redrover_harness/factory_docs.py`

Route generic proposals through the authored writer. Select types before building keys. Preview when `documentTypes` is absent on the generic path. Return `(expectedWrites, written)`.

```python
def propose_documents(tools, agent, run, answers):
    specs = _writes(agent)
    inputs = run.get("input") or {}
    preview = "documentTypes" not in inputs
    if not preview:
        specs = _select_types(specs, inputs["documentTypes"])
        _require_plan_writes(run, specs)
    drafts = [
        {"name": run["goal"], "body": "## statement\n\n" + _answer_text(answers, run["goal"]), "collection": spec["collection"]}
        for spec in specs
    ]
    return propose_authored_documents(tools, agent, run, drafts, preview=preview)
```

Keep authored validation: collection on the write contract, name and body required, declared predicates, `$draftN` aliases. Assign ids with `assigned_id`. When `documentTypes` is present, the prepared types must match that list.

Drop sequential `next_id` and Hub listing from the generic path. Leave Hub listing unused unless another caller still needs it.

Match Hub receipts before copying `versionId`:

```python
receipt = result.get("receipt") if isinstance(result, dict) else None
document = (receipt or {}).get("document") if isinstance(receipt, dict) else None
if accepted is True and isinstance(document, dict) and document.get("id") == row["id"] and receipt.get("key") == row["key"]:
    row["versionId"] = receipt.get("versionId")
elif accepted is True:
    row["receiptMismatch"] = True
```

Forward the run token. Pass the agent `stage` so Hub can apply the stage write set.

### `src/redrover_harness/worker.py`

Generic writes require `document.propose@1` on the agent and on the plan allow-list, matching the authored path. Store `expectedWrites` on both write paths. `documents` keeps only rows with `accepted is True`. Preview rows stay on `written` and stay off `documents`.

### `src/redrover_harness/orchestrator.py`

When the deciding step has `expectedWrites`, set `output.delivery.status` from `write_status`, or `not_requested` when that list is empty. Leave the rest of `_output` unchanged.

### `src/redrover_harness/knowledge.py`

Raise `GatewayError` with the HTTP status from gateway calls. Keep the current message shape so existing callers that catch `RuntimeError` still see the failure. Delivery uses the status to separate 404 from 403.

### `src/redrover_harness/control.py`

Bind caller access on delivery the same way start binds it. Check `requiresDelivery` after the generation pin and before planning.

```python
if "requiresDelivery" in body:
    source = body["requiresDelivery"]
    if not isinstance(source, str) or not source.strip():
        raise ValueError("requiresDelivery must name a run")
    delivery = self.delivery(caller, source, generation)
    if delivery["namespace"] != namespace or delivery["status"] != "verified":
        raise ValueError(f"Required delivery for {namespace} is not verified ({delivery['status']})")
```

`delivery` loads the owned run, refuses a generation that is not later than the run pin, and returns `unverified` when the run is not `completed`. Empty `expectedWrites` is `not_requested`. Otherwise it applies `write_status`, then Graph reads. It does not write Hub and does not change the run.

`provide_input` refuses `input.documentTypes`.

Store `requiresDelivery` on the in-memory run. ClickHouse `runs` columns stay as they are. Current reads use the process map. `documentTypes` already lives in `input`. The write-time snapshot lives in `output`.

### `src/redrover_harness/http.py`

Add `GET /v1/runs/{run_id}/delivery` with required query `generation`. Authenticate, bind access, and map errors through `http_error`. Missing bearer when auth is required is 401. Another caller is 403.

### `src/redrover_harness/evals.py`

Add assertion `writesAccepted`. Rebuild expected ids from the case targets, run id, created time, and namespace. Score `accepted` only when `write_status` is `pending`. Keep `waitResume` independent. Do not change the seeded Discovery case in this enhancement. A later case can request one Requirement and assert `writesAccepted`.

### Documentation after implementation

Do not add `.docs/operations/document-delivery.md`. After the code lands, update current-state pages:

- [`.docs/implementation/knowledge.md`](../../implementation/knowledge.md): generic writes use product paths, type selection, and preview
- [`.docs/implementation/worker.md`](../../implementation/worker.md): expected writes and receipt fields
- [`.docs/implementation/runs.md`](../../implementation/runs.md): `requiresDelivery` and delivery reads
- [`.docs/implementation/http.md`](../../implementation/http.md): `GET /v1/runs/{run_id}/delivery`
- [`.docs/implementation/evals.md`](../../implementation/evals.md): `writesAccepted`
- [`.docs/implementation/data.md`](../../implementation/data.md): delivery fields on the run output
- [`.docs/implementation/tests.md`](../../implementation/tests.md): new coverage and the new pytest count

Pull request 1 can close after this enhancement is implemented on current `main`. The close comment should point at this design and at the replacement change.

## New and enhanced

### New

- `delivery.py` write and publication comparison
- Generic preview unless `input.documentTypes` is set
- Run-owned uuid5 ids and plural product keys on the generic writer
- `expectedWrites` and write-time `output.delivery`
- `GET /v1/runs/{run_id}/delivery`
- Optional `requiresDelivery` on start
- Evaluation assertion `writesAccepted`
- `GatewayError` with HTTP status

### Enhanced

- `propose_documents` and `propose_authored_documents`
- Worker write results
- Orchestrator output
- Resume input handling
- Design tests for authored type mismatch
- Discovery and architecture tests that currently expect unscoped generic writes

### Unchanged

- Run statuses, including `completed` after refused writes
- Seeded Discovery wait and resume evaluation
- Authored Design writes when `documentTypes` is absent
- Hub path grammar and Graph publication
- `001` JWT verification, RBAC load, plan intersection, and token forward
- Stage read and write lists on Hub agents
- ClickHouse table columns

## Data model

No Hub document schema change. The run record gains optional `requiresDelivery`. Step results gain `expectedWrites`. Written rows gain `preview`, `versionId`, and `receiptMismatch` when those facts exist. Output gains `delivery.status`.

```mermaid
erDiagram
  RUN {
    string run_id
    int generation
    object input
    object output
    string requiresDelivery
  }
  INPUT {
    string[] documentTypes
  }
  STEP {
    object[] expectedWrites
    object[] written
  }
  WRITE {
    string id
    string key
    string versionId
    bool accepted
    bool preview
  }
  DELIVERY {
    string status
    int generation
  }
  RUN ||--|| INPUT : stores
  RUN ||--o| STEP : decide
  STEP ||--o{ WRITE : records
  RUN ||--o| DELIVERY : output
```

`documentTypes` stays inside `input`. Publication reads do not rewrite `output.delivery`. That field remains the write-time snapshot.

## References needed for implementation

| Artifact | Why |
| --- | --- |
| [Pull request 1](https://github.com/kevinprice41/red-rover-agent-harness/pull/1) | Reported miss, proposed contract, Product A evidence |
| Pull request 1 notes at `a2388ab` | Reproduction, status table, and integration outline |
| [`src/redrover_harness/factory_docs.py`](../../../src/redrover_harness/factory_docs.py) | Current generic and authored writers |
| [`src/redrover_harness/worker.py`](../../../src/redrover_harness/worker.py) | Generic and authored write dispatch |
| [`src/redrover_harness/orchestrator.py`](../../../src/redrover_harness/orchestrator.py) | Completion output |
| [`src/redrover_harness/control.py`](../../../src/redrover_harness/control.py) | Start, ownership, resume |
| [`src/redrover_harness/http.py`](../../../src/redrover_harness/http.py) | Run routes and access bind |
| [`src/redrover_harness/knowledge.py`](../../../src/redrover_harness/knowledge.py) | Gateway errors and `001` read filters |
| [`src/redrover_harness/tools.py`](../../../src/redrover_harness/tools.py) | Hub put and receipt shape |
| [`src/redrover_harness/evals.py`](../../../src/redrover_harness/evals.py) | Assertion dispatch |
| [`tests/test_runs.py`](../../../tests/test_runs.py) | Discovery, Design `@1`, and Architecture writes |
| [`tests/test_design.py`](../../../tests/test_design.py) | Authored Design `@2` |
| [`tests/test_web.py`](../../../tests/test_web.py) | Discovery still searches, then writes |
| [Hub `factory.discovery.json`](/Users/kevinprice41/Development/RedRover/red-rover-hub/corpus/registry/agents/factory.discovery.json) | Seventeen write specifications |
| [Hub `PUT /v1/documents`](/Users/kevinprice41/Development/RedRover/red-rover-hub/app/src/server/service.ts) | Product-key check and label write |
| [Graph `get_document`](/Users/kevinprice41/Development/RedRover/red-rover-graph/src/redrover_graph/gateway.py) | Record anchor and generation |
| [`001` design](../001/design.md) | Caller access that still applies to writes and reads |

## Tests

Keep the current 77 tests passing in auth-off mode after updating the write expectations.

1. Discovery with `documentTypes: ["Requirement"]` and a stub Hub writes one key under `documentation/products/product-a/requirements/` and stores a matching `versionId`.
2. Discovery with no `documentTypes` sends no Hub write. `written` still lists the 17 collections as preview rows. `output.delivery.status` is `not_requested`.
3. Invalid `documentTypes` fail the run and send no write: empty list, `null`, a string, an unknown type, and a repeated type.
4. Resume cannot add `documentTypes`.
5. Design `@1` and Architecture `@1` without `documentTypes` preview their current collections and send no write. The same runs with explicit types write only those collections on the plural path.
6. Authored Design `@2` still writes one document when `documentTypes` is absent. A `documentTypes` list that does not match the model batch fails before Hub.
7. A Hub 403, a receipt without `versionId`, and a receipt whose id or key differs cannot produce write-time `pending`.
8. `GET` delivery at a later generation returns `verified` only when Graph `record.anchor` matches the receipt. An older generation, missing record, or unpublished later generation is `pending`. A wrong version is `mismatch`. A 403 is `unverified`. The read does not call Hub again. The run pin stays at the original generation.
9. Another caller cannot read delivery. The same caller cannot request delivery at the run pin.
10. A timeout records one Hub attempt. Delivery stays `unverified`.
11. `requiresDelivery` blocks start on `mismatch` and allows start when the source batch verifies at the consumer generation.
12. `writesAccepted` scores independently of `waitResume`. A refused write fails the write assertion and can still pass wait and resume.
13. With auth on, a caller whose grants omit write on `requirements` cannot deliver a Requirement. A delivery read uses the caller token. A Graph deny is `unverified`.

Use a stub Hub in pytest. Fixture Graph reads cannot establish `verified`. Mock `knowledge.call` or a gateway that returns `record.anchor`. Leave the seeded Discovery evaluation on wait and resume.

A sibling-checkout script against live Hub and Graph is optional local evidence. It is not a CI requirement. Restart recovery, partial-batch retry, and exactly-once writes stay out of this enhancement. A partial batch can leave accepted documents in Hub. Delivery reports that state. It does not roll those writes back.

## Lint and related checks

- `ruff check src tests scripts`
- `pytest -q`
- `python3 scripts/check-manifests.py`

The useful check is that a generic factory run writes only declared types on Hub product keys, that `completed` can coexist with a refused or pending delivery, and that a consumer can require a Graph-verified batch. Keep line length within the existing Ruff limit of 160. Current `main` still has three `E501` findings in `knowledge.py`, `test_runs.py`, and `test_web.py`. Wrap those lines if this change already touches them. Do not treat unrelated formatting as the subject of the enhancement.
