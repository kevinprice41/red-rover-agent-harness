"""Control plane. Authenticated entry for runs, registry reads, and session reads."""

from __future__ import annotations

import threading
import time
from typing import Any

from redrover_harness.audit import emit_audit
from redrover_harness.auth import (
    AuthError,
    Caller,
    authorize_action,
    authorize_scope,
    bound_access,
    scope_labels,
)
from redrover_harness.codemode import CodeModeError
from redrover_harness.config import Settings
from redrover_harness.contracts import GENERATOR_VERSION
from redrover_harness.delivery import publication_status, write_status
from redrover_harness.ids import new_id
from redrover_harness.knowledge import GatewayError, Knowledge
from redrover_harness.metrics import RUNS
from redrover_harness.orchestrator import Orchestrator
from redrover_harness.planner import PlanError, Planner
from redrover_harness.progress import TERMINAL, Progress, snapshot
from redrover_harness.registry import Registry, RegistryError
from redrover_harness.scope import ScopeError, namespace_of, parse_scope
from redrover_harness.scripts import ScriptError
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
        progress: Progress | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.registry = registry
        self.sessions = sessions
        self.planner = planner
        self.orchestrator = orchestrator
        self.knowledge = knowledge
        self.progress = progress or Progress(store, registry)

    def status(self) -> dict[str, Any]:
        return {
            "service": "agent-harness",
            "environmentId": self.settings.environment_id,
            "store": "clickhouse" if self.settings.store_backend == "clickhouse" else "memory",
            "gateway": bool(self.settings.gateway_url),
            "litellm": bool(self.settings.litellm_url),
            "registryDigest": self.registry.digest(),
            "libraryGenerator": GENERATOR_VERSION,
            "contractDigests": self.registry.contract_digests(),
        }

    def start_run(self, caller: Caller, body: dict[str, Any], wait: bool = True) -> dict[str, Any]:
        with bound_access(caller.access):
            return self._start_run(caller, body, wait)

    def _start_run(self, caller: Caller, body: dict[str, Any], wait: bool = True) -> dict[str, Any]:
        try:
            scope = parse_scope(body)
        except ScopeError as exc:
            raise ValueError(str(exc)) from exc
        namespace = namespace_of(scope)
        authorize_scope(caller, scope)
        authorize_action(caller, "run", scope_labels(scope))
        named = body.get("codeMode") or body.get("workflow")
        if named:
            self._authorize_capability(caller, str(named), "run")
        goal = str(body.get("goal") or "").strip()
        if not goal:
            raise ValueError("goal is required")
        generation = scope.get("generation")
        if generation is None:
            generation = self.knowledge.current_generation(namespace, caller.token or None)
        generation = int(generation)
        scope["generation"] = generation
        served = self.knowledge.current_generation(namespace, caller.token or None)
        if generation > served:
            RUNS.labels("deny").inc()
            raise PlanError(f"generation {generation} is invisible")
        if "requiresDelivery" in body:
            source = body["requiresDelivery"]
            if not isinstance(source, str) or not source.strip():
                raise ValueError("requiresDelivery must name a run")
            delivery = self._delivery(caller, source, generation)
            if delivery["namespace"] != namespace or delivery["status"] != "verified":
                raise ValueError(f"Required delivery for {namespace} is not verified ({delivery['status']})")
        session_id = body.get("sessionId")
        if session_id:
            session = self.sessions.require(str(session_id), caller, namespace)
        else:
            session = self.sessions.open(caller, scope, self.settings.environment_id)
        run = {
            "run_id": new_id("run"),
            "session_id": session["session_id"],
            "environment_id": self.settings.environment_id,
            "scope": scope,
            "namespace": namespace,
            "caller_sub": caller.subject,
            "goal": goal,
            "generation": generation,
            "workflow": body.get("workflow") or body.get("codeMode"),
            "codeMode": body.get("codeMode"),
            "input": body.get("input") or {},
            "status": "accepted",
            "created_at": utcnow(),
            "updated_at": utcnow(),
            "token": caller.token,
        }
        if "requiresDelivery" in body:
            run["requiresDelivery"] = body["requiresDelivery"]
        self.store.put_run(run)
        self.progress.emit(run, "run.accepted", text="The run was accepted.")
        self.sessions.record_turn(session["session_id"], run["run_id"], goal)
        self.progress.emit(run, "plan.progress", text="Dialing the namespace and pinning the plan.")
        try:
            plan = self.planner.plan(
                goal=goal,
                scope=scope,
                generation=generation,
                workflow=body.get("workflow"),
                authorization=caller.token or None,
                code_mode=body.get("codeMode"),
            )
            if not named:
                self._authorize_capability(caller, str(plan.get("workflow") or ""), "run")
        except AuthError:
            run["status"] = "failed"
            run["error"] = "caller access does not cover the requested labels"
            run["updated_at"] = utcnow()
            self.store.put_run(run)
            self.progress.emit(run, "run.failed", text="The plan could not be pinned.")
            RUNS.labels("deny").inc()
            raise
        except (PlanError, RegistryError, CodeModeError, ScriptError, ValueError, KeyError) as exc:
            run["status"] = "failed"
            run["error"] = str(exc)
            run["updated_at"] = utcnow()
            self.store.put_run(run)
            self.progress.emit(run, "run.failed", text="The plan could not be pinned.")
            RUNS.labels("failed").inc()
            raise
        self.sessions.record_plan(session["session_id"], plan)
        run["status"] = "planned"
        run["plan_id"] = plan["planId"]
        run["skills"] = list(plan.get("skills") or [])
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        self.progress.emit(
            run,
            "run.planned",
            revision=int(plan.get("revision") or 1),
            stepCount=len(plan.get("steps") or []),
            text=f"Pinned {len(plan.get('steps') or [])} steps for this goal.",
        )
        RUNS.labels("accept").inc()
        emit_audit(
            "run.accept",
            actor=caller.subject,
            run_id=run["run_id"],
            namespace=namespace,
            generation=generation,
            capability=run.get("workflow") or "",
        )
        self._dispatch(run["run_id"])
        if wait:
            return self.wait_for_run(caller, run["run_id"])
        return self.get_run(caller, run["run_id"])

    def get_run(self, caller: Caller, run_id: str) -> dict[str, Any]:
        run = self._owned_run(caller, run_id)
        plan = self.store.latest_plan(run["plan_id"]) if run.get("plan_id") else None
        return self._public_run(run, (plan or {}).get("body") if plan else None)

    def delivery(self, caller: Caller, run_id: str, generation: int) -> dict[str, Any]:
        with bound_access(caller.access):
            return self._delivery(caller, run_id, generation)

    def _delivery(self, caller: Caller, run_id: str, generation: int) -> dict[str, Any]:
        """Check publication without advancing the run's read pin or repeating a write."""
        run = self._owned_run(caller, run_id)
        if generation <= int(run["generation"]):
            raise ValueError("Expected a publication generation later than the run pin")
        namespace = namespace_of(run["scope"])
        result = {"runId": run_id, "namespace": namespace, "generation": generation, "status": "unverified"}
        if run["status"] != "completed":
            return result
        step = ((run.get("output") or {}).get("steps") or {}).get("decide") or {}
        expected, rows = step.get("expectedWrites"), step.get("written")
        if expected == []:
            return {**result, "status": "not_requested"}
        status = write_status(namespace, expected, rows)
        if status != "pending":
            return {**result, "status": status}
        if "get_document@1" not in (run.get("planTools") or []):
            return result
        for row in rows:
            args = {"productId": namespace, "generation": generation, "hubId": row["id"]}
            try:
                response = self.knowledge.call("get_document", args, caller.token or None)
            except GatewayError as exc:
                return {**result, "status": "pending"} if exc.status == 404 else result
            except (RuntimeError, KeyError, ValueError):
                return result
            status = publication_status(response, row, generation)
            if status != "verified":
                return {**result, "status": status, "id": row["id"]}
        return {**result, "status": "verified"}

    def events(self, caller: Caller, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        self._owned_run(caller, run_id)
        return self.store.list_events(run_id, after=after)

    def follow_events(self, caller: Caller, run_id: str, after: int = 0, timeout: float = 15.0) -> list[dict[str, Any]]:
        self._owned_run(caller, run_id)
        return self.store.wait_for_events(run_id, after=after, timeout=timeout)

    def wait_for_run(self, caller: Caller, run_id: str, timeout: float = 60.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            run = self.get_run(caller, run_id)
            if run.get("status") in TERMINAL:
                return run
            time.sleep(0.02)
        raise TimeoutError(f"run {run_id} did not settle")

    def cancel(self, caller: Caller, run_id: str) -> dict[str, Any]:
        run = self._owned_run(caller, run_id)
        if run["status"] in {"completed", "failed", "cancelled"}:
            return self._public_run(run, None)
        run["status"] = "cancelling"
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        run["status"] = "cancelled"
        self.store.put_run(run)
        self.progress.emit(run, "run.cancelled", text="The run was cancelled.")
        emit_audit("run.cancel", actor=caller.subject, run_id=run_id, namespace=namespace_of(run.get("scope")))
        return self._public_run(run, None)

    def provide_input(self, caller: Caller, run_id: str, body: dict[str, Any], wait: bool = True) -> dict[str, Any]:
        run = self._owned_run(caller, run_id)
        if run["status"] != "waiting":
            raise ValueError("run is not waiting for input")
        session = self.sessions.require(run["session_id"], caller, namespace_of(run.get("scope")))
        if isinstance(body.get("input"), dict) and "documentTypes" in body["input"]:
            raise ValueError("documentTypes must be fixed at run creation")
        answers = body.get("answers") if isinstance(body.get("answers"), dict) else {}
        if not answers and body.get("answer"):
            answers = {"answer": body.get("answer")}
        statement = str(body.get("statement") or body.get("answer") or answers.get("answer") or "").strip()
        if not statement and answers:
            statement = str(answers)
        if not statement:
            raise ValueError("input is required")
        self.sessions.record_turn(session["session_id"], run_id, statement)
        self.sessions.fact(session, statement, [], "caller-input", run_id, int(run["generation"]))
        merged = dict(run.get("input") or {})
        merged["answers"] = answers or {"answer": statement}
        if isinstance(body.get("input"), dict):
            merged.update(body["input"])
        waiting = dict(run.get("waiting") or {})
        if waiting.get("gate"):
            gates = dict(merged.get("gates") or {})
            gates[str(waiting["gate"])] = merged["answers"]
            merged["gates"] = gates
            choice = str(body.get("choice") or answers.get("choice") or answers.get("answer") or statement)
            choices = dict(merged.get("choices") or {})
            choices[str(waiting["gate"])] = choice
            merged["choices"] = choices
        run["input"] = merged
        run["status"] = "running"
        run.pop("waiting", None)
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        self.progress.emit(run, "input.received", text="Caller input was recorded.")
        emit_audit("input.received", actor=caller.subject, run_id=run_id, namespace=namespace_of(run.get("scope")))
        self._dispatch(run_id)
        if wait:
            return self.wait_for_run(caller, run_id)
        return self.get_run(caller, run_id)

    def decide_gate(self, caller: Caller, run_id: str, statement: str) -> dict[str, Any]:
        return self.provide_input(caller, run_id, {"statement": statement, "answer": statement})

    def list_runs(self, caller: Caller, namespace: str | None = None) -> list[dict[str, Any]]:
        return [self._public_run(row, None) for row in self.store.list_runs(caller.subject, namespace)]

    def get_session(self, caller: Caller, session_id: str) -> dict[str, Any]:
        session = self.sessions.require(session_id, caller)
        authorize_action(caller, "read", scope_labels(session.get("scope") or {"namespace": session.get("namespace")}))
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
        scope = run.get("scope") or {"namespace": run.get("namespace")}
        authorize_scope(caller, scope)
        authorize_action(caller, "read", scope_labels(scope))
        return run

    def _authorize_capability(self, caller: Caller, ref: str, action: str) -> None:
        if not ref:
            return
        try:
            if "@" in ref:
                doc = self.registry.get(ref, enforce_access=False)
            else:
                matches = [
                    item
                    for key, item in self.registry.capabilities.items()
                    if "@" in key and str(item.get("id") or "") == ref
                ]
                if not matches:
                    return
                doc = matches[0]
        except RegistryError:
            return
        authorize_action(caller, action, list(doc.get("labels") or []))

    def _public_run(self, run: dict[str, Any], plan: dict[str, Any] | None) -> dict[str, Any]:
        body = {key: value for key, value in run.items() if key != "token"}
        body["checkpoints"] = self.store.list_checkpoints(run["run_id"])
        if plan:
            body["plan"] = plan
        body["progress"] = snapshot(run, plan, body["checkpoints"])
        return body

    def _dispatch(self, run_id: str) -> None:
        thread = threading.Thread(target=self._execute, args=(run_id,), daemon=True, name=f"run-{run_id}")
        thread.start()

    def _execute(self, run_id: str) -> None:
        run = self.store.get_run(run_id)
        if not run:
            return
        plan_row = self.store.latest_plan(run["plan_id"]) if run.get("plan_id") else None
        plan = (plan_row or {}).get("body") or {}
        try:
            self.orchestrator.run(run, plan)
        except Exception as exc:
            run["status"] = "failed"
            run["error"] = str(exc)
            run["updated_at"] = utcnow()
            self.store.put_run(run)
            self.progress.emit(run, "run.failed", text="The run failed.")


def http_error(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, AuthError):
        return exc.status, exc.message
    if isinstance(exc, SessionError):
        return 403, str(exc)
    if isinstance(exc, KeyError):
        return 404, str(exc)
    from redrover_harness.evals import EvalError

    if isinstance(exc, (PlanError, RegistryError, CodeModeError, ScriptError, ScopeError, EvalError, ValueError)):
        return 400, str(exc)
    return 500, str(exc)
