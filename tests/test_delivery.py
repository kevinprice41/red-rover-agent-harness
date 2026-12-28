import re

import httpx
import pytest

from redrover_harness.auth import Caller

CALLER = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))


@pytest.fixture
def hub(harness, monkeypatch):
    calls = []
    monkeypatch.setattr(harness.settings, "document_hub_url", "http://hub.test")

    def put(url, *, json, **kwargs):
        calls.append(json)
        key = json["key"]
        request = httpx.Request("PUT", url)
        if not key.startswith("documentation/products/product-a/"):
            return httpx.Response(403, request=request)
        local = key.split("/")[-1].removesuffix(".md")
        return httpx.Response(200, json={"key": key, "document": {"id": f"doc:product:product-a:{local}"}, "versionId": "v1"}, request=request)

    monkeypatch.setattr(httpx, "put", put)
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: httpx.Response(200, json={}, request=httpx.Request("GET", a[0])))
    return calls


def discover(harness, **inputs):
    run = harness.control.start_run(CALLER, {
        "scope": {"namespace": "product-a"}, "generation": 42, "workflow": "factory.discovery@1",
        "goal": "Discover owner access", "input": inputs,
    })
    assert run["status"] == "waiting"
    return harness.control.provide_input(CALLER, run["run_id"], {"answer": "Only the owner can resume."})


def test_discovery_writes_one_selected_requirement(harness, hub):
    run = discover(harness, documentTypes=["Requirement"])
    assert run["status"] == "completed", run.get("error")
    assert len(hub) == 1
    assert re.fullmatch(r"documentation/products/product-a/requirements/REQ-\d+\.md", hub[0]["key"])
    assert hub[0]["stage"] == "discovery"
    row, = run["output"]["steps"]["decide"]["written"]
    assert row["accepted"] is True
    assert row["versionId"] == "v1"
    assert row["id"] == "doc:product:product-a:" + row["localId"]
    assert row["key"] == hub[0]["key"]

def test_no_selection_is_preview_only(harness, hub):
    run = discover(harness)
    assert not hub
    assert run["output"]["steps"]["decide"]["written"][0]["preview"] is True
    assert run["output"]["delivery"]["status"] == "not_requested"


@pytest.mark.parametrize("types", [[], None, "Requirement", ["Requirement", "Decision"], ["Requirement", "Requirement"]])
def test_invalid_selection_never_writes(harness, hub, types):
    run = discover(harness, documentTypes=types)
    assert run["status"] == "failed"
    assert not hub


def test_resume_cannot_widen_intent(harness, hub):
    run = harness.control.start_run(CALLER, {
        "scope": {"namespace": "product-a"}, "generation": 42, "workflow": "factory.discovery@1",
        "goal": "Discover owner access", "input": {"documentTypes": ["Requirement"]},
    })
    with pytest.raises(ValueError, match="documentTypes"):
        harness.control.provide_input(CALLER, run["run_id"], {"answer": "Yes", "input": {"documentTypes": ["Client"]}})
    assert not hub

def test_hub_acceptance_requires_a_verified_receipt(harness, hub):
    run = discover(harness, documentTypes=["Requirement"])
    output = run["output"]
    assert output["delivery"]["status"] == "pending"
    assert output["steps"]["decide"]["expectedWrites"] == [{"id": "doc:product:product-a:" + hub[0]["key"].split("/")[-1][:-3], "key": hub[0]["key"]}]


@pytest.mark.parametrize("receipt,status", [
    ({"accepted": False}, "rejected"), ({"accepted": "true"}, "unverified"),
    ({"accepted": True}, "unverified"), ({"accepted": True, "receipt": {"versionId": "v2"}}, "unverified"),
    ({"accepted": True, "receipt": {"key": "other", "document": {"id": "other"}, "versionId": "v1"}}, "mismatch"),
])
def test_invalid_receipt_cannot_establish_delivery(harness, monkeypatch, receipt, status):
    original = harness.tools.invoke

    def invoke(capability, args, authorization=None):
        return receipt if capability == "document.propose@1" else original(capability, args, authorization)

    monkeypatch.setattr(harness.tools, "invoke", invoke)
    run = discover(harness, documentTypes=["Requirement"])
    assert run["status"] == "completed"
    assert run["output"]["delivery"]["status"] == status
