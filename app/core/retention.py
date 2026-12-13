from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.analytics import purge_old_events
from app.core.config import get_settings
from app.core.storage import StorageBackend, get_storage
from app.invoices.models import Invoice
from app.tenants.models import ApiKey, Tenant

logger = logging.getLogger(__name__)


@dataclass
class PurgeResult:
    expired_demo_tenants: int = 0
    retained_invoices: int = 0
    purged_events: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "expired_demo_tenants": self.expired_demo_tenants,
            "retained_invoices": self.retained_invoices,
            "purged_events": self.purged_events,
        }


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def purge_expired(db: Session, storage: StorageBackend | None = None, *, now: datetime | None = None) -> PurgeResult:
    """Delete expired demo tenants and soft-delete invoices past retention_days."""
    storage = storage or get_storage()
    now = now or datetime.now(timezone.utc)
    result = PurgeResult()

    expired = (
        db.query(Tenant)
        .filter(Tenant.is_demo.is_(True), Tenant.expires_at.isnot(None))
        .all()
    )
    for tenant in expired:
        expires = _aware(tenant.expires_at)
        if expires is None or expires >= now:
            continue
        invoices = db.query(Invoice).filter(Invoice.tenant_id == tenant.id).all()
        for inv in invoices:
            if inv.storage_key:
                try:
                    storage.delete(inv.storage_key)
                except Exception:  # noqa: BLE001
                    logger.exception("Failed deleting storage for %s", inv.id)
                inv.storage_key = None
            inv.deleted_at = now
            inv.sha256 = f"deleted-{inv.id}"
        db.query(ApiKey).filter(ApiKey.tenant_id == tenant.id).delete()
        db.delete(tenant)
        result.expired_demo_tenants += 1

    tenants = db.query(Tenant).all()
    for tenant in tenants:
        cutoff = now - timedelta(days=tenant.retention_days or 90)
        old = (
            db.query(Invoice)
            .filter(
                Invoice.tenant_id == tenant.id,
                Invoice.deleted_at.is_(None),
            )
            .all()
        )
        for inv in old:
            created = _aware(inv.created_at)
            if created is None or created >= cutoff:
                continue
            if inv.storage_key:
                try:
                    storage.delete(inv.storage_key)
                except Exception:  # noqa: BLE001
                    logger.exception("Failed deleting storage for %s", inv.id)
                inv.storage_key = None
            inv.deleted_at = now
            inv.sha256 = f"deleted-{inv.id}"
            # Blank PII fields per right-to-delete / retention
            inv.vendor_name = None
            inv.vendor_address = None
            inv.invoice_number = None
            inv.gstin_or_vat = None
            inv.line_items = None
            result.retained_invoices += 1

    settings = get_settings()
    result.purged_events = purge_old_events(
        db, days=settings.analytics_events_retention_days, now=now
    )

    db.commit()
    return result
