from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Header, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.analytics import record_event as track
from app.core.audit import AuditEvent, record_event
from app.core.config import get_settings
from app.core.db import get_db
from app.core.ratelimit import get_rate_limiter
from app.core.security import Principal, verify_bearer_token
from app.core.storage import get_storage
from app.invoices import service
from app.invoices.export import invoices_to_csv
from app.invoices.schemas import (
    ApproveRequest,
    InvoiceListResponse,
    InvoiceOut,
    RejectRequest,
    StatsResponse,
    UploadResponse,
)

router = APIRouter(prefix="/v1/invoices", tags=["invoices"])


def require_principal(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    return verify_bearer_token(db, authorization)


@router.post("", response_model=UploadResponse, status_code=202)
async def upload_invoices(
    files: list[UploadFile] = File(...),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> UploadResponse:
    settings = get_settings()
    get_rate_limiter().check(
        f"upload:{principal.key_id}",
        limit=settings.upload_rate_per_minute,
    )
    payloads: list[tuple[str | None, bytes]] = []
    for upload in files:
        content = await upload.read()
        payloads.append((upload.filename, content))
    invoices = service.ingest_files(db, principal, payloads)
    new_count = sum(1 for inv in invoices if not inv.deduplicated)
    if new_count:
        track(
            db,
            name="invoice_uploaded",
            tenant_id=principal.tenant_id,
            props={"count": new_count},
        )
        db.commit()
    return UploadResponse(invoices=invoices, count=len(invoices))


@router.get("", response_model=InvoiceListResponse)
def list_invoices(
    status: str | None = None,
    q: str | None = Query(None, description="Search vendor_name / invoice_number"),
    sort: str = Query("created_at"),
    order: str = Query("desc"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> InvoiceListResponse:
    invoices, count = service.list_invoices(
        db,
        principal,
        status=status,
        q=q,
        sort=sort,
        order=order,
        limit=limit,
        offset=offset,
    )
    return InvoiceListResponse(invoices=invoices, count=count, limit=limit, offset=offset)


@router.get("/stats", response_model=StatsResponse)
def invoice_stats(
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> StatsResponse:
    counts, approved_total = service.stats(db, principal)
    return StatsResponse(
        counts=counts,
        total=sum(counts.values()),
        approved_total=approved_total,
    )


@router.get("/export.csv")
def export_csv(
    status: str | None = Query("approved"),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> Response:
    from app.core.errors import ValidationAppError
    from app.invoices.models import Invoice
    from sqlalchemy import func

    q = db.query(Invoice).filter(
        Invoice.tenant_id == principal.tenant_id,
        Invoice.deleted_at.is_(None),
    )
    if status:
        q = q.filter(Invoice.status == status)

    total = q.with_entities(func.count(Invoice.id)).scalar() or 0
    if total > 1000:
        raise ValidationAppError(
            "Export exceeds 1000 rows — narrow with a status (or date) filter and retry",
            code="EXPORT_TOO_LARGE",
            status_code=400,
        )

    rows = q.order_by(Invoice.created_at.desc()).all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.exported_at = now
    record_event(
        db,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="invoice.exported",
        entity_type="invoice",
        entity_id="batch",
        data={"count": len(rows), "status": status},
    )
    track(
        db,
        name="export_downloaded",
        tenant_id=principal.tenant_id,
        props={"count": len(rows), "status": status or "all"},
    )
    db.commit()
    csv_text = invoices_to_csv(rows)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="invoiceguard_export.csv"'},
    )


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(
    invoice_id: str,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return service.get_invoice(db, principal, invoice_id)


@router.get("/{invoice_id}/file")
def get_file(
    invoice_id: str,
    inline: int = Query(0, ge=0, le=1),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> Response:
    from app.core.errors import NotFoundError, UnsupportedMediaTypeError

    inv = service.get_invoice_model(db, principal, invoice_id)
    if not inv.storage_key:
        raise NotFoundError("File not available")
    data = get_storage().get(inv.storage_key)
    mime = inv.mime_type or "application/octet-stream"
    disposition = "attachment"
    if inline == 1:
        allowed = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
        if mime not in allowed:
            raise UnsupportedMediaTypeError(
                f"Inline preview only allowed for PDF/PNG/JPEG/WEBP, got {mime}"
            )
        disposition = "inline"
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'{disposition}; filename="{inv.filename}"'},
    )


@router.get("/{invoice_id}/audit")
def get_audit(
    invoice_id: str,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> dict:
    service.get_invoice_model(db, principal, invoice_id)  # 404 if other tenant
    events = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.tenant_id == principal.tenant_id,
            AuditEvent.entity_type == "invoice",
            AuditEvent.entity_id == invoice_id,
        )
        .order_by(AuditEvent.id.asc())
        .all()
    )
    return {
        "events": [
            {
                "id": e.id,
                "actor": e.actor,
                "action": e.action,
                "data": e.data,
                "request_id": e.request_id,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in events
        ]
    }


@router.post("/{invoice_id}/approve", response_model=InvoiceOut)
def approve_invoice(
    invoice_id: str,
    body: ApproveRequest,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return service.approve(db, principal, invoice_id, body.note)


@router.post("/{invoice_id}/reject", response_model=InvoiceOut)
def reject_invoice(
    invoice_id: str,
    body: RejectRequest,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return service.reject(db, principal, invoice_id, body.reason)


@router.post("/{invoice_id}/retry", response_model=InvoiceOut)
def retry_invoice(
    invoice_id: str,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return service.retry(db, principal, invoice_id)


@router.delete("/{invoice_id}", status_code=204)
def delete_invoice(
    invoice_id: str,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> Response:
    service.delete_invoice(db, principal, invoice_id)
    return Response(status_code=204)
