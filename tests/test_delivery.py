import re
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from redrover_harness.auth import Access, Caller
from redrover_harness.config import Settings
from redrover_harness.http import control_app
from redrover_harness.runtime import build_harness
from redrover_harness.session import SessionError

CALLER = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
ISSUER = "https://issuer.example/realms/red-rover"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
FACTORY = {
    "sub": "user-190",
    "actions": ["read", "query", "write", "run"],
    "grants": [
        "rr:foundation",
        "rr:foundation:harness",
        "rr:product:product-a",
        "rr:class:internal",
        "rr:class:product",
    ],
    "denies": [],
}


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
        body = {"key": key, "document": {"id": f"doc:product:product-a:{local}"}, "versionId": "v1"}
        return httpx.Response(200, json=body, request=request)

    monkeypatch.setattr(httpx, "put", put)
    return calls


def discover(harness, generation=42, **inputs):
    run = harness.control.start_run(
        CALLER,
        {
            "scope": {"namespace": "product-a"},
            "generation": generation,
            "workflow": "factory.discovery@1",
            "goal": "Discover owner access",
            "input": inputs,
        },
    )
    assert run["status"] == "waiting", run.get("error")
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
    assert run["output"]["delivery"]["status"] == "pending"


def test_no_selection_is_preview_only(harness, hub):
    run = discover(harness)
    assert run["status"] == "completed", run.get("error")
    assert not hub
    written = run["output"]["steps"]["decide"]["written"]
    assert len(written) == 17
    assert written[0]["preview"] is True
    assert run["output"]["delivery"]["status"] == "not_requested"


@pytest.mark.parametrize("types", [[], None, "Requirement", ["Requirement", "Decision"], ["Requirement", "Requirement"]])
def test_invalid_selection_never_writes(harness, hub, types):
    run = discover(harness, documentTypes=types)
    assert run["status"] == "failed"
    assert not hub


def test_resume_cannot_widen_intent(harness, hub):
    run = harness.control.start_run(
        CALLER,
        {
            "scope": {"namespace": "product-a"},
            "generation": 42,
            "workflow": "factory.discovery@1",
            "goal": "Discover owner access",
            "input": {"documentTypes": ["Requirement"]},
        },
    )
    with pytest.raises(ValueError, match="documentTypes"):
        harness.control.provide_input(CALLER, run["run_id"], {"answer": "Yes", "input": {"documentTypes": ["Client"]}})
    assert not hub


def test_design_and_architecture_preview_without_types(harness, hub):
    design = harness.control.start_run(
        CALLER,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "factory.design@1",
            "goal": "design the owner open path",
            "generation": 42,
        },
    )
    architecture = harness.control.start_run(
        CALLER,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "factory.architecture@1",
            "goal": "architect the owner open path",
            "generation": 42,
        },
    )
    assert design["status"] == "completed", design.get("error")
    assert architecture["status"] == "completed", architecture.get("error")
    assert {item["collection"] for item in design["output"]["steps"]["decide"]["written"]} == {"product-design", "components"}
    assert {item["collection"] for item in architecture["output"]["steps"]["decide"]["written"]} == {
        "architecture",
        "specifications",
        "interfaces",
        "domain",
        "services",
    }
    assert design["output"]["delivery"]["status"] == "not_requested"
    assert architecture["output"]["delivery"]["status"] == "not_requested"
    assert not hub


def test_design_and_architecture_write_declared_types(harness, hub):
    design = harness.control.start_run(
        CALLER,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "factory.design@1",
            "goal": "design the owner open path",
            "generation": 42,
            "input": {"documentTypes": ["DesignFlow"]},
        },
    )
    architecture = harness.control.start_run(
        CALLER,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "factory.architecture@1",
            "goal": "architect the owner open path",
            "generation": 42,
            "input": {"documentTypes": ["Decision", "Specification"]},
        },
    )
    assert design["status"] == "completed", design.get("error")
    assert architecture["status"] == "completed", architecture.get("error")
    assert [item["collection"] for item in hub] == ["product-design", "architecture", "specifications"]
    assert all(item["key"].startswith("documentation/products/product-a/") for item in hub)


