# Agent and registry claim filtering

## Requirements overview

The Foundation Structure tab requires that a client application can run only the agents built for its products. A run also plans over a subset of registry components. That subset comes from the agent metadata scope and is then limited by the caller’s access.

This enhancement makes the harness verify the Keycloak JWT on every entry point, label every registry capability, load RBAC access for the subject, and plan only over the intersection of agent scope, request scope, and caller access.

RBAC companion [`red-rover-rbac/.docs/tech-design/001/design.md`](/Users/kevinprice41/Development/RedRover/red-rover-rbac/.docs/tech-design/001/design.md) is the access authority. Hub companion [`red-rover-hub/.docs/tech-design/001/design.md`](/Users/kevinprice41/Development/RedRover/red-rover-hub/.docs/tech-design/001/design.md) defines the overlay.

## Current state

[`src/redrover_harness/auth.py`](../../../src/redrover_harness/auth.py) base64-decodes the JWT payload. `PyJWT` is declared and unused. Signature, `exp`, and `aud` are not checked.

Control registry, run, session, and evaluation routes authenticate. Split registry, session, worker, and orchestrator HTTP routes do not. `authorize_scope` allows a caller when the namespace is in token scopes, or when the namespace is empty.

Registry visibility today is namespace, kind, tag, and collection dial. Capabilities have `scope` and optional `productScope`. They have no `labels`. Seed agent `factory.design` has empty `scope`. The planner dials by scope and agent collections. It does not intersect that set with user-specific grants.

## Target harness contract

```text
effective plan set =
    agent metadata scope
  ∩ request scope
  ∩ caller RBAC access
```

A role such as `ROL-runner` is global: it supplies `run`. The caller’s grants decide which agents, tools, skills, and documents that `run` can touch. Nested deny can hide one agent or one collection under a broader grant.

Default capability labels:

| Capability | Default labels |
| --- | --- |
| Empty scope factory agent, skill, tool, workflow | `rr:foundation:harness`, `rr:foundation:registry:<kind>`, `rr:class:internal` |
| Capability with `scope` or `productScope` `product-a` | `rr:product:product-a:harness`, `rr:product:product-a:registry:<kind>`, `rr:class:product` |
| Explicit JSON `labels` | added to the defaults |

```mermaid
sequenceDiagram
  participant App as Client app
  participant Control as harness control
  participant KC as Keycloak
  participant RBAC as rbac
  participant Registry as registry
  participant Hub as document-hub
  participant GW as semantic-gateway

  App->>Control: POST /v1/runs agent A
  Control->>KC: verify JWT
  Control->>RBAC: GET /v1/subjects/{sub}/access
  Control->>Registry: dial agent A metadata
  Control->>Control: keep items allowed by caller access
  Control->>Hub: document reads with caller token
  Control->>GW: query with caller token
  Hub-->>Control: documents allowed for the caller
  GW-->>Control: records allowed for the caller
```

The stored run token is forwarded to hub and gateway. Those services re-verify the same JWT and apply the same RBAC access. The agent does not receive a wider document or query view than the user.

## Required changes

### `src/redrover_harness/auth.py`

Verify the JWT with `PyJWT` and JWKS. Require issuer, audience `agent-harness`, expiry, and signature when `REQUIRE_AUTH` is true. Load RBAC access for `sub`. Keep request-scope checks as filters, then apply RBAC.

### Registry and planner

On load, compute default labels and merge JSON `labels`. `list`, `search`, `dial`, `resolve`, and `get` drop capabilities the caller cannot `read`. Align refuses a pin the caller cannot use. The planner dials the agent metadata first, then intersects with caller access.

If agent `A` names a product-b tool and the caller’s grants cover only product-a, that tool is absent from the plan set. The run starts only when the caller holds `run` and access allows agent `A`.

Hub executable catalog JSON under `corpus/registry/` gains optional `labels`.

### HTTP

| Surface | Change |
| --- | --- |
| Control `/v1/registry*` | filter by caller RBAC access |
| `POST /v1/runs` | require `run` and allowed agent labels; plan on the intersection |
| Run, session, eval reads | keep caller ownership, then label-check the run scope |
| Split registry, session, worker, eval | authenticate when `REQUIRE_AUTH=true` |
| Worker hub and gateway calls | forward the caller token |

`GET /v1/status` stays unauthenticated and must not list capability ids.

### Config

Add `TOKEN_AUDIENCE` default `agent-harness`, optional `JWKS_URL`, and `RBAC_URL`.

## New and enhanced

### New

- JWKS verification in the harness
- Capability labels
- RBAC access load
- Plan-set intersection of agent scope, request scope, and caller access
- Auth on split process routes

### Enhanced

- Registry visibility, dial, align, and planner
- Control status payload
- `tests/test_auth.py`

### Unchanged

- Run ownership by `caller_sub`
- Catalog digest and pin rules
- Local `REQUIRE_AUTH=false`

## Data model

Capability documents gain `labels: string[]`. Public list and resolve include `labels`. Run records stay as they are. Caller access is request-scoped.

## References needed for implementation

| Artifact | Why |
| --- | --- |
| RBAC `001` design | Resolve contract and evaluation rule |
| Hub `001` design | Shared overlay |
| [`src/redrover_harness/auth.py`](../../../src/redrover_harness/auth.py) | Current decode |
| [`src/redrover_harness/registry.py`](../../../src/redrover_harness/registry.py) | Visibility and dial |
| [`src/redrover_harness/planner.py`](../../../src/redrover_harness/planner.py) | Plan set |
| [`.docs/implementation/http.md`](../../implementation/http.md) | Unauthenticated split routes |
| Hub `corpus/registry/agents/*.json` | Capability documents that receive labels |

## Tests

1. Unsigned token is 401 when auth is required and issuer is set.
2. A product-a runner lists product-a agents and does not list `factory.design`.
3. The same caller receives 403 starting a factory workflow.
4. Starting an allowed agent plans only registry items covered by that caller’s grants.
5. A nested deny hides one product-a agent while leaving sibling agents visible.
6. Split registry `POST /v1/registry` returns 401 without a bearer token when auth is required.
7. Forwarded hub and gateway calls still send the original bearer token.
8. Document reads during the run omit collections the caller cannot read.

## Lint and related checks

- `ruff check src tests scripts`
- `pytest -q`
- Confirm `PyJWT` is imported by `auth.py`

Current tree already has unrelated `E501` findings. New auth and label code stays inside the existing line length.
