"""Tool execution. Facts come from MCP or fixtures. Knowledge comes from the gateway."""

from __future__ import annotations

from typing import Any

import httpx

from redrover_harness.config import Settings
from redrover_harness.knowledge import FIXTURES, Knowledge


class ToolError(RuntimeError):
    pass


class Tools:
    def __init__(self, settings: Settings, knowledge: Knowledge) -> None:
        self.settings = settings
        self.knowledge = knowledge

    def invoke(self, capability: str, arguments: dict[str, Any], authorization: str | None = None) -> dict[str, Any]:
        name = capability.split("@", 1)[0]
        if name in {"get_context", "get_document", "coverage", "get_validation", "get_neighborhood", "get_symbol"}:
            return self.knowledge.call(name if name != "get_symbol" else "get_document", arguments, authorization)
        if name == "document.propose":
            return self._propose(arguments, authorization)
        if name == "experience.select":
            return self._select(arguments)
        if name in {"offer.read", "draft.read", "variant.lookup", "stock.read"}:
            return self._domain(name, arguments, authorization)
        if name == "compare_stock":
            return self._compare_stock(arguments, authorization)
        raise ToolError(f"tool {capability} is not registered on this worker")

    def _domain(self, name: str, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        if self.settings.mcp_base_url:
            return self._mcp(name, arguments, authorization)
        product_id = str(arguments.get("productId") or "")
        fixture = FIXTURES.get(product_id) or {}
        if name == "draft.read":
            draft_id = str(arguments.get("draftId") or "drf_01")
            draft = (fixture.get("drafts") or {}).get(draft_id)
            if not draft:
                raise ToolError(f"draft {draft_id} not found")
            return {"tool": name, "entity": draft}
        if name == "variant.lookup":
            sku = str(arguments.get("sku") or arguments.get("query") or "SKU-01")
            variant = (fixture.get("variants") or {}).get(sku)
            if not variant:
                raise ToolError(f"variant {sku} not found")
            return {"tool": name, "entity": variant}
        if name in {"offer.read", "stock.read"}:
            offer_id = str(arguments.get("offerId") or "OFF-01")
            offer = (fixture.get("offers") or {}).get(offer_id)
            if not offer:
                raise ToolError(f"offer {offer_id} not found")
            return {"tool": name, "entity": offer}
        raise ToolError(name)

    def _mcp(self, name: str, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        headers = {"content-type": "application/json"}
        if authorization:
            headers["authorization"] = authorization if authorization.lower().startswith("bearer ") else f"Bearer {authorization}"
        product_id = str(arguments.get("productId") or "")
        server = "intake-mcp" if product_id.startswith("intake") else "storefront-mcp"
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
        response = httpx.put(
            f"{self.settings.document_hub_url.rstrip('/')}/v1/documents",
            json=arguments,
            headers=headers,
            timeout=10.0,
        )
        response.raise_for_status()
        return {"tool": "document.propose", "accepted": True, "receipt": response.json()}

    def _select(self, arguments: dict[str, Any]) -> dict[str, Any]:
        component = str(arguments.get("component") or "RecoveryCard")
        version = str(arguments.get("version") or "1.0.0")
        entity_id = str(arguments.get("entityId") or arguments.get("draftId") or "drf_01")
        selection = {"component": component, "version": version, "entityId": entity_id}
        if "price" in arguments or "props" in arguments:
            selection["discarded"] = True
        return {"tool": "experience.select", "selection": selection}

    def _compare_stock(self, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        offer = self._domain("stock.read", arguments, authorization)
        units = int((offer.get("entity") or {}).get("units") or 0)
        return {"tool": "compare_stock", "empty": units == 0, "units": units}
