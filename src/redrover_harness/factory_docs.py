"""Propose hub documents named by the agent's write collections."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from redrover_harness.delivery import assigned_id
from redrover_harness.scope import namespace_of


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


def _validate_types(requested):
    if not isinstance(requested, list) or not requested or not all(isinstance(t, str) and t.strip() for t in requested):
        raise ValueError("documentTypes must be a non-empty list of document types")


def propose_documents(tools, agent, run, answers):
    """Narrow the agent's write contract before building any product keys."""
    specs = _writes(agent)
    inputs = run.get("input") or {}
    if "documentTypes" in inputs:
        requested = inputs["documentTypes"]
        _validate_types(requested)
        selected = [item for item in specs if item["type"] in requested]
        if len(set(requested)) != len(requested) or sorted(item["type"] for item in selected) != sorted(requested):
            raise ValueError("Expected distinct types from the agent write contract")
        specs = selected
    goal = run["goal"]
    drafts = [{"name": goal, "body": "## statement\n\n" + _answer_text(answers, goal),
               "collection": spec["collection"]} for spec in specs]
    return propose_authored_documents(tools, agent, run, drafts, preview="documentTypes" not in inputs)


def propose_authored_documents(tools, agent, run, drafts, *, preview=False):
    """Validate the whole batch before proposing each selected, run-owned draft."""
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
        local = assigned_id(run, namespace, spec["prefix"], index)
        aliases[f"$draft{index + 1}"] = local
        prepared.append((draft, spec, local))
    inputs = run.get("input") or {}
    if "documentTypes" in inputs:
        _validate_types(inputs["documentTypes"])
        if sorted(inputs["documentTypes"]) != sorted(spec["type"] for _, spec, _ in prepared):
            raise ValueError("Drafts do not match the requested documentTypes")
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
    expected = [] if preview else [{"id": f"doc:product:{namespace}:{local}", "key": payload["key"]} for local, _, payload in payloads]
    written = []
    for local, draft, payload in payloads:
        row = {"id": f"doc:product:{namespace}:{local}", "localId": local, "name": draft["name"],
               "collection": draft["collection"], "key": payload["key"]}
        written.append(row)
        if preview:
            row["preview"] = True
            continue
        try:
            result = tools.invoke("document.propose@1", payload, run.get("token"))
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            result = {"accepted": False if 400 <= code < 500 and code != 408 else None, "reason": f"Hub HTTP {code}"}
        except (httpx.RequestError, ValueError):
            result = {"accepted": None, "reason": "No usable Hub receipt"}
        result = result if isinstance(result, dict) else {}
        accepted = result.get("accepted")
        row.update(accepted=accepted if isinstance(accepted, bool) else None, reason=result.get("reason"))
        receipt = result.get("receipt")
        if accepted is not True or not isinstance(receipt, dict):
            continue
        document = receipt.get("document")
        if isinstance(document, dict) and document.get("id") and receipt.get("key"):
            if document["id"] != row["id"] or receipt["key"] != row["key"]:
                row["receiptMismatch"] = True
            else:
                row["versionId"] = receipt.get("versionId")
    return expected, written
