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
            "productId": "intake-recovery",
            "workflow": "intake.recovery-review@1",
            "goal": "Say where usr_17 left off",
            "generation": 42,
            "input": {"draftId": "drf_01"},
        },
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "completed"
    fetched = client.get(f"/v1/runs/{body['run_id']}")
    assert fetched.json()["output"]["selection"]["entityId"] == "drf_01"
    events = client.get(f"/v1/runs/{body['run_id']}/events")
    assert "step.completed" in events.text
    registry = client.get("/v1/registry?kind=workflow")
    assert any(item["id"] == "intake.recovery-review" for item in registry.json()["capabilities"])


def test_unpinned_workflow_is_rejected(harness):
    client = TestClient(control_app(harness.settings, harness))
    response = client.post(
        "/v1/runs",
        json={"productId": "intake-recovery", "workflow": "intake.recovery-review", "goal": "resume", "generation": 42},
    )
    assert response.status_code == 400
