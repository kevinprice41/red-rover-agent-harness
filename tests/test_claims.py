import time
from pathlib import Path
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from redrover_harness.auth import Access, authenticate, bound_access
from redrover_harness.config import Settings
from redrover_harness.http import control_app, registry_app
from redrover_harness.runtime import build_harness

ROOT = Path(__file__).resolve().parents[1]
ISSUER = "https://issuer.example/realms/red-rover"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
RUNNER = {
    "sub": "user-188",
    "actions": ["read", "query", "run"],
    "grants": [
        "rr:product:product-a",
        "rr:product:product-a:harness",
        "rr:product:product-a:registry:agents",
        "rr:class:product",
    ],
    "denies": [],
}


def _token(sub: str = "user-188", products: list[str] | None = None) -> str:
    return jwt.encode(
        {
            "iss": ISSUER,
            "aud": "agent-harness",
            "exp": int(time.time()) + 3600,
            "sub": sub,
            "environment": "local",
            "products": products or ["product-a"],
        },
        KEY,
        algorithm="RS256",
    )


def _auth_settings(**extra) -> Settings:
    return Settings(
        ENVIRONMENT_ID="local",
        EVAL_DIR=ROOT / "evals",
        STORE_BACKEND="memory",
        REQUIRE_AUTH=True,
        ISSUER_URL=ISSUER,
        JWKS_URL="https://issuer.example/certs",
        TOKEN_AUDIENCE="agent-harness",
        RBAC_URL="http://rbac.test",
        EXA_API_KEY="",
        DOCS_ROOT=ROOT / ".docs",
        **extra,
    )


def _stub_auth(monkeypatch, access_by_sub: dict[str, dict] | None = None) -> None:
    catalog = access_by_sub or {"user-188": RUNNER}

    def load_access(settings, sub, token):
        body = catalog.get(sub) or {"sub": sub, "actions": [], "grants": [], "denies": []}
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


def _client(monkeypatch, access_by_sub=None, **extra):
    _stub_auth(monkeypatch, access_by_sub)
    settings = _auth_settings(**extra)
    harness = build_harness(settings)
    return TestClient(control_app(settings, harness)), harness


def test_unsigned_token_is_401_when_auth_required(monkeypatch):
    client, _ = _client(monkeypatch)
    response = client.post(
        "/v1/registry",
        json={"scope": {"namespace": "product-a"}},
        headers={"Authorization": "Bearer h.e30.s"},
    )
    assert response.status_code == 401


def test_product_a_runner_lists_product_agents_not_factory_design(monkeypatch):
    client, _ = _client(monkeypatch)
    headers = {"Authorization": "Bearer " + _token()}
    listed = client.post("/v1/registry", json={"scope": {"namespace": "product-a"}, "kind": "agent"}, headers=headers)
    assert listed.status_code == 200, listed.text
    ids = {item["id"] for item in listed.json()["capabilities"]}
    assert "product.assistant" in ids
    assert "factory.design" not in ids
    assert all("labels" in item for item in listed.json()["capabilities"])
    status = client.get("/v1/status")
    assert status.status_code == 200
    payload = status.json()
    assert "workflows" not in payload
    assert "codeModes" not in payload
    assert "factory.design" not in str(payload)
    assert "product.assistant" not in str(payload)


def test_runner_cannot_start_factory_workflow(monkeypatch):
    client, _ = _client(monkeypatch)
    response = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "workflow": "factory.design@2",
            "goal": "Design the resume experience",
            "generation": 42,
        },
        headers={"Authorization": "Bearer " + _token()},
    )
    assert response.status_code == 403, response.text


def test_allowed_agent_plans_only_granted_registry_items(monkeypatch):
    client, harness = _client(monkeypatch)
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "workflow": "product.assistant@1.0.0",
            "goal": "Say where the caller left off",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
        headers={"Authorization": "Bearer " + _token()},
    )
    assert started.status_code == 202, started.text
    caller = authenticate(harness.settings, "Bearer " + _token())
    run = harness.control.get_run(caller, started.json()["run_id"])
    plan = run.get("plan") or {}
    tools = set(plan.get("tools") or [])
    skills = set(plan.get("skills") or [])
    assert "record.read@1.0.0" in tools
    assert "get_context@1" not in tools
    assert "registry.query@1" not in tools
    assert "cite-generation@1" not in skills
    assert "ask-user@1" not in skills
    assert "owner-only-record@1" in skills


