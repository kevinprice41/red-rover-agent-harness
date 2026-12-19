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
            rows = [row for row in rows if row["product_id"] == product_id]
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
            rows = [row for row in rows if row["product_id"] == product_id]
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)

    def append_event(self, run_id: str, event: dict[str, Any]) -> None:
        with self._lock:
            self.events.setdefault(run_id, []).append(deepcopy(event))

    def list_events(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return deepcopy(self.events.get(run_id) or [])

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
        self._insert("sessions", stored)
        return stored

    def put_run(self, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_run(row)
        self._insert("runs", stored)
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

    def _insert(self, table: str, row: dict[str, Any]) -> None:
        columns = list(row.keys())
        values = [[_cell(row[column]) for column in columns]]
        self.client.insert(table, values, column_names=columns)


def _cell(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return value


def open_store(settings: Settings) -> MemoryStore:
    if settings.store_backend == "clickhouse" and settings.clickhouse_host:
        return ClickHouseStore(settings)
    return MemoryStore()
