"""Control plane. Authenticated entry for runs, registry reads, and session reads."""

from __future__ import annotations

from typing import Any

from redrover_harness.auth import AuthError, Caller, authorize_product
from redrover_harness.config import Settings
from redrover_harness.ids import new_id
from redrover_harness.knowledge import Knowledge
from redrover_harness.metrics import RUNS
from redrover_harness.orchestrator import Orchestrator
from redrover_harness.planner import PlanError, Planner
from redrover_harness.registry import Registry, RegistryError
from redrover_harness.session import SessionError, SessionService
from redrover_harness.store import MemoryStore, utcnow


class ControlPlane:
    def __init__(
        self,
        settings: Settings,
        store: MemoryStore,
        registry: Registry,
        sessions: SessionService,
        planner: Planner,
        orchestrator: Orchestrator,
        knowledge: Knowledge,
    ) -> None:
        self.settings = settings
        self.store = store
        self.registry = registry
        self.sessions = sessions
        self.planner = planner
        self.orchestrator = orchestrator
        self.knowledge = knowledge

    def status(self) -> dict[str, Any]:
        return {
            "service": "agent-harness",
            "environmentId": self.settings.environment_id,
            "store": "clickhouse" if self.settings.store_backend == "clickhouse" else "memory",
            "gateway": bool(self.settings.gateway_url),
            "litellm": bool(self.settings.litellm_url),
            "registryDigest": self.registry.digest(),
            "products": ["intake-recovery", "store-pickup"],
            "workflows": [item["id"] + "@" + item["version"] for item in self.registry.list(kind="workflow")],
        }

    def start_run(self, caller: Caller, body: dict[str, Any]) -> dict[str, Any]:
        product_id = str(body.get("productId") or "")
        if not product_id:
            raise ValueError("productId is required")
        authorize_product(caller, product_id)
        goal = str(body.get("goal") or "").strip()
        if not goal:
            raise ValueError("goal is required")
        generation = body.get("generation")
        if generation is None:
            generation = self.knowledge.current_generation(product_id, caller.token or None)
        generation = int(generation)
        served = self.knowledge.current_generation(product_id, caller.token or None)
        if generation > served:
            RUNS.labels("deny").inc()
            raise PlanError(f"generation {generation} is invisible")
        session_id = body.get("sessionId")
        if session_id:
            session = self.sessions.require(str(session_id), caller, product_id)
        else:
            session = self.sessions.open(caller, product_id, self.settings.environment_id)
        run = {
            "run_id": new_id("run"),
            "session_id": session["session_id"],
            "environment_id": self.settings.environment_id,
            "product_id": product_id,
            "caller_sub": caller.subject,
            "goal": goal,
            "generation": generation,
            "workflow": body.get("workflow"),
            "input": body.get("input") or {},
            "status": "accepted",
            "created_at": utcnow(),
            "updated_at": utcnow(),
            "token": caller.token,
        }
        self.store.put_run(run)
        self.sessions.record_turn(session["session_id"], run["run_id"], goal)
        try:
            plan = self.planner.plan(
                goal=goal,
                product_id=product_id,
                generation=generation,
                workflow=body.get("workflow"),
                authorization=caller.token or None,
            )
        except (PlanError, RegistryError, ValueError, KeyError) as exc:
            run["status"] = "failed"
            run["error"] = str(exc)
            run["updated_at"] = utcnow()
            self.store.put_run(run)
            RUNS.labels("failed").inc()
            raise
        self.sessions.record_plan(session["session_id"], plan)
        run["status"] = "planned"
        run["plan_id"] = plan["planId"]
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        RUNS.labels("accept").inc()
        finished = self.orchestrator.run(run, plan)
        finished.pop("token", None)
        return self._public_run(finished, plan)

    def get_run(self, caller: Caller, run_id: str) -> dict[str, Any]:
        run = self._owned_run(caller, run_id)
        plan = self.store.latest_plan(run["plan_id"]) if run.get("plan_id") else None
        return self._public_run(run, (plan or {}).get("body") if plan else None)

    def events(self, caller: Caller, run_id: str) -> list[dict[str, Any]]:
        self._owned_run(caller, run_id)
        return self.store.list_events(run_id)

    def cancel(self, caller: Caller, run_id: str) -> dict[str, Any]:
        run = self._owned_run(caller, run_id)
        if run["status"] in {"completed", "failed", "cancelled"}:
            return self._public_run(run, None)
        run["status"] = "cancelling"
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        run["status"] = "cancelled"
        self.store.put_run(run)
        self.store.append_event(run_id, {"type": "run.cancelled", "at": utcnow()})
        return self._public_run(run, None)

    def decide_gate(self, caller: Caller, run_id: str, statement: str) -> dict[str, Any]:
        run = self._owned_run(caller, run_id)
        session = self.sessions.require(run["session_id"], caller, run["product_id"])
        fact = self.sessions.fact(session, statement, [], "human-gate", run_id, int(run["generation"]))
        if run["status"] == "waiting":
            run["status"] = "running"
            run["updated_at"] = utcnow()
            self.store.put_run(run)
        return fact

    def list_runs(self, caller: Caller, product_id: str | None = None) -> list[dict[str, Any]]:
        return [self._public_run(row, None) for row in self.store.list_runs(caller.subject, product_id)]

    def get_session(self, caller: Caller, session_id: str) -> dict[str, Any]:
        session = self.sessions.require(session_id, caller)
        return {
            "session": session,
            "turns": self.store.list_turns(session_id),
            "plans": self.store.list_plans(session_id),
            "facts": self.store.list_facts(session_id),
        }

    def _owned_run(self, caller: Caller, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if not run:
            raise KeyError(run_id)
        if run["caller_sub"] != caller.subject:
            raise SessionError("run belongs to another caller")
        authorize_product(caller, run["product_id"])
        return run

    def _public_run(self, run: dict[str, Any], plan: dict[str, Any] | None) -> dict[str, Any]:
        body = {key: value for key, value in run.items() if key != "token"}
        body["checkpoints"] = self.store.list_checkpoints(run["run_id"])
        if plan:
            body["plan"] = plan
        return body


def http_error(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, AuthError):
        return exc.status, exc.message
    if isinstance(exc, SessionError):
        return 403, str(exc)
    if isinstance(exc, KeyError):
        return 404, str(exc)
    if isinstance(exc, (PlanError, RegistryError, ValueError)):
        return 400, str(exc)
    return 500, str(exc)
