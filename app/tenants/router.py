from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import Principal, verify_bearer_token
from app.invoices.models import Invoice
from app.tenants.models import Tenant

router = APIRouter(prefix="/v1", tags=["tenants"])


class MeResponse(BaseModel):
    tenant_id: str
    tenant_name: str
    is_demo: bool
    auto_approve_clean: bool
    max_invoices: int | None
    invoice_count: int
    expires_at: datetime | None = None
    actor: str


def require_principal(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    return verify_bearer_token(db, authorization)


@router.get("/me", response_model=MeResponse)
def me(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)) -> MeResponse:
    tenant = db.query(Tenant).filter(Tenant.id == principal.tenant_id).one()
    count = (
        db.query(Invoice)
        .filter(Invoice.tenant_id == principal.tenant_id, Invoice.deleted_at.is_(None))
        .count()
    )
    return MeResponse(
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        is_demo=tenant.is_demo,
        auto_approve_clean=tenant.auto_approve_clean,
        max_invoices=tenant.max_invoices,
        invoice_count=count,
        expires_at=tenant.expires_at,
        actor=principal.actor,
    )
