"""Request scope. The harness plans over this metadata. It does not interpret the names inside it."""

from __future__ import annotations

from typing import Any


class ScopeError(ValueError):
    pass


def parse_scope(body: dict[str, Any] | None) -> dict[str, Any]:
    payload = dict(body or {})
    if "productId" in payload or "product_id" in payload:
        raise ScopeError("scope is required; productId is not part of the harness contract")
    raw = payload.get("scope")
    if raw is None:
        scope: dict[str, Any] = {}
    elif isinstance(raw, str):
        scope = {"namespace": raw}
    elif isinstance(raw, dict):
        scope = dict(raw)
    else:
        raise ScopeError("scope must be an object")
    if payload.get("generation") is not None and scope.get("generation") is None:
        scope["generation"] = payload.get("generation")
    return normalize_scope(scope)


def normalize_scope(scope: dict[str, Any] | None) -> dict[str, Any]:
    raw = dict(scope or {})
    collections = raw.get("collections") if isinstance(raw.get("collections"), dict) else {}
    tags = raw.get("tags") if isinstance(raw.get("tags"), dict) else {}
    refs = [str(item) for item in (raw.get("refs") or []) if item]
    kinds = [str(item) for item in (raw.get("kinds") or []) if item]
    return {
        "namespace": str(raw.get("namespace") or ""),
        "corpus": str(raw.get("corpus") or ""),
        "generation": raw.get("generation"),
        "kinds": kinds,
        "collections": {
            "read": [str(item) for item in (collections.get("read") or []) if item],
            "write": [str(item) for item in (collections.get("write") or []) if item],
        },
        "refs": refs,
        "query": str(raw.get("query") or ""),
        "band": str(raw.get("band") or ""),
        "layer": str(raw.get("layer") or ""),
        "tags": {str(key): value for key, value in tags.items()},
    }


def namespace_of(scope: dict[str, Any] | None) -> str:
    if not scope:
        return ""
    if isinstance(scope, str):
        return scope
    return str(scope.get("namespace") or "")


def generation_of(scope: dict[str, Any] | None, fallback: Any = None) -> int | None:
    value = None if not scope else scope.get("generation")
    if value is None:
        value = fallback
    if value is None or value == "":
        return None
    return int(value)


def gateway_arguments(scope: dict[str, Any] | None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Map harness scope onto the gateway read. The gateway still names a namespace productId."""
    closed = normalize_scope(scope)
    arguments = dict(extra or {})
    namespace = closed["namespace"]
    if namespace:
        arguments.setdefault("productId", namespace)
    if closed.get("generation") is not None:
        arguments.setdefault("generation", closed["generation"])
    if closed["kinds"] and "kind" not in arguments and len(closed["kinds"]) == 1:
        arguments["kind"] = closed["kinds"][0]
    if closed["query"] and "query" not in arguments:
        arguments["query"] = closed["query"]
    if closed["band"]:
        arguments.setdefault("band", closed["band"])
    if closed["layer"]:
        arguments.setdefault("layer", closed["layer"])
    for key, value in closed["tags"].items():
        arguments.setdefault(key, value)
    arguments["scope"] = arguments.get("scope") or closed
    return arguments
