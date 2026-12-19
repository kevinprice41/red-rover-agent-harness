import base64
import json

from redrover_harness.auth import AuthError, authenticate, authorize_product
from redrover_harness.config import Settings


def _token(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def test_product_scope():
    settings = Settings(REQUIRE_AUTH=True, ENVIRONMENT_ID="local", ISSUER_URL="")
    caller = authenticate(
        settings,
        "Bearer " + _token({"sub": "agent", "environment": "local", "products": ["intake-recovery"]}),
    )
    authorize_product(caller, "intake-recovery")
    try:
        authorize_product(caller, "store-pickup")
        raise AssertionError("foreign product should fail")
    except AuthError as exc:
        assert exc.status == 403
