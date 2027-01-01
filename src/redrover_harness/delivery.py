"""Compare a factory write batch with its declared document targets."""

from __future__ import annotations

import re
import uuid
from typing import Any


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value != "null"


def write_status(namespace: str, expected: Any, written: Any) -> str:
    """Only a complete, versioned batch can advance to publication review."""
    if not namespace or not isinstance(expected, list) or not expected or not isinstance(written, list) or not written:
        return "unverified"
    targets: dict[str, str] = {}
    for item in expected:
        if not isinstance(item, dict) or not _text(item.get("id")) or not _text(item.get("key")):
            return "unverified"
        ident, key = str(item["id"]), str(item["key"])
        local = ident.rsplit(":", 1)[-1]
        if (
            ident != f"doc:product:{namespace}:{local}"
            or ident in targets
            or not re.fullmatch(r"[\w-]+", local)
            or not re.fullmatch(rf"documentation/products/{re.escape(namespace)}/[\w-]+/{re.escape(local)}\.md", key)
        ):
            return "mismatch"
        targets[ident] = key
    if any(isinstance(row, dict) and row.get("accepted") is False for row in written):
        return "rejected"
    for row in written:
        if not isinstance(row, dict) or not _text(row.get("id")) or not _text(row.get("key")):
            return "unverified"
        if targets.pop(str(row["id"]), None) != row["key"] or row.get("receiptMismatch"):
            return "mismatch"
        if row.get("accepted") is not True or not _text(row.get("versionId")):
            return "unverified"
    return "mismatch" if targets else "pending"


def publication_status(response: Any, row: dict[str, Any], generation: int) -> str:
    if not isinstance(response, dict) or type(response.get("generation")) is not int:
        return "unverified"
    if response["generation"] != generation:
        return "pending" if response["generation"] < generation else "mismatch"
    if response.get("projectionVersion", generation) != generation:
        return "mismatch"
    record = response.get("record")
    if not isinstance(record, dict) or not isinstance(record.get("anchor"), dict):
        return "unverified"
    anchor = record["anchor"]
    observed = record.get("id"), anchor.get("key"), anchor.get("versionId")
    if not all(_text(field) for field in observed):
        return "unverified"
    return "verified" if observed == (row["id"], row["key"], row["versionId"]) else "mismatch"


def assigned_id(run: dict[str, Any], namespace: str, prefix: str, index: int) -> str:
    key = f"{namespace}/{run['run_id']}/{run.get('created_at')}/{index}"
    return f"{prefix}-{uuid.uuid5(uuid.NAMESPACE_URL, key).int}"


def evaluate_writes(spec: dict[str, Any], run: dict[str, Any], namespace: str) -> str:
    """Build expected IDs from the evaluation case before looking at the worker rows."""
    targets = spec.get("targets")
    if not isinstance(targets, list) or not targets or not run.get("run_id") or not run.get("created_at"):
        return "unverified"
    if not namespace or run.get("namespace") != namespace:
        return "mismatch"
    expected = []
    for index, target in enumerate(targets):
        if not isinstance(target, dict) or not _text(target.get("collection")) or not _text(target.get("prefix")):
            return "unverified"
        local = assigned_id(run, namespace, str(target["prefix"]), index)
        key = f"documentation/products/{namespace}/{target['collection']}/{local}.md"
        expected.append({"id": f"doc:product:{namespace}:{local}", "key": key})
    steps = (run.get("output") or {}).get("steps")
    name = spec.get("step")
    if not isinstance(steps, dict) or not _text(name) or not isinstance(steps.get(name), dict):
        return "unverified"
    status = write_status(namespace, expected, steps[name].get("written"))
    return "accepted" if status == "pending" else status
