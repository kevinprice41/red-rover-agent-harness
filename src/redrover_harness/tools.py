"""Tool execution. Facts come from MCP or fixtures. Knowledge comes from the gateway."""

from __future__ import annotations

from typing import Any

import httpx

from redrover_harness.config import Settings
from redrover_harness.knowledge import FIXTURES, Knowledge
from redrover_harness.web import WebError, WebResearch
from redrover_harness.workspace import Workspace, WorkspaceError


class ToolError(RuntimeError):
    pass


class Tools:
    def __init__(self, settings: Settings, knowledge: Knowledge) -> None:
        self.settings = settings
        self.knowledge = knowledge
        self.web = WebResearch(settings)
        self.workspace = Workspace()
        self.scripts = None

    def invoke(self, capability: str, arguments: dict[str, Any], authorization: str | None = None) -> dict[str, Any]:
        name = capability.split("@", 1)[0]
        if name in {
            "get_context",
            "get_document",
            "coverage",
            "get_validation",
            "get_neighborhood",
            "get_symbol",
            "search",
            "query_stage",
            "traverse",
            "analyze_impact",
            "get_provenance",
        }:
            return self.knowledge.call(name if name != "get_symbol" else "get_document", arguments, authorization)
        if name == "registry.query":
            return self.knowledge.call("query_registry", arguments, authorization)
        if name == "registry.get":
            return self.knowledge.call("get_registry_entry", arguments, authorization)
        if name == "web.search":
            return self._web_search(arguments)
        if name == "web.fetch":
            return self._web_fetch(arguments)
        if name == "code.evaluate":
            return self._code_evaluate(arguments, authorization)
        if name == "discovery.interview":
            return self._interview(arguments)
        if name == "document.propose":
            return self._propose(arguments, authorization)
        if name == "ontology.read":
            return self._ontology_read(arguments, authorization)
        if name == "ontology.propose":
            return self._ontology_propose(arguments, authorization)
        if name in {"workspace.read", "workspace.patch", "workspace.diff", "verify.run"}:
            return self._workspace(name, arguments)
        if name == "experience.select":
            return self._select(arguments)
        if name in {"item.read", "record.read", "item.lookup", "inventory.read"}:
            return self._domain(name, arguments, authorization)
        if self.scripts and name in {"compare_inventory", "collect_web_sources"}:
            return self.scripts(capability, arguments, authorization)
        if name == "compare_inventory":
            return self._compare_inventory(arguments, authorization)
        if name == "collect_web_sources":
            return self._collect_web_sources(arguments, authorization)
        raise ToolError(f"tool {capability} is not registered on this worker")

    def _domain(self, name: str, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        if self.settings.mcp_base_url:
            return self._mcp(name, arguments, authorization)
        product_id = str(arguments.get("namespace") or arguments.get("productId") or "")
        fixture = FIXTURES.get(product_id) or {}
        if name == "record.read":
            record_id = str(arguments.get("recordId") or arguments.get("draftId") or "rec_01")
            record = (fixture.get("records") or {}).get(record_id)
            if not record:
                raise ToolError(f"record {record_id} not found")
            return {"tool": name, "entity": record}
        if name == "item.lookup":
            sku = str(arguments.get("sku") or arguments.get("query") or "SKU-01")
            variant = (fixture.get("variants") or {}).get(sku)
            if not variant:
                raise ToolError(f"item {sku} not found")
            return {"tool": name, "entity": variant}
        if name in {"item.read", "inventory.read"}:
            item_id = str(arguments.get("itemId") or arguments.get("offerId") or "ITEM-01")
            item = (fixture.get("items") or {}).get(item_id)
            if not item:
                raise ToolError(f"item {item_id} not found")
            return {"tool": name, "entity": item}
        raise ToolError(name)

    def _mcp(self, name: str, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        headers = {"content-type": "application/json"}
        if authorization:
            headers["authorization"] = authorization if authorization.lower().startswith("bearer ") else f"Bearer {authorization}"
        namespace = str(arguments.get("namespace") or arguments.get("productId") or "")
        server = f"{namespace}-mcp" if namespace else "platform-mcp"
        response = httpx.post(
            f"{self.settings.mcp_base_url.rstrip('/')}/{server}/tools/{name}",
            json=arguments,
            headers=headers,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    def _propose(self, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        if not self.settings.document_hub_url:
            return {
                "tool": "document.propose",
                "accepted": False,
                "reason": "document service is not configured",
                "proposal": arguments,
            }
        headers = {"content-type": "application/json"}
        if authorization:
            headers["authorization"] = authorization if authorization.lower().startswith("bearer ") else f"Bearer {authorization}"
        payload = dict(arguments)
        response = httpx.put(
            f"{self.settings.document_hub_url.rstrip('/')}/v1/documents",
            json=payload,
            headers=headers,
            timeout=10.0,
        )
        response.raise_for_status()
        return {"tool": "document.propose", "accepted": True, "receipt": response.json()}

    def _ontology_read(self, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        payload = dict(arguments)
        scope = payload.get("scope") if isinstance(payload.get("scope"), dict) else {}
        payload["productId"] = payload.get("productId") or payload.get("namespace") or scope.get("namespace")
        result = self.knowledge.call("get_ontology", payload, authorization)
        result["tool"] = "ontology.read"
        return result

    def _ontology_propose(self, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        key = str(arguments.get("key") or "")
        if key.startswith("documentation/foundation/") or "foundation" in str(arguments.get("layer") or ""):
            return {
                "tool": "ontology.propose",
                "accepted": False,
                "reason": "Foundation ontology is immutable",
                "proposal": arguments,
            }
        if not self.settings.document_hub_url:
            return {
                "tool": "ontology.propose",
                "accepted": False,
                "reason": "document service is not configured",
                "proposal": arguments,
            }
        headers = {"content-type": "application/json"}
        if authorization:
            headers["authorization"] = authorization if authorization.lower().startswith("bearer ") else f"Bearer {authorization}"
        scope = arguments.get("scope") if isinstance(arguments.get("scope"), dict) else {}
        product_id = str(arguments.get("productId") or arguments.get("namespace") or scope.get("namespace") or "")
        payload: dict[str, Any] = {"productId": product_id, "key": key or None}
        if isinstance(arguments.get("object"), dict):
            payload["object"] = arguments["object"]
        elif isinstance(arguments.get("objects"), dict):
            payload["objects"] = arguments["objects"]
        else:
            raw = arguments.get("raw")
            if not raw and isinstance(arguments.get("extension"), dict):
                import json

                raw = json.dumps(arguments["extension"])
            payload["raw"] = raw or ""
        response = httpx.put(
            f"{self.settings.document_hub_url.rstrip('/')}/v1/ontology",
            json=payload,
            headers=headers,
            timeout=10.0,
        )
        if response.status_code >= 400:
            return {
                "tool": "ontology.propose",
                "accepted": False,
                "reason": response.text,
                "proposal": arguments,
            }
        return {"tool": "ontology.propose", "accepted": True, "receipt": response.json()}

    def _select(self, arguments: dict[str, Any]) -> dict[str, Any]:
        component = str(arguments.get("component") or arguments.get("harnessId") or "CMP-01")
        version = str(arguments.get("version") or "1.0.0")
        entity_id = str(arguments.get("entityId") or arguments.get("recordId") or arguments.get("draftId") or "rec_01")
        selection = {"component": component, "version": version, "entityId": entity_id}
        if "price" in arguments or "props" in arguments:
            selection["discarded"] = True
        return {"tool": "experience.select", "selection": selection}

    def _web_search(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.web.search(arguments)
        except WebError as exc:
            raise ToolError(str(exc)) from exc

    def _web_fetch(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.web.fetch(arguments)
        except WebError as exc:
            raise ToolError(str(exc)) from exc

    def _code_evaluate(self, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        product_id = str(arguments.get("namespace") or arguments.get("productId") or "")
        generation = arguments.get("generation")
        symbols = []
        try:
            coverage = self.knowledge.call("coverage", {"scope": arguments.get("scope"), "productId": product_id, "generation": generation}, authorization)
            symbols = list(coverage.get("citations") or [])
        except Exception:
            symbols = []
        return {
            "tool": "code.evaluate",
            "productId": product_id,
            "question": str(arguments.get("question") or arguments.get("goal") or "evaluate the current codebase for a refactor"),
            "symbols": symbols,
            "findings": [
                {
                    "id": "CODE-1",
                    "statement": "Existing symbols and specifications name the behavior a refactor must keep.",
                    "evidence": symbols[:3],
                }
            ],
        }

    def _interview(self, arguments: dict[str, Any]) -> dict[str, Any]:
        answers = arguments.get("answers") if isinstance(arguments.get("answers"), dict) else {}
        question = str(arguments.get("question") or arguments.get("goal") or "What information does this run still need?")
        excerpt = ""
        if answers:
            excerpt = str(answers.get("excerpt") or answers.get("answer") or "")
        return {
            "tool": "discovery.interview",
            "question": question,
            "answers": answers,
            "kind": "interview",
            "excerpt": excerpt,
        }

    def _compare_inventory(self, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        item = self._domain("inventory.read", arguments, authorization)
        units = int((item.get("entity") or {}).get("units") or 0)
        return {"tool": "compare_inventory", "empty": units == 0, "units": units}

    def _workspace(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        run_id = str(arguments.get("runId") or arguments.get("run_id") or "")
        if not run_id:
            raise ToolError("workspace tools require a run id")
        files = arguments.get("workspace") if isinstance(arguments.get("workspace"), dict) else None
        self.workspace.bind(run_id, {str(key): str(value) for key, value in (files or {}).items()} if files else None)
        try:
            if name == "workspace.read":
                return self.workspace.read(run_id, str(arguments.get("path") or ""))
            if name == "workspace.patch":
                return self.workspace.patch(run_id, str(arguments.get("path") or ""), str(arguments.get("content") or ""))
            if name == "workspace.diff":
                path = arguments.get("path")
                return self.workspace.diff(run_id, str(path) if path else None)
            return self.workspace.verify(
                run_id,
                str(arguments.get("check") or "present"),
                str(arguments.get("path")) if arguments.get("path") else None,
            )
        except WorkspaceError as exc:
            raise ToolError(str(exc)) from exc

    def _collect_web_sources(self, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        search = self._web_search(arguments)
        sources = []
        for hit in search.get("hits") or []:
            url = str(hit.get("url") or "")
            if not url:
                continue
            page = self._web_fetch({"url": url})
            sources.append({"title": page.get("title"), "url": page.get("url"), "excerpt": page.get("excerpt"), "kind": "web"})
        return {"tool": "collect_web_sources", "sources": sources}
