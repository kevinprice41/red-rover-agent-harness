"""Pin a named workflow, or construct a plan from a goal and the gateway."""

from __future__ import annotations

from typing import Any

from redrover_harness.ids import new_id
from redrover_harness.knowledge import Knowledge
from redrover_harness.registry import Registry, RegistryError


class PlanError(ValueError):
    pass


class Planner:
    def __init__(self, registry: Registry, knowledge: Knowledge) -> None:
        self.registry = registry
        self.knowledge = knowledge

    def plan(
        self,
        *,
        goal: str,
        product_id: str,
        generation: int,
        workflow: str | None,
        authorization: str | None = None,
        revision: int = 1,
        plan_id: str | None = None,
    ) -> dict[str, Any]:
        if workflow:
            aligned = self.registry.align(workflow)
            steps = []
            for step in aligned["workflow"].get("steps") or []:
                resolved = self.registry.resolve(step["capability"])
                steps.append(
                    {
                        "id": step["id"],
                        "type": step["type"],
                        "capability": f"{resolved['id']}@{resolved['version']}",
                    }
                )
            citations = self._citations(product_id, generation, authorization)
            return {
                "planId": plan_id or new_id("pln"),
                "revision": revision,
                "goal": goal,
                "productId": product_id,
                "generation": generation,
                "projectionVersion": generation,
                "workflow": f"{aligned['workflow']['id']}@{aligned['workflow']['version']}",
                "steps": steps,
                "skills": [f"{item['id']}@{item['version']}" for item in aligned["skills"]],
                "citations": citations,
                "tools": aligned["tools"],
            }
        return self._from_goal(goal, product_id, generation, authorization, revision, plan_id)

    def _from_goal(
        self,
        goal: str,
        product_id: str,
        generation: int,
        authorization: str | None,
        revision: int,
        plan_id: str | None,
    ) -> dict[str, Any]:
        coverage = self.knowledge.call("coverage", {"productId": product_id, "generation": generation}, authorization)
        validation = self.knowledge.call("get_validation", {"productId": product_id, "generation": generation}, authorization)
        if int(coverage.get("projectionVersion") or 0) != generation:
            raise PlanError(f"generation {generation} is not served")
        citations = list(coverage.get("citations") or [])
        unmet = list(coverage.get("unmetRequirements") or [])
        citations.extend(unmet)
        workflow = "intake.recovery-review@1" if product_id.startswith("intake") else "storefront.offer-review@1"
        if "implement" in goal.lower() or "ready task" in goal.lower() or unmet:
            workflow = "factory.coverage-plan@1"
        try:
            planned = self.plan(
                goal=goal,
                product_id=product_id,
                generation=generation,
                workflow=workflow,
                authorization=authorization,
                revision=revision,
                plan_id=plan_id,
            )
        except RegistryError as exc:
            raise PlanError(str(exc)) from exc
        planned["citations"] = sorted(set(citations + list(planned.get("citations") or [])))
        planned["coverage"] = {"unmetRequirements": unmet, "derived": validation.get("derived")}
        return planned

    def _citations(self, product_id: str, generation: int, authorization: str | None) -> list[str]:
        try:
            coverage = self.knowledge.call("coverage", {"productId": product_id, "generation": generation}, authorization)
        except Exception:
            return []
        return list(coverage.get("citations") or [])
