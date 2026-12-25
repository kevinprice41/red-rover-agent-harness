"""Propose hub documents named by the agent's write collections."""

from __future__ import annotations

import re
from typing import Any

import httpx

from redrover_harness.config import Settings
from redrover_harness.scope import namespace_of, normalize_scope
from redrover_harness.tools import Tools

ID_RE = re.compile(r"\b([A-Z]+)-(\d+)\b")


def local_id(value: Any) -> str:
    text = str(value or "")
    if ":" in text:
        text = text.rsplit(":", 1)[-1]
    return text


def collect_ids(*groups: Any) -> set[str]:
    found: set[str] = set()
    for group in groups:
        if isinstance(group, dict):
            for key in ("localId", "id", "name"):
                ident = local_id(group.get(key))
                if ident:
                    found.add(ident)
            for nested in group.values():
                found.update(collect_ids(nested))
        elif isinstance(group, list):
            for item in group:
                found.update(collect_ids(item))
        elif isinstance(group, str):
            ident = local_id(group)
            if ID_RE.fullmatch(ident):
                found.add(ident)
            else:
                for match in ID_RE.finditer(group):
                    found.add(match.group(0))
    return found


def next_id(prefix: str, existing: set[str]) -> str:
    highest = 0
    for item in existing:
        match = ID_RE.fullmatch(item)
        if match and match.group(1) == prefix:
            highest = max(highest, int(match.group(2)))
    return f"{prefix}-{highest + 1:02d}"


def hub_ids(settings: Settings, namespace: str, authorization: str | None) -> set[str]:
    if not settings.document_hub_url or not namespace:
        return set()
    headers = {}
    if authorization:
        headers["authorization"] = (
            authorization if authorization.lower().startswith("bearer ") else f"Bearer {authorization}"
        )
    try:
        response = httpx.get(
            f"{settings.document_hub_url.rstrip('/')}/v1/products/{namespace}",
            headers=headers,
            timeout=10.0,
        )
        response.raise_for_status()
    except Exception:
        return set()
    body = response.json()
    found: set[str] = set()
    for docs in (body.get("collections") or {}).values():
        found.update(collect_ids(docs))
    return found


def _answer_text(answers: dict[str, Any] | None, goal: str) -> str:
    if not answers:
        return goal
    return str(answers.get("excerpt") or answers.get("answer") or goal)


def _writes(agent: dict[str, Any]) -> list[dict[str, str]]:
    writes = agent.get("writes")
    if isinstance(writes, list) and writes:
        rows = []
        for item in writes:
            if isinstance(item, dict) and item.get("collection"):
                rows.append(
                    {
                        "collection": str(item["collection"]),
                        "type": str(item.get("type") or item["collection"]),
                        "prefix": str(item.get("prefix") or "DOC"),
                    }
                )
            elif isinstance(item, str):
                rows.append({"collection": item, "type": item, "prefix": "DOC"})
        return rows
    collections = ((agent.get("collections") or {}).get("write") or [])
    return [{"collection": str(item), "type": str(item), "prefix": "DOC"} for item in collections]


def propose_documents(
    *,
    tools: Tools,
    settings: Settings,
    agent: dict[str, Any],
    scope: dict[str, Any],
    goal: str,
    answers: dict[str, Any] | None,
    prior: dict[str, Any],
    authorization: str | None,
) -> list[dict[str, Any]]:
    closed = normalize_scope(scope)
    namespace = namespace_of(closed)
    corpus = closed.get("corpus") or ("product" if namespace else "foundation")
    existing = collect_ids(prior)
    existing.update(hub_ids(settings, namespace, authorization))
    excerpt = _answer_text(answers, goal)
    written: list[dict[str, Any]] = []
    for spec in _writes(agent):
        local = next_id(spec["prefix"], existing)
        collection = spec["collection"]
        key = f"documentation/{corpus}/{namespace}/{collection}/{local}.md" if namespace else f"documentation/{corpus}/{collection}/{local}.md"
        raw = f"""---
id: {local}
type: {spec["type"]}
name: {goal}
status: draft
schemaVersion: "1.0"
---

# {goal}

## statement

{excerpt}
"""
        receipt: dict[str, Any]
        try:
            receipt = tools.invoke(
                "document.propose@1",
                {"key": key, "raw": raw, "scope": closed, "collection": collection},
                authorization,
            )
        except Exception as exc:
            receipt = {"tool": "document.propose", "accepted": False, "reason": str(exc)}
        written.append(
            {
                "id": f"doc:{corpus}:{namespace}:{local}" if namespace else f"doc:{corpus}:{local}",
                "localId": local,
                "name": goal,
                "collection": collection,
                "key": key,
                "accepted": bool(receipt.get("accepted")),
                "reason": receipt.get("reason"),
            }
        )
        existing.add(local)
    return written
