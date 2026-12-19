"""HTTP surfaces for the harness processes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from redrover_harness.auth import authenticate
from redrover_harness.config import Settings, load_settings
from redrover_harness.control import http_error
from redrover_harness.metrics import READY, REQUESTS, metrics_payload
from redrover_harness.runtime import Harness, build_harness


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


def _raise(exc: Exception) -> None:
    status, message = http_error(exc)
    raise HTTPException(status_code=status, detail=message) from exc


def control_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover harness control plane", docs_url=None, redoc_url=None)
    app.state.harness = harness
    _health(app, harness.settings.process or "control", lambda: harness.store.ping() and harness.registry.ping())

    @app.get("/v1/status")
    def status() -> dict[str, Any]:
        return harness.control.status()

    @app.get("/v1/registry")
    def registry(productId: str | None = None, kind: str | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        if productId:
            try:
                from redrover_harness.auth import authorize_product

                authorize_product(caller, productId)
            except Exception as exc:
                _raise(exc)
        return {"digest": harness.registry.digest(), "capabilities": harness.registry.list(product_id=productId, kind=kind)}

    @app.get("/v1/registry/search")
    def registry_search(q: str = "", productId: str | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _caller(harness, authorization)
        return {"hits": harness.registry.search(q, product_id=productId)}

    @app.post("/v1/registry/resolve")
    def registry_resolve(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _caller(harness, authorization)
        try:
            ref = str(body.get("ref") or "")
            if body.get("align"):
                return harness.registry.align(ref)
            return harness.registry.resolve(ref)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/registry/{capability_id}")
    def registry_get(capability_id: str, version: str | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _caller(harness, authorization)
        try:
            ref = f"{capability_id}@{version}" if version else capability_id
            return harness.registry.resolve(ref) if "@" in ref else harness.registry.get(ref)
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/runs")
    def start_run(body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.control.start_run(caller, body)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/runs")
    def list_runs(productId: str | None = None, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        return {"runs": harness.control.list_runs(caller, productId)}

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.control.get_run(caller, run_id)
        except Exception as exc:
            _raise(exc)
            raise

    @app.get("/v1/runs/{run_id}/events")
    def run_events(run_id: str, authorization: str | None = Header(default=None)) -> StreamingResponse:
        caller = _caller(harness, authorization)
        try:
            events = harness.control.events(caller, run_id)
        except Exception as exc:
            _raise(exc)
            raise

        def stream():
            import json

            for event in events:
                yield f"data: {json.dumps(event)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/v1/runs/{run_id}/cancel")
    def cancel_run(run_id: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.control.cancel(caller, run_id)
        except Exception as exc:
            _raise(exc)
            raise

    @app.post("/v1/runs/{run_id}/gates")
    def decide_gate(run_id: str, body: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
        caller = _caller(harness, authorization)
        try:
            return harness.control.decide_gate(caller, run_id, str(body.get("statement") or "owner decided"))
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

    @app.get("/api/docs")
    def docs_index() -> dict[str, Any]:
        return {
            "pages": [
                "README.md",
                "architecture.md",
                "composition.md",
                "knowledge.md",
                "runtime.md",
                "operations.md",
                "application.md",
                "glossary.md",
                "document-map.md",
                "operations/local.md",
                "operations/deploy.md",
                "visuals/README.md",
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

    web_root = Path(harness.settings.web_root)
    if web_root.exists():
        app.mount("/assets", StaticFiles(directory=web_root / "assets"), name="assets")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(web_root / "index.html")

    return app


def registry_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover capability registry", docs_url=None, redoc_url=None)
    _health(app, "registry", harness.registry.ping)

    @app.get("/v1/registry")
    def registry(productId: str | None = None, kind: str | None = None) -> dict[str, Any]:
        return {"digest": harness.registry.digest(), "capabilities": harness.registry.list(product_id=productId, kind=kind)}

    @app.post("/v1/registry/resolve")
    def resolve(body: dict[str, Any]) -> dict[str, Any]:
        ref = str(body.get("ref") or "")
        return harness.registry.align(ref) if body.get("align") else harness.registry.resolve(ref)

    return app


def session_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover session service", docs_url=None, redoc_url=None)
    _health(app, "session", harness.store.ping)

    @app.get("/v1/sessions/{session_id}")
    def get_session(session_id: str) -> dict[str, Any]:
        row = harness.store.get_session(session_id)
        if not row:
            raise HTTPException(status_code=404, detail=session_id)
        return {
            "session": row,
            "turns": harness.store.list_turns(session_id),
            "plans": harness.store.list_plans(session_id),
            "facts": harness.store.list_facts(session_id),
            "checkpoints": [],
        }

    return app


def worker_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover harness worker", docs_url=None, redoc_url=None)
    _health(app, "worker", harness.registry.ping)

    @app.post("/v1/steps")
    def execute(body: dict[str, Any]) -> dict[str, Any]:
        return harness.worker.execute(body["step"], body["run"], body.get("prior") or {})

    return app


def orchestrator_app(settings: Settings | None = None, harness: Harness | None = None) -> FastAPI:
    harness = harness or build_harness(settings or load_settings())
    app = FastAPI(title="Red Rover orchestrator", docs_url=None, redoc_url=None)
    _health(app, "orchestrator", harness.store.ping)
    return app
