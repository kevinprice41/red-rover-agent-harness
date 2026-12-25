"""Session store. Memory locally. ClickHouse database agents in cluster."""

from __future__ import annotations

import json
import threading
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from redrover_harness.config import Settings


def utcnow() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class MemoryStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.sessions: dict[str, dict[str, Any]] = {}
        self.turns: list[dict[str, Any]] = []
        self.plans: list[dict[str, Any]] = []
        self.checkpoints: list[dict[str, Any]] = []
        self.facts: list[dict[str, Any]] = []
        self.runs: dict[str, dict[str, Any]] = {}
        self.events: dict[str, list[dict[str, Any]]] = {}
        self._event_waiters: dict[str, list[threading.Event]] = {}

    def ping(self) -> bool:
        return True

    def put_session(self, row: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.sessions[row["session_id"]] = deepcopy(row)
            return deepcopy(row)

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.sessions.get(session_id)
            return deepcopy(row) if row else None

    def list_sessions(self, caller_sub: str, product_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            rows = [deepcopy(row) for row in self.sessions.values() if row["caller_sub"] == caller_sub]
        if product_id:
            rows = [row for row in rows if str(row.get("namespace") or row.get("product_id") or "") == product_id]
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)

    def put_run(self, row: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.runs[row["run_id"]] = deepcopy(row)
            self.events.setdefault(row["run_id"], [])
            return deepcopy(row)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.runs.get(run_id)
            return deepcopy(row) if row else None

    def list_runs(self, caller_sub: str, product_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            rows = [deepcopy(row) for row in self.runs.values() if row["caller_sub"] == caller_sub]
        if product_id:
            rows = [row for row in rows if str(row.get("namespace") or row.get("product_id") or "") == product_id]
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)

    def append_event(self, run_id: str, event: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rows = self.events.setdefault(run_id, [])
            stored = deepcopy(event)
            stored["seq"] = int(stored.get("seq") or (len(rows) + 1))
            rows.append(stored)
            waiters = list(self._event_waiters.get(run_id) or [])
        for waiter in waiters:
            waiter.set()
        return deepcopy(stored)

    def list_events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            rows = deepcopy(self.events.get(run_id) or [])
        if after:
            rows = [row for row in rows if int(row.get("seq") or 0) > after]
        return rows

    def wait_for_events(self, run_id: str, after: int = 0, timeout: float = 15.0) -> list[dict[str, Any]]:
        ready = self.list_events(run_id, after=after)
        if ready:
            return ready
        waiter = threading.Event()
        with self._lock:
            self._event_waiters.setdefault(run_id, []).append(waiter)
        waiter.wait(timeout)
        with self._lock:
            current = self._event_waiters.get(run_id) or []
            self._event_waiters[run_id] = [item for item in current if item is not waiter]
        return self.list_events(run_id, after=after)

    def put_turn(self, row: dict[str, Any]) -> None:
        with self._lock:
            self.turns.append(deepcopy(row))

    def list_turns(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [deepcopy(row) for row in self.turns if row["session_id"] == session_id]

    def put_plan(self, row: dict[str, Any]) -> None:
        with self._lock:
            self.plans.append(deepcopy(row))

    def list_plans(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [deepcopy(row) for row in self.plans if row["session_id"] == session_id]

    def latest_plan(self, plan_id: str) -> dict[str, Any] | None:
        with self._lock:
            matches = [row for row in self.plans if row["plan_id"] == plan_id]
        if not matches:
            return None
        return deepcopy(max(matches, key=lambda row: int(row["revision"])))

    def put_checkpoint(self, row: dict[str, Any]) -> None:
        with self._lock:
            self.checkpoints = [
                item
                for item in self.checkpoints
                if not (item["run_id"] == row["run_id"] and item["step_id"] == row["step_id"])
            ]
            self.checkpoints.append(deepcopy(row))

    def get_checkpoint(self, run_id: str, step_id: str) -> dict[str, Any] | None:
        with self._lock:
            for row in self.checkpoints:
                if row["run_id"] == run_id and row["step_id"] == step_id:
                    return deepcopy(row)
        return None

    def list_checkpoints(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [deepcopy(row) for row in self.checkpoints if row["run_id"] == run_id]

    def put_fact(self, row: dict[str, Any]) -> None:
        with self._lock:
            self.facts.append(deepcopy(row))

    def list_facts(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [deepcopy(row) for row in self.facts if row["session_id"] == session_id]


class ClickHouseStore(MemoryStore):
    """Write-through cache. ClickHouse is the durable copy. Memory serves the process."""

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        import clickhouse_connect

        self.client = clickhouse_connect.get_client(
            host=settings.clickhouse_host,
            port=settings.clickhouse_port,
            username=settings.clickhouse_user,
            password=settings.clickhouse_password,
            database="agents",
        )

    def ping(self) -> bool:
        try:
            self.client.query("SELECT 1")
            return True
        except Exception:
            return False

    def put_session(self, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_session(row)
        payload = dict(stored)
        payload["product_id"] = stored.get("namespace") or stored.get("product_id") or ""
        self._insert("sessions", payload)
        return stored

    def put_run(self, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_run(row)
        payload = dict(stored)
        payload["product_id"] = stored.get("namespace") or stored.get("product_id") or ""
        self._insert("runs", payload)
        return stored

    def put_turn(self, row: dict[str, Any]) -> None:
        super().put_turn(row)
        self._insert("turns", row)

    def put_plan(self, row: dict[str, Any]) -> None:
        super().put_plan(row)
        payload = dict(row)
        payload["body"] = json.dumps(row.get("body") or row)
        self._insert("plans", payload)

    def put_checkpoint(self, row: dict[str, Any]) -> None:
        super().put_checkpoint(row)
        payload = dict(row)
        payload["result"] = json.dumps(row.get("result") or {})
        self._insert("checkpoints", payload)

    def put_fact(self, row: dict[str, Any]) -> None:
        super().put_fact(row)
        payload = dict(row)
        payload["citations"] = json.dumps(row.get("citations") or [])
        self._insert("facts", payload)

    def append_event(self, run_id: str, event: dict[str, Any]) -> dict[str, Any]:
        stored = super().append_event(run_id, event)
        self._insert(
            "run_events",
            {
                "run_id": run_id,
                "seq": stored.get("seq") or 0,
                "event_id": stored.get("id") or "",
                "event_type": stored.get("type") or "",
                "body": json.dumps(stored),
                "created_at": stored.get("at") or "",
            },
        )
        return stored

    def list_events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        rows = super().list_events(run_id, after=0)
        if not rows:
            rows = self._load_events(run_id)
        if after:
            rows = [row for row in rows if int(row.get("seq") or 0) > after]
        return rows

    def _load_events(self, run_id: str) -> list[dict[str, Any]]:
        try:
            result = self.client.query(
                "SELECT body FROM run_events WHERE run_id = {run_id:String} ORDER BY seq",
                parameters={"run_id": run_id},
            )
        except Exception:
            return []
        loaded: list[dict[str, Any]] = []
        for (body,) in result.result_rows:
            try:
                loaded.append(json.loads(body) if isinstance(body, str) else dict(body))
            except Exception:
                continue
        if loaded:
            with self._lock:
                self.events[run_id] = deepcopy(loaded)
        return deepcopy(loaded)

    def _insert(self, table: str, row: dict[str, Any]) -> None:
        columns = [column for column in TABLE_COLUMNS[table] if column in row or column in RUN_DEFAULTS]
        values = [[_cell(row.get(column, RUN_DEFAULTS.get(column, ""))) for column in columns]]
        self.client.insert(table, values, column_names=columns)


TABLE_COLUMNS = {
    "sessions": ["session_id", "environment_id", "product_id", "caller_sub", "status", "created_at"],
    "runs": [
        "run_id",
        "session_id",
        "environment_id",
        "product_id",
        "caller_sub",
        "goal",
        "generation",
        "workflow",
        "input",
        "status",
        "created_at",
        "updated_at",
        "plan_id",
        "output",
        "error",
    ],
    "turns": ["turn_id", "session_id", "run_id", "text", "created_at"],
    "plans": ["session_id", "plan_id", "revision", "body", "created_at"],
    "checkpoints": ["run_id", "session_id", "step_id", "attempt_id", "status", "result", "created_at"],
    "facts": [
        "factId",
        "sessionId",
        "session_id",
        "productId",
        "product_id",
        "generation",
        "statement",
        "citations",
        "source",
        "runId",
        "run_id",
        "created_at",
    ],
    "run_events": ["run_id", "seq", "event_id", "event_type", "body", "created_at"],
}
RUN_DEFAULTS = {"plan_id": "", "output": "", "error": "", "workflow": ""}


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return value


def open_store(settings: Settings) -> MemoryStore:
    if (
        settings.store_backend == "clickhouse"
        and settings.clickhouse_host
        and settings.process in {"all", "control", "registry", "session", "orchestrator", "worker"}
    ):
        return ClickHouseStore(settings)
    return MemoryStore()
