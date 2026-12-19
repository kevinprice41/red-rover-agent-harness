# Knowledge, planning, and session memory

A run uses three memories, each with its own write path. Knowledge is the published generation, read through the semantic gateway. Planning memory is the execution plan and the citations that justified it. Session memory is what this caller did in this product, including turns, tool results, and facts that are still session-scoped.

![Three memories](visuals/memories.svg)

The knowledge engine stays independent of the harness. The projector and the semantic runtime remain the writers of `loom` and `knowledge`. The engine continues to derive findings without calling a model.

## 1. Three memories

| Memory | Store | Authority | Lifetime |
| --- | --- | --- | --- |
| Knowledge | Gateway over `loom` and `knowledge` | Hub documents and the runtime’s derived set | Generation retention the hub already sets |
| Planning | Session service, plan revisions | The pinned plan for this run | The session, then the audit window |
| Session | ClickHouse `agents` and bucket prefix `agents/sessions/` | Rows the session service wrote for this caller | 90 days hot, aligned with `audit`. Durability is the ClickHouse `BACKUP` |

```mermaid
flowchart LR
  docs["Hub documents"] --> projector["Projector"]
  projector --> loom["loom"]
  loom --> runtime["Semantic runtime"]
  runtime --> know["knowledge"]
  loom --> gw["Semantic gateway"]
  know --> gw
  gw --> planner["Planner"]
  gw --> worker["Worker"]
  planner --> sess["Session service"]
  worker --> sess
  sess --> agents["ClickHouse · agents"]
```

A later reader who wants the requirement opens the hub id. A later reader who wants what the assistant said yesterday opens the session. Mixing those reads is how a conversation would become a false edge.

## 2. Knowledge reads

