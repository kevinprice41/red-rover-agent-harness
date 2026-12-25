"""Caller-facing run progress. Thoughts stay on this stream and off audit."""

from __future__ import annotations

import re
from typing import Any, Protocol

from redrover_harness.ids import new_id
from redrover_harness.store import utcnow

THOUGHT_LIMIT = 8192
TERMINAL = {"waiting", "completed", "failed", "cancelled"}
SECRETISH = re.compile(r"(bearer\s+[a-z0-9._\-]+|authorization\s*:|api[_-]?key\s*[:=])", re.I)

STEP_TEXT = {
    "tool": "Running {label}.",
    "code": "Running the generated script for {label}.",
    "agent": "Deciding the next result for {label}.",
    "think": "Considering the goal against the evidence so far.",
    "condition": "Evaluating whether {label} should continue.",
    "replan": "Replanning the remaining steps.",
}


class EventSink(Protocol):
    def emit(self, run: dict[str, Any], event_type: str, **fields: Any) -> dict[str, Any]: ...


def capability_label(capability: dict[str, Any] | None, fallback: str) -> str:
    if not capability:
        return fallback
    return str(capability.get("name") or capability.get("id") or fallback)


def narrate_step(step: dict[str, Any], capability: dict[str, Any] | None = None) -> tuple[str, str]:
    label = capability_label(capability, str(step.get("id") or "step"))
    custom = str((capability or {}).get("progressText") or "").strip()
    if custom:
        return label, custom
    description = str((capability or {}).get("description") or "").strip()
    if description:
        return label, description
    template = STEP_TEXT.get(str(step.get("type") or ""), "Working on {label}.")
    return label, template.format(label=label)


def sanitize_thought(text: str, existing: str = "") -> str:
    cleaned = SECRETISH.sub("[redacted]", str(text or ""))
    combined = f"{existing}{cleaned}"
    if len(combined) > THOUGHT_LIMIT:
        combined = combined[-THOUGHT_LIMIT:]
    return combined


def completion_text(step: dict[str, Any], result: dict[str, Any] | None) -> str:
    payload = result or {}
    if payload.get("needsInput"):
        return "Waiting for caller input."
    if isinstance(payload.get("hits"), list):
        return f"Found {len(payload['hits'])} results."
    if isinstance(payload.get("entries"), list):
        return f"Read {len(payload['entries'])} registry entries."
    if isinstance(payload.get("documents"), list) and payload.get("documents"):
        return f"Prepared {len(payload['documents'])} documents."
    if isinstance(payload.get("written"), list) and payload.get("written"):
        return f"Wrote {len(payload['written'])} document proposals."
    sources = ((payload.get("result") or {}) if isinstance(payload.get("result"), dict) else {}).get("sources")
    if isinstance(sources, list):
        return f"Collected {len(sources)} sources."
    item_ids = ((payload.get("result") or {}) if isinstance(payload.get("result"), dict) else {}).get("itemIds")
    if isinstance(item_ids, list):
        return f"Returned {len(item_ids)} item ids."
    selection = payload.get("selection") if isinstance(payload.get("selection"), dict) else None
    if selection and selection.get("component"):
        entity = selection.get("entityId") or ""
        return f"Selected {selection['component']}" + (f" for {entity}." if entity else ".")
    if payload.get("thought"):
        return "Recorded the step thought."
    if payload.get("skipped"):
        return "Skipped this step."
    return f"Finished {step.get('id') or 'step'}."


def snapshot(run: dict[str, Any], plan: dict[str, Any] | None, checkpoints: list[dict[str, Any]]) -> dict[str, Any]:
    steps = list((plan or {}).get("steps") or [])
    completed = {row["step_id"] for row in checkpoints if row.get("status") == "completed"}
    current = dict(run.get("progress") or {})
    current_id = current.get("stepId")
    if not current_id:
        waiting = run.get("waiting") or {}
        current_id = waiting.get("stepId")
    return {
        "revision": int((plan or {}).get("revision") or 1),
        "stepCount": len(steps),
        "completedCount": len([step for step in steps if step.get("id") in completed]),
        "currentStep": current or None,
        "steps": [
            {
                "id": step.get("id"),
                "type": step.get("type"),
                "capability": step.get("capability"),
                "status": _step_status(step.get("id"), current_id, checkpoints, run.get("status")),
            }
            for step in steps
        ],
    }


def _step_status(step_id: Any, current_id: Any, checkpoints: list[dict[str, Any]], run_status: Any) -> str:
    for row in checkpoints:
        if row.get("step_id") == step_id:
            return str(row.get("status") or "completed")
    if step_id and step_id == current_id and run_status in {"running", "replanning", "waiting"}:
        return "waiting" if run_status == "waiting" else "running"
    return "pending"


class Progress:
    def __init__(self, store: Any, registry: Any = None) -> None:
        self.store = store
        self.registry = registry

    def emit(self, run: dict[str, Any], event_type: str, **fields: Any) -> dict[str, Any]:
        thought = fields.pop("thought", None)
        if thought:
            current = dict(run.get("progress") or {})
            delta = sanitize_thought(str(thought))
            current["thought"] = sanitize_thought(delta, str(current.get("thought") or ""))
            run["progress"] = current
            fields["thought"] = delta if event_type == "model.thought" else current["thought"]
        event = {
            "id": new_id("evt"),
            "type": event_type,
            "runId": run.get("run_id"),
            "at": utcnow(),
            "planId": run.get("plan_id") or fields.get("planId"),
            "revision": fields.pop("revision", None) or (run.get("progress") or {}).get("revision") or 1,
        }
        for key, value in fields.items():
            if value is None or value == "":
                continue
            if key in {"token", "authorization", "prompt", "completion", "source", "result"}:
                continue
            event[key] = value
        stored = self.store.append_event(str(run["run_id"]), event)
        if event_type in {"step.started", "step.progress", "model.started", "model.thought", "tool.started", "script.started"}:
            progress = dict(run.get("progress") or {})
            for key in ("stepId", "stepIndex", "stepCount", "stepType", "capability", "label", "text", "thought"):
                if key in event:
                    progress[key] = event[key]
            progress["status"] = "running"
            run["progress"] = progress
            run["updated_at"] = utcnow()
            self.store.put_run(run)
        return stored

    def describe(self, step: dict[str, Any]) -> tuple[str, str]:
        capability = None
        ref = str(step.get("capability") or "")
        if self.registry and ref:
            try:
                capability = self.registry.resolve(ref if "@" in ref else f"{ref}@1")
            except Exception:
                capability = None
        return narrate_step(step, capability)
