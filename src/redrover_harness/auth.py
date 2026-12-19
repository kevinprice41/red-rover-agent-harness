"""Caller tokens. Local mode accepts an unauthenticated caller."""

from __future__ import annotations

from dataclasses import dataclass

from redrover_harness.config import Settings


class AuthError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Caller:
    subject: str
    environment_id: str
    products: frozenset[str]
    token: str = ""


def authenticate(settings: Settings, authorization: str | None) -> Caller:
    if not settings.require_auth:
        return Caller(subject="local", environment_id=settings.environment_id, products=frozenset({"*"}))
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
    raw = claims.get("products") or claims.get("product_scope") or []
    if isinstance(raw, str):
        products = {item.strip() for item in raw.split(",") if item.strip()}
    else:
        products = {str(item) for item in raw}
    return Caller(
        subject=str(claims.get("sub") or "unknown"),
        environment_id=environment or settings.environment_id,
        products=frozenset(products),
        token=token,
    )


def authorize_product(caller: Caller, product_id: str) -> None:
    if "*" in caller.products or product_id in caller.products:
        return
    if not product_id and (not caller.products or caller.products == frozenset()):
        return
    raise AuthError(403, "product scope does not include the requested product")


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
