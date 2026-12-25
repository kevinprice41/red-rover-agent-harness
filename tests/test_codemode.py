from conftest import wait_http_run
from fastapi.testclient import TestClient

from redrover_harness.auth import Caller
from redrover_harness.http import control_app
from redrover_harness.scripts import ScriptError, check_script

CALLER = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-b"}))
SCOPE = {"namespace": "product-b"}


def test_registry_lists_codemode_item(harness):
    item = harness.registry.resolve("product.inventory-compose@1.0.0")
    assert item["kind"] == "codeMode"
    assert item["skills"] == ["generate-script@1"]
    assert {api["library"] for api in item["apis"]} == {"bff.product@1.0.0", "domain.inventory@1.2.0"}
    skill = harness.registry.resolve("generate-script@1")
    assert "codeMode" in skill["text"]
    aligned = harness.registry.align("product.inventory-compose@1.0.0")
    assert "generate-script@1" in [f"{row['id']}@{row['version']}" for row in aligned["skills"]]
    assert "domain.inventory@1.2.0" in aligned["libraries"]
    library = harness.registry.resolve("domain.inventory@1.2.0")
    names = {method["name"] for method in library["signatures"]["methods"]}
    assert names == {"read", "read_many"}


def test_align_workflow_pins_codemode_step(harness):
    aligned = harness.registry.align("product-b.inventory@1")
    assert "product.inventory-compose@1.0.0" in aligned["codeMode"]
    assert "generate-script@1" in [f"{row['id']}@{row['version']}" for row in aligned["skills"]]
    assert "bff.product@1.0.0" in aligned["libraries"]


def test_standalone_codemode_run(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-b"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-b"},
            "codeMode": "product.inventory-compose@1.0.0",
            "goal": "Return item ids whose units are zero",
            "generation": 7,
            "input": {"productId": "product-b"},
        },
    )
    assert run["status"] == "completed"
    assert run["plan"]["codeMode"] == ["product.inventory-compose@1.0.0"]
    assert run["output"]["result"] == {"itemIds": ["ITEM-01"]}
    assert run["output"]["steps"]["code"]["sourceDigest"].startswith("sha256:")


def test_workflow_codemode_step(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-b"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-b"},
            "workflow": "product-b.inventory@1",
            "goal": "Compose inventory",
            "generation": 7,
        },
    )
    assert run["status"] == "completed"
    assert run["plan"]["steps"][0]["type"] == "code"
    assert run["output"]["result"]["itemIds"] == ["ITEM-01"]


def test_agent_generates_script_from_codemode_item(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-b"}))
    aligned = harness.registry.align("product-b.compose@1")
    assert "product.inventory-compose@1.0.0" in aligned["codeMode"]
    assert "generate-script@1" in [f"{row['id']}@{row['version']}" for row in aligned["skills"]]
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-b"},
            "workflow": "product-b.compose@1",
            "goal": "compose a script for zero units",
            "generation": 7,
        },
    )
    assert run["status"] == "completed"
    assert run["plan"]["steps"][0]["type"] == "agent"
    assert run["plan"]["steps"][0]["capability"] == "product.composer@1.0.0"
    assert run["output"]["result"]["itemIds"] == ["ITEM-01"]
    assert run["output"]["steps"]["compose"]["codeMode"] == "product.inventory-compose@1.0.0"


def test_goal_selects_inventory_compose_workflow(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-b"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-b"},
            "goal": "compose a script for zero units",
            "generation": 7,
        },
    )
    assert run["status"] == "completed"
    assert run["plan"]["workflow"] == "product-b.inventory@1"
    assert run["output"]["result"]["itemIds"] == ["ITEM-01"]


def test_published_script_runs_as_python(harness):
    result = harness.codemode.run_published(
        "compare_inventory@1.1.0",
        {"scope": {"namespace": "product-b"}, "namespace": "product-b", "input": {"itemId": "ITEM-01"}, "token": None},
    )
    assert result["result"]["empty"] is True
    assert result["result"]["itemIds"] == ["ITEM-01"]


def test_local_codemode_falls_back_when_model_fails(harness, monkeypatch):
    from redrover_harness.models import ModelError

    harness.codemode.models.settings.litellm_url = "http://litellm.invalid"
    harness.settings.environment_id = "local"

    def boom(**_kwargs):
        raise ModelError("LiteLLM returned 401")

    monkeypatch.setattr(harness.codemode.models, "complete_json", boom)
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-b"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-b"},
            "codeMode": "product.inventory-compose@1.0.0",
            "goal": "Return item ids whose units are zero",
            "generation": 7,
        },
    )
    assert run["status"] == "completed"
    assert run["output"]["result"]["itemIds"] == ["ITEM-01"]


def test_script_rejects_httpx_import():
    try:
        check_script("import httpx\n\ndef run(input):\n    return {}\n", {"domain.inventory"})
        raise AssertionError("httpx import should fail")
    except ScriptError as exc:
        assert "httpx" in str(exc)


def test_http_codemode_contract(harness):
    client = TestClient(control_app(harness.settings, harness))
    listed = client.post("/v1/registry", json={"scope": {"namespace": "product-b"}, "kind": "codeMode"})
    assert listed.status_code == 200, listed.text
    assert any(item["id"] == "product.inventory-compose" for item in listed.json()["capabilities"])
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-b"},
            "codeMode": "product.inventory-compose@1.0.0",
            "goal": "Return empty item ids",
            "generation": 7,
        },
    )
    assert started.status_code == 202, started.text
    finished = wait_http_run(client, started.json()["run_id"])
    assert finished["output"]["result"]["itemIds"] == ["ITEM-01"]
