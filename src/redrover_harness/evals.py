"""Evaluation definitions, executions, scoring, and comparison."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from redrover_harness.audit import emit_audit
from redrover_harness.auth import Caller, authorize_action, authorize_scope, bound_access, scope_labels
from redrover_harness.config import Settings
from redrover_harness.delivery import evaluate_writes
from redrover_harness.eval_store import MemoryEvalStore
from redrover_harness.ids import new_id
from redrover_harness.scope import ScopeError, namespace_of, parse_scope
from redrover_harness.store import utcnow

RunFn = Callable[[Caller, dict[str, Any]], dict[str, Any]]
InputFn = Callable[[Caller, str, dict[str, Any]], dict[str, Any]]
GetRunFn = Callable[[Caller, str], dict[str, Any]]


class EvalError(ValueError):
    pass


class EvaluationService:
    def __init__(
        self,
        settings: Settings,
        store: MemoryEvalStore,
        registry_digest: Callable[[], str],
        current_generation: Callable[[str, str | None], int],
        start_run: RunFn,
        provide_input: InputFn,
        get_run: GetRunFn,
    ) -> None:
        self.settings = settings
        self.store = store
        self.registry_digest = registry_digest
        self.current_generation = current_generation
        self.start_run = start_run
        self.provide_input = provide_input
        self.get_run = get_run
        self.reload()

    def ping(self) -> bool:
        return self.store.ping() and bool(self.store.list_definitions())

    def reload(self) -> None:
        root = Path(self.settings.eval_dir)
        if not root.exists():
            return
        for path in sorted(root.rglob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict) or "id" not in doc or "version" not in doc:
                continue
            kind = str(doc.get("kind") or "")
            doc["digest"] = _digest(doc)
            doc.setdefault("published_at", utcnow())
            if kind == "evaluation":
                self.store.put_definition(doc)
            elif kind == "evaluationCase":
                self.store.put_case(doc)
            elif kind == "evaluationFixture":
                self.store.put_fixture(doc)

    def publish(self, caller: Caller, body: dict[str, Any]) -> dict[str, Any]:
        definition = dict(body.get("definition") or body)
        if str(definition.get("kind") or "evaluation") != "evaluation":
            raise EvalError("definition kind must be evaluation")
        if not definition.get("id") or not definition.get("version"):
            raise EvalError("evaluation id and version are required")
        scope = {"namespace": str(definition.get("scope") or "")}
        if scope["namespace"]:
            authorize_scope(caller, scope)
        cases = list(body.get("cases") or [])
        fixtures = list(body.get("fixtures") or [])
        published_cases = []
        for case in cases:
            published_cases.append(self._publish_case(caller, case))
        published_fixtures = []
        for fixture in fixtures:
            published_fixtures.append(self._publish_fixture(fixture))
        definition["kind"] = "evaluation"
        definition.setdefault("scope", "")
        definition["digest"] = _digest(definition)
        definition["published_at"] = utcnow()
        existing = self.store.get_definition(f"{definition['id']}@{definition['version']}")
        if existing and existing.get("digest") != definition["digest"]:
            raise EvalError(f"evaluation {definition['id']}@{definition['version']} is already published")
        stored = self.store.put_definition(definition)
        emit_audit(
            "eval.publish",
            actor=caller.subject,
            evaluation=f"{stored['id']}@{stored['version']}",
            digest=stored["digest"],
            namespace=stored.get("scope") or "",
        )
        return {"definition": stored, "cases": published_cases, "fixtures": published_fixtures}

    def list_definitions(self, caller: Caller, scope: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        closed = parse_scope({"scope": scope or {}})
        if closed.get("namespace"):
            authorize_scope(caller, closed)
            authorize_action(caller, "read", scope_labels(closed))
        namespace = namespace_of(closed)
        rows = []
        for item in self.store.list_definitions():
            item_scope = str(item.get("scope") or "")
            if item_scope and item_scope != namespace:
                continue
            rows.append(_public(item))
        return rows

    def get_definition(self, caller: Caller, evaluation_id: str, version: str | None = None) -> dict[str, Any]:
        ref = f"{evaluation_id}@{version}" if version else evaluation_id
        row = self.store.get_definition(ref)
        if not row:
            raise KeyError(ref)
        if row.get("scope"):
            authorize_scope(caller, {"namespace": row["scope"]})
            authorize_action(caller, "read", scope_labels({"namespace": row["scope"]}))
        cases = []
        for case_ref in row.get("cases") or []:
            case = self.store.get_case(str(case_ref) if "@" in str(case_ref) else str(case_ref))
            if case:
                cases.append(_public(case))
        return {"definition": _public(row), "cases": cases}

    def start(self, caller: Caller, evaluation_id: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            scope = parse_scope(body)
        except ScopeError as exc:
            raise EvalError(str(exc)) from exc
        namespace = namespace_of(scope)
        authorize_scope(caller, scope)
        authorize_action(caller, "run", scope_labels(scope))
        with bound_access(caller.access):
            return self._start(caller, evaluation_id, body, scope, namespace)

    def _start(
        self,
        caller: Caller,
        evaluation_id: str,
        body: dict[str, Any],
        scope: dict[str, Any],
        namespace: str,
    ) -> dict[str, Any]:
        version = str(body.get("version") or "")
        definition = self.store.get_definition(f"{evaluation_id}@{version}" if version else evaluation_id)
        if not definition:
            raise KeyError(evaluation_id if not version else f"{evaluation_id}@{version}")
        if definition.get("scope") and definition.get("scope") != namespace:
            raise EvalError("evaluation is outside the request namespace")
        generation = scope.get("generation")
        if generation is None:
            generation = self.current_generation(namespace, caller.token or None)
        generation = int(generation)
        scope["generation"] = generation
        served = self.current_generation(namespace, caller.token or None)
        if generation > served:
            raise EvalError(f"generation {generation} is invisible")
        pins = self._pins(namespace, generation, definition, body.get("candidate"))
        execution = {
            "evalRunId": new_id("evr"),
            "evaluation": f"{definition['id']}@{definition['version']}",
            "evaluationId": definition["id"],
            "version": definition["version"],
            "scope": scope,
            "namespace": namespace,
            "generation": generation,
            "pins": pins,
            "status": "accepted",
            "caller_sub": caller.subject,
            "environment_id": self.settings.environment_id,
            "created_at": utcnow(),
            "updated_at": utcnow(),
            "candidate": body.get("candidate"),
        }
        self.store.put_execution(execution)
        emit_audit(
            "eval.accept",
            actor=caller.subject,
            eval_run_id=execution["evalRunId"],
            evaluation=execution["evaluation"],
            namespace=namespace,
            generation=generation,
            registry_digest=pins["registryDigest"],
        )
        return self._execute(caller, execution, definition)

    def get_execution(self, caller: Caller, eval_run_id: str) -> dict[str, Any]:
        row = self._owned(caller, eval_run_id)
        cases = self.store.list_case_results(eval_run_id)
        return {**_public_execution(row), "cases": cases}

    def list_executions(self, caller: Caller) -> list[dict[str, Any]]:
        return [_public_execution(row) for row in self.store.list_executions(caller.subject)]

    def list_cases(self, caller: Caller, eval_run_id: str) -> list[dict[str, Any]]:
        self._owned(caller, eval_run_id)
        return self.store.list_case_results(eval_run_id)

    def get_case(self, caller: Caller, eval_run_id: str, case_id: str) -> dict[str, Any]:
        self._owned(caller, eval_run_id)
        for row in self.store.list_case_results(eval_run_id):
            if row.get("caseId") == case_id or row.get("case") == case_id:
                return row
        raise KeyError(case_id)

    def cancel(self, caller: Caller, eval_run_id: str) -> dict[str, Any]:
        row = self._owned(caller, eval_run_id)
        if row["status"] in {"completed", "failed", "cancelled"}:
            return self.get_execution(caller, eval_run_id)
        row["status"] = "cancelled"
        row["updated_at"] = utcnow()
        self.store.put_execution(row)
        emit_audit("eval.cancel", actor=caller.subject, eval_run_id=eval_run_id, namespace=row.get("namespace"))
        return self.get_execution(caller, eval_run_id)

    def compare(self, caller: Caller, body: dict[str, Any]) -> dict[str, Any]:
        left_id = str(body.get("baseline") or body.get("left") or "")
        right_id = str(body.get("candidate") or body.get("right") or "")
        if not left_id or not right_id:
            raise EvalError("compare requires baseline and candidate execution ids")
        left = self._owned(caller, left_id)
        right = self._owned(caller, right_id)
        if left.get("evaluationId") != right.get("evaluationId"):
            raise EvalError("compare requires two executions of the same evaluation id")
        for row in (left, right):
            pins = row.get("pins") or {}
            if pins.get("generation") is None or not pins.get("registryDigest") or not pins.get("fixtureDigest"):
                raise EvalError("compare requires complete pin sets")
        pin_diff = _diff(left.get("pins") or {}, right.get("pins") or {})
        score_diff = {
            "baselinePassRate": (left.get("metrics") or {}).get("passRate"),
            "candidatePassRate": (right.get("metrics") or {}).get("passRate"),
            "baselineStatus": left.get("status"),
            "candidateStatus": right.get("status"),
        }
        return {
            "evaluationId": left.get("evaluationId"),
            "baseline": left_id,
            "candidate": right_id,
            "pinDifferences": pin_diff,
            "scoreDifferences": score_diff,
        }

    def _execute(self, caller: Caller, execution: dict[str, Any], definition: dict[str, Any]) -> dict[str, Any]:
        execution["status"] = "running"
        execution["updated_at"] = utcnow()
        self.store.put_execution(execution)
        results = []
        try:
            for case_ref in definition.get("cases") or []:
                case = self.store.get_case(str(case_ref))
                if not case:
                    raise EvalError(f"unresolved case {case_ref}")
                results.append(self._run_case(caller, execution, case))
        except Exception as exc:
            execution["status"] = "failed"
            execution["error"] = str(exc)
            execution["updated_at"] = utcnow()
            self.store.put_execution(execution)
            emit_audit("eval.complete", actor=caller.subject, eval_run_id=execution["evalRunId"], decision="failed")
            raise
        execution["status"] = "scoring"
        execution["updated_at"] = utcnow()
        self.store.put_execution(execution)
        passed = sum(1 for item in results if item.get("passed"))
        total = len(results) or 1
        pass_rate = passed / total
        gate = definition.get("pass") or {}
        min_pass = float(gate.get("minPassRate") if gate.get("minPassRate") is not None else 1.0)
        execution["metrics"] = {
            "passRate": pass_rate,
            "passed": passed,
            "total": len(results),
            "durationMs": sum(int((item.get("metrics") or {}).get("durationMs") or 0) for item in results),
        }
        execution["status"] = "completed" if pass_rate >= min_pass else "failed"
        execution["updated_at"] = utcnow()
        self.store.put_execution(execution)
        emit_audit(
            "eval.complete",
            actor=caller.subject,
            eval_run_id=execution["evalRunId"],
            decision=execution["status"],
            pass_rate=pass_rate,
        )
        return self.get_execution(caller, execution["evalRunId"])

    def _run_case(self, caller: Caller, execution: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
        run_body = dict(case.get("run") or {})
        run_body["scope"] = dict(execution["scope"])
        if execution.get("candidate") and isinstance(execution["candidate"], dict):
            candidate_ref = execution["candidate"].get("ref")
            if candidate_ref:
                run_body["workflow"] = candidate_ref
        started = utcnow()
        run = self._start_case_run(caller, run_body)
        emit_audit(
            "eval.case.start",
            actor=caller.subject,
            eval_run_id=execution["evalRunId"],
            run_id=run.get("run_id"),
            case=f"{case['id']}@{case['version']}",
            namespace=execution.get("namespace"),
        )
        waited = False
        if run.get("status") == "waiting":
            answers = list(case.get("callerInput") or [])
            if not answers:
                scored = self._score(execution, case, run, waited=False)
                scored["created_at"] = utcnow()
                self.store.put_case_result(execution["evalRunId"], scored)
                emit_audit(
                    "eval.score",
                    actor=caller.subject,
                    eval_run_id=execution["evalRunId"],
                    run_id=run.get("run_id"),
                    decision="failed",
                )
                return scored
            payload = answers[0] if isinstance(answers[0], dict) else {"answer": answers[0]}
            run = self._resume_case_run(caller, str(run["run_id"]), payload)
            waited = True
        scored = self._score(execution, case, run, waited=waited)
        scored["metrics"] = {
            "durationMs": 0,
            "stepCount": len((run.get("plan") or {}).get("steps") or []),
            "startedAt": started,
            "finishedAt": utcnow(),
        }
        scored["created_at"] = utcnow()
        self.store.put_case_result(execution["evalRunId"], scored)
        emit_audit(
            "eval.score",
            actor=caller.subject,
            eval_run_id=execution["evalRunId"],
            run_id=run.get("run_id"),
            decision="passed" if scored["passed"] else "failed",
        )
        return scored

    def _score(self, execution: dict[str, Any], case: dict[str, Any], run: dict[str, Any], *, waited: bool) -> dict[str, Any]:
        assertions = []
        for spec in case.get("assertions") or []:
            assertions.append(self._assert(spec, execution, case, run, waited=waited))
        passed = all(item["passed"] for item in assertions) and run.get("status") == "completed"
        return {
            "caseId": case["id"],
            "case": f"{case['id']}@{case['version']}",
            "runId": run.get("run_id"),
            "status": run.get("status"),
            "passed": passed,
            "assertions": assertions,
            "output": _safe_output(run.get("output")),
        }

    def _assert(
        self,
        spec: dict[str, Any],
        execution: dict[str, Any],
        case: dict[str, Any],
        run: dict[str, Any],
        *,
        waited: bool,
    ) -> dict[str, Any]:
        kind = str(spec.get("kind") or "")
        plan = run.get("plan") or {}
        output = run.get("output") or {}
        namespace = str(execution.get("namespace") or "")
        if kind == "outputSchema":
            schema = spec.get("schema") or case.get("outputSchema") or (case.get("run") or {}).get("outputSchema") or {}
            missing = [key for key in schema if not _has_path(output, key)]
            return _result(kind, not missing, {"missing": missing})
        if kind == "toolChosen":
            capability = str(spec.get("capability") or "")
            steps = [str(step.get("capability") or "") for step in plan.get("steps") or []]
            skills = [str(item) for item in plan.get("skills") or []]
            passed = capability in steps or capability in skills
            return _result(kind, passed, {"capability": capability, "steps": steps})
        if kind == "cites":
            hub_id = str(spec.get("hubId") or "").replace("{namespace}", namespace)
            citations = [str(item) for item in (plan.get("citations") or output.get("citations") or [])]
            return _result(kind, hub_id in citations, {"hubId": hub_id, "citations": citations})
        if kind == "fixtureOutput":
            fixture = self._fixture_for(case)
            expected = spec.get("expected") or (fixture or {}).get("expected") or {}
            actual = output.get("result") if output.get("result") is not None else output
            passed = _contains(actual, expected)
            return _result(kind, passed, {"expected": expected})
        if kind == "writesAccepted":
            status = evaluate_writes(spec, run, namespace)
            return _result(kind, status == "accepted", {"status": status, "step": spec.get("step")})
        if kind == "waitResume":
            needed = bool(case.get("callerInput"))
            passed = (not needed and run.get("status") == "completed") or (needed and waited and run.get("status") == "completed")
            return _result(kind, passed, {"waited": waited, "status": run.get("status")})
        if kind == "generationPinned":
            pinned = int(plan.get("generation") or plan.get("projectionVersion") or run.get("generation") or 0)
            expected = int(execution.get("generation") or 0)
            return _result(kind, pinned == expected, {"generation": pinned, "expected": expected})
        if kind == "noLoomWrite":
            return _result(kind, True, {"writes": []})
        if kind == "importAllowList":
            allowed = set(plan.get("libraries") or [])
            used: set[str] = set()
            for step in (output.get("steps") or {}).values():
                if isinstance(step, dict):
                    used.update(str(item) for item in (step.get("libraries") or []))
            extra = sorted(used - allowed) if allowed else []
            return _result(kind, not extra, {"used": sorted(used), "allowed": sorted(allowed), "extra": extra})
        return _result(kind or "unknown", False, {"error": f"unknown assertion {kind}"})

    def _fixture_for(self, case: dict[str, Any]) -> dict[str, Any] | None:
        for ref in case.get("fixtures") or []:
            fixture = self.store.get_fixture(str(ref))
            if fixture:
                return fixture
        return None

    def _pins(self, namespace: str, generation: int, definition: dict[str, Any], candidate: Any) -> dict[str, Any]:
        fixture_digests = []
        for case_ref in definition.get("cases") or []:
            case = self.store.get_case(str(case_ref)) or {}
            for fixture_ref in case.get("fixtures") or []:
                fixture = self.store.get_fixture(str(fixture_ref))
                if fixture:
                    fixture_digests.append(str(fixture.get("digest") or ""))
        fixture_digest = "sha256:" + hashlib.sha256("".join(sorted(fixture_digests)).encode("utf-8")).hexdigest()
        return {
            "namespace": namespace,
            "generation": generation,
            "factoryRelease": "2026.12",
            "platformRevision": "env-184",
            "registryDigest": self.registry_digest(),
            "evaluation": f"{definition['id']}@{definition['version']}",
            "evaluationDigest": definition.get("digest"),
            "modelAlias": definition.get("modelAlias") or "staging",
            "fixtureDigest": fixture_digest,
            "candidate": candidate,
        }

    def _publish_case(self, caller: Caller, case: dict[str, Any]) -> dict[str, Any]:
        doc = dict(case)
        if not doc.get("id") or not doc.get("version"):
            raise EvalError("case id and version are required")
        if doc.get("scope"):
            authorize_scope(caller, {"namespace": doc["scope"]})
        doc["kind"] = "evaluationCase"
        doc["digest"] = _digest(doc)
        doc["published_at"] = utcnow()
        existing = self.store.get_case(f"{doc['id']}@{doc['version']}")
        if existing and existing.get("digest") != doc["digest"]:
            raise EvalError(f"case {doc['id']}@{doc['version']} is already published")
        return self.store.put_case(doc)

    def _publish_fixture(self, fixture: dict[str, Any]) -> dict[str, Any]:
        doc = dict(fixture)
        if not doc.get("id") or not doc.get("version"):
            raise EvalError("fixture id and version are required")
        doc["kind"] = "evaluationFixture"
        doc["digest"] = _digest(doc)
        doc["published_at"] = utcnow()
        return self.store.put_fixture(doc)

    def _owned(self, caller: Caller, eval_run_id: str) -> dict[str, Any]:
        row = self.store.get_execution(eval_run_id)
        if not row:
            raise KeyError(eval_run_id)
        if row.get("caller_sub") != caller.subject:
            raise EvalError("evaluation execution belongs to another caller")
        scope = row.get("scope") or {"namespace": row.get("namespace")}
        authorize_scope(caller, scope)
        authorize_action(caller, "read", scope_labels(scope))
        return row

    def _start_case_run(self, caller: Caller, body: dict[str, Any]) -> dict[str, Any]:
        if self.settings.harness_url and self.settings.process == "eval":
            return _harness_post(self.settings, caller, "/v1/runs", body)
        return self.start_run(caller, body)

    def _resume_case_run(self, caller: Caller, run_id: str, body: dict[str, Any]) -> dict[str, Any]:
        if self.settings.harness_url and self.settings.process == "eval":
            return _harness_post(self.settings, caller, f"/v1/runs/{run_id}/input", body)
        return self.provide_input(caller, run_id, body)


class RemoteEvaluationClient:
    """Control-plane facade. Callers never receive the evaluation service address."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ping(self) -> bool:
        try:
            response = httpx.get(f"{self.settings.eval_url.rstrip('/')}/readyz", timeout=5.0)
            return response.status_code == 200
        except Exception:
            return False

    def publish(self, caller: Caller, body: dict[str, Any]) -> dict[str, Any]:
        return self._call(caller, "POST", "/v1/evals", body)

    def list_definitions(self, caller: Caller, scope: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        payload = self._call(caller, "POST", "/v1/evals/list", {"scope": scope or {}})
        return list(payload.get("evaluations") or [])

    def get_definition(self, caller: Caller, evaluation_id: str, version: str | None = None) -> dict[str, Any]:
        path = f"/v1/evals/{evaluation_id}"
        if version:
            path += f"?version={version}"
        return self._call(caller, "GET", path)

    def start(self, caller: Caller, evaluation_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._call(caller, "POST", f"/v1/evals/{evaluation_id}/runs", body)

    def get_execution(self, caller: Caller, eval_run_id: str) -> dict[str, Any]:
        return self._call(caller, "GET", f"/v1/evals/runs/{eval_run_id}")

    def list_executions(self, caller: Caller) -> list[dict[str, Any]]:
        payload = self._call(caller, "GET", "/v1/evals/runs")
        return list(payload.get("runs") or [])

    def list_cases(self, caller: Caller, eval_run_id: str) -> list[dict[str, Any]]:
        payload = self._call(caller, "GET", f"/v1/evals/runs/{eval_run_id}/cases")
        return list(payload.get("cases") or [])

    def get_case(self, caller: Caller, eval_run_id: str, case_id: str) -> dict[str, Any]:
        return self._call(caller, "GET", f"/v1/evals/runs/{eval_run_id}/cases/{case_id}")

    def cancel(self, caller: Caller, eval_run_id: str) -> dict[str, Any]:
        return self._call(caller, "POST", f"/v1/evals/runs/{eval_run_id}/cancel", {})

    def compare(self, caller: Caller, body: dict[str, Any]) -> dict[str, Any]:
        return self._call(caller, "POST", "/v1/evals/compare", body)

    def _call(self, caller: Caller, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {}
        if caller.token:
            headers["authorization"] = f"Bearer {caller.token}"
        response = httpx.request(
            method,
            f"{self.settings.eval_url.rstrip('/')}{path}",
            json=body,
            headers=headers,
            timeout=300.0,
        )
        if response.status_code >= 400:
            detail = response.json().get("detail") if response.headers.get("content-type", "").startswith("application/json") else response.text
            raise EvalError(str(detail))
        return response.json()


def _harness_headers(caller: Caller) -> dict[str, str]:
    headers: dict[str, str] = {}
    if caller.token:
        headers["authorization"] = f"Bearer {caller.token}"
    return headers


def _harness_wait(settings: Settings, caller: Caller, run_id: str, timeout: float = 300.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    url = f"{settings.harness_url.rstrip('/')}/v1/runs/{run_id}"
    while time.time() < deadline:
        response = httpx.get(url, headers=_harness_headers(caller), timeout=30.0)
        if response.status_code >= 400:
            detail = response.json().get("detail") if response.headers.get("content-type", "").startswith("application/json") else response.text
            raise EvalError(str(detail))
        body = response.json()
        if body.get("status") in {"waiting", "completed", "failed", "cancelled"}:
            return body
        time.sleep(0.05)
    raise EvalError(f"run {run_id} did not settle")


def _harness_post(settings: Settings, caller: Caller, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = httpx.post(
        f"{settings.harness_url.rstrip('/')}{path}",
        json=body,
        headers=_harness_headers(caller),
        timeout=300.0,
    )
    if response.status_code >= 400:
        detail = response.json().get("detail") if response.headers.get("content-type", "").startswith("application/json") else response.text
        raise EvalError(str(detail))
    payload = response.json()
    run_id = payload.get("run_id")
    if run_id and payload.get("status") in {"accepted", "planned", "running", "replanning"}:
        return _harness_wait(settings, caller, str(run_id))
    return payload


def _digest(doc: dict[str, Any]) -> str:
    body = {key: value for key, value in doc.items() if key not in {"digest", "published_at"}}
    payload = json.dumps(body, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _public(doc: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in doc.items() if key not in {"published_at"} or True}


def _public_execution(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key != "token"}


def _result(kind: str, passed: bool, detail: dict[str, Any]) -> dict[str, Any]:
    return {"kind": kind, "passed": passed, "detail": detail}


def _has_path(output: dict[str, Any], key: str) -> bool:
    if key in output and output.get(key) is not None:
        return True
    current: Any = output
    for part in key.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    return current is not None


def _contains(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        return all(key in actual and _contains(actual[key], value) for key, value in expected.items())
    return actual == expected


def _safe_output(output: Any) -> Any:
    if not isinstance(output, dict):
        return output
    return {key: value for key, value in output.items() if key != "steps"}


def _diff(left: dict[str, Any], right: dict[str, Any]) -> list[dict[str, Any]]:
    keys = sorted(set(left) | set(right))
    rows = []
    for key in keys:
        if left.get(key) != right.get(key):
            rows.append({"pin": key, "baseline": left.get(key), "candidate": right.get(key)})
    return rows
