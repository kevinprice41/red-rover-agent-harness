from fastapi.testclient import TestClient

from redrover_harness.audit import list_audit, reset_audit
from redrover_harness.auth import Caller
from redrover_harness.http import control_app, eval_app
from redrover_harness.store import MemoryStore, open_store


def test_seed_evaluations_are_listed(harness):
    client = TestClient(control_app(harness.settings, harness))
    listed = client.get("/v1/evals", params={"namespace": "product-a"})
    assert listed.status_code == 200, listed.text
    ids = {item["id"] for item in listed.json()["evaluations"]}
    assert "eval.product.review" in ids
    assert "eval.factory.discovery" in ids
    hidden = client.get("/v1/evals", params={"namespace": "product-b"})
    hidden_ids = {item["id"] for item in hidden.json()["evaluations"]}
    assert "eval.product.review" not in hidden_ids
    assert "eval.product-b.inventory" in hidden_ids


def test_assistant_evaluation_scores_and_extends_audit(harness):
    reset_audit()
    client = TestClient(control_app(harness.settings, harness))
    started = client.post(
        "/v1/evals/eval.product.review/runs",
        json={"scope": {"namespace": "product-a", "generation": 42}, "version": "1"},
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "completed"
    assert body["metrics"]["passRate"] == 1.0
    assert body["pins"]["generation"] == 42
    assert body["pins"]["registryDigest"]
    assert body["cases"][0]["passed"] is True
    run_id = body["cases"][0]["runId"]
    actions = {row["red-rover.action"] for row in list_audit(eval_run_id=body["evalRunId"])}
    assert {"eval.accept", "eval.case.start", "eval.score", "eval.complete"} <= actions
    run_actions = {row["red-rover.action"] for row in list_audit(run_id=run_id)}
    assert "run.accept" in run_actions
    fetched = client.get(f"/v1/evals/runs/{body['evalRunId']}")
    assert fetched.json()["evalRunId"] == body["evalRunId"]


def test_discovery_evaluation_waits_and_resumes(harness):
    client = TestClient(control_app(harness.settings, harness))
    started = client.post(
        "/v1/evals/eval.factory.discovery/runs",
        json={"scope": {"namespace": "product-a", "generation": 42}, "version": "1"},
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "completed"
    assert body["cases"][0]["passed"] is True
    wait = next(item for item in body["cases"][0]["assertions"] if item["kind"] == "waitResume")
    assert wait["passed"] is True


def test_inventory_evaluation_matches_fixture(harness):
    client = TestClient(control_app(harness.settings, harness))
    started = client.post(
        "/v1/evals/eval.product-b.inventory/runs",
        json={"scope": {"namespace": "product-b", "generation": 7}, "version": "1"},
    )
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "completed"
    assert started.json()["cases"][0]["passed"] is True


def test_compare_requires_complete_pins_and_reports_scores(harness):
    client = TestClient(control_app(harness.settings, harness))
    first = client.post(
        "/v1/evals/eval.product.review/runs",
        json={"scope": {"namespace": "product-a", "generation": 42}, "version": "1"},
    ).json()
    second = client.post(
        "/v1/evals/eval.product.review/runs",
        json={"scope": {"namespace": "product-a", "generation": 42}, "version": "1"},
    ).json()
    compared = client.post("/v1/evals/compare", json={"baseline": first["evalRunId"], "candidate": second["evalRunId"]})
    assert compared.status_code == 200, compared.text
    assert compared.json()["evaluationId"] == "eval.product.review"
    assert compared.json()["scoreDifferences"]["baselinePassRate"] == 1.0


def test_publish_requires_version(harness):
    caller = Caller(subject="local", environment_id="local", scopes=frozenset({"*"}))
    try:
        harness.evals.publish(caller, {"definition": {"id": "eval.missing", "kind": "evaluation"}})
        raise AssertionError("expected publish to fail")
    except Exception as exc:
        assert "version" in str(exc)


def test_eval_process_keeps_session_store_off_agents_database(settings, harness):
    settings.process = "eval"
    settings.store_backend = "clickhouse"
    settings.clickhouse_host = "clickhouse.example"
    settings.clickhouse_user = "evals_writer"
    assert isinstance(open_store(settings), MemoryStore)
    client = TestClient(eval_app(settings, harness))
    listed = client.post("/v1/evals/list", json={"scope": {"namespace": "product-a"}})
    assert listed.status_code == 200, listed.text
    ids = {item["id"] for item in listed.json()["evaluations"]}
    assert "eval.product.review" in ids