@pytest.mark.parametrize(
    "receipt,status",
    [
        ({"accepted": False}, "rejected"),
        ({"accepted": "true"}, "unverified"),
        ({"accepted": True}, "unverified"),
        ({"accepted": True, "receipt": {"versionId": "v2"}}, "unverified"),
        ({"accepted": True, "receipt": {"key": "other", "document": {"id": "other"}, "versionId": "v1"}}, "mismatch"),
    ],
)
def test_invalid_receipt_cannot_establish_delivery(harness, monkeypatch, receipt, status):
    original = harness.tools.invoke

    def invoke(capability, args, authorization=None):
        return receipt if capability == "document.propose@1" else original(capability, args, authorization)

    monkeypatch.setattr(harness.tools, "invoke", invoke)
    run = discover(harness, documentTypes=["Requirement"])
    assert run["status"] == "completed"
    assert run["output"]["delivery"]["status"] == status


@pytest.mark.parametrize(
    "change,status",
    [
        ("none", "verified"),
        ("older", "pending"),
        ("wrong_version", "mismatch"),
        ("wrong_id", "mismatch"),
        ("wrong_key", "mismatch"),
        ("missing", "unverified"),
        ("unavailable", "pending"),
        ("denied", "unverified"),
        ("bad_generation", "unverified"),
    ],
)
def test_delivery_reads_the_requested_generation(harness, hub, monkeypatch, change, status):
    run = discover(harness, documentTypes=["Requirement"])
    key = hub[0]["key"]
    ident = "doc:product:product-a:" + key.split("/")[-1][:-3]
    calls = []

    def read(tool, args, authorization=None):
        from redrover_harness.knowledge import GatewayError

        calls.append((tool, args, authorization))
        if change == "unavailable":
            raise GatewayError("get_document", 404, "missing")
        if change == "denied":
            raise GatewayError("get_document", 403, "forbidden")
        return {
            "generation": 42 if change == "older" else "43" if change == "bad_generation" else 43,
            "record": {
                "id": "doc:product:product-b:REQ-01" if change == "wrong_id" else ident,
                "anchor": {
                    "key": "wrong" if change == "wrong_key" else key,
                    "versionId": None if change == "missing" else "v2" if change == "wrong_version" else "v1",
                },
            },
        }

    monkeypatch.setattr(harness.knowledge, "call", read)
    result = harness.control.delivery(CALLER, run["run_id"], 43)
    assert result["status"] == status
    assert calls == [("get_document", {"productId": "product-a", "generation": 43, "hubId": ident}, None)]
    assert len(hub) == 1
    assert harness.control.get_run(CALLER, run["run_id"])["generation"] == 42


def test_delivery_rechecks_owner_and_pin(harness, hub):
    run = discover(harness, documentTypes=["Requirement"])
    other = Caller(subject="different", environment_id="local", scopes=CALLER.scopes)
    with pytest.raises(SessionError):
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
    assert run["status"] == "completed"
    assert harness.control.delivery(CALLER, run["run_id"], 43)["status"] == "unverified"
    assert len(hub) == 1


