"""Dial the request scope, then pin a plan from that closed working set."""

from __future__ import annotations

from typing import Any

from redrover_harness.auth import AuthError, allowed_collections, current_access
from redrover_harness.ids import new_id
from redrover_harness.knowledge import Knowledge
from redrover_harness.registry import Registry, RegistryError
from redrover_harness.scope import gateway_arguments, namespace_of, normalize_scope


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
        scope: dict[str, Any],
        generation: int,
        workflow: str | None,
        authorization: str | None = None,
        revision: int = 1,
        plan_id: str | None = None,
        code_mode: str | None = None,
    ) -> dict[str, Any]:
        self.registry.refresh()
        with self.registry.pin() as digest:
            plan = self._plan(goal=goal, scope=scope, generation=generation, workflow=workflow, authorization=authorization,
                              revision=revision, plan_id=plan_id, code_mode=code_mode)
            return {**plan, "catalogDigest": digest}

    def _plan(
        self,
        *,
        goal: str,
        scope: dict[str, Any],
        generation: int,
        workflow: str | None,
        authorization: str | None = None,
        revision: int = 1,
        plan_id: str | None = None,
        code_mode: str | None = None,
    ) -> dict[str, Any]:
        closed = normalize_scope(scope)
        closed["generation"] = generation
        named = code_mode or workflow
        dialed = self._dial_agent(closed, named)
        ref = named or self._select(goal, closed, dialed)
        if not ref:
            raise PlanError("no capability in the dialed scope matches this goal")
        if named and not self._in_scope(named, closed):
            raise PlanError(f"{named} is outside the dialed scope")
        try:
            aligned = self.registry.align(ref)
        except AuthError:
            raise
        except RegistryError as exc:
            raise PlanError(str(exc)) from exc
        aligned = self._intersect(aligned)
        steps = self._produce_steps(aligned)
        citations = self._citations(closed, generation, authorization)
        skills = aligned["skills"]
        skill_refs = [f"{item['id']}@{item['version']}" if isinstance(item, dict) else str(item) for item in skills]
        code_modes = list(aligned.get("codeMode") or [])
        if aligned["workflow"].get("kind") == "codeMode":
            code_modes = [f"{aligned['workflow']['id']}@{aligned['workflow']['version']}"]
        collections = dialed.get("collections") or aligned["workflow"].get("collections") or {}
        if not collections.get("read") and not collections.get("write"):
            agent_ref = next(iter(aligned.get("agents") or []), None)
            if agent_ref:
                collections = self.registry.resolve(agent_ref).get("collections") or collections
        collections = self._filter_collections(closed, collections)
        return {
            "planId": plan_id or new_id("pln"),
            "revision": revision,
            "goal": goal,
            "scope": closed,
            "generation": generation,
            "projectionVersion": generation,
            "workflow": f"{aligned['workflow']['id']}@{aligned['workflow']['version']}",
            "recipe": f"{aligned['workflow']['id']}@{aligned['workflow']['version']}",
            "produced": True,
            "steps": steps,
            "skills": skill_refs,
            "citations": citations,
            "tools": aligned.get("tools") or [],
            "codeMode": code_modes,
            "contracts": aligned.get("contracts") or [],
            "libraries": aligned.get("libraries") or [],
            "scripts": aligned.get("scripts") or [],
            "collections": collections,
            "queries": dialed.get("queries") or [],
            "gates": list(aligned["workflow"].get("gates") or []),
            "stage": aligned["workflow"].get("stage") or self.registry.resolve(ref).get("stage"),
        }

    def _dial_agent(self, closed: dict[str, Any], named: str | None) -> dict[str, Any]:
        if named:
            try:
                meta = self.registry.resolve(named if "@" in named else named)
            except (RegistryError, AuthError):
                meta = {}
            agent_scope = dict(closed)
            item_scope = str(meta.get("scope") or "")
            if item_scope and not agent_scope.get("namespace"):
                agent_scope["namespace"] = item_scope
            collections = meta.get("collections") or {}
            if collections:
                agent_scope["collections"] = {
                    "read": list(collections.get("read") or []),
                    "write": list(collections.get("write") or []),
                }
            return self.registry.dial(agent_scope, ref=named)
        return self.registry.dial(closed, ref=named)

    def _intersect(self, aligned: dict[str, Any]) -> dict[str, Any]:
        access = current_access()
        if access is None or access.unrestricted:
            return aligned
        tools = [ref for ref in aligned.get("tools") or [] if self._allowed_ref(ref)]
        skills = [item for item in aligned.get("skills") or [] if self._allowed_skill(item)]
        pinned = [ref for ref in aligned.get("pinned") or [] if self._allowed_ref(ref)]
        workflow = dict(aligned.get("workflow") or {})
        steps = []
        for step in workflow.get("steps") or []:
            if self._allowed_ref(str(step.get("capability") or "")):
                steps.append(step)
        workflow["steps"] = steps
        return {**aligned, "tools": tools, "skills": skills, "pinned": pinned, "workflow": workflow}

    def _allowed_ref(self, ref: str) -> bool:
        try:
            self.registry.resolve(ref if "@" in ref else f"{ref}@1")
            return True
        except (AuthError, RegistryError):
            return False

    def _allowed_skill(self, item: Any) -> bool:
        ref = f"{item['id']}@{item['version']}" if isinstance(item, dict) else str(item)
        return self._allowed_ref(ref)

    def _filter_collections(self, scope: dict[str, Any], collections: dict[str, Any]) -> dict[str, Any]:
        namespace = namespace_of(scope)
        return {
            **collections,
            "read": allowed_collections(namespace, list(collections.get("read") or [])),
            "write": allowed_collections(namespace, list(collections.get("write") or [])),
        }

    def _produce_steps(self, aligned: dict[str, Any]) -> list[dict[str, Any]]:
        steps = []
        for step in aligned["workflow"].get("steps") or []:
            resolved = self.registry.resolve(step["capability"])
            planned_step = {
                "id": step["id"],
                "type": step["type"] if resolved["kind"] != "codeMode" else "code",
                "capability": f"{resolved['id']}@{resolved['version']}",
            }
            for key in ("predicate", "gate", "prompt", "after", "choices"):
                if key in step:
                    planned_step[key] = step[key]
            steps.append(planned_step)
        produced = self._plan_step_tools(aligned)
        if not produced:
            return steps
        existing = {step["capability"] for step in steps}
        inserts = [step for step in produced if step["capability"] not in existing]
        if not inserts:
            return steps
        agent_at = next((index for index, step in enumerate(steps) if step["type"] == "agent"), len(steps))
        return [*steps[:agent_at], *inserts, *steps[agent_at:]]

    def _plan_step_tools(self, aligned: dict[str, Any]) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for ref in aligned.get("tools") or []:
            resolved = self.registry.resolve(ref)
            if not resolved.get("planStep"):
                continue
            found.append(resolved)
        found.sort(key=lambda item: (int(item.get("planOrder") or 1000), item["id"]))
        return [
            {
                "id": str(item["id"]).replace(".", "_"),
                "type": "tool",
                "capability": f"{item['id']}@{item['version']}",
            }
            for item in found
        ]

    def _select(self, goal: str, scope: dict[str, Any], dialed: dict[str, Any]) -> str | None:
        if scope.get("refs"):
            return str(scope["refs"][0])
        hits = [item for item in self.registry.search(goal, scope) if item.get("kind") in {"workflow", "codeMode", "agent"}]
        # Keep the newest numeric version first among equally relevant editions of one recipe.
        hits.sort(key=lambda item: tuple(int(part) if part.isdigit() else 0 for part in str(item["version"]).split(".")), reverse=True)
        hits.sort(key=lambda item: (-int(item.get("score") or 0), 0 if item.get("kind") in {"workflow", "codeMode"} else 1, item["id"]))
        if hits:
            best = hits[0]
            return f"{best['id']}@{best['version']}"
        visible = [
            item
            for item in dialed.get("visible") or []
            if item.get("kind") in {"workflow", "codeMode", "agent"}
        ]
        if not visible:
            return None
        best = visible[0]
        return f"{best['id']}@{best['version']}"

    def _in_scope(self, ref: str, scope: dict[str, Any]) -> bool:
        try:
            resolved = self.registry.resolve(ref)
        except (RegistryError, AuthError):
            return False
        visible = {f"{item['id']}@{item['version']}" for item in self.registry.list(scope)}
        return f"{resolved['id']}@{resolved['version']}" in visible

    def _citations(self, scope: dict[str, Any], generation: int, authorization: str | None) -> list[str]:
        arguments = gateway_arguments(scope, {"generation": generation})
        citations: list[str] = []
        try:
            coverage = self.knowledge.call("coverage", arguments, authorization)
            if int(coverage.get("projectionVersion") or generation) != generation:
                raise PlanError(f"generation {generation} is not served")
            citations.extend(coverage.get("citations") or [])
            citations.extend(coverage.get("unmetRequirements") or [])
        except PlanError:
            raise
        except Exception:
            pass
        try:
            registry = self.knowledge.call("query_registry", arguments, authorization)
            citations.extend(item["id"] for item in registry.get("entries") or [] if item.get("id"))
        except Exception:
            pass
        return sorted(set(citations))
