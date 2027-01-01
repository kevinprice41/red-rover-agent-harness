# Implementation plan: 001 Agent and registry claim filtering

This plan executes [`design.md`](design.md). It does not replace that design.

Branch: `tech-design/001`

## Order

1. Label registry capabilities.
2. Verify JWT and load RBAC access.
3. Intersect dial, align, and plan with caller access.
4. Authenticate split process routes.
5. Add tests.

Capability JSON lives in `red-rover-hub/corpus/registry/`. Coordinate optional `labels` with the hub change. Default labels still apply when JSON omits them.

## Work

### Auth

Replace decode-only [`src/redrover_harness/auth.py`](../../../src/redrover_harness/auth.py) with JWKS verification, audience `agent-harness`, and RBAC access load. Add `TOKEN_AUDIENCE`, `JWKS_URL`, and `RBAC_URL` to settings.

### Registry and planner

On load in [`src/redrover_harness/registry.py`](../../../src/redrover_harness/registry.py), compute default labels and merge JSON `labels`. Filter list, search, dial, resolve, and get by `read`.

In [`src/redrover_harness/planner.py`](../../../src/redrover_harness/planner.py), dial agent metadata first, then keep only items allowed by caller access. Start a run only when the caller holds `run` and access allows the agent labels.

### HTTP

Update control routes and split registry, session, worker, and eval routes so `REQUIRE_AUTH=true` authenticates. Keep forwarding the caller token to hub and gateway. Strip capability names from unauthenticated `/v1/status`.

## Tests

Add the eight design tests, including plan-set intersection and nested deny of one agent. Keep existing auth-off tests passing.

## Checks

- `ruff check src tests scripts`
- `pytest -q`
- Confirm `auth.py` imports `PyJWT`

Do not widen existing `E501` lines.

## Close-out

After implementation: grill, update `.docs/implementation/`, then open the pull request with sequence `001`, date `2027-01-01`, and title `Agent and registry claim filtering`.
