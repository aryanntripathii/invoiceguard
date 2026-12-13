"""Authenticated product-analytics event intake (allow-listed names only)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.analytics import ALLOWED_EVENTS, record_event
from app.core.db import get_db
from app.core.errors import ValidationAppError
from app.core.ratelimit import get_rate_limiter
from app.core.security import Principal, verify_bearer_token

router = APIRouter(prefix="/v1/events", tags=["events"])


class EventIn(BaseModel):
    name: str
    props: dict[str, Any] = Field(default_factory=dict)


def require_principal(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    return verify_bearer_token(db, authorization)


@router.post("", status_code=202)
def post_event(
    body: EventIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> dict:
    if body.name not in ALLOWED_EVENTS:
        raise ValidationAppError(f"Unknown event name: {body.name}", code="INVALID_EVENT")
    # Client may only emit review_opened (others are server-side)
    if body.name != "review_opened":
        raise ValidationAppError("Event must be recorded server-side", code="EVENT_FORBIDDEN")

    from app.core.request_info import client_ip as resolve_client_ip

    ip = resolve_client_ip(request)
    get_rate_limiter().check(f"events:{principal.key_id}:{ip}", limit=60, window_seconds=60)

    record_event(
        db,
        name=body.name,
        tenant_id=principal.tenant_id,
        props={"source": "client"},
    )
    db.commit()
    return {"status": "accepted"}
