from types import SimpleNamespace

from conftest import wait_http_run
from fastapi.testclient import TestClient

from redrover_harness.auth import Caller
from redrover_harness.http import control_app


def test_assistant_turn_does_not_ask_when_context_is_enough(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "Say where caller-01 left off on product-a",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    assert run["status"] == "completed"
    assert "ask-user@1" in run["plan"]["skills"]
    assert run.get("waiting") in (None, {})


def test_agent_can_request_input_and_resume(harness):
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "goal": "discover requirements for the owner open path",
            "generation": 42,
        },
    )
    assert run["status"] == "waiting"
    assert run["waiting"]["needsInput"] is True
    assert run["waiting"]["questions"]
    assert run["waiting"]["prompt"]
    assert run["waiting"]["prompt"] != "This run needs information from the caller."
    session = harness.control.get_session(caller, run["session_id"])
    assert session["facts"] == []
    resumed = harness.control.provide_input(
        caller,
        run["run_id"],
        {"answer": "Owners lose the open path after the first save."},
    )
    assert resumed["status"] == "completed"
    facts = harness.control.get_session(caller, run["session_id"])["facts"]
    assert any(item["source"] == "caller-input" for item in facts)


def test_workflow_gate_extends_the_same_wait(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    session = harness.sessions.open(caller, {"namespace": "product-a"}, "local")
    run = {
        "run_id": "run_gate",
        "session_id": session["session_id"],
        "environment_id": "local",
        "scope": {"namespace": "product-a"},
        "namespace": "product-a",
        "product_id": "product-a",
        "caller_sub": caller.subject,
        "goal": "Say where caller-01 left off on product-a",
        "generation": 42,
        "workflow": "product.review@1",
        "input": {"recordId": "rec_01"},
        "status": "planned",
        "token": "",
    }
    harness.store.put_run(run)
    plan = harness.planner.plan(
        goal=run["goal"],
        scope={"namespace": "product-a"},
        generation=42,
        workflow="product.review@1",
    )
    plan["gates"] = [{"id": "confirm", "after": "decide", "prompt": "Confirm before presenting the selection."}]
    harness.sessions.record_plan(run["session_id"], plan)
    run["plan_id"] = plan["planId"]
    waiting = harness.orchestrator.run(run, plan)
    assert waiting["status"] == "waiting"
    assert waiting["waiting"]["source"] == "workflow"
    assert waiting["waiting"]["gate"] == "confirm"
    resumed = harness.control.provide_input(caller, "run_gate", {"answer": "Continue."})
    assert resumed["status"] == "completed"
    assert resumed["output"]["selection"]["entityId"] == "rec_01"


def test_input_route_resumes_a_waiting_run(harness):
    client = TestClient(control_app(harness.settings, harness))
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "goal": "discover requirements for the owner open path",
            "generation": 42,
        },
    )
    assert started.status_code == 202, started.text
    body = wait_http_run(client, started.json()["run_id"])
    assert body["status"] == "waiting"
    resumed = client.post(f"/v1/runs/{body['run_id']}/input", json={"answer": "The remaining gap is the open path."})
    assert resumed.status_code == 202, resumed.text
    finished = wait_http_run(client, body["run_id"])
    assert finished["status"] == "completed"


def test_waiting_prompt_uses_model_questions(harness, monkeypatch):
    question = "Who experiences the ACT math study problem most recently?"

    def complete_json(**kwargs):
        return {"needsInput": True, "questions": [{"id": "answer", "prompt": question}]}

    monkeypatch.setattr(harness.worker, "models", SimpleNamespace(configured=True, complete_json=complete_json))
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "goal": "discover requirements for an ACT math study product",
            "generation": 42,
        },
    )
    assert run["status"] == "waiting"
    assert run["waiting"]["prompt"] == question
    assert run["waiting"]["questions"][0]["prompt"] == question