@pytest.mark.parametrize("accepted", [True, False])
def test_wait_and_write_assertions_score_independently(harness, hub, monkeypatch, accepted):
    if not accepted:

        def refuse(url, **kwargs):
            return httpx.Response(403, request=httpx.Request("PUT", url))

        monkeypatch.setattr(httpx, "put", refuse)
    harness.evals.publish(
        CALLER,
        {
            "definition": {"id": "delivery", "version": "1", "scope": "product-a", "cases": ["delivery.one@1"]},
            "cases": [
                {
                    "id": "delivery.one",
                    "version": "1",
                    "scope": "product-a",
                    "run": {
                        "workflow": "factory.discovery@1",
                        "goal": "Discover owner access",
                        "input": {"documentTypes": ["Requirement"]},
                    },
                    "callerInput": [{"answer": "Only the owner can resume."}],
                    "assertions": [
                        {"kind": "waitResume"},
                        {
                            "kind": "writesAccepted",
                            "step": "decide",
                            "targets": [{"collection": "requirements", "prefix": "REQ"}],
                        },
                    ],
                }
            ],
        },
    )
    execution = harness.evals.start(CALLER, "delivery", {"scope": {"namespace": "product-a", "generation": 42}})
    wait, write = execution["cases"][0]["assertions"]
    assert wait["passed"] is True
    assert write["passed"] is accepted
    assert write["detail"]["status"] == ("accepted" if accepted else "rejected")
    assert execution["cases"][0]["passed"] is accepted


def test_dependent_run_requires_verified_source_at_its_own_pin(harness, hub, monkeypatch):
    source = discover(harness, generation=41, documentTypes=["Requirement"])
    row, = source["output"]["steps"]["decide"]["written"]
    body = {
        "scope": {"namespace": "product-a"},
        "workflow": "factory.architecture@1",
        "goal": "Architect owner access",
        "generation": 42,
        "requiresDelivery": source["run_id"],
        "input": {"documentTypes": ["Decision"]},
    }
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
    assert len(hub) == 2


def test_http_delivery_route_requires_owner(harness, hub):
    client = TestClient(control_app(harness.settings, harness))
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "generation": 42,
            "workflow": "factory.discovery@1",
            "goal": "Discover owner access",
            "input": {"documentTypes": ["Requirement"]},
        },
    )
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    deadline = time.time() + 10
    current = {}
    while time.time() < deadline:
        current = client.get(f"/v1/runs/{run_id}").json()
        if current.get("status") in {"waiting", "completed", "failed"}:
            break
        time.sleep(0.02)
    assert current.get("status") == "waiting", current
    resumed = client.post(f"/v1/runs/{run_id}/input", json={"answer": "Only the owner can resume."})
    assert resumed.status_code == 202, resumed.text
    deadline = time.time() + 10
    while time.time() < deadline:
        current = client.get(f"/v1/runs/{run_id}").json()
        if current.get("status") in {"completed", "failed"}:
            break
        time.sleep(0.02)
    assert current.get("status") == "completed", current.get("error")
    missing = client.get(f"/v1/runs/{run_id}/delivery")
    assert missing.status_code == 422
    held = client.get(f"/v1/runs/{run_id}/delivery", params={"generation": 43})
    assert held.status_code == 200
    assert held.json()["status"] == "unverified"


def _token(sub: str = "user-190") -> str:
    return jwt.encode(
        {
            "iss": ISSUER,
            "aud": "agent-harness",
            "exp": int(time.time()) + 3600,
            "sub": sub,
            "environment": "local",
            "products": ["product-a"],
        },
        KEY,
        algorithm="RS256",
    )


def _auth_harness(monkeypatch, access: dict, **extra):
    def load_access(settings, sub, token):
        body = access if sub == access["sub"] else {"sub": sub, "actions": [], "grants": [], "denies": []}
        return Access(
            sub=str(body.get("sub") or sub),
            actions=frozenset(str(item) for item in body.get("actions") or []),
            grants=tuple(str(item) for item in body.get("grants") or []),
            denies=tuple(str(item) for item in body.get("denies") or []),
        )

    monkeypatch.setattr(
        "redrover_harness.auth._jwks",
        lambda url: SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=KEY.public_key())),
    )
    monkeypatch.setattr("redrover_harness.auth.load_access", load_access)
    settings = Settings(
        ENVIRONMENT_ID="local",
        STORE_BACKEND="memory",
        REQUIRE_AUTH=True,
        ISSUER_URL=ISSUER,
        JWKS_URL="https://issuer.example/certs",
        TOKEN_AUDIENCE="agent-harness",
        RBAC_URL="http://rbac.test",
        DOCUMENT_HUB_URL="http://hub.test",
        **extra,
    )
    return build_harness(settings)


