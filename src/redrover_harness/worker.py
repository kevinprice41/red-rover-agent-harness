"""Review worker. Executes one pinned step. No AWS identity. No Loom write."""

from __future__ import annotations

from typing import Any

from redrover_harness.config import Settings
from redrover_harness.ids import new_id
from redrover_harness.registry import Registry
from redrover_harness.tools import Tools


class Worker:
    def __init__(self, settings: Settings, registry: Registry, tools: Tools) -> None:
        self.settings = settings
        self.registry = registry
        self.tools = tools

    def execute(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        attempt_id = new_id("atm")
        step_type = step["type"]
        if step_type == "tool":
            result = self._tool(step, run, prior)
        elif step_type == "agent":
            result = self._agent(step, run, prior)
        elif step_type == "think":
            result = self._think(step, run, prior)
        elif step_type == "condition":
            result = self._condition(step, prior)
        elif step_type == "replan":
            result = {"replan": True}
        else:
            raise ValueError(f"unknown step type {step_type}")
        return {"attemptId": attempt_id, "stepId": step["id"], "status": "completed", "result": result}

    def _tool(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        arguments = dict(run.get("input") or {})
        arguments["productId"] = run["product_id"]
        arguments["generation"] = run["generation"]
        if prior.get("load"):
            entity = (prior["load"].get("entity") or {})
            arguments.setdefault("draftId", entity.get("id"))
            arguments.setdefault("entityId", entity.get("id"))
        if prior.get("resolve"):
            entity = prior["resolve"].get("entity") or {}
            arguments.setdefault("sku", entity.get("sku"))
            arguments.setdefault("offerId", entity.get("offerId"))
        if prior.get("read"):
            entity = prior["read"].get("entity") or {}
            arguments.setdefault("offerId", entity.get("id"))
            arguments.setdefault("entityId", entity.get("id"))
        if step["id"] == "present":
            decide = prior.get("decide") or {}
            arguments.update(decide.get("selection") or {})
        if step["capability"].startswith("get_context"):
            arguments.setdefault("hubId", "doc:product:intake-recovery:FLOW-03")
        return self.tools.invoke(step["capability"], arguments, run.get("token"))

    def _agent(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        agent = self.registry.resolve(step["capability"])
        allowed = set(agent.get("tools") or [])
        if not self.settings.bedrock_enabled and agent.get("modelAlias"):
            raise RuntimeError("bedrock is off; agent steps that require a model are refused")
        selection = {
            "component": "OfferCard" if run["product_id"] == "store-pickup" else "RecoveryCard",
            "version": "1.0.0",
            "entityId": ((prior.get("read") or prior.get("load") or {}).get("entity") or {}).get("id")
            or (run.get("input") or {}).get("draftId")
            or "drf_01",
        }
        return {
            "agent": f"{agent['id']}@{agent['version']}",
            "allowedTools": sorted(allowed),
            "selection": selection,
            "statement": f"{agent['name']} completed {run['goal']}",
        }

    def _think(self, step: dict[str, Any], run: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.bedrock_enabled:
            raise RuntimeError("bedrock is off; think steps are refused")
        return {"thought": run["goal"], "prior": list(prior)}

    def _condition(self, step: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        predicate = step.get("predicate") or "true"
        return {"predicate": predicate, "branch": True, "prior": list(prior)}
