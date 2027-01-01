# Tools

`Tools.invoke` strips the version from the capability and dispatches on the id. Unknown names raise `tool {capability} is not registered on this worker`.

## Knowledge tools

These call `Knowledge.call`:

| Tool id | Knowledge tool |
| --- | --- |
| `get_context`, `get_document`, `get_symbol` | `get_document` for `get_symbol` |
| `coverage`, `get_validation`, `get_neighborhood` | same name |
| `search`, `query_stage`, `traverse` | same name |
| `analyze_impact`, `get_provenance` | same name |
| `registry.query` | `query_registry` |
| `registry.get` | `get_registry_entry` |

## Web

`web.search` and `web.fetch` go to `WebResearch`. Fetch requires a public http or https URL. Localhost, `.local`, and non-global IP hosts are refused.

Without `EXA_API_KEY`, search returns one fixture hit at `https://example.invalid/research`. Fetch returns a fixture excerpt.

With a key, search posts Exa `/search` with `type=auto`, result cap 20, default 8. Fetch posts `/contents`. Timeouts are 20s and 30s.

## Domain

`item.read`, `record.read`, `item.lookup`, and `inventory.read` call MCP when `MCP_BASE_URL` is set. The server name is `{namespace}-mcp`, or `platform-mcp` when namespace is empty.

Without MCP:

| Tool | Fixture default |
| --- | --- |
| `record.read` | `rec_01` on the namespace fixture |
| `item.lookup` | SKU `SKU-01` |
| `item.read`, `inventory.read` | item `ITEM-01` |

## Documents and ontology

`document.propose` puts the argument object to `{DOCUMENT_HUB_URL}/v1/documents`. Missing hub URL returns `accepted: false` and reason `document service is not configured`. A successful put returns `accepted: true` and the Hub receipt. HTTP errors raise. The factory writer maps those errors to `accepted: false` or `accepted: null`.

`ontology.read` calls knowledge `get_ontology`.

`ontology.propose` refuses keys under `documentation/foundation/` or layer containing `foundation` with `Foundation ontology is immutable`. Otherwise it puts to `/v1/ontology`. Hub errors return `accepted: false`.

## Workspace

`workspace.read`, `workspace.patch`, `workspace.diff`, and `verify.run` require a run id. Optional `workspace` object seeds files on first bind. Paths must be relative POSIX paths with no `..`. Verify checks are `present` and `unchanged`.

## Other local tools

| Tool | Behavior |
| --- | --- |
| `code.evaluate` | Reads coverage citations and returns one finding `CODE-1` |
| `discovery.interview` | Echoes question, answers, and excerpt |
| `experience.select` | Returns `{component, version, entityId}`. `price` or `props` set `discarded: true` and are not copied into the selection |
| `compare_inventory` | If `tools.scripts` is set, runs the published script. Else reads inventory and returns `empty` when units are 0 |
| `collect_web_sources` | If `tools.scripts` is set, runs the published script. Else search then fetch each hit |

`build_harness` sets `tools.scripts`, so the published-script path is the one used at runtime.

## Libraries used by scripts

`Libraries.bind` currently registers:

- `bff.product` with `get_page`
- `domain.inventory` with `read` and `read_many`
- `web` with `search` and `fetch`

Any other import name raises `library {name} is not registered on this worker`. Tokens stay inside the library client and are passed to `tools.invoke`.
