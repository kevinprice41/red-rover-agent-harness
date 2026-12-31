# Code mode

A `codeMode` registry item names libraries, contracts, skills, and an output schema. The harness generates or loads one Python script and runs it in process.

## Run a codeMode item

`CodeMode.run_item`:

1. Resolve the item and align it.
2. Build a payload with input, scope, namespace, `product_id`, `productId`, generation, goal, and prior.
3. Obtain source.
4. Bind allowed library import names, the id before `@`.
5. Execute with allow-list `allowed | {redrover.script}`.
6. Require every output-schema key on a dict result.

Return fields: `codeMode`, `apis`, `skills`, `sourceDigest`, `source`, `result`.

## Source selection

Fixture scripts exist for `product.inventory-compose` and `research.web-compose`. Any other id uses the inventory fixture script.

If `generate` is false, the fixture is used. If LiteLLM is configured:

- `BEDROCK_ENABLED=false` refuses generation
- the model must return JSON `{"source": "<python>"}`
- on model or empty-source failure, `ENVIRONMENT_ID=local` falls back to the fixture. Any other environment re-raises

If LiteLLM is not configured, the fixture is used.

Tests cover the local fallback when LiteLLM returns 401.

## Published scripts

`run_published` requires kind `script` and `_source` from the catalog. Allowed imports are the script libraries. The result dict is merged into the return body so callers can read fields such as `empty` and `itemIds` at the top level.

`compare_inventory@1.1.0` and `collect_web_sources@1.0.0` are the published scripts in the current hub catalog.

## Sandbox

`check_script` parses the AST and requires `def run(`. Allowed stdlib: `json`, `math`, `datetime`, `collections`, `itertools`, `functools`, `typing`. Allowed runtime: `redrover.script`. Forbidden names: `eval`, `exec`, `open`, `compile`, `__import__`, `getattr`, `os`, `sys`, `socket`, `subprocess`. Imports outside the allow-list fail. Attribute roots `domain`, `bff`, `knowledge`, `documents`, and `web` must be on the allow-list.

`execute_script` compiles and `exec`s with a reduced builtins dict. `__import__` is replaced with the allow-list checker. `run(ScriptInput)` is called. If `run` is missing, a `result` local is accepted.

This is an in-process AST check plus reduced builtins. It is not a separate interpreter or container.

## Library signatures

On catalog load, each library's contract OpenAPI must be 3.1 and every operation must have `operationId`. Method names are the snake_case leaf of the operation id. Signatures are stored on the library and hashed. Code-mode align checks that each library's `contract` matches the named contract.

Current bound clients implement `bff.product.get_page`, `domain.inventory.read` / `read_many`, and `web.search` / `fetch`. Signature catalogs may list those methods. A generated script that calls an unbound library fails at bind or import check.
