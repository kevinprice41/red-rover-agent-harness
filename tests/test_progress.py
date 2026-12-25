from conftest import wait_http_run
from fastapi.testclient import TestClient

from redrover_harness.auth import Caller
from redrover_harness.http import control_app
from redrover_harness.progress import sanitize_thought


def test_async_run_emits_narration_and_progress(harness):
    client = TestClient(control_app(harness.settings, harness))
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
    run_id = started.json()["run_id"]
    body = wait_http_run(client, run_id)
    assert body["status"] == "completed"
    assert body["progress"]["completedCount"] == body["progress"]["stepCount"]
    events = harness.store.list_events(run_id)
    types = [event["type"] for event in events]
    assert "run.accepted" in types
    assert "run.planned" in types
    assert "step.started" in types
    assert "step.completed" in types
    assert "run.completed" in types
    started_steps = [event for event in events if event["type"] == "step.started"]
    assert started_steps
    assert all(event.get("text") for event in started_steps)
    assert all(event.get("seq") for event in events)
    replay = client.get(f"/v1/runs/{run_id}/events", params={"after": started_steps[0]["seq"] - 1, "follow": False})
    assert replay.status_code == 200
    assert "step.started" in replay.text


def test_python_start_run_still_waits(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "open",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    assert run["status"] == "completed"
    events = harness.control.events(caller, run["run_id"])
    assert any(event["type"] == "tool.started" for event in events)
    assert any("text" in event for event in events if event["type"] == "step.started")


def test_thoughts_are_sanitized_and_kept_off_audit(harness):
    assert "[redacted]" in sanitize_thought("Authorization: Bearer secret-token")
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "open",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    from redrover_harness.audit import list_audit

    for row in list_audit(run_id=run["run_id"]):
        assert "thought" not in row
        assert "prompt" not in row
        assert "completion" not in row
