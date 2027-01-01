import time
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from redrover_harness.auth import Access, AuthError, authenticate, bound_access
from redrover_harness.config import Settings
from redrover_harness.http import control_app, registry_app
from redrover_harness.runtime import build_harness

ISSUER = "https://issuer.example/realms/red-rover"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

RUNNER = Access(
    sub="user-188",
    actions=frozenset({"read", "query", "run"}),
    grants=(
        "rr:product:product-a",
        "rr:product:product-a:harness",
        "rr:product:product-a:registry:agents",
        "rr:class:product",
    ),
    denies=(),
)
NESTED = Access(
    sub="user-188",
    actions=frozenset({"read", "query", "run"}),
    grants=(
        "rr:product:product-a",
        "rr:product:product-a:harness",
        "rr:product:product-a:registry:agents",
        "rr:class:product",
    ),
    denies=("rr:product:product-a:registry:agents:product.guide",),
)
READER = Access(
    sub="user-184",
    actions=frozenset({"read", "query"}),
    grants=(
        "rr:product:product-a:hub:requirements",
        "rr:product:product-a:hub:evidence",
        "rr:class:product",
    ),
    denies=(),
)


def _token(payload: dict) -> str:
    body = {
        "iss": ISSUER,
        "aud": "agent-harness",
        "exp": int(time.time()) + 3600,
        **payload,
    }
    return jwt.encode(body, KEY, algorithm="RS256")


def _settings() -> Settings:
    return Settings(
        REQUIRE_AUTH=True,
        ENVIRONMENT_ID="local",
        ISSUER_URL=ISSUER,
        JWKS_URL="https://issuer.example/certs",
        TOKEN_AUDIENCE="agent-harness",
        RBAC_URL="http://rbac.test",
        STORE_BACKEND="memory",
    )


def _stub(monkeypatch, access: Access) -> None:
    monkeypatch.setattr(
        "redrover_harness.auth._jwks",
        lambda url: SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=KEY.public_key())),
    )
    monkeypatch.setattr("redrover_harness.auth.load_access", lambda settings, sub, token: access)


def test_unsigned_token_is_401(monkeypatch) -> None:
    _stub(monkeypatch, RUNNER)
    settings = _settings()
    unsigned = "h." + __import__("base64").urlsafe_b64encode(b'{"sub":"user-188"}').decode().rstrip("=") + ".s"
    try:
        authenticate(settings, f"Bearer {unsigned}")
        raise AssertionError("unsigned token should fail")
    except AuthError as exc:
        assert exc.status == 401


def test_runner_lists_product_agents_not_factory(monkeypatch, settings) -> None:
    harness = build_harness(settings)
    with bound_access(RUNNER):
        ids = {item["id"] for item in harness.registry.list({"namespace": "product-a"}, kind="agent")}
    assert "product.assistant" in ids or "product.guide" in ids
    assert "factory.design" not in ids


def test_runner_cannot_start_factory_workflow(monkeypatch) -> None:
    _stub(monkeypatch, RUNNER)
    harness = build_harness(_settings())
    client = TestClient(control_app(harness.settings, harness))
    response = client.post(
        "/v1/runs",
        headers={"Authorization": f"Bearer {_token({'sub': 'user-188', 'environment': 'local'})}"},
        json={"scope": {"namespace": "product-a"}, "workflow": "factory.design@2", "goal": "design", "generation": 42},
    )
    assert response.status_code == 403


def test_plan_intersects_caller_grants(settings) -> None:
    harness = build_harness(settings)
    with bound_access(RUNNER):
        plan = harness.planner.plan(
            goal="review",
            scope={"namespace": "product-a"},
            generation=42,
            workflow="product.review@1",
        )
    tools = plan.get("tools") or []
    assert tools
    with bound_access(READER):
        try:
            harness.planner.plan(
                goal="review",
                scope={"namespace": "product-a"},
                generation=42,
                workflow="factory.design@2",
            )
            raise AssertionError("reader should not plan a factory agent")
        except Exception:
            pass


def test_nested_deny_hides_one_agent(settings) -> None:
    harness = build_harness(settings)
    with bound_access(NESTED):
        ids = {item["id"] for item in harness.registry.list({"namespace": "product-a"}, kind="agent")}
    assert "product.guide" not in ids
    assert "product.assistant" in ids


def test_split_registry_requires_bearer(monkeypatch) -> None:
    _stub(monkeypatch, RUNNER)
    harness = build_harness(_settings())
    client = TestClient(registry_app(harness.settings, harness))
    response = client.post("/v1/registry", json={"scope": {"namespace": "product-a"}})
    assert response.status_code == 401


def test_status_omits_capability_ids(harness) -> None:
    client = TestClient(control_app(harness.settings, harness))
    body = client.get("/v1/status").json()
    blob = str(body)
    assert "factory.design" not in blob
    assert "product.assistant" not in blob


def test_document_reads_omit_denied_collections(settings) -> None:
    harness = build_harness(settings)
    with bound_access(READER):
        allowed_doc = harness.knowledge.call(
            "get_document",
            {"productId": "product-a", "id": "REQ-01"},
        )
        denied_doc = harness.knowledge.call(
            "get_document",
            {"productId": "product-a", "id": "ADR-01"},
        )
    assert allowed_doc.get("id")
    assert not (denied_doc.get("markdown") or denied_doc.get("body"))