Every knowledge call names the product and the generation pinned on the run. The gateway checks on every call are the ones in the [graph gateway contract](https://github.com/kevinprice41/red-rover-graph/blob/main/.docs/gateway.md). The harness uses those same checks.

| Need | Tool |
| --- | --- |
| What a document contains | `get_document`, Markdown at the generation’s version |
| Typed neighborhood | `get_neighborhood`, vocabulary filter required |
| One predicate, including `dependsOn` | `traverse` |
| Foundation rule at a `conformsTo` or `runsOn` | `continue_in_foundation` |
| Code symbol and its specification | `get_symbol` |
| Unmet requirements and digest mismatches | `coverage` |
| Findings for the generation | `get_validation` |
| JSON-LD for the model context | `get_context` |
| A read-only graph question | `query_sparql` |

`get_neighborhood` returns asserted edges. Findings travel on `get_context` and `get_validation`. The planner keeps them distinguishable, which is the property the engine requires of derived knowledge.

`get_validation` may return `derived: pending`. The planner may still use asserted tools. A plan whose goal is “does this generation violate a world rule” waits, or it fails with that pending status. It does not treat a missing finding list as a clean generation.

The implementation agent’s walk is the chain the engine already documents:

```text
SYM-recovery-handler  implementsSpec  SPEC-recovery-api
SPEC-recovery-api     realizes        FLOW-03
FLOW-03               satisfies       REQ-014
REQ-014               acceptance      AC-1
ADR-007               conformsTo      doc:foundation:2026.12:ADR-OWNERSHIP
```

The worker fetches Markdown only for the documents it must quote. `projectionVersion` on every response is the generation the run pinned.

## 3. Planning against the graph

The planner uses knowledge to decide what the plan must cover. It does not invent a requirement the generation does not contain.

| Planning question | Read |
| --- | --- |
| Which factory workflow applies to this operation? | `get_neighborhood` on the `DomainOperation`, predicate `targets` inverted at read time by walking from `WF-*` |
| Which requirements are unmet? | `coverage` |
| Which findings block acting on this generation? | `get_validation` |
| Which specification does this symbol implement? | `get_symbol` |
| Which platform rule binds this operation? | `constrainedBy`, then `continue_in_foundation` |
| Which build tasks are ready? | `traverse` on `dependsOn` from the open `BuildTask` set |

A factory goal such as “implement the next ready task for intake-recovery” becomes a plan whose steps cite those hub ids. The citations are stored on the plan revision. They are not written back as `implements` edges. When the coding work lands, the author or the document tool writes `BuildTask`, `CodeSymbol`, and `Change`. The projector publishes the next generation.

If `coverage` reports `REQ-014` unmet, the planner may include a step that proposes a test or a flow. The proposal is a session artifact until `document.propose` succeeds. A missing `satisfies` link is repaired by editing `FLOW-03`.

The planner may read session memory for this caller: an earlier plan that already cited `FLOW-03`, a human gate still open, a tool result from this session. It may not treat a session fact as coverage. Coverage SQL on hub edge keys ignores session rows, the same way it ignores derived triples.

## 4. Session memory

Session memory lets a later turn continue without starting the product question again. The narrative’s discovery workshop is the case: the owner left to find an attachment, and the next turn still knows the draft, the interview, and the open choice.

### 4.1 What a session holds

| Record | Contents |
| --- | --- |
| Session | `session_id`, caller, product, created time, status |
| Turn | User text or action, run id, trace id |
| Plan revision | The JSON in [composition.md](composition.md) |
| Step checkpoint | Step id, attempt id, status, result digest, artifact key |
| Session fact | A statement the run recorded, with citations |
| Artifact | Large payload on `agents/sessions/{sessionId}/` |

A session fact looks like this:

```json
{
  "factId": "fct_19",
  "sessionId": "ses_04",
  "productId": "intake-recovery",
  "generation": 42,
  "statement": "Owner chose the application list as the recovery entry point.",
  "citations": ["doc:product:intake-recovery:FLOW-03"],
  "source": "human-gate",
  "runId": "run_88"
}
```

The statement is not an asserted edge. If the owner’s choice must change the product, a later step writes the flow or the decision document. Until that write publishes, the fact is true of the session only.

### 4.2 What a session may recall

| Recall | Allowed | Refused |
| --- | --- | --- |
| Prior turns in this session | Yes, same caller | Another caller’s session |
| Plan checkpoint after a worker restart | Yes | A checkpoint from another product |
| Session facts that cite a hub id the current goal names | Yes, same caller and product | Using the fact as a substitute for `get_document` |
| Embedding search over this caller’s session facts | Yes, inside `agents` | Loom co-occurrence over hub documents as “memory” |
| Another product’s sessions | No | |

Entity keys on a citation are the full hub id. Display names are not keys. Alias folding stays out of this store, matching the engine’s rule for the traceability graph.

### 4.3 Writes

The session service writes the session tables. The registry process writes `agents.registry`. Workers and the planner call those services. ClickHouse passwords stay on the services.

A checkpoint is written before the worker acks the JetStream message. A redelivered step reads the checkpoint and returns the stored result when the digest matches. Domain commands still carry the idempotency key the domain API already requires.

Prompts and completions are not session rows. A turn stores the caller’s text, the agent’s selection or structured output, and the artifact key when a payload is large. Model input assembled for one call stays in the sandbox for that attempt. This profile does not add content logging.

### 4.4 Relation to observations

A domain authorize decision already becomes an audit row, and the decision observer may record `red-rover:observedDecision` when the resource is a hub id. A session fact does not become an observation. The runtime does not hydrate `agents`. An investigator who needs both reads the session by run id and the finding by generation.

## 5. ClickHouse `agents`

One installation, the one namespace `data` already runs. New database, new users. Knowledge users keep their existing grants. The review profile leaves `grafana` without a grant on `agents`. An operator investigating a run uses the session service, or a later readonly user added with the dashboard.

| Table | Purpose |
| --- | --- |
| `agents.sessions` | Session identity and status |
| `agents.runs` | Run identity, status, and output |
| `agents.turns` | Turns on a session |
| `agents.plans` | Plan revisions |
| `agents.checkpoints` | Step results |
| `agents.facts` | Session facts and citations |
| `agents.registry` | Published capability digests and metadata. Bytes stay on `agents/registry/` |

Users:

| User | Grant |
| --- | --- |
| `agents_writer` | `CREATE`, `INSERT`, `ALTER DELETE` on `agents` only. Used by the session service and the registry process |
| `agents_reader` | `SELECT` on `agents` only, readonly profile |

Passwords join `/red-rover/<clientId>/<environmentId>/data/clickhouse-users`. The daily `BACKUP` adds database `agents` when it exists. Rebuild of `loom` from the lake does not rebuild sessions. A lost `agents` database loses in-flight checkpoints; runs fail closed and callers start a new session. Published hub documents are unaffected.

Order keys start with `(environment_id, product_id, session_id)`. TTL is 90 days on turns, facts, and checkpoints. Plan revisions follow the session. Registry rows follow publication, not the session TTL.

## 6. What this design refuses

| Request | Response |
| --- | --- |
| Write a session fact into `loom` | Rejected |
| Answer a product question from session memory when the gateway can serve the generation | The worker calls the gateway. Session memory may name the hub id to fetch |
| Plan from a generation the token cannot read | Rejected at the control plane |
| Continue a run on a new generation without a new plan revision | Rejected. Replan pins the generation again |
| Store a prompt, a completion, or a bearer token on a session row | Rejected |
| Use SPARQL update to record a plan | Rejected. The gateway is read-only |
