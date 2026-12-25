"""Evaluation store. Memory locally. ClickHouse database evals in cluster."""

from __future__ import annotations

import json
import threading
from copy import deepcopy
from typing import Any

from redrover_harness.config import Settings


class MemoryEvalStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.definitions: dict[str, dict[str, Any]] = {}
        self.cases: dict[str, dict[str, Any]] = {}
        self.fixtures: dict[str, dict[str, Any]] = {}
        self.executions: dict[str, dict[str, Any]] = {}
        self.case_results: dict[str, list[dict[str, Any]]] = {}

    def ping(self) -> bool:
        return True

    def put_definition(self, row: dict[str, Any]) -> dict[str, Any]:
        key = f"{row['id']}@{row['version']}"
        with self._lock:
            self.definitions[key] = deepcopy(row)
            self.definitions.setdefault(str(row["id"]), deepcopy(row))
            return deepcopy(row)

    def get_definition(self, ref: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.definitions.get(ref)
            return deepcopy(row) if row else None

    def list_definitions(self) -> list[dict[str, Any]]:
        with self._lock:
            seen: set[str] = set()
            rows: list[dict[str, Any]] = []
            for key, row in self.definitions.items():
                if "@" not in key or key in seen:
                    continue
                seen.add(key)
                rows.append(deepcopy(row))
        return sorted(rows, key=lambda item: (item["id"], item["version"]))

    def put_case(self, row: dict[str, Any]) -> dict[str, Any]:
        key = f"{row['id']}@{row['version']}"
        with self._lock:
            self.cases[key] = deepcopy(row)
            self.cases.setdefault(str(row["id"]), deepcopy(row))
            return deepcopy(row)

    def get_case(self, ref: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.cases.get(ref)
            return deepcopy(row) if row else None

    def put_fixture(self, row: dict[str, Any]) -> dict[str, Any]:
        key = f"{row['id']}@{row['version']}"
        with self._lock:
            self.fixtures[key] = deepcopy(row)
            self.fixtures.setdefault(str(row["id"]), deepcopy(row))
            return deepcopy(row)

    def get_fixture(self, ref: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.fixtures.get(ref)
            return deepcopy(row) if row else None

    def put_execution(self, row: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.executions[row["evalRunId"]] = deepcopy(row)
            return deepcopy(row)

    def get_execution(self, eval_run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.executions.get(eval_run_id)
            return deepcopy(row) if row else None

    def list_executions(self, caller_sub: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = [deepcopy(row) for row in self.executions.values() if row.get("caller_sub") == caller_sub]
        return sorted(rows, key=lambda row: row.get("created_at") or "", reverse=True)

    def put_case_result(self, eval_run_id: str, row: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = [item for item in self.case_results.get(eval_run_id, []) if item.get("caseId") != row.get("caseId")]
            current.append(deepcopy(row))
            self.case_results[eval_run_id] = current
            return deepcopy(row)

    def list_case_results(self, eval_run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return deepcopy(self.case_results.get(eval_run_id) or [])


class ClickHouseEvalStore(MemoryEvalStore):
    """Write-through cache. ClickHouse is the durable copy."""

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        import clickhouse_connect

        self.client = clickhouse_connect.get_client(
            host=settings.clickhouse_host,
            port=settings.clickhouse_port,
            username=settings.clickhouse_user,
            password=settings.clickhouse_password,
            database="evals",
        )
        self._hydrate()

    def ping(self) -> bool:
        try:
            self.client.query("SELECT 1")
            return True
        except Exception:
            return False

    def put_definition(self, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_definition(row)
        self._insert(
            "definitions",
            {
                "evaluation_id": stored["id"],
                "version": stored["version"],
                "digest": stored.get("digest") or "",
                "scope": stored.get("scope") or "",
                "body": json.dumps(stored),
                "published_at": stored.get("published_at") or "",
            },
        )
        return stored

    def put_case(self, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_case(row)
        self._insert(
            "cases_def",
            {
                "case_id": stored["id"],
                "version": stored["version"],
                "digest": stored.get("digest") or "",
                "scope": stored.get("scope") or "",
                "body": json.dumps(stored),
                "published_at": stored.get("published_at") or "",
            },
        )
        return stored

    def put_fixture(self, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_fixture(row)
        self._insert(
            "fixtures",
            {
                "fixture_id": stored["id"],
                "version": stored["version"],
                "digest": stored.get("digest") or "",
                "body": json.dumps(stored),
                "published_at": stored.get("published_at") or "",
            },
        )
        return stored

    def put_execution(self, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_execution(row)
        self._insert(
            "executions",
            {
                "eval_run_id": stored["evalRunId"],
                "environment_id": stored.get("environment_id") or "",
                "product_id": stored.get("namespace") or "",
                "caller_sub": stored.get("caller_sub") or "",
                "evaluation_id": stored.get("evaluationId") or "",
                "version": stored.get("version") or "",
                "status": stored.get("status") or "",
                "body": json.dumps(stored),
                "created_at": stored.get("created_at") or "",
            },
        )
        return stored

    def put_case_result(self, eval_run_id: str, row: dict[str, Any]) -> dict[str, Any]:
        stored = super().put_case_result(eval_run_id, row)
        self._insert(
            "case_results",
            {
                "eval_run_id": eval_run_id,
                "case_id": stored.get("caseId") or "",
                "run_id": stored.get("runId") or "",
                "body": json.dumps(stored),
                "created_at": stored.get("created_at") or "",
            },
        )
        return stored

    def _insert(self, table: str, row: dict[str, Any]) -> None:
        columns = list(row)
        self.client.insert(table, [[row[column] for column in columns]], column_names=columns)

    def _hydrate(self) -> None:
        for row in self._bodies("definitions"):
            super().put_definition(row)
        for row in self._bodies("cases_def"):
            super().put_case(row)
        for row in self._bodies("fixtures"):
            super().put_fixture(row)
        for row in self._bodies("executions"):
            super().put_execution(row)
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        for row in self._bodies("case_results", with_keys=True):
            latest[(str(row.get("_eval_run_id")), str(row.get("caseId")))] = row
        for (eval_run_id, _), row in latest.items():
            clean = {key: value for key, value in row.items() if not key.startswith("_")}
            super().put_case_result(eval_run_id, clean)

    def _bodies(self, table: str, with_keys: bool = False) -> list[dict[str, Any]]:
        try:
            result = self.client.query(f"SELECT * FROM {table}")
        except Exception:
            return []
        rows: list[dict[str, Any]] = []
        columns = result.column_names
        for values in result.result_rows:
            payload = dict(zip(columns, values, strict=False))
            body = payload.get("body")
            parsed = json.loads(body) if isinstance(body, str) and body else {}
            if with_keys:
                parsed["_eval_run_id"] = payload.get("eval_run_id")
            rows.append(parsed)
        return rows


def open_eval_store(settings: Settings) -> MemoryEvalStore:
    if settings.store_backend == "clickhouse" and settings.clickhouse_host and settings.process in {"eval", "all"}:
        return ClickHouseEvalStore(settings)
    return MemoryEvalStore()
