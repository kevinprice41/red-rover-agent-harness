"""Load the pinned plan, run steps, and checkpoint before the next dispatch."""

from __future__ import annotations

from typing import Any

from redrover_harness.metrics import STEPS
from redrover_harness.session import SessionService
from redrover_harness.store import MemoryStore, utcnow
from redrover_harness.worker import Worker


class Orchestrator:
    def __init__(self, store: MemoryStore, sessions: SessionService, worker: Worker) -> None:
        self.store = store
        self.sessions = sessions
        self.worker = worker

    def run(self, run: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
        prior: dict[str, Any] = {}
        run["status"] = "running"
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        self.store.append_event(run["run_id"], {"type": "run.accepted", "at": utcnow()})
        for step in plan["steps"]:
            if run.get("status") == "cancelling":
                run["status"] = "cancelled"
                run["updated_at"] = utcnow()
                self.store.put_run(run)
                self.store.append_event(run["run_id"], {"type": "run.cancelled", "at": utcnow()})
                return run
            existing = self.store.get_checkpoint(run["run_id"], step["id"])
            if existing and existing["status"] == "completed":
                prior[step["id"]] = existing["result"]
                continue
            self.store.append_event(
                run["run_id"],
                {"type": "step.ready", "stepId": step["id"], "capability": step["capability"], "at": utcnow()},
            )
            try:
                outcome = self.worker.execute(step, run, prior)
            except Exception as exc:
                STEPS.labels(step["type"], "failed").inc()
                self.sessions.checkpoint(run["run_id"], run["session_id"], step["id"], "atm_fail", "failed", {"error": str(exc)})
                run["status"] = "failed"
                run["error"] = str(exc)
                run["updated_at"] = utcnow()
                self.store.put_run(run)
                self.store.append_event(run["run_id"], {"type": "step.failed", "stepId": step["id"], "error": str(exc), "at": utcnow()})
                return run
            self.sessions.checkpoint(
                run["run_id"],
                run["session_id"],
                step["id"],
                outcome["attemptId"],
                "completed",
                outcome["result"],
            )
            prior[step["id"]] = outcome["result"]
            STEPS.labels(step["type"], "completed").inc()
            self.store.append_event(
                run["run_id"],
                {"type": "step.completed", "stepId": step["id"], "at": utcnow()},
            )
        output = self._output(plan, prior)
        run["status"] = "completed"
        run["output"] = output
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        self.store.append_event(run["run_id"], {"type": "run.completed", "at": utcnow()})
        session = self.store.get_session(run["session_id"])
        if session and output.get("statement"):
            self.sessions.fact(
                session,
                str(output["statement"]),
                list(plan.get("citations") or []),
                "run",
                run["run_id"],
                int(run["generation"]),
            )
        return run

    def _output(self, plan: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        present = prior.get("present") or {}
        selection = present.get("selection")
        decide = prior.get("decide") or prior.get("explain") or {}
        if not selection:
            selection = decide.get("selection")
        return {
            "workflow": plan.get("workflow"),
            "citations": plan.get("citations") or [],
            "selection": selection,
            "statement": decide.get("statement"),
            "steps": prior,
        }
