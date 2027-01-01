"""Caller tokens. Local mode accepts an unauthenticated caller."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx
import jwt

from redrover_harness.config import Settings
from redrover_harness.scope import namespace_of

_JWKS: dict[str, jwt.PyJWKClient] = {}

KIND_COLLECTION = {
    "agent": "agents",
    "skill": "skills",
    "tool": "tools",
    "workflow": "workflows",
    "script": "scripts",
    "library": "libraries",
    "contract": "contracts",
    "codeMode": "codemode",
}


class AuthError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Access:
    sub: str
    actions: frozenset[str]
    grants: tuple[str, ...]
    denies: tuple[str, ...]
    unrestricted: bool = False


def local_access() -> Access:
    return Access(
        sub="local",
        actions=frozenset({"read", "query", "write", "run", "admin"}),
        grants=("rr",),
        denies=(),
        unrestricted=True,
    )


_ACCESS: ContextVar[Access | None] = ContextVar("caller_access", default=None)


@dataclass(frozen=True)
class Caller:
    subject: str
    environment_id: str
    scopes: frozenset[str]
    token: str = ""
    access: Access = field(default_factory=local_access)

    @property
    def products(self) -> frozenset[str]:
        return self.scopes


def covers(rule: str, label: str) -> bool:
    return label == rule or label.startswith(rule + ":")


def longest_match(rules, label):
    matched = [rule for rule in rules if covers(rule, label)]
    return max(matched, key=len) if matched else None


def grant_for(grants, label):
    covering = longest_match(grants, label)
    nested = [g for g in grants if g == label or g.startswith(label + ":")]
    nested_grant = max(nested, key=len) if nested else None
    if covering and nested_grant:
        return covering if len(covering) >= len(nested_grant) else nested_grant
    return covering or nested_grant


def label_allowed(access, label):
    grant = grant_for(access.grants, label)
    deny = longest_match(access.denies, label)
    if not grant:
        return False
    if deny and len(deny) >= len(grant):
        return False
    return True


def allowed(access, action, labels):
    if action not in access.actions:
        return False
    return all(label_allowed(access, label) for label in labels)


def current_access() -> Access | None:
    return _ACCESS.get()


@contextmanager
def bound_access(access: Access | None):
    token = _ACCESS.set(access)
    try:
        yield
    finally:
        _ACCESS.reset(token)


def authenticate(settings: Settings, authorization: str | None) -> Caller:
    if not settings.require_auth:
        return Caller(
            subject="local",
            environment_id=settings.environment_id,
            scopes=frozenset({"*"}),
            access=local_access(),
        )
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError(401, "missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    claims = _verify(settings, token)
    environment = str(claims.get("environment") or claims.get("red-rover:environment") or "")
    if environment and environment != settings.environment_id:
        raise AuthError(403, "environment mismatch")
    raw = claims.get("scopes") or claims.get("products") or claims.get("product_scope") or []
    if isinstance(raw, str):
        scopes = {item.strip() for item in raw.split(",") if item.strip()}
    else:
        scopes = {str(item) for item in raw}
    subject = str(claims.get("sub") or "unknown")
    access = load_access(settings, subject, token)
    return Caller(
        subject=subject,
        environment_id=environment or settings.environment_id,
        scopes=frozenset(scopes),
        token=token,
        access=access,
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


def authorize_action(caller: Caller, action: str, labels: list[str]) -> None:
    if caller.access.unrestricted:
        return
    if not allowed(caller.access, action, labels):
        raise AuthError(403, "caller access does not cover the requested labels")


def can_read(access: Access | None, labels: list[str]) -> bool:
    if access is None or access.unrestricted:
        return True
    return allowed(access, "read", labels)


def scope_labels(scope: dict | str | None) -> list[str]:
    namespace = namespace_of(scope if isinstance(scope, dict) else {"namespace": scope or ""})
    if namespace:
        return [f"rr:product:{namespace}:harness", "rr:class:product"]
    return ["rr:foundation:harness", "rr:class:internal"]


def capability_labels(doc: dict[str, Any]) -> list[str]:
    kind = str(doc.get("kind") or "")
    collection = KIND_COLLECTION.get(kind, kind or "item")
    scope = str(doc.get("scope") or doc.get("productScope") or "")
    if scope:
        defaults = [
            f"rr:product:{scope}:harness",
            f"rr:product:{scope}:registry:{collection}",
            "rr:class:product",
        ]
    else:
        defaults = ["rr:foundation:harness", f"rr:foundation:registry:{collection}", "rr:class:internal"]
    extra = [str(item) for item in (doc.get("labels") or []) if item]
    merged: list[str] = []
    for item in [*defaults, *extra]:
        if item not in merged:
            merged.append(item)
    return merged


def collection_labels(namespace: str, collection: str) -> list[str]:
    if namespace:
        return [
            f"rr:product:{namespace}",
            f"rr:product:{namespace}:hub",
            f"rr:product:{namespace}:hub:{collection}",
            "rr:class:product",
        ]
    return ["rr:foundation", "rr:foundation:hub", f"rr:foundation:hub:{collection}", "rr:class:internal"]


def allowed_collections(namespace: str, collections: list[str], access: Access | None = None) -> list[str]:
    access = current_access() if access is None else access
    if access is None or access.unrestricted:
        return list(collections)
    kept: list[str] = []
    for name in collections:
        if allowed(access, "read", collection_labels(namespace, str(name))):
            kept.append(str(name))
    return kept


def load_access(settings: Settings, sub: str, token: str) -> Access:
    if not settings.rbac_url:
        raise AuthError(503, "RBAC_URL is required")
    url = f"{settings.rbac_url.rstrip('/')}/v1/subjects/{quote(sub, safe='')}/access"
    headers = {"authorization": f"Bearer {token}"} if token else {}
    try:
        response = httpx.get(url, headers=headers, timeout=10.0)
    except Exception as exc:
        raise AuthError(503, "rbac access resolve failed") from exc
    if response.status_code == 401:
        raise AuthError(401, "rbac rejected the caller token")
    if response.is_error:
        raise AuthError(503, "rbac access resolve failed")
    body = response.json()
    return Access(
        sub=str(body.get("sub") or sub),
        actions=frozenset(str(item) for item in (body.get("actions") or [])),
        grants=tuple(str(item) for item in (body.get("grants") or [])),
        denies=tuple(str(item) for item in (body.get("denies") or [])),
    )


def _verify(settings: Settings, token: str) -> dict:
    if not settings.issuer_url:
        raise AuthError(401, "issuer is required")
    issuer = settings.issuer_url.rstrip("/")
    jwks_url = settings.jwks_url or f"{issuer}/protocol/openid-connect/certs"
    try:
        key = _jwks(jwks_url).get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=settings.token_audience,
            issuer=settings.issuer_url,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except AuthError:
        raise
    except Exception as exc:
        raise AuthError(401, "invalid bearer token") from exc


def _jwks(url: str) -> jwt.PyJWKClient:
    client = _JWKS.get(url)
    if client is None:
        client = jwt.PyJWKClient(url)
        _JWKS[url] = client
    return client
