"""Knowledge reads. The gateway is the cluster path. Local fixtures stand in."""

from __future__ import annotations

from typing import Any

import httpx

from redrover_harness.config import Settings

FIXTURES: dict[str, dict[str, Any]] = {
    "intake-recovery": {
        "generation": 42,
        "projectionVersion": 42,
        "coverage": {
            "unmetRequirements": [],
            "citations": ["doc:product:intake-recovery:FLOW-03", "doc:product:intake-recovery:REQ-014"],
        },
        "validation": {"derived": "ready", "findings": []},
        "documents": {
            "doc:product:intake-recovery:FLOW-03": {
                "id": "doc:product:intake-recovery:FLOW-03",
                "name": "Resume the saved draft",
                "markdown": "The owner resumes from the application list.",
            },
            "doc:foundation:2026.12:ADR-OWNERSHIP": {
                "id": "doc:foundation:2026.12:ADR-OWNERSHIP",
                "name": "Owner-only resume",
                "markdown": "A caller may resume only a draft they own.",
            },
        },
        "drafts": {
            "drf_01": {
                "id": "drf_01",
                "owner": "usr_17",
                "status": "saved",
                "step": "household",
                "productId": "intake-recovery",
            }
        },
    },
    "store-pickup": {
        "generation": 7,
        "projectionVersion": 7,
        "coverage": {"unmetRequirements": ["doc:product:store-pickup:REQ-02"], "citations": ["doc:product:store-pickup:REQ-02"]},
        "validation": {"derived": "ready", "findings": []},
        "documents": {},
        "offers": {
            "OFF-01": {"id": "OFF-01", "sku": "SKU-01", "productId": "P-100", "price": 12.5, "units": 0},
        },
        "variants": {"SKU-01": {"sku": "SKU-01", "productId": "P-100", "offerId": "OFF-01"}},
    },
}


class Knowledge:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def current_generation(self, product_id: str, authorization: str | None = None) -> int:
        if self.settings.gateway_url:
            payload = self._tool("coverage", {"productId": product_id}, authorization)
            return int(payload.get("projectionVersion") or payload.get("generation") or 0)
        fixture = FIXTURES.get(product_id) or {}
        return int(fixture.get("generation") or 1)

    def call(self, tool: str, arguments: dict[str, Any], authorization: str | None = None) -> dict[str, Any]:
        if self.settings.gateway_url:
            return self._tool(tool, arguments, authorization)
        return self._fixture(tool, arguments)

    def _tool(self, tool: str, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        headers = {"content-type": "application/json"}
        if authorization:
            headers["authorization"] = authorization if authorization.lower().startswith("bearer ") else f"Bearer {authorization}"
        response = httpx.post(
            f"{self.settings.gateway_url.rstrip('/')}/v1/tools/{tool}",
            json=arguments,
            headers=headers,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()

    def _fixture(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        product_id = str(arguments.get("productId") or "")
        fixture = FIXTURES.get(product_id)
        if not fixture:
            raise KeyError(product_id)
        generation = int(arguments.get("generation") or fixture["generation"])
        if generation > int(fixture["generation"]):
            raise ValueError(f"generation {generation} is invisible")
        base = {"productId": product_id, "generation": generation, "projectionVersion": generation, "source": "fixture"}
        if tool == "coverage":
            return {**base, **fixture["coverage"]}
        if tool == "get_validation":
            return {**base, **fixture["validation"]}
        if tool in {"get_context", "get_document"}:
            hub_id = str(arguments.get("hubId") or arguments.get("id") or "")
            document = (fixture.get("documents") or {}).get(hub_id)
            if not document:
                raise KeyError(hub_id)
            return {**base, **document}
        if tool == "get_neighborhood":
            return {**base, "edges": []}
        raise ValueError(f"unsupported knowledge tool {tool}")
