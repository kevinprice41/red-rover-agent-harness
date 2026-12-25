"""Caller tokens. Local mode accepts an unauthenticated caller."""

from __future__ import annotations

from dataclasses import dataclass

from redrover_harness.config import Settings
from redrover_harness.scope import namespace_of


class AuthError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Caller:
    subject: str
    environment_id: str
    scopes: frozenset[str]
    token: str = ""

    @property
    def products(self) -> frozenset[str]:
        return self.scopes


def authenticate(settings: Settings, authorization: str | None) -> Caller:
    if not settings.require_auth:
        return Caller(subject="local", environment_id=settings.environment_id, scopes=frozenset({"*"}))
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError(401, "missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    claims = _decode(token)
    issuer = str(claims.get("iss") or "")
    if settings.issuer_url and issuer and issuer.rstrip("/") != settings.issuer_url.rstrip("/"):
        raise AuthError(401, "issuer mismatch")
    environment = str(claims.get("environment") or claims.get("red-rover:environment") or "")
    if environment and environment != settings.environment_id:
        raise AuthError(403, "environment mismatch")
    raw = claims.get("scopes") or claims.get("products") or claims.get("product_scope") or []
    if isinstance(raw, str):
        scopes = {item.strip() for item in raw.split(",") if item.strip()}
    else:
        scopes = {str(item) for item in raw}
    return Caller(
        subject=str(claims.get("sub") or "unknown"),
        environment_id=environment or settings.environment_id,
        scopes=frozenset(scopes),
        token=token,
    )


def authorize_scope(caller: Caller, scope: dict | str | None) -> None:
    namespace = namespace_of(scope if isinstance(scope, dict) else {"namespace": scope or ""})
    if "*" in caller.scopes or (namespace and namespace in caller.scopes):
        return
    if not namespace:
        return
    raise AuthError(403, "caller scope does not include the requested namespace")


def authorize_product(caller: Caller, product_id: str) -> None:
    authorize_scope(caller, {"namespace": product_id})


def _decode(token: str) -> dict:
    import base64
    import json

    parts = token.split(".")
    if len(parts) < 2:
        raise AuthError(401, "malformed bearer token")
    padded = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, json.JSONDecodeError) as exc:
        raise AuthError(401, "malformed bearer token") from exc
