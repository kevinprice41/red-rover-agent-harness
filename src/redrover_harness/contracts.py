"""Deterministic OpenAPI to Python library signatures."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

GENERATOR_VERSION = "1"
_CAMEL = re.compile(r"([a-z0-9])([A-Z])")


class ContractError(ValueError):
    pass


def emit_library(openapi: dict[str, Any], *, library_id: str, import_name: str) -> dict[str, Any]:
    if str(openapi.get("openapi") or "")[:3] != "3.1":
        raise ContractError("OpenAPI 3.1 is required")
    methods: list[dict[str, Any]] = []
    for path, item in (openapi.get("paths") or {}).items():
        if not isinstance(item, dict):
            continue
        for method, operation in item.items():
            if method.startswith("x-") or not isinstance(operation, dict):
                continue
            operation_id = str(operation.get("operationId") or "")
            if not operation_id:
                raise ContractError(f"{method.upper()} {path} is missing operationId")
            methods.append(
                {
                    "name": _method_name(operation_id),
                    "operationId": operation_id,
                    "httpMethod": method.upper(),
                    "path": path,
                    "parameters": _parameters(operation),
                    "returns": _returns(operation),
                }
            )
    if not methods:
        raise ContractError("OpenAPI document has no operations")
    catalog = {
        "library": library_id,
        "importName": import_name,
        "generator": GENERATOR_VERSION,
        "methods": sorted(methods, key=lambda item: item["name"]),
    }
    catalog["digest"] = _digest(catalog)
    return catalog


def load_openapi(root: Path, relative: str) -> dict[str, Any]:
    path = (root / relative).resolve()
    if root.resolve() not in path.parents and path != root.resolve():
        raise ContractError(f"OpenAPI path {relative} is outside the registry")
    if not path.exists():
        raise ContractError(f"OpenAPI document {relative} is missing")
    return json.loads(path.read_text(encoding="utf-8"))


def _method_name(operation_id: str) -> str:
    leaf = operation_id.split(".")[-1]
    return _CAMEL.sub(r"\1_\2", leaf).replace("-", "_").lower()


def _parameters(operation: dict[str, Any]) -> dict[str, str]:
    params: dict[str, str] = {}
    for item in operation.get("parameters") or []:
        name = _python_name(str(item.get("name") or ""))
        schema = item.get("schema") or {}
        params[name] = _type_name(schema)
    body = ((operation.get("requestBody") or {}).get("content") or {}).get("application/json") or {}
    schema = body.get("schema") or {}
    for key, value in (schema.get("properties") or {}).items():
        params[_python_name(key)] = _type_name(value)
    return params


def _returns(operation: dict[str, Any]) -> str:
    content = (((operation.get("responses") or {}).get("200") or {}).get("content") or {}).get("application/json") or {}
    return _type_name(content.get("schema") or {})


def _type_name(schema: dict[str, Any]) -> str:
    kind = str(schema.get("type") or "object")
    if kind == "array":
        return f"{_type_name(schema.get('items') or {})}[]"
    if kind == "integer":
        return "integer"
    if kind == "boolean":
        return "boolean"
    if kind == "string":
        return "string"
    return "object"


def _python_name(name: str) -> str:
    return _CAMEL.sub(r"\1_\2", name).replace("-", "_").lower()


def _digest(doc: dict[str, Any]) -> str:
    body = {key: value for key, value in doc.items() if key != "digest"}
    payload = json.dumps(body, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()
