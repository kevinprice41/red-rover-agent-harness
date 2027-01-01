"""HTTP surfaces for the harness processes."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from redrover_harness.auth import authenticate, authorize_scope, bound_access
from redrover_harness.config import Settings, load_settings
from redrover_harness.control import http_error
from redrover_harness.metrics import READY, REQUESTS, metrics_payload
from redrover_harness.progress import TERMINAL
from redrover_harness.runtime import Harness, build_harness
from redrover_harness.scope import parse_scope
from redrover_harness.telemetry import instrument_app


def _health(app: FastAPI, process: str, ready_fn) -> None:
    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        REQUESTS.labels(process, "/healthz", "200").inc()
        return {"status": "ok", "process": process}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        ready = bool(ready_fn())
        READY.labels(process).set(1 if ready else 0)
        status = 200 if ready else 503
        REQUESTS.labels(process, "/readyz", str(status)).inc()
        return JSONResponse({"status": "ready" if ready else "not-ready"}, status_code=status)

    @app.get("/metrics")
    def metrics() -> Response:
        payload, content_type = metrics_payload()
        return Response(payload, media_type=content_type)


def _caller(harness: Harness, authorization: str | None):
    try:
        return authenticate(harness.settings, authorization)
    except Exception as exc:
        status, message = http_error(exc)
        raise HTTPException(status_code=status, detail=message) from exc


def _bound(harness: Harness, authorization: str | None):
    caller = _caller(harness, authorization)
    return caller, bound_access(caller.access)


def _raise(exc: Exception) -> None:
    status, message = http_error(exc)
    raise HTTPException(status_code=status, detail=message) from exc


def _catalog_receipt(app: FastAPI, harness: Harness) -> None:
    @app.get("/catalog-receipt")
    def catalog_receipt() -> dict[str, str]:
        harness.registry.refresh()
        return {"packageDigest": harness.registry.package_digest, "hubCommit": os.environ.get("HUB_CATALOG_COMMIT", "")}


def control_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover harness control plane", docs_url=None, redoc_url=None)
    app.state.harness = harness
    if harness.settings.process == "all":
        _catalog_receipt(app, harness)
    _health(app, harness.settings.process or "control", lambda: harness.store.ping() and harness.registry.ping() and harness.evals.ping())

    @app.get("/v1/status")
    def status() -> dict[str, Any]:
        return harness.control.status()

    @app.post("/v1/registry")
    def registry(body: dict[str, Any] | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                harness.registry.refresh()
                scope = parse_scope(body or {})
                authorize_scope(caller, scope)
                kind = str((body or {}).get("kind") or "") or None
                include_all = not scope.get("namespace") and not scope.get("refs")
                return {
                    "digest": harness.registry.digest(),
                    "packageDigest": harness.registry.package_digest,
                    "scope": scope,
                    "capabilities": harness.registry.list(scope, kind=kind, include_all=include_all),
                }
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/registry/search")
    def registry_search(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                scope = parse_scope(body)
                authorize_scope(caller, scope)
                query = str(body.get("query") or body.get("q") or scope.get("query") or "")
                return {"scope": scope, "hits": harness.registry.search(query, scope)}
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/registry/dial")
    def registry_dial(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                scope = parse_scope(body)
                authorize_scope(caller, scope)
                return harness.registry.dial(scope, ref=body.get("ref"))
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/registry/resolve")
    def registry_resolve(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                if body.get("scope") is not None:
                    authorize_scope(caller, parse_scope(body))
                ref = str(body.get("ref") or "")
                if body.get("align"):
                    return harness.registry.align(ref)
                return harness.registry.resolve(ref)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/registry/{capability_id}")
    def registry_get(capability_id: str, version: str | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _, access = _bound(harness, authorization)
        try:
            with access:
                ref = f"{capability_id}@{version}" if version else capability_id
                if "@" in ref:
                    return harness.registry.resolve(ref)
                return {k: v for k, v in harness.registry.get(ref).items() if k != "_source"}
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/runs")
    def start_run(body: dict[str, Any], authorization: str | None = Header(default=None)) -> JSONResponse:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                return JSONResponse(harness.control.start_run(caller, body, wait=False), status_code=202)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/runs")
    def list_runs(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        return {"runs": harness.control.list_runs(caller)}

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.control.get_run(caller, run_id)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/runs/{run_id}/delivery")
    def delivery(run_id: str, generation: int, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                return harness.control.delivery(caller, run_id, generation)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/runs/{run_id}/events")
    def run_events(
        run_id: str,
        request: Request,
        after: int | None = None,
        follow: bool = True,
        authorization: str | None = Header(default=None),
    ) -> StreamingResponse:
        caller = _caller(harness, authorization)
        try:
            harness.control.get_run(caller, run_id)
        except Exception as exc:
            _raise(exc)
            raise
        start = after
        if start is None:
            header = request.headers.get("last-event-id")
            start = int(header) if header and header.isdigit() else 0

        def stream():
            import json

            cursor = int(start or 0)
            idle = 0
            while True:
                events = harness.control.events(caller, run_id, after=cursor)
                if not events and follow:
                    events = harness.control.follow_events(caller, run_id, after=cursor, timeout=15.0)
                if not events:
                    idle += 1
                    run = harness.control.get_run(caller, run_id)
                    if not follow or run.get("status") in TERMINAL:
                        break
                    if idle >= 40:
                        break
                    continue
                idle = 0
                for event in events:
                    cursor = int(event.get("seq") or cursor)
                    yield f"id: {cursor}\ndata: {json.dumps(event)}\n\n"
                run = harness.control.get_run(caller, run_id)
                if not follow and not harness.control.events(caller, run_id, after=cursor):
                    break
                if follow and run.get("status") in TERMINAL:
                    leftover = harness.control.events(caller, run_id, after=cursor)
                    if not leftover:
                        break

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/v1/runs/{run_id}/cancel")
    def cancel_run(run_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.control.cancel(caller, run_id)
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/runs/{run_id}/input")
    def provide_input(run_id: str, body: dict[str, Any], authorization: str | None = Header(default=None)) -> JSONResponse:
        caller = _caller(harness, authorization)
        try:
            return JSONResponse(harness.control.provide_input(caller, run_id, body, wait=False), status_code=202)
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/runs/{run_id}/gates")
    def decide_gate(run_id: str, body: dict[str, Any], authorization: str | None = Header(default=None)) -> JSONResponse:
        caller = _caller(harness, authorization)
        try:
            return JSONResponse(harness.control.provide_input(caller, run_id, body, wait=False), status_code=202)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/sessions/{session_id}")
    def get_session(session_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.control.get_session(caller, session_id)
        except Exception as exc:
            _raise(exc)
            raise

    _eval_routes(app, harness)

    @app.get("/api/docs")
    def docs_index() -> dict[str, Any]:
        return {
            "pages": [
                "README.md",
                "implementation/README.md",
                "implementation/architecture.md",
                "implementation/layout.md",
                "implementation/config.md",
                "implementation/processes.md",
                "implementation/http.md",
                "implementation/auth.md",
                "implementation/registry.md",
                "implementation/planner.md",
                "implementation/runs.md",
                "implementation/orchestrator.md",
                "implementation/worker.md",
                "implementation/tools.md",
                "implementation/knowledge.md",
                "implementation/code-mode.md",
                "implementation/session.md",
                "implementation/evals.md",
                "implementation/store.md",
                "implementation/data.md",
                "implementation/flows.md",
                "implementation/local.md",
                "implementation/deploy.md",
                "implementation/observability.md",
                "implementation/tests.md",
            ]
        }

    @app.get("/api/docs/{path:path}")
    def docs_page(path: str) -> Response:
        if ".." in path:
            raise HTTPException(status_code=400, detail="invalid path")
        target = Path(harness.settings.docs_root) / path
        if not target.exists():
            raise HTTPException(status_code=404, detail="not found")
        media = "image/svg+xml" if target.suffix == ".svg" else "text/plain; charset=utf-8"
        return Response(target.read_text(encoding="utf-8"), media_type=media)

    instrument_app(app)
    return app


def _eval_routes(app: FastAPI, harness: Harness) -> None:
    @app.post("/v1/evals")
    def publish_eval(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.evals.publish(caller, body)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/evals")
    def list_evals(
        namespace: str | None = None,
        generation: int | None = None,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            scope = {"namespace": namespace or "", "generation": generation}
            return {"evaluations": harness.evals.list_definitions(caller, scope)}
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/evals/list")
    def list_evals_post(body: dict[str, Any] | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            scope = parse_scope(body or {})
            return {"evaluations": harness.evals.list_definitions(caller, scope)}
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/evals/runs")
    def list_eval_runs(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return {"runs": harness.evals.list_executions(caller)}
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/evals/compare")
    def compare_evals(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.evals.compare(caller, body)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/evals/runs/{eval_run_id}")
    def get_eval_run(eval_run_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.evals.get_execution(caller, eval_run_id)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/evals/runs/{eval_run_id}/cases")
    def list_eval_cases(eval_run_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return {"cases": harness.evals.list_cases(caller, eval_run_id)}
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/evals/runs/{eval_run_id}/cases/{case_id}")
    def get_eval_case(eval_run_id: str, case_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.evals.get_case(caller, eval_run_id, case_id)
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/evals/runs/{eval_run_id}/cancel")
    def cancel_eval_run(eval_run_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.evals.cancel(caller, eval_run_id)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/evals/{evaluation_id}")
    def get_eval(evaluation_id: str, version: str | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.evals.get_definition(caller, evaluation_id, version)
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/evals/{evaluation_id}/runs")
    def start_eval(evaluation_id: str, body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.evals.start(caller, evaluation_id, body)
        except Exception as exc:
            _raise(exc)
            raise

    instrument_app(app)
    return app


def eval_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover evaluation service", docs_url=None, redoc_url=None)
    _health(app, "eval", harness.evals.ping)
    _eval_routes(app, harness)
    instrument_app(app)
    return app


def registry_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover capability registry", docs_url=None, redoc_url=None)
    _health(app, "registry", harness.registry.ping)

    @app.post("/v1/registry")
    def registry(body: dict[str, Any] | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                harness.registry.refresh()
                scope = parse_scope(body or {})
                authorize_scope(caller, scope)
                kind = str((body or {}).get("kind") or "") or None
                include_all = not scope.get("namespace") and not scope.get("refs")
                return {
                    "digest": harness.registry.digest(),
                    "scope": scope,
                    "capabilities": harness.registry.list(scope, kind=kind, include_all=include_all),
                }
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/registry/search")
    def registry_search(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                scope = parse_scope(body)
                authorize_scope(caller, scope)
                query = str(body.get("query") or body.get("q") or scope.get("query") or "")
                return {"scope": scope, "hits": harness.registry.search(query, scope)}
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/registry/dial")
    def registry_dial(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                scope = parse_scope(body)
                authorize_scope(caller, scope)
                return harness.registry.dial(scope, ref=body.get("ref"))
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/registry/resolve")
    def resolve(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                if body.get("scope") is not None:
                    authorize_scope(caller, parse_scope(body))
                ref = str(body.get("ref") or "")
                return harness.registry.align(ref) if body.get("align") else harness.registry.resolve(ref)
        except Exception as exc:
            _raise(exc)
            raise

    instrument_app(app)
    return app


def session_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover session service", docs_url=None, redoc_url=None)
    _health(app, "session", harness.store.ping)

    @app.get("/v1/sessions/{session_id}")
    def get_session(session_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                return harness.control.get_session(caller, session_id)
        except Exception as exc:
            _raise(exc)
            raise

    instrument_app(app)
    return app


def worker_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover harness worker", docs_url=None, redoc_url=None)
    _catalog_receipt(app, harness)
    _health(app, "worker", harness.registry.ping)

    @app.post("/v1/steps")
    def execute(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller, access = _bound(harness, authorization)
        try:
            with access:
                run = dict(body["run"])
                if caller.token and not run.get("token"):
                    run["token"] = caller.token
                return harness.worker.execute(body["step"], run, body.get("prior") or {})
        except Exception as exc:
            _raise(exc)
            raise

    instrument_app(app)
    return app


def orchestrator_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover orchestrator", docs_url=None, redoc_url=None)
    _health(app, "orchestrator", harness.store.ping)
    instrument_app(app)
    return app
