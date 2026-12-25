"""Session service. Workers and the planner write through this process."""

from __future__ import annotations

from typing import Any

from redrover_harness.auth import Caller
from redrover_harness.ids import new_id
from redrover_harness.scope import normalize_scope
from redrover_harness.store import MemoryStore, utcnow


class SessionError(PermissionError):
    pass


class SessionService:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def open(self, caller: Caller, scope: dict[str, Any] | str, environment_id: str) -> dict[str, Any]:
        closed = normalize_scope(scope if isinstance(scope, dict) else {"namespace": scope})
        namespace = str(closed.get("namespace") or "")
        row = {
            "session_id": new_id("ses"),
            "environment_id": environment_id,
            "scope": closed,
            "namespace": namespace,
            "product_id": namespace,
            "caller_sub": caller.subject,
            "status": "open",
            "created_at": utcnow(),
        }
        return self.store.put_session(row)

    def require(self, session_id: str, caller: Caller, namespace: str | None = None) -> dict[str, Any]:
        row = self.store.get_session(session_id)
        if not row:
            raise KeyError(session_id)
        if row["caller_sub"] != caller.subject:
            raise SessionError("session belongs to another caller")
        session_namespace = str(row.get("namespace") or row.get("product_id") or "")
        if namespace and session_namespace != namespace:
            raise SessionError("session belongs to another scope")
        return row

    def record_turn(self, session_id: str, run_id: str, text: str) -> dict[str, Any]:
        row = {
            "turn_id": new_id("trn"),
            "session_id": session_id,
            "run_id": run_id,
            "text": text,
            "created_at": utcnow(),
        }
        self.store.put_turn(row)
        return row

    def record_plan(self, session_id: str, plan: dict[str, Any]) -> dict[str, Any]:
        row = {
            "session_id": session_id,
            "plan_id": plan["planId"],
            "revision": plan["revision"],
            "body": plan,
            "created_at": utcnow(),
        }
        self.store.put_plan(row)
        return row

    def checkpoint(self, run_id: str, session_id: str, step_id: str, attempt_id: str, status: str, result: dict[str, Any]) -> dict[str, Any]:
        row = {
            "run_id": run_id,
            "session_id": session_id,
            "step_id": step_id,
            "attempt_id": attempt_id,
            "status": status,
            "result": result,
            "created_at": utcnow(),
        }
        self.store.put_checkpoint(row)
        return row

    def fact(self, session: dict[str, Any], statement: str, citations: list[str], source: str, run_id: str, generation: int) -> dict[str, Any]:
        row = {
            "factId": new_id("fct"),
            "sessionId": session["session_id"],
            "session_id": session["session_id"],
            "scope": session.get("scope") or {"namespace": session.get("namespace") or session.get("product_id")},
            "namespace": session.get("namespace") or session.get("product_id"),
            "product_id": session.get("namespace") or session.get("product_id"),
            "generation": generation,
            "statement": statement,
            "citations": citations,
            "source": source,
            "runId": run_id,
            "run_id": run_id,
            "created_at": utcnow(),
        }
        self.store.put_fact(row)
        return row
