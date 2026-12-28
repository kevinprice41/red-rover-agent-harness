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

@pytest.mark.parametrize("change,status", [
    ("none", "verified"), ("older", "pending"), ("wrong_version", "mismatch"),
    ("wrong_id", "mismatch"), ("wrong_key", "mismatch"), ("missing", "unverified"),
    ("unavailable", "pending"), ("bad_generation", "unverified"),
])
def test_delivery_reads_the_requested_generation(harness, hub, monkeypatch, change, status):
    run = discover(harness, documentTypes=["Requirement"])
    key = hub[0]["key"]
    ident = "doc:product:product-a:" + key.split("/")[-1][:-3]
    calls = []

    def read(tool, args, authorization=None):
        calls.append((tool, args))
        if change == "unavailable":
            raise RuntimeError("publication held")
        return {"generation": 42 if change == "older" else "43" if change == "bad_generation" else 43,
                "record": {"id": "doc:product:product-b:REQ-01" if change == "wrong_id" else ident,
                           "anchor": {"key": "wrong" if change == "wrong_key" else key,
                                      "versionId": {"missing": None, "wrong_version": "v2"}.get(change, "v1")}}}

    monkeypatch.setattr(harness.knowledge, "call", read)
    result = harness.control.delivery(CALLER, run["run_id"], 43)
    assert result["status"] == status
    assert calls == [("get_document", {"productId": "product-a", "generation": 43, "hubId": ident})]
    assert len(hub) == 1
    assert harness.control.get_run(CALLER, run["run_id"])["generation"] == 42

def test_delivery_rechecks_owner_and_pin(harness, hub):
    run = discover(harness, documentTypes=["Requirement"])
    other = Caller(subject="different", environment_id="local", scopes=CALLER.scopes)
    with pytest.raises(PermissionError):
        harness.control.delivery(other, run["run_id"], 43)
    with pytest.raises(ValueError, match="generation"):
        harness.control.delivery(CALLER, run["run_id"], 42)
    assert len(hub) == 1


def test_delivery_does_not_retry_an_uncertain_write(harness, hub, monkeypatch):
    def timeout(url, *, json, **kw):
        hub.append(json)
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(httpx, "put", timeout)
    run = discover(harness, documentTypes=["Requirement"])
    assert harness.control.delivery(CALLER, run["run_id"], 43)["status"] == "unverified"
    assert len(hub) == 1
