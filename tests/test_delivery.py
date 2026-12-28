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


def discover(harness, generation=42, **inputs):
    run = harness.control.start_run(CALLER, {
        "scope": {"namespace": "product-a"}, "generation": generation, "workflow": "factory.discovery@1",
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

@pytest.mark.parametrize("accepted", [True, False])
def test_wait_and_write_assertions_score_independently(harness, hub, monkeypatch, accepted):
    if not accepted:
        def refuse(url, **kwargs):
            return httpx.Response(403, request=httpx.Request("PUT", url))

        monkeypatch.setattr(httpx, "put", refuse)
    harness.evals.publish(CALLER, {
        "definition": {"id": "delivery", "version": "1", "scope": "product-a", "cases": ["delivery.one@1"]},
        "cases": [{"id": "delivery.one", "version": "1", "scope": "product-a",
                   "run": {"workflow": "factory.discovery@1", "goal": "Discover owner access", "input": {"documentTypes": ["Requirement"]}},
                   "callerInput": [{"answer": "Only the owner can resume."}],
                   "assertions": [{"kind": "waitResume"}, {"kind": "writesAccepted", "step": "decide",
                                                            "targets": [{"collection": "requirements", "prefix": "REQ"}]}]}],
    })
    execution = harness.evals.start(CALLER, "delivery", {"scope": {"namespace": "product-a", "generation": 42}})
    wait, write = execution["cases"][0]["assertions"]
    assert wait["passed"] is True
    assert write["passed"] is accepted
    assert write["detail"]["status"] == ("accepted" if accepted else "rejected")
    assert execution["cases"][0]["passed"] is accepted

@pytest.mark.parametrize("variant,expected", [
    ("good", "accepted"), ("duplicate", "mismatch"), ("extra", "mismatch"), ("missing", "mismatch"),
    ("foreign", "mismatch"), ("wrong_key", "mismatch"), ("refused", "rejected"), ("empty", "unverified"),
    ("malformed", "unverified"), ("absent", "unverified"), ("no_version", "unverified"),
])
def test_write_evidence_comes_only_from_the_named_step(harness, hub, variant, expected):
    from redrover_harness.delivery import evaluate_writes

    run = discover(harness, documentTypes=["Requirement", "SourceEvidence"])
    step = run["output"]["steps"]["decide"]
    rows = step["written"]
    run["output"]["documents"] = [row.copy() for row in rows]
    if variant == "duplicate":
        rows[1] = rows[0]
    if variant == "extra":
        rows.append(rows[0])
    if variant == "missing":
        rows.pop()
    if variant == "foreign":
        rows[0]["id"] = rows[0]["id"].replace("product-a", "product-b")
    if variant == "wrong_key":
        rows[0]["key"] = rows[1]["key"]
    if variant == "refused":
        rows[1]["accepted"] = False
    if variant == "empty":
        rows.clear()
    if variant == "malformed":
        rows[0]["accepted"] = "true"
    if variant == "absent":
        del step["written"]
    if variant == "no_version":
        del rows[0]["versionId"]
    spec = {"step": "decide", "targets": [{"collection": "evidence", "prefix": "SRC"}, {"collection": "requirements", "prefix": "REQ"}]}
    assert evaluate_writes(spec, run, "product-a") == expected

def test_dependent_run_requires_verified_source_at_its_own_pin(harness, hub, monkeypatch):
    source = discover(harness, generation=41, documentTypes=["Requirement"])
    row, = source["output"]["steps"]["decide"]["written"]
    body = {"scope": {"namespace": "product-a"}, "workflow": "factory.architecture@1",
            "goal": "Architect owner access", "generation": 42, "requiresDelivery": source["run_id"]}
    call = harness.knowledge.call
    version = "other"

    def read(tool, args, authorization=None):
        if tool == "get_document" and args.get("hubId") == row["id"]:
            return {"generation": 42, "record": {"id": row["id"], "anchor": {"key": row["key"], "versionId": version}}}
        return call(tool, args, authorization)

    monkeypatch.setattr(harness.knowledge, "call", read)
    with pytest.raises(ValueError, match="mismatch"):
        harness.control.start_run(CALLER, body)
    version = "v1"
    target = harness.control.start_run(CALLER, body)
    assert target["status"] == "completed", target.get("error")
    assert target["requiresDelivery"] == source["run_id"]
    assert len(hub) == 1

def test_gateway_denial_is_not_a_publication_delay(harness, hub, monkeypatch):
    run = discover(harness, documentTypes=["Requirement"])
    monkeypatch.setattr(harness.settings, "gateway_url", "http://graph.test")
    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: httpx.Response(403, text="forbidden"))
    result = harness.control.delivery(CALLER, run["run_id"], 43)
    assert result["status"] == "unverified"
    assert len(hub) == 1


def test_second_record_can_block_the_entire_delivery(harness, hub, monkeypatch):
    run = discover(harness, documentTypes=["Requirement", "SourceEvidence"])
    records = {row["id"]: row["key"] for row in run["output"]["steps"]["decide"]["written"]}

    def read(tool, args, authorization=None):
        ident = args["hubId"]
        version = "v2" if ":REQ-" in ident else "v1"
        return {"generation": 43, "record": {"id": ident, "anchor": {"key": records[ident], "versionId": version}}}

    monkeypatch.setattr(harness.knowledge, "call", read)
    assert harness.control.delivery(CALLER, run["run_id"], 43)["status"] == "mismatch"
    assert len(hub) == 2
