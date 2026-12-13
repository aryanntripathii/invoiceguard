from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.errors import UnauthorizedError


KEY_PREFIX_LIVE = "ig_live_"
KEY_PREFIX_DEMO = "ig_demo_"


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    key_id: str
    actor: str  # api_key:<name>
    is_demo: bool = False


def generate_api_key(*, demo: bool = False) -> str:
    prefix = KEY_PREFIX_DEMO if demo else KEY_PREFIX_LIVE
    return prefix + secrets.token_urlsafe(24)


def hash_api_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def key_prefix(plaintext: str) -> str:
    return plaintext[:8]


def verify_bearer_token(db: Session, authorization: str | None) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError("Missing or invalid Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    if not token.startswith(KEY_PREFIX_LIVE) and not token.startswith(KEY_PREFIX_DEMO):
        raise UnauthorizedError("Invalid API key format")

    from app.tenants.models import ApiKey, Tenant

    digest = hash_api_key(token)
    api_key = db.query(ApiKey).filter(ApiKey.key_hash == digest).one_or_none()
    if api_key is None or api_key.revoked_at is not None:
        raise UnauthorizedError("Invalid API key")

    tenant = db.query(Tenant).filter(Tenant.id == api_key.tenant_id).one_or_none()
    if tenant is None:
        raise UnauthorizedError("Invalid API key")
    if tenant.expires_at is not None:
        expires = tenant.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            raise UnauthorizedError("Demo session expired")

    api_key.last_used_at = datetime.now(timezone.utc)
    db.flush()

    return Principal(
        tenant_id=tenant.id,
        key_id=api_key.id,
        actor=f"api_key:{api_key.name}",
        is_demo=bool(tenant.is_demo),
    )
