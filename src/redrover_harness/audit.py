"""Audit lines for runs and evaluation lifecycle. Prompts, completions, and tokens stay out."""

from __future__ import annotations

import json
import sys
from typing import Any

from redrover_harness.store import utcnow
from redrover_harness.telemetry import emit_otlp_log

RECORDS: list[dict[str, Any]] = []


def emit_audit(action: str, **attrs: Any) -> dict[str, Any]:
    record = {
        "red-rover.record": "audit",
        "red-rover.action": action,
        "at": utcnow(),
    }
    for key, value in attrs.items():
        if value is None or value == "":
            continue
        if key in {"token", "authorization", "prompt", "completion"}:
            continue
        record[f"red-rover.{key}" if not key.startswith("red-rover.") else key] = value
    RECORDS.append(record)
    sys.stdout.write(json.dumps(record, sort_keys=True) + "\n")
    sys.stdout.flush()
    emit_otlp_log(record)
    return record


def list_audit(*, eval_run_id: str | None = None, run_id: str | None = None) -> list[dict[str, Any]]:
    rows = list(RECORDS)
    if eval_run_id:
        rows = [row for row in rows if row.get("red-rover.eval_run_id") == eval_run_id]
    if run_id:
        rows = [row for row in rows if row.get("red-rover.run_id") == run_id]
    return rows


def reset_audit() -> None:
    RECORDS.clear()
