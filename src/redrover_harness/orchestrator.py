"""Load the pinned plan, run steps, and checkpoint before the next dispatch."""

from __future__ import annotations

from typing import Any

from redrover_harness.audit import emit_audit
from redrover_harness.delivery import write_status
from redrover_harness.metrics import STEPS
from redrover_harness.progress import Progress, completion_text
from redrover_harness.session import SessionService
from redrover_harness.store import MemoryStore, utcnow
from redrover_harness.worker import Worker


class Orchestrator:
    def __init__(
        self,
        store: MemoryStore,
        sessions: SessionService,
        worker: Worker,
        planner: Any = None,
        progress: Progress | None = None,
    ) -> None:
        self.store = store
        self.sessions = sessions
        self.worker = worker
        self.planner = planner
        self.progress = progress or Progress(store)

    def run(self, run: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
        run["catalogDigest"] = plan.get("catalogDigest")
        with self.worker.registry.pin(run["catalogDigest"]):
            return self._run(run, plan)

    def _run(self, run: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
        prior: dict[str, Any] = {}
        run["scope"] = plan.get("scope") or run.get("scope") or {}
        run["namespace"] = run.get("namespace") or (run["scope"] or {}).get("namespace") or ""
        run["workflow"] = plan.get("workflow") or run.get("workflow")
        run["collections"] = plan.get("collections") or {}
        run["citations"] = list(plan.get("citations") or [])
        run["skills"] = list(plan.get("skills") or [])
        run["planTools"] = list(plan.get("tools") or [])
        run["facts"] = self.store.list_facts(run["session_id"])
        run["status"] = "running"
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        if not any(event.get("type") == "run.accepted" for event in self.store.list_events(run["run_id"])):
            self.progress.emit(run, "run.accepted", text="The run was accepted.")
        if not any(event.get("type") == "run.planned" for event in self.store.list_events(run["run_id"])):
            self.progress.emit(
                run,
                "run.planned",
                revision=int(plan.get("revision") or 1),
                stepCount=len(plan.get("steps") or []),
                text=f"Pinned {len(plan.get('steps') or [])} steps for this goal.",
            )
        skip: set[str] = set()
        steps = list(plan.get("steps") or [])
        for index, step in enumerate(steps, start=1):
            if step["id"] in skip:
                self.progress.emit(
                    run,
                    "step.skipped",
                    stepId=step["id"],
                    stepIndex=index,
                    stepCount=len(steps),
                    stepType=step.get("type"),
                    capability=step.get("capability"),
                    text="Skipped this step.",
                )
                continue
            live = self.store.get_run(run["run_id"]) or run
            if live.get("status") in {"cancelling", "cancelled"}:
                run["status"] = "cancelled"
                run["updated_at"] = utcnow()
                self.store.put_run(run)
                self.progress.emit(run, "run.cancelled", text="The run was cancelled.")
                return run
            existing = self.store.get_checkpoint(run["run_id"], step["id"])
            if existing and existing["status"] == "completed" and not self._needs_refresh(step, existing, run):
                prior[step["id"]] = existing["result"]
                parked = self._park_for_gate(run, plan, step, prior)
                if parked:
                    return parked
                continue
            label, text = self.progress.describe(step)
            self.progress.emit(
                run,
                "step.started",
                stepId=step["id"],
                stepIndex=index,
                stepCount=len(steps),
                stepType=step.get("type"),
                capability=step.get("capability"),
                label=label,
                text=text,
            )
            self.progress.emit(
                run,
                "step.ready",
                stepId=step["id"],
                capability=step["capability"],
                text=text,
            )
            emit_audit(
                "step.dispatch",
                run_id=run["run_id"],
                step_id=step["id"],
                capability=step.get("capability"),
                namespace=run.get("namespace"),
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
                self.progress.emit(run, "step.failed", stepId=step["id"], error=str(exc), text="This step failed.")
                self.progress.emit(run, "run.failed", text="The run failed.")
                return run
            if outcome["status"] == "waiting":
                return self._park(run, step, outcome)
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
            self.progress.emit(
                run,
                "step.completed",
                stepId=step["id"],
                stepIndex=index,
                stepCount=len(steps),
                capability=step.get("capability"),
                label=label,
                text=completion_text(step, outcome["result"] if isinstance(outcome.get("result"), dict) else {}),
            )
            if step["type"] == "replan" or outcome["result"].get("replan"):
                replanned = self._replan(run, plan, prior)
                if replanned:
                    return replanned
            parked = self._park_for_gate(run, plan, step, prior)
            if parked:
                return parked
            if step["type"] == "condition" and not outcome["result"].get("branch"):
                skipped = self._skip_next(plan, step)
                if skipped:
                    skip.add(skipped)
                    prior[skipped] = {"skipped": True, "reason": "condition"}
        output = self._output(plan, prior)
        run["status"] = "completed"
        run["output"] = output
        run.pop("waiting", None)
        run.pop("progress", None)
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        self.progress.emit(run, "run.completed", text="The run completed.")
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

    def _park(self, run: dict[str, Any], step: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
        waiting = dict(outcome["result"])
        waiting["stepId"] = step["id"]
        self.sessions.checkpoint(
            run["run_id"],
            run["session_id"],
            step["id"],
            outcome["attemptId"],
            "waiting",
            waiting,
        )
        run["status"] = "waiting"
        run["waiting"] = waiting
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        self.progress.emit(
            run,
            "input.requested",
            stepId=step["id"],
            source=waiting.get("source"),
            text=str(waiting.get("prompt") or "This run needs information from the caller."),
        )
        emit_audit("input.requested", run_id=run["run_id"], step_id=step["id"], namespace=run.get("namespace"))
        return run

    def _needs_refresh(self, step: dict[str, Any], checkpoint: dict[str, Any], run: dict[str, Any]) -> bool:
        result = checkpoint.get("result") or {}
        if "answers" not in result:
            return False
        answers = (run.get("input") or {}).get("answers")
        return bool(answers) and not result.get("answers")

    def _park_for_gate(self, run: dict[str, Any], plan: dict[str, Any], step: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any] | None:
        for gate in plan.get("gates") or []:
            after = str(gate.get("after") or "")
            gate_id = str(gate.get("id") or "")
            if after != step["id"] or not gate_id:
                continue
            answered = ((run.get("input") or {}).get("gates") or {}).get(gate_id)
            if answered:
                continue
            waiting = {
                "needsInput": True,
                "source": "workflow",
                "stepId": step["id"],
                "gate": gate_id,
                "prompt": str(gate.get("prompt") or "This workflow needs input from the caller before it can continue."),
                "questions": gate.get("questions") or [{"id": "answer", "prompt": str(gate.get("prompt") or "Provide the input this workflow needs.")}],
                "choices": gate.get("choices") or [],
            }
            return self._park(run, {"id": f"gate:{gate_id}", "capability": gate_id}, {"attemptId": "atm_gate", "result": waiting})
        return None

    def _replan(self, run: dict[str, Any], plan: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any] | None:
        if not self.planner:
            return None
        run["status"] = "replanning"
        run["updated_at"] = utcnow()
        self.store.put_run(run)
        self.progress.emit(run, "run.replanning", text="Replanning the remaining steps.")
        next_plan = self.planner.plan(
            goal=str(run.get("goal") or plan.get("goal") or ""),
            scope=run.get("scope") or plan.get("scope") or {},
            generation=int(run.get("generation") or plan.get("generation") or 0),
            workflow=None,
            authorization=run.get("token"),
            revision=int(plan.get("revision") or 1) + 1,
            plan_id=str(plan.get("planId") or run.get("plan_id") or ""),
        )
        completed = {step_id for step_id, result in prior.items() if not (isinstance(result, dict) and result.get("skipped"))}
        next_plan["steps"] = [step for step in next_plan.get("steps") or [] if step["id"] not in completed] or next_plan.get("steps") or []
        self.sessions.record_plan(run["session_id"], next_plan)
        run["plan_id"] = next_plan["planId"]
        run["status"] = "running"
        self.store.put_run(run)
        return self.run(run, next_plan)

    def _skip_next(self, plan: dict[str, Any], step: dict[str, Any]) -> str | None:
        ids = [item["id"] for item in plan.get("steps") or []]
        if step["id"] not in ids:
            return None
        index = ids.index(step["id"])
        if index + 1 >= len(ids):
            return None
        return ids[index + 1]

    def _output(self, plan: dict[str, Any], prior: dict[str, Any]) -> dict[str, Any]:
        present = prior.get("present") or {}
        selection = present.get("selection")
        decide = prior.get("decide") or prior.get("act") or prior.get("explain") or prior.get("compose") or prior.get("code") or {}
        if not selection:
            selection = decide.get("selection")
        delivery = {}
        if "expectedWrites" in decide:
            expected = decide["expectedWrites"]
            namespace = (plan.get("scope") or {}).get("namespace")
            status = write_status(namespace, expected, decide.get("written")) if expected else "not_requested"
            delivery = {"delivery": {"status": status}}
        result = None
        for step in prior.values():
            if isinstance(step, dict) and "result" in step and step.get("codeMode"):
                result = step.get("result")
        return {
            "workflow": plan.get("workflow"),
            "citations": decide.get("sourceCitations", plan.get("citations") or []),
            "selection": selection,
            "statement": decide.get("statement"),
            "documents": decide.get("documents"),
            **delivery,
            "scope": plan.get("scope"),
            "stage": plan.get("stage"),
            "collections": decide.get("collections") or plan.get("collections"),
            "result": result if result is not None else decide.get("result"),
            "codeMode": decide.get("codeMode"),
            "steps": prior,
        }
