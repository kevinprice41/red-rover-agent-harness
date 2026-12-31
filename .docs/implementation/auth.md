# Auth

Caller identity as implemented in `src/redrover_harness/auth.py`.

## Local mode

When `REQUIRE_AUTH` is false, `authenticate` ignores the `Authorization` header and returns:

- subject `local`
- `environment_id` from Settings
- scopes `*`
- empty token

Tests and local source runs use this mode. The local Kubernetes profile sets `REQUIRE_AUTH=false`.

## Required auth

When `REQUIRE_AUTH` is true:

1. Missing header or a header that does not start with `bearer ` (case-insensitive) is 401 `missing bearer token`.
2. The token must have at least two JWT segments. The payload segment is base64url-decoded. The signature is not checked. `PyJWT` is unused.
3. If `ISSUER_URL` is set and claim `iss` is present, trailing slashes are stripped and the values must match. Mismatch is 401 `issuer mismatch`. A missing `iss` is accepted.
4. Environment comes from claim `environment` or `red-rover:environment`. If that claim is present and differs from `ENVIRONMENT_ID`, the result is 403 `environment mismatch`. A missing environment claim is accepted and the caller environment becomes Settings.
5. Scopes come from `scopes`, `products`, or `product_scope`. A string is split on commas. Subject is claim `sub` or `unknown`. The raw token is stored on the caller and later on the run.

Malformed payload is 401 `malformed bearer token`.

## Scope authorization

`authorize_scope` reads `namespace` from the scope. Access is allowed when:

- caller scopes contain `*`
- the namespace is in caller scopes
- the namespace is empty

Otherwise 403 `caller scope does not include the requested namespace`.

`authorize_product` is the same check with `{"namespace": product_id}`.

Run reads require `run.caller_sub == caller.subject` and then `authorize_scope` on the run scope. Session reads require the same caller and, when a namespace is supplied, the same session namespace.

Evaluation list with a namespace authorizes that namespace. A definition with a non-empty `scope` authorizes that scope on get.

## What is not verified

- JWT signature, `exp`, `aud`, or key set
- Token issuer when `ISSUER_URL` is empty
- Environment when the token omits the environment claim
- Split registry, session, and worker routes

Review-profile control and eval set `REQUIRE_AUTH=true` and `ISSUER_URL` from ConfigMap `harness`.
