"""Compare a single factory step with its declared document targets."""

from __future__ import annotations

import re


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and value != "null"


def write_status(namespace, expected, written):
    """Only a complete, versioned batch can advance to publication review."""
    if not namespace or not isinstance(expected, list) or not expected or not isinstance(written, list) or not written:
        return "unverified"
    targets = {}
    for item in expected:
        if not isinstance(item, dict) or not _text(item.get("id")) or not _text(item.get("key")):
            return "unverified"
        ident, key = item["id"], item["key"]
        local = ident.rsplit(":", 1)[-1]
        if (ident != f"doc:product:{namespace}:{local}" or ident in targets
                or not re.fullmatch(r"[\w-]+", local)
                or not re.fullmatch(rf"documentation/products/{re.escape(namespace)}/[\w-]+/{re.escape(local)}\.md", key)):
            return "mismatch"
        targets[ident] = key
    if any(isinstance(row, dict) and row.get("accepted") is False for row in written):
        return "rejected"
    for row in written:
        if not isinstance(row, dict) or not _text(row.get("id")) or not _text(row.get("key")):
            return "unverified"
        if targets.pop(row["id"], None) != row["key"] or row.get("receiptMismatch"):
            return "mismatch"
        if row.get("accepted") is not True or not _text(row.get("versionId")):
            return "unverified"
    return "mismatch" if targets else "pending"

def publication_status(response, row, generation):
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
