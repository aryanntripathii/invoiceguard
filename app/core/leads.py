"""First-party lead capture — reusable across products. Never logs email/IP."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import secrets
import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Boolean, DateTime, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.audit import record_event as record_audit_event
from app.core.config import get_settings
from app.core.csv_safe import escape_csv_cell
from app.core.db import Base
from app.core.errors import RateLimitError, UnauthorizedError, ValidationAppError
from app.core.ratelimit import get_rate_limiter

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONSENT_TEXT_VERSION = "ig-leads-v1"
SOURCE_PRODUCT_DEFAULT = "invoiceguard"
ROLES = frozenset({"ca_accountant", "finance_team", "founder", "other"})
# Seeded in migration 003 — used only for platform audit rows (no PII in data).
PLATFORM_TENANT_ID = "00000000-0000-4000-8000-000000000001"


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("email_normalized", "source_product", name="uq_leads_email_product"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(Text, nullable=False)
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    company: Mapped[str | None] = mapped_column(Text, nullable=True)
    role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    use_case: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_product: Mapped[str] = mapped_column(String(64), nullable=False, default=SOURCE_PRODUCT_DEFAULT)
    source_page: Mapped[str | None] = mapped_column(String(64), nullable=True)
    consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_text_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True
    )
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class LeadCreateRequest(BaseModel):
    email: str
    name: str | None = None
    company: str | None = None
    role: str | None = None
    use_case: str | None = Field(None, max_length=2000)
    source_product: str = SOURCE_PRODUCT_DEFAULT
    source_page: str | None = "landing"
    consent: bool = False
    website: str | None = None  # honeypot — must be empty

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return (value or "").strip()

    @field_validator("role")
    @classmethod
    def check_role(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if value not in ROLES:
            raise ValueError("Invalid role")
        return value


def _hash_client(value: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{value}".encode("utf-8")).hexdigest()


def create_lead(
    db: Session,
    body: LeadCreateRequest,
    *,
    client_ip: str,
    user_agent: str,
) -> dict[str, str]:
    """Create a lead or no-op. Always returns a generic accepted payload (no enumeration)."""
    if body.website and body.website.strip():
        return {"status": "accepted"}

    if not body.consent:
        raise ValidationAppError("Consent is required", code="CONSENT_REQUIRED")

    email = body.email.strip()
    if not email or not EMAIL_RE.match(email) or len(email) > 320:
        raise ValidationAppError("Invalid email", code="INVALID_EMAIL")

    try:
        get_rate_limiter().check(f"leads:{client_ip}", limit=5, window_seconds=3600)
    except RateLimitError:
        raise RateLimitError("Too many attempts, try again later") from None

    settings = get_settings()
    salt = settings.leads_hash_salt or "dev-leads-salt"
    email_normalized = email.lower()
    source_product = (body.source_product or SOURCE_PRODUCT_DEFAULT).strip()[:64] or SOURCE_PRODUCT_DEFAULT

    existing = (
        db.query(Lead)
        .filter(
            Lead.email_normalized == email_normalized,
            Lead.source_product == source_product,
        )
        .one_or_none()
    )
    if existing:
        return {"status": "accepted"}

    lead = Lead(
        email=email,
        email_normalized=email_normalized,
        name=(body.name or "").strip()[:200] or None,
        company=(body.company or "").strip()[:200] or None,
        role=body.role,
        use_case=(body.use_case or "").strip()[:2000] or None,
        source_product=source_product,
        source_page=(body.source_page or "landing")[:64],
        consent=True,
        consent_text_version=CONSENT_TEXT_VERSION,
        ip_hash=_hash_client(client_ip or "unknown", salt),
        user_agent_hash=_hash_client((user_agent or "")[:512], salt),
    )
    db.add(lead)
    db.flush()

    record_audit_event(
        db,
        tenant_id=PLATFORM_TENANT_ID,
        actor="public",
        action="lead.created",
        entity_type="lead",
        entity_id=lead.id,
        data={
            "source_product": source_product,
            "source_page": lead.source_page,
            "role": lead.role,
            "consent_text_version": CONSENT_TEXT_VERSION,
        },
    )

    from app.core.analytics import record_event as track

    track(
        db,
        name="lead_created",
        tenant_id=None,
        props={"source_page": lead.source_page, "role": lead.role},
    )
    db.commit()

    from app.core.notify import LeadNotifyPayload, enqueue_lead_notify

    enqueue_lead_notify(
        LeadNotifyPayload(
            product=source_product,
            email=lead.email,
            company=lead.company,
            role=lead.role,
            use_case=lead.use_case,
            source_page=lead.source_page,
            created_at=lead.created_at or datetime.now(timezone.utc),
            lead_id=lead.id,
        )
    )
    return {"status": "accepted"}


def delete_lead(db: Session, lead_id: str) -> None:
    from app.core.errors import NotFoundError

    lead = db.query(Lead).filter(Lead.id == lead_id).one_or_none()
    if lead is None:
        raise NotFoundError("Lead not found")
    db.delete(lead)
    db.commit()


def leads_to_csv(db: Session) -> str:
    rows = db.query(Lead).order_by(Lead.created_at.desc()).all()
    buffer = io.StringIO()
    columns = [
        "id",
        "email",
        "name",
        "company",
        "role",
        "use_case",
        "source_product",
        "source_page",
        "consent",
        "consent_text_version",
        "created_at",
    ]
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    for lead in rows:
        writer.writerow(
            {
                "id": escape_csv_cell(lead.id),
                "email": escape_csv_cell(lead.email),
                "name": escape_csv_cell(lead.name),
                "company": escape_csv_cell(lead.company),
                "role": escape_csv_cell(lead.role),
                "use_case": escape_csv_cell(lead.use_case),
                "source_product": escape_csv_cell(lead.source_product),
                "source_page": escape_csv_cell(lead.source_page),
                "consent": escape_csv_cell(lead.consent),
                "consent_text_version": escape_csv_cell(lead.consent_text_version),
                "created_at": escape_csv_cell(
                    lead.created_at.isoformat() if lead.created_at else ""
                ),
            }
        )
    return buffer.getvalue()


def verify_admin_token(authorization: str | None) -> None:
    settings = get_settings()
    expected = settings.admin_token or ""
    if not expected:
        raise UnauthorizedError("Admin access is not configured")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing admin token")
    provided = authorization.split(" ", 1)[1].strip()
    if not secrets.compare_digest(provided, expected):
        raise UnauthorizedError("Invalid admin token")
