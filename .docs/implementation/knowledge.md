# Knowledge

Reads go through `Knowledge`. Writes of documents and ontology go through Tools to the document hub.

## Generation

`current_generation` calls gateway `coverage` when `GATEWAY_URL` is set and returns `projectionVersion` or `generation`. Otherwise it uses fixture generation: `product-a` is 42, `product-b` is 7, unknown namespace is 1.

## Gateway

`POST {GATEWAY_URL}/v1/tools/{tool}` with JSON arguments, timeout 10 seconds. Authorization is forwarded. HTTP errors become `RuntimeError`.

Before the call, scope namespace is copied to `productId`. For `query_registry` and `get_registry_entry`, object scope is replaced with band, or `product` when a product id exists, else `foundation`. Other tools drop object `scope` from the gateway payload.

## Fixtures

When `GATEWAY_URL` is empty, fixtures stand in. A requested generation greater than the fixture generation raises `generation {n} is invisible`.

Supported fixture tools: `get_ontology`, `coverage`, `get_validation`, `get_context`, `get_document`, `get_neighborhood`, `analyze_impact`, `get_provenance`, `traverse`, `search`, `query_stage`, `query_registry`, `get_registry_entry`. Any other name is `unsupported knowledge tool`.

`product-a` fixtures include FLOW-01, REQ-01, foundation ADR-OWNERSHIP, record `rec_01`, and registry entries CMP-01 plus foundation skills and installed platform rows. `product-b` fixtures include unmet REQ-02, items ITEM-01 with 0 units and ITEM-02 with 4 units, and variant SKU-01.

Ontology fixture responses mark foundation classes and predicates immutable and list product extension objects. `ontology.propose` refuses foundation writes even when the hub URL is set.

## Document context

Agents with `documentContext` use stage documents from prior `query_stage`. Required type currently `Requirement` for factory design. Selection comes from `requirementIds`, answers, attached hub ids, or a single required document. `standaloneBrief: true` allows an empty selection. Linked predicates on YAML front matter add related documents. Automatic types, currently `DesignSystem`, are read without a request. The model may ask for more reads from `availableReads`. A request outside that set fails.

## Document proposals

`propose_documents` writes one draft per agent write collection. Local ids increment from existing prior ids and hub product ids. Keys are `documentation/{corpus}/{namespace}/{collection}/{local}.md`. Body is YAML front matter plus the goal and caller excerpt. Missing hub URL still records the proposal with `accepted: false`.

`propose_authored_documents` validates the whole batch first. Collection must be on the agent write contract. Name and body are required. Local id is `{prefix}-{uuid5}`. Links must use declared `documentPredicates`. `$draftN` aliases resolve to earlier ids in the batch. Keys are `documentation/products/{namespace}/{collection}/{local}.md`.

Hub product listing for next-id uses `GET /v1/products/{namespace}`. Failure returns an empty id set.
