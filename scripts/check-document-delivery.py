#!/usr/bin/env python3
"""Exercise Product A with a built Hub app and the Graph package on PYTHONPATH."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from redrover_graph.config import load_settings
from redrover_graph.gateway import Gateway
from redrover_graph.projector import Projector
from redrover_graph.runtime import SemanticRuntime
from redrover_graph.store import open_store

from redrover_harness.auth import Caller
from redrover_harness.config import Settings
from redrover_harness.http import control_app
from redrover_harness.runtime import build_harness

PUT = """
import { createService } from "./dist/server/service.js";
import { loadSettings } from "./dist/server/config.js";
import { openLake } from "./dist/server/lake.js";
import { readFileSync } from "node:fs";
const settings = loadSettings();
const service = createService(settings, openLake(settings, false));
const response = await service.request("/documents", {
  method: "PUT", body: readFileSync(0, "utf8"), headers: {"content-type": "application/json"}
});
console.log(JSON.stringify([response.status, await response.json()]));
"""


def exercise(hub, scratch):
    def send(payload):
        body = subprocess.check_output(["node", "--input-type=module", "-e", PUT], cwd=hub / "app", text=True, input=json.dumps(payload))
        return json.loads(body)

    assert send({"key": "documentation/product/product-a/requirements/REQ-02.md", "raw": "old path"})[0] == 403
    calls = []

    def put(url, *, json, **kwargs):
        assert url == "http://hub.test/v1/documents"
        status, body = send(json)
        calls.append(json["collection"])
        return httpx.Response(status, json=body, request=httpx.Request("PUT", url))

    graph = load_settings()
    store = open_store(graph)
    runtime = SemanticRuntime(graph, store=store)

    def project():
        for product in Projector(graph, store=store).project_all()["products"]:
            if pointer := product.get("pointer"):
                runtime.recompute(pointer["scope"], pointer["generation"])

    project()
    settings = Settings(REGISTRY_DIR=scratch / "corpus/registry", DOCUMENT_HUB_URL="http://hub.test", GATEWAY_URL="http://graph.test")
    harness = build_harness(settings)
    caller = Caller(subject="local", environment_id="local", scopes=frozenset({"product-a"}))
    client = TestClient(control_app(settings, harness))
    models = harness.worker.models

    def design(**kwargs):
        draft = {"collection": "product-design", "name": "Resume", "body": "## experience\\nResume the latest save.",
                 "links": {"specifies": [requirement], "uses": ["CMP-01"]}}
        return {"documents": [draft]}

    with patch.object(httpx, "put", put), patch.object(harness.knowledge, "_tool", Gateway(graph, store=store).call):
        request = {"scope": {"namespace": "product-a"}, "goal": "Resume the saved application"}
        stages = [
            ("factory.discovery@1", ["Requirement"], ["requirements"]),
            ("factory.design@2", ["DesignFlow"], ["product-design"]),
            ("factory.architecture@1", ["Decision", "Specification"], ["architecture", "specifications"]),
        ]
        requirement = None
        for generation, (workflow, types, collections) in enumerate(stages, 1):
            calls.clear()
            inputs = {"documentTypes": types}
            if workflow == "factory.design@2":
                harness.worker.models = SimpleNamespace(configured=True, complete_json=design)
                inputs["requirementIds"] = [requirement]
            run = harness.control.start_run(caller, {**request, "workflow": workflow, "generation": generation, "input": inputs})
            harness.worker.models = models
            if generation == 1:
                assert run["status"] == "waiting", run.get("error")
                run = harness.control.provide_input(caller, run["run_id"], {"answer": "Only the owner can resume."})
            assert run["status"] == "completed", run.get("error")
            assert run["output"]["delivery"]["status"] == "pending"
            if generation == 1:
                requirement = run["output"]["steps"]["decide"]["written"][0]["localId"]
            path = f"/v1/runs/{run['run_id']}/delivery"
            params = {"generation": generation + 1}
            held = client.get(path, params=params)
            assert held.status_code == 200 and held.json()["status"] in {"pending", "unverified"}, held.text
            project()
            response = client.get(path, params=params)
            assert response.status_code == 200 and response.json()["status"] == "verified", response.text
            assert calls == collections, calls
            print(f"{workflow} verified documents={len(calls)} at generation {generation + 1}")
            request["requiresDelivery"] = run["run_id"]


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit("Usage: python scripts/check-document-delivery.py /path/to/red-rover-hub")
    hub = Path(sys.argv[1]).resolve(strict=True)
    with TemporaryDirectory() as tmp:
        scratch = Path(tmp).resolve()
        shutil.copytree(hub / "corpus", scratch / "corpus")
        env = {"PATH": os.environ["PATH"], "LAKE_ROOT": str(scratch / "corpus"), "SCRATCH_DIR": str(scratch / "scratch")}
        with chdir(scratch), patch.dict(os.environ, env, clear=True):
            exercise(hub, scratch)
