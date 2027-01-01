# Auth

Caller identity and access as implemented in `src/redrover_harness/auth.py`.

## Local mode

When `REQUIRE_AUTH` is false, `authenticate` ignores the `Authorization` header and returns:

- subject `local`
- `environment_id` from Settings
- scopes `*`
- empty token
- unrestricted access: actions `read`, `query`, `write`, `run`, `admin`, grant `rr`

Tests and local source runs use this mode. The local Kubernetes profile sets `REQUIRE_AUTH=false` on every process. Settings default `REQUIRE_AUTH` is also `false`.

## Required auth

When `REQUIRE_AUTH` is true:

1. Missing header or a header that does not start with `bearer ` (case-insensitive) is 401 `missing bearer token`.
2. `ISSUER_URL` is required. An empty issuer is 401 `issuer is required`.
3. The signing key is loaded from JWKS. `JWKS_URL` is used when set. Otherwise the URL is `{ISSUER_URL without trailing slash}/protocol/openid-connect/certs`. `PyJWKClient` instances are cached by URL.
4. `jwt.decode` verifies RS256, audience `TOKEN_AUDIENCE` (default `agent-harness`), issuer `ISSUER_URL`, and required claims `exp`, `iss`, `aud`, and `sub`. Any verify failure is 401 `invalid bearer token`.
5. Environment comes from claim `environment` or `red-rover:environment`. If that claim is present and differs from `ENVIRONMENT_ID`, the result is 403 `environment mismatch`. A missing environment claim is accepted and the caller environment becomes Settings.
6. Scopes come from `scopes`, `products`, or `product_scope`. A string is split on commas. Subject is claim `sub` or `unknown`. The raw token is stored on the caller and later on the run.
7. Access is loaded from RBAC for that subject.

```mermaid
sequenceDiagram
  participant Client
  participant HTTP as Process HTTP
  participant Auth as authenticate
  participant JWKS as JWKS
  participant RBAC as RBAC
  Client->>HTTP: Authorization Bearer token
  HTTP->>Auth: authenticate
  Auth->>JWKS: signing key for token
  JWKS-->>Auth: RS256 key
  Auth->>Auth: decode aud issuer exp
  Auth->>RBAC: GET /v1/subjects/{sub}/access
  RBAC-->>Auth: actions grants denies
  Auth-->>HTTP: Caller with Access
```

## RBAC load

`load_access` requires `RBAC_URL`. Empty `RBAC_URL` is 503 `RBAC_URL is required`. Settings default is `http://rbac.foundations.svc:8080`.

The call is `GET {RBAC_URL}/v1/subjects/{sub}/access` with the caller bearer token, timeout 10 seconds. Status 401 from RBAC is 401 `rbac rejected the caller token`. Any other error or transport failure is 503 `rbac access resolve failed`.

The returned `Access` keeps `sub`, `actions`, `grants`, and `denies`. `unrestricted` is false.

HTTP handlers that list, plan, or execute bind that access on a context variable for the request. Registry list, search, dial, resolve, and get then hide items the caller cannot read.

## Scope authorization

`authorize_scope` reads `namespace` from the scope. Access is allowed when:

- caller scopes contain `*`
- the namespace is in caller scopes
- the namespace is empty

Otherwise 403 `caller scope does not include the requested namespace`.

`authorize_product` is the same check with `{"namespace": product_id}`.

## Label authorization

A grant or deny covers a label when the label equals the rule or starts with `rule:`. The longest covering grant is kept. A nested grant under the label can also match. A deny whose length is greater than or equal to the grant length refuses the label.

`allowed` requires the action on `access.actions` and every label allowed.

`authorize_action` is a no-op when access is unrestricted. Otherwise a failed check is 403 `caller access does not cover the requested labels`.

Scope labels:

- namespaced: `rr:product:{namespace}:harness`, `rr:class:product`
- empty namespace: `rr:foundation:harness`, `rr:class:internal`

Capability labels are written onto each loaded catalog document:

| Kind | Collection segment |
| --- | --- |
| `agent` | `agents` |
| `skill` | `skills` |
| `tool` | `tools` |
| `workflow` | `workflows` |
| `script` | `scripts` |
| `library` | `libraries` |
| `contract` | `contracts` |
| `codeMode` | `codemode` |

A namespaced item gets `rr:product:{scope}:harness`, `rr:product:{scope}:registry:{collection}`, and `rr:class:product`. An unscoped item gets `rr:foundation:harness`, `rr:foundation:registry:{collection}`, and `rr:class:internal`. Document `labels` are appended when they are not already present. Hub agents `product.guide` and `product.assistant` currently publish nested labels of the form `rr:product:product-a:registry:agents:{id}`.

Collection labels for knowledge reads:

- namespaced: `rr:product:{namespace}`, `rr:product:{namespace}:hub`, `rr:product:{namespace}:hub:{collection}`, `rr:class:product`
- empty namespace: `rr:foundation`, `rr:foundation:hub`, `rr:foundation:hub:{collection}`, `rr:class:internal`

## Run, session, and evaluation checks

Starting a run authorizes the namespace, then `run` on the scope labels. A named workflow or codeMode is authorized for `run` on that capability's labels. After planning, a goal-selected workflow is authorized the same way.

Run reads require `run.caller_sub == caller.subject`, then `authorize_scope` and `read` on the run scope. Delivery reads use the same ownership check. Session reads require the same caller and `read` on the session scope. When a namespace is supplied on reuse, the session namespace must match.

Plan collections `write` keep only names allowed by `allowed_collections`, which checks `read` on the hub labels. Factory writes require the selected collection on that plan write list. The run thread does not bind caller access. Hub still enforces `write` on the forwarded token.

Evaluation list with a namespace authorizes that namespace and `read` on the scope labels. A definition with a non-empty `scope` authorizes that scope and `read` on get. Start authorizes `run` on the request scope labels.

## Split processes

When `REQUIRE_AUTH=true`, registry, session, and worker routes call the same `authenticate` path. Missing bearer is 401. Local mode still returns the unrestricted local caller.

`GET /catalog-receipt`, health, ready, metrics, `GET /v1/status`, and `/api/docs` stay unauthenticated.

## What is still accepted without a matching claim

- Environment when the token omits the environment claim
- Empty request namespace on `authorize_scope`

Review-profile processes set `REQUIRE_AUTH=true`, `ISSUER_URL`, `JWKS_URL`, `TOKEN_AUDIENCE=agent-harness`, and `RBAC_URL`.
