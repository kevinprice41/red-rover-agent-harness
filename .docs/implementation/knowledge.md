# Knowledge

Reads go through `Knowledge`. Writes of documents and ontology go through Tools to the document hub.

## Generation

`current_generation` calls gateway `coverage` when `GATEWAY_URL` is set and returns `projectionVersion` or `generation`. Otherwise it uses fixture generation: `product-a` is 42, `product-b` is 7, unknown namespace is 1.

## Gateway

`POST {GATEWAY_URL}/v1/tools/{tool}` with JSON arguments, timeout 10 seconds. The run token is forwarded as `Authorization`. A raw token is prefixed with `Bearer `. HTTP errors become `GatewayError`, a `RuntimeError` subclass that keeps the status code. Delivery reads treat gateway 404 as `pending` and 403 as `unverified`.

Before the call, scope namespace is copied to `productId`. For `query_registry` and `get_registry_entry`, object scope is replaced with band, or `product` when a product id exists, else `foundation`. Other tools drop object `scope` from the gateway payload.

## Fixtures

When `GATEWAY_URL` is empty, fixtures stand in. A requested generation greater than the fixture generation raises `generation {n} is invisible`.

Supported fixture tools: `get_ontology`, `coverage`, `get_validation`, `get_context`, `get_document`, `get_neighborhood`, `analyze_impact`, `get_provenance`, `traverse`, `search`, `query_stage`, `query_registry`, `get_registry_entry`. Any other name is `unsupported knowledge tool`.

`product-a` fixtures include FLOW-01, REQ-01, foundation ADR-OWNERSHIP, record `rec_01`, and registry entries CMP-01 plus foundation skills and installed platform rows. `product-b` fixtures include unmet REQ-02, items ITEM-01 with 0 units and ITEM-02 with 4 units, and variant SKU-01.

Ontology fixture responses mark foundation classes and predicates immutable and list product extension objects. `ontology.propose` refuses foundation writes even when the hub URL is set.

## Access filter

When caller access is bound and not unrestricted, knowledge filters before and after the read.

`query_stage` request collections are reduced with `allowed_collections`. After the call, stage documents whose collection is denied are dropped, and a document with no collection is kept only when the hub id is allowed. Search hits are kept only when the hub id is allowed. `get_document` and `get_context` return empty `markdown` and `body` when the collection or hub id is denied.

Hub id checks: `doc:foundation:` requires foundation hub labels. `doc:product:{namespace}:` uses that product. Collection is taken from the document, or inferred from the local id prefix: `REQ` requirements, `ADR` architecture, `FLOW` product-design, `SRC` evidence, `SPEC` specifications, `CMP` components.

A reader granted `requirements` and `evidence` can read `REQ-01` and cannot read `ADR-01`. A deny on `rr:product:product-a:hub:evidence` drops `evidence` from plan reads and from `query_stage`.

## Document context

Agents with `documentContext` use stage documents from prior `query_stage`. Required type currently `Requirement` for factory design. Selection comes from `requirementIds`, answers, attached hub ids, or a single required document. `standaloneBrief: true` allows an empty selection. Linked predicates on YAML front matter add related documents. Automatic types, currently `DesignSystem`, are read without a request. The model may ask for more reads from `availableReads`. A request outside that set fails.

## Document proposals

Both writers assign run-owned ids `{prefix}-{uuid5}` from namespace, run id, created time, and batch index. Keys are `documentation/products/{namespace}/{collection}/{localId}.md`. Hub ids are `doc:product:{namespace}:{localId}`. Document and ontology puts forward the caller token.

`propose_documents` is the generic factory path. With no `input.documentTypes`, it previews one draft per agent write specification, marks each row `preview: true`, and sends no Hub write. With `documentTypes`, it selects distinct types from the agent write contract, requires those collections on the plan write list, and writes only that batch. Unknown, repeated, empty, or non-list selections fail before any Hub request.

The plan write list is filtered at plan time by `allowed_collections`, which keeps a collection only when the caller can `read` its hub labels. The run daemon thread does not bind caller access, so the write-time `write` check in the factory writer does not run on that path. Hub still enforces `write` on the forwarded token. A deny on `rr:product:product-a:hub:requirements` drops `requirements` from the plan write list, so a Requirement delivery fails before Hub.

`propose_authored_documents` validates the whole batch first. Collection must be on the agent write contract. Name and body are required. Links must use declared `documentPredicates`. `$draftN` aliases resolve to earlier ids in the batch. Authored Design still writes the model batch when `documentTypes` is absent. When `documentTypes` is present, the authored batch must match those types before the first write.

Both writers return `expectedWrites` and `written`. A Hub 4xx other than 408 is `accepted: false`. A timeout, transport error, or unusable receipt is `accepted: null`. The writer does not retry. `versionId` is copied only from a receipt whose document id and key match the prepared target. Missing hub URL still records `accepted: false`.
