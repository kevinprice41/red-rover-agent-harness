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


def propose_authored_documents(tools, agent, run, drafts):
    """Validate the whole batch before proposing each selected, run-owned draft."""
    import json
    import uuid

    if not isinstance(drafts, list) or not drafts:
        raise ValueError("Expected one or more authored document proposals")
    specs = {item["collection"]: item for item in _writes(agent)}
    namespace = namespace_of(run["scope"])
    if not re.fullmatch(r"[\w-]+", namespace):
        raise ValueError("A product namespace is required")
    prepared = []
    aliases = {}
    for index, draft in enumerate(drafts):
        if not isinstance(draft, dict) or draft.get("collection") not in specs:
            raise ValueError("Document collection outside the agent write contract")
        if not all(isinstance(draft.get(field), str) and draft[field].strip() for field in ("name", "body")):
            raise ValueError("Authored documents require a name and Markdown body")
        spec = specs[draft["collection"]]
        key = f"{namespace}/{run['run_id']}/{run.get('created_at')}/{index}"
        local = f"{spec['prefix']}-{uuid.uuid5(uuid.NAMESPACE_URL, key).int}"
        aliases[f"$draft{index + 1}"] = local
        prepared.append((draft, spec, local))
    payloads = []
    for draft, spec, local in prepared:
        collection = spec["collection"]
        links = draft.get("links", {})
        if not isinstance(links, dict):
            raise ValueError("Document links must be an object")
        fields = []
        for predicate, targets in links.items():
            if predicate not in agent.get("documentPredicates", []) or not isinstance(targets, list):
                raise ValueError("Undeclared document link")
            if any(not isinstance(t, str) or not t or (t.startswith("$") and t not in aliases) for t in targets):
                raise ValueError("Invalid document link target")
            fields.append(f"{predicate}: {json.dumps([aliases.get(t, t) for t in targets])}")
        header = ["---", f"id: {local}", f"type: {spec['type']}", f"name: {json.dumps(draft['name'])}",
                  "status: draft", 'schemaVersion: "1.0"', *fields, "---"]
        raw = "\n".join(header) + "\n\n" + draft["body"].rstrip() + "\n"
        key = f"documentation/products/{namespace}/{collection}/{local}.md"
        payloads.append((local, draft, {"key": key, "raw": raw, "stage": agent.get("stage"), "scope": run["scope"], "collection": collection}))
    written = []
    for local, draft, payload in payloads:
        try:
            receipt = tools.invoke("document.propose@1", payload, run.get("token"))
        except Exception as exc:
            receipt = {"accepted": False, "reason": str(exc)}
        written.append({"id": f"doc:product:{namespace}:{local}", "localId": local, "name": draft["name"],
                        "collection": draft["collection"], "key": payload["key"], "accepted": bool(receipt.get("accepted")),
                        "versionId": (receipt.get("receipt") or {}).get("versionId"), "reason": receipt.get("reason")})
    return written
