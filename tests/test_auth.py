import time
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from redrover_harness.auth import Access, AuthError, authenticate, authorize_product
from redrover_harness.config import Settings

ISSUER = "https://issuer.example/realms/red-rover"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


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
    )


def test_product_scope(monkeypatch):
    monkeypatch.setattr(
        "redrover_harness.auth._jwks",
        lambda url: SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=KEY.public_key())),
    )
    monkeypatch.setattr(
        "redrover_harness.auth.load_access",
        lambda settings, sub, token: Access(
            sub=sub,
            actions=frozenset({"read", "query", "run"}),
            grants=("rr:product:product-a", "rr:class:product"),
            denies=(),
        ),
    )
    settings = _settings()
    caller = authenticate(
        settings,
        "Bearer " + _token({"sub": "agent", "environment": "local", "products": ["product-a"]}),
    )
    authorize_product(caller, "product-a")
    try:
        authorize_product(caller, "product-b")
        raise AssertionError("foreign product should fail")
    except AuthError as exc:
        assert exc.status == 403
