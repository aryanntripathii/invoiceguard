"""First-party product analytics — server-side only, allow-listed event names."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text, delete
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import JSON

from app.core.db import Base
from app.core.errors import ValidationAppError

ALLOWED_EVENTS = frozenset(
    {
        "demo_session_created",
        "samples_loaded",
        "invoice_uploaded",
        "invoice_approved",
        "invoice_rejected",
        "export_downloaded",
        "review_opened",
        "lead_created",
    }
)

# Props keys that look like PII — rejected if present
_BLOCKED_PROP_KEYS = frozenset(
    {
        "email",
        "name",
        "company",
        "phone",
        "ip",
        "user_agent",
        "filename",
        "vendor_name",
        "gstin",
        "invoice_number",
        "content",
        "text",
        "body",
    }
)


class ProductEvent(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    session_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    props: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )


def record_event(
    db: Session,
    *,
    name: str,
    tenant_id: str | None = None,
    session_hash: str | None = None,
    props: dict[str, Any] | None = None,
) -> ProductEvent | None:
    """Append a product analytics event. Unknown names raise; PII-looking props rejected."""
    if name not in ALLOWED_EVENTS:
        raise ValidationAppError(f"Unknown event name: {name}", code="INVALID_EVENT")
    clean: dict[str, Any] = {}
    for key, value in (props or {}).items():
        if key.lower() in _BLOCKED_PROP_KEYS:
            raise ValidationAppError(f"Prop '{key}' is not allowed", code="INVALID_EVENT_PROPS")
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[key] = value
        else:
            clean[key] = str(value)[:200]
    event = ProductEvent(
        name=name,
        tenant_id=tenant_id,
        session_hash=session_hash,
        props=clean or None,
    )
    db.add(event)
    db.flush()
    return event


def purge_old_events(db: Session, *, days: int = 180, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    result = db.execute(delete(ProductEvent).where(ProductEvent.created_at < cutoff))
    return int(result.rowcount or 0)


def daily_funnel(db: Session, *, days: int = 30) -> dict[str, Any]:
    """Daily counts for the product funnel over the last N days."""
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    funnel_names = [
        "demo_session_created",
        "samples_loaded",
        "review_opened",
        "invoice_approved",
        "export_downloaded",
        "lead_created",
    ]
    rows = (
        db.query(ProductEvent)
        .filter(ProductEvent.created_at >= start, ProductEvent.name.in_(funnel_names))
        .all()
    )
    by_day: dict[str, dict[str, int]] = {}
    totals = {n: 0 for n in funnel_names}
    for ev in rows:
        day = ev.created_at.astimezone(timezone.utc).date().isoformat() if ev.created_at.tzinfo else ev.created_at.date().isoformat()
        bucket = by_day.setdefault(day, {n: 0 for n in funnel_names})
        if ev.name in bucket:
            bucket[ev.name] += 1
            totals[ev.name] += 1

    # Fill empty days
    daily = []
    for i in range(days):
        day = (start + timedelta(days=i)).date().isoformat()
        daily.append({"date": day, **by_day.get(day, {n: 0 for n in funnel_names})})

    return {"days": days, "daily": daily, "totals": totals}