def test_denied_write_cannot_deliver_requirement(monkeypatch, hub):
    access = {**FACTORY, "denies": ["rr:product:product-a:hub:requirements"]}
    harness = _auth_harness(monkeypatch, access)
    monkeypatch.setattr(harness.settings, "document_hub_url", "http://hub.test")
    caller = Caller(
        subject="user-190",
        environment_id="local",
        scopes=frozenset({"product-a"}),
        token=_token(),
        access=Access(
            sub="user-190",
            actions=frozenset(access["actions"]),
            grants=tuple(access["grants"]),
            denies=tuple(access["denies"]),
        ),
    )
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "generation": 42,
            "workflow": "factory.discovery@1",
            "goal": "Discover owner access",
            "input": {"documentTypes": ["Requirement"]},
        },
    )
    assert run["status"] == "waiting", run.get("error")
    finished = harness.control.provide_input(caller, run["run_id"], {"answer": "Only the owner can resume."})
    assert finished["status"] == "failed"
    assert not hub


def test_delivery_read_forwards_caller_token(monkeypatch, hub):
    seen = []

    def capture_post(url, json=None, headers=None, timeout=None):
        seen.append(str((headers or {}).get("authorization") or ""))
        tool = str(url).rsplit("/", 1)[-1]
        if tool == "coverage":
            body = {"projectionVersion": 42, "generation": 42, "citations": [], "unmetRequirements": []}
        elif tool == "get_document":
            body = {"generation": 43, "record": {"id": "missing", "anchor": {}}}
        else:
            body = {"entries": [], "hits": [], "documents": [], "generation": 42}
        return SimpleNamespace(is_error=False, status_code=200, json=lambda: body, text="", reason_phrase="OK")

    harness = _auth_harness(monkeypatch, FACTORY, GATEWAY_URL="http://gateway.test")
    monkeypatch.setattr(harness.knowledge, "settings", harness.settings)
    monkeypatch.setattr("redrover_harness.knowledge.httpx.post", capture_post)
    monkeypatch.setattr(harness.settings, "document_hub_url", "http://hub.test")
    client = TestClient(control_app(harness.settings, harness))
    token = _token()
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "generation": 42,
            "workflow": "factory.discovery@1",
            "goal": "Discover owner access",
            "input": {"documentTypes": ["Requirement"]},
        },
        headers={"Authorization": "Bearer " + token},
    )
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    deadline = time.time() + 10
    status = ""
    while time.time() < deadline:
        current = client.get(f"/v1/runs/{run_id}", headers={"Authorization": "Bearer " + token}).json()
        status = current.get("status")
        if status in {"waiting", "completed", "failed"}:
            break
        time.sleep(0.02)
    assert status == "waiting", current
    resumed = client.post(
        f"/v1/runs/{run_id}/input",
        json={"answer": "Only the owner can resume."},
        headers={"Authorization": "Bearer " + token},
    )
    assert resumed.status_code == 202, resumed.text
    deadline = time.time() + 10
    while time.time() < deadline:
        current = client.get(f"/v1/runs/{run_id}", headers={"Authorization": "Bearer " + token}).json()
        if current.get("status") in {"completed", "failed"}:
            break
        time.sleep(0.02)
    assert current["status"] == "completed", current.get("error")
    seen.clear()
    delivery = client.get(
        f"/v1/runs/{run_id}/delivery",
        params={"generation": 43},
        headers={"Authorization": "Bearer " + token},
    )
    assert delivery.status_code == 200, delivery.text
    assert any(item == f"Bearer {token}" or item == token for item in seen)
    denied = client.get(f"/v1/runs/{run_id}/delivery", params={"generation": 43})
    assert denied.status_code == 401
