from conftest import wait_http_run
from fastapi.testclient import TestClient

from redrover_harness.http import control_app


def test_control_plane_contract(harness):
    client = TestClient(control_app(harness.settings, harness))
    health = client.get("/healthz")
    assert health.status_code == 200
    status = client.get("/v1/status")
    assert status.json()["service"] == "agent-harness"
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "Say where caller-01 left off",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    assert started.status_code == 202, started.text
    accepted = started.json()
    assert accepted["run_id"]
    assert accepted["status"] in {"accepted", "planned", "running", "completed"}
    body = wait_http_run(client, accepted["run_id"])
    assert body["status"] == "completed"
    fetched = client.get(f"/v1/runs/{body['run_id']}")
    assert fetched.json()["output"]["selection"]["entityId"] == "rec_01"
    assert fetched.json()["progress"]["stepCount"] >= 1
    events = client.get(f"/v1/runs/{body['run_id']}/events")
    assert "step.completed" in events.text
    assert "step.started" in events.text
    assert "Search" in events.text or "Read" in events.text or "step.progress" in events.text
    registry = client.post("/v1/registry", json={"scope": {"namespace": "product-a"}, "kind": "workflow"})
    assert registry.status_code == 200, registry.text
    assert any(item["id"] == "product.review" for item in registry.json()["capabilities"])


def test_unpinned_workflow_is_rejected(harness):
    client = TestClient(control_app(harness.settings, harness))
    response = client.post(
        "/v1/runs",
        json={"scope": {"namespace": "product-a"}, "workflow": "product.review", "goal": "open", "generation": 42},
    )
    assert response.status_code == 400