def test_nested_deny_hides_one_product_agent(monkeypatch):
    denied = {
        **RUNNER,
        "denies": ["rr:product:product-a:registry:agents:product.assistant"],
    }
    client, _ = _client(monkeypatch, {"user-188": denied})
    listed = client.post(
        "/v1/registry",
        json={"scope": {"namespace": "product-a"}, "kind": "agent"},
        headers={"Authorization": "Bearer " + _token()},
    )
    assert listed.status_code == 200, listed.text
    ids = {item["id"] for item in listed.json()["capabilities"]}
    assert "product.assistant" not in ids
    assert "product.guide" in ids


def test_split_registry_requires_bearer_when_auth_on(monkeypatch):
    _stub_auth(monkeypatch)
    settings = _auth_settings()
    harness = build_harness(settings)
    client = TestClient(registry_app(settings, harness))
    response = client.post("/v1/registry", json={"scope": {"namespace": "product-a"}})
    assert response.status_code == 401


def test_hub_and_gateway_calls_forward_caller_token(monkeypatch):
    seen: list[str] = []

    def capture_post(url, json=None, headers=None, timeout=None):
        seen.append(str((headers or {}).get("authorization") or ""))
        tool = str(url).rsplit("/", 1)[-1]
        if tool == "coverage":
            body = {"projectionVersion": 42, "generation": 42, "citations": [], "unmetRequirements": []}
        else:
            body = {"entries": [], "hits": [], "documents": []}
        return SimpleNamespace(is_error=False, status_code=200, json=lambda: body, text="", reason_phrase="OK")

    def capture_get(url, headers=None, timeout=None):
        seen.append(str((headers or {}).get("authorization") or ""))
        return SimpleNamespace(is_error=False, status_code=200, json=lambda: {"collections": {}}, raise_for_status=lambda: None)

    client, harness = _client(
        monkeypatch,
        GATEWAY_URL="http://gateway.test",
        DOCUMENT_HUB_URL="http://hub.test",
    )
    monkeypatch.setattr(harness.knowledge, "settings", harness.settings)
    monkeypatch.setattr("redrover_harness.knowledge.httpx.post", capture_post)
    monkeypatch.setattr("redrover_harness.factory_docs.httpx.get", capture_get)
    token = _token()
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "workflow": "product.assistant@1.0.0",
            "goal": "Say where the caller left off",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
        headers={"Authorization": "Bearer " + token},
    )
    assert started.status_code == 202, started.text
    assert any(item == f"Bearer {token}" or item == token for item in seen)


def test_document_reads_omit_denied_collections(monkeypatch):
    access = {
        "sub": "user-188",
        "actions": ["read", "query", "run"],
        "grants": [
            "rr:foundation",
            "rr:product:product-a",
            "rr:class:internal",
            "rr:class:product",
        ],
        "denies": ["rr:product:product-a:hub:evidence"],
    }
    client, harness = _client(monkeypatch, {"user-188": access})
    started = client.post(
        "/v1/runs",
        json={
            "scope": {"namespace": "product-a"},
            "workflow": "factory.design@2",
            "goal": "Design the resume experience",
            "generation": 42,
            "input": {"requirementIds": ["REQ-01"], "standaloneBrief": True},
        },
        headers={"Authorization": "Bearer " + _token()},
    )
    assert started.status_code == 202, started.text
    run = harness.store.get_run(started.json()["run_id"])
    plan = harness.store.latest_plan(run["plan_id"])["body"]
    reads = list((plan.get("collections") or {}).get("read") or [])
    assert "requirements" in reads
    assert "evidence" not in reads
    caller_access = Access(
        sub="user-188",
        actions=frozenset(access["actions"]),
        grants=tuple(access["grants"]),
        denies=tuple(access["denies"]),
    )
    with bound_access(caller_access):
        stage = harness.knowledge.call(
            "query_stage",
            {"productId": "product-a", "generation": 42, "collections": ["requirements", "evidence"]},
        )
    assert "evidence" not in (stage.get("collections") or [])
    assert "requirements" in (stage.get("collections") or [])
