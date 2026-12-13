from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.analytics import record_event as track
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ratelimit import get_rate_limiter
from app.core.security import Principal, generate_api_key, hash_api_key, key_prefix, verify_bearer_token
from app.invoices.schemas import UploadResponse
from app.invoices import service as invoice_service
from app.tenants.models import ApiKey, Tenant

router = APIRouter(prefix="/v1/demo", tags=["demo"])

SAMPLE_FILES = (
    "01_cloudstack_ok.pdf",
    "08_wrong_total.pdf",
    "09_invalid_gstin.pdf",
    "10_duplicate_of_01.pdf",
)
SAMPLES_DIR = Path(__file__).resolve().parents[2] / "eval" / "samples"


class DemoSessionResponse(BaseModel):
    tenant_id: str
    api_key: str
    expires_at: datetime
    max_invoices: int


def require_principal(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    return verify_bearer_token(db, authorization)


@router.post("/sessions", response_model=DemoSessionResponse)
def create_demo_session(request: Request, db: Session = Depends(get_db)) -> DemoSessionResponse:
    settings = get_settings()
    if not settings.demo_mode and settings.is_production:
        raise AppError("Demo mode is disabled", code="DEMO_DISABLED", status_code=403)

    from app.core.request_info import client_ip as resolve_client_ip

    ip = resolve_client_ip(request)
    get_rate_limiter().check(f"demo:{ip}", limit=10, window_seconds=3600)

    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    tenant = Tenant(
        name=f"Demo {datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}",
        is_demo=True,
        auto_approve_clean=False,
        retention_days=1,
        max_invoices=25,
        expires_at=expires,
    )
    db.add(tenant)
    db.flush()

    plaintext = generate_api_key(demo=True)
    api_key = ApiKey(
        tenant_id=tenant.id,
        name="Demo User",
        prefix=key_prefix(plaintext),
        key_hash=hash_api_key(plaintext),
    )
    db.add(api_key)
    track(db, name="demo_session_created", tenant_id=tenant.id, props={"is_demo": True})
    db.commit()

    return DemoSessionResponse(
        tenant_id=tenant.id,
        api_key=plaintext,
        expires_at=expires,
        max_invoices=25,
    )


@router.post("/samples", response_model=UploadResponse, status_code=202)
def load_demo_samples(
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> UploadResponse:
    """Ingest the 4 demo sample PDFs — demo tenants only."""
    tenant = db.query(Tenant).filter(Tenant.id == principal.tenant_id).one()
    if not tenant.is_demo:
        raise AppError("Sample invoices are only available for demo tenants", code="DEMO_ONLY", status_code=403)

    get_rate_limiter().check(f"demo-samples:{principal.key_id}", limit=3, window_seconds=60)

    payloads: list[tuple[str | None, bytes]] = []
    for name in SAMPLE_FILES:
        path = SAMPLES_DIR / name
        if not path.exists():
            raise AppError(f"Sample file missing: {name}", code="SAMPLE_MISSING", status_code=500)
        payloads.append((name, path.read_bytes()))

    invoices = invoice_service.ingest_files(db, principal, payloads)
    track(
        db,
        name="samples_loaded",
        tenant_id=principal.tenant_id,
        props={"count": len(invoices)},
    )
    db.commit()
    return UploadResponse(invoices=invoices, count=len(invoices))
