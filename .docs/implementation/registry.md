# Registry

Capability catalog loaded from files. Publication is treated as immutable for a given `id@version`. A run pins a catalog digest.

## Load

`Registry` walks `REGISTRY_DIR` for `.json` and `.py` files. Package digest is SHA-256 of `relative-path`, NUL, `sha256:<file-digest>`, newline, for every file in sorted path order.

A JSON object is a capability when it has `id`, `kind`, and `version`. If `scope` is missing and `productScope` is present, `scope` is copied from `productScope`. Duplicate `id@version` is an error.

A script with `sourceFile` must have that file in the walked set. Source bytes are stored as `_source`. `sourceDigest` is the SHA-256 of those bytes.

Each capability gets `digest` over the document minus `digest`, `signatures`, `openapiDigest`, and `labels`. Load then writes `labels` from `capability_labels`. See [auth.md](auth.md).

After load the registry:

1. Emits library signatures from each library's contract OpenAPI
2. Walks every skill for cycles
3. Aligns every `codeMode` item
4. Optionally retains the snapshot in SQLite history

`reload` skips work when the file stamp of path, mtime, size, and inode is unchanged.

## Live reload and history

`refresh` reloads at most once per second when live mode is on and no pin is selected. Live mode is on only when `ENVIRONMENT_ID=local` and `registry-pages.json` exists beside the registry directory.

History path is `REGISTRY_HISTORY_DIR`, or `.hydration` next to the registry in that same local layout. History writes `catalogs.sqlite` tables `bundles` and `pins`. Pin hashes omit `labels`. A published `id@version` whose remaining bytes change is refused: `changed bytes for published {ref}, publish a new version`.

`pin(digest)` uses the active snapshot when the digest matches or is omitted. A different digest is loaded from history. Without history, or when the digest is missing, pin raises `catalog {digest} is unavailable`.

Planner, orchestrator, and worker pin around plan and execute.

## Public document

`_public` drops `path`, `productScope`, and `_source`. Script source is not returned on list, search, or resolve. Computed `labels` stay on the public document.

## List, search, visibility

`list(scope)` returns versioned capabilities visible to the closed scope, sorted by kind, id, version.

Visibility:

- A namespaced item is hidden unless the request namespace matches
- An empty request namespace hides namespaced items
- `kinds` filters unless the item id is in the dialed pin set
- Tag filters skip when the document field is empty. Otherwise the value must match
- Agent and workflow collection filters hide items whose collections are disjoint from the requested read and write sets
- When `refs` are present, items outside the aligned pin ids are hidden unless the kind is `skill`, `tool`, `contract`, or `library`

`include_all=True` skips dial visibility and still applies kind and tag filters.

When `enforce_access` is true, which is the default, list also drops items the bound caller cannot `read`. `can_read` is true when no access is bound or access is unrestricted. HTTP registry routes bind caller access before list, search, dial, resolve, and get. `get` and `resolve` raise 403 `caller access does not cover the requested labels` when the item is not readable. Align uses the same read check on the named item. Nested pin of a denied tool, skill, library, or contract is skipped. Skill expansion skips a skill the caller cannot read.

`digest()`, `namespaces()`, and `contract_digests()` list with `enforce_access=False`, so status and evaluation pins hash the full catalog.

Search scores tokens longer than two characters against id, name, description, match, tools, skills, and codeMode. Exact token match scores 3. Prefix match on tokens longer than three scores 2. Search uses `list`, so access filtering applies.

## Resolve and align

`resolve` requires `id@version`. `get` accepts an unversioned id and returns the last loaded document for that id.

Align accepts workflow, agent, or codeMode.

Workflow align pins the workflow, each step capability, agent tools, code-mode libraries and contracts, script libraries, and skills. Platform skill `ask-user@1` is always prepended. Skill `references` are expanded depth-first. A cycle is an error.

Agent align produces a synthetic workflow with one step `act` of type `agent`.

Code-mode align requires each API library and contract, matching `library.contract` to the named contract, and produces a synthetic workflow with one step `code`.

## Dial

`dial(scope, ref)` lists visible items. If a ref is present, it aligns that ref, takes collections from the resolved item, and narrows `visible` to pinned ids. Queries returned:

- `query_registry` with the scope
- `search` with read collections
- `get_document` when read collections exist
- `align` with pinned refs when a target was aligned

## Digests used elsewhere

`package_digest` is the file inventory hash. `digest()` hashes the public `include_all` list with access enforcement off. Status and evaluations use `digest()`, not `package_digest`. Catalog receipt returns `package_digest`.

`namespaces()` is the sorted set of non-empty capability `scope` values. `contract_digests()` is the sorted set of contract `openapiDigest` or `digest`.

## Current hub catalog used by tests

Tests load the sibling hub registry. Workflows currently include `product.review@1`, `factory.discovery@1`, `factory.design@2`, `factory.architecture@1`, `factory.coverage-plan@1`, `product-b.inventory@1`, `product-b.compose@1`, and `product-b.review@1`. Code-mode items include `product.inventory-compose@1.0.0` and `research.web-compose@1.0.0`. Workspace tools set `planStep: true`.
