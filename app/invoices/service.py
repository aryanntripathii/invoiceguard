from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.core.analytics import record_event as track
from app.core.audit import record_event
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, QuotaExceededError, ValidationAppError
from app.core.files import prepare_upload, safe_display_filename
from app.core.jobs import get_job_runner
from app.core.llm.factory import get_llm_provider
from app.core.llm.gemini import TransientLLMError
from app.core.security import Principal
from app.core.storage import get_storage
from app.invoices import state
from app.invoices.extraction import PROMPT_VERSION, extract_invoice
from app.invoices.models import Invoice
from app.invoices.schemas import InvoiceOut, ValidationIssue
from app.invoices.validation import has_blocking_errors, run_validation
from app.tenants.models import Tenant

logger = logging.getLogger(__name__)


def _to_out(invoice: Invoice, *, deduplicated: bool = False) -> InvoiceOut:
    issues = [ValidationIssue(**i) for i in (invoice.issues or [])]
    return InvoiceOut(
        id=invoice.id,
        status=invoice.status,
        filename=invoice.filename,
        mime_type=invoice.mime_type,
        size_bytes=invoice.size_bytes,
        sha256=invoice.sha256,
        vendor_name=invoice.vendor_name,
        vendor_address=invoice.vendor_address,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        gstin_or_vat=invoice.gstin_or_vat,
        currency=invoice.currency,
        subtotal=invoice.subtotal,
        tax_amount=invoice.tax_amount,
        total=invoice.total,
        line_items=invoice.line_items or [],
        issues=issues,
        llm_provider=invoice.llm_provider,
        llm_model=invoice.llm_model,
        prompt_version=invoice.prompt_version,
        llm_latency_ms=invoice.llm_latency_ms,
        attempts=invoice.attempts or 0,
        error_code=invoice.error_code,
        error_message=invoice.error_message,
        reviewed_by=invoice.reviewed_by,
        review_note=invoice.review_note,
        reviewed_at=invoice.reviewed_at,
        exported_at=invoice.exported_at,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
        deduplicated=deduplicated,
    )


def _tenant_or_raise(db: Session, tenant_id: str) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).one_or_none()
    if tenant is None:
        raise AppError("Tenant not found", code="TENANT_MISSING", status_code=500)
    return tenant


def _check_quota(db: Session, tenant: Tenant) -> None:
    if tenant.max_invoices is None:
        return
    count = (
        db.query(func.count(Invoice.id))
        .filter(Invoice.tenant_id == tenant.id, Invoice.deleted_at.is_(None))
        .scalar()
        or 0
    )
    if count >= tenant.max_invoices:
        raise QuotaExceededError(f"Invoice quota reached ({tenant.max_invoices})")


def ingest_files(
    db: Session,
    principal: Principal,
    files: list[tuple[str | None, bytes]],
) -> list[InvoiceOut]:
    settings = get_settings()
    if len(files) > settings.max_files_per_request:
        raise ValidationAppError(
            f"Max {settings.max_files_per_request} files per request",
            code="TOO_MANY_FILES",
        )

    tenant = _tenant_or_raise(db, principal.tenant_id)
    storage = get_storage()
    results: list[InvoiceOut] = []

    for filename, content in files:
        _check_quota(db, tenant)
        sniffed = prepare_upload(content, max_bytes=settings.max_upload_bytes, filename=filename)
        display_name = safe_display_filename(filename)

        existing = (
            db.query(Invoice)
            .filter(
                Invoice.tenant_id == principal.tenant_id,
                Invoice.sha256 == sniffed.sha256,
                Invoice.deleted_at.is_(None),
            )
            .one_or_none()
        )
        if existing is not None:
            results.append(_to_out(existing, deduplicated=True))
            continue

        storage_key = f"{principal.tenant_id}/{sniffed.sha256}.{sniffed.extension}"
        storage.put(storage_key, sniffed.content)

        invoice = Invoice(
            tenant_id=principal.tenant_id,
            status=state.QUEUED,
            filename=display_name,
            mime_type=sniffed.mime_type,
            size_bytes=sniffed.size_bytes,
            sha256=sniffed.sha256,
            storage_key=storage_key,
        )
        db.add(invoice)
        db.flush()

        record_event(
            db,
            tenant_id=principal.tenant_id,
            actor=principal.actor,
            action="invoice.uploaded",
            entity_type="invoice",
            entity_id=invoice.id,
            data={"filename": display_name, "sha256": sniffed.sha256, "mime_type": sniffed.mime_type},
        )
        db.commit()
        db.refresh(invoice)

        invoice_id = invoice.id
        get_job_runner().enqueue(lambda iid=invoice_id: process_invoice_job(iid), job_id=invoice_id)
        # Inline runner finishes before this line; thread runner leaves status queued.
        db.expire_all()
        fresh = db.query(Invoice).filter(Invoice.id == invoice_id).one()
        results.append(_to_out(fresh))

    return results


def process_invoice_job(invoice_id: str) -> None:
    """Background worker entrypoint — opens its own DB session."""
    from app.core.db import get_session_factory

    settings = get_settings()
    session = get_session_factory()()
    try:
        _process_invoice(session, invoice_id, max_attempts=settings.job_max_attempts)
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("process_invoice_job failed", extra={"invoice_id": invoice_id})
        raise
    finally:
        session.close()


def _claim(db: Session, invoice_id: str, expected: str, new_status: str) -> Invoice | None:
    result = db.execute(
        update(Invoice)
        .where(Invoice.id == invoice_id, Invoice.status == expected)
        .values(status=new_status, updated_at=datetime.now(timezone.utc))
    )
    db.flush()
    if result.rowcount == 0:
        return None
    return db.query(Invoice).filter(Invoice.id == invoice_id).one()


def _process_invoice(db: Session, invoice_id: str, *, max_attempts: int) -> None:
    invoice = _claim(db, invoice_id, state.QUEUED, state.EXTRACTING)
    if invoice is None:
        return  # another worker has it or status changed

    invoice.attempts = (invoice.attempts or 0) + 1
    db.flush()

    try:
        if not invoice.storage_key:
            raise AppError("Missing storage key", code="STORAGE_MISSING", status_code=500)
        data = get_storage().get(invoice.storage_key)
        provider = get_llm_provider()
        extracted, llm = extract_invoice(provider, data, invoice.mime_type or "application/pdf")

        existing_rows = (
            db.query(Invoice)
            .filter(
                Invoice.tenant_id == invoice.tenant_id,
                Invoice.id != invoice.id,
                Invoice.deleted_at.is_(None),
                Invoice.status.notin_([state.REJECTED, state.FAILED]),
            )
            .all()
        )
        existing = [
            {
                "id": r.id,
                "vendor_name": r.vendor_name,
                "invoice_number": r.invoice_number,
                "total": r.total,
                "invoice_date": r.invoice_date,
            }
            for r in existing_rows
        ]
        issues = run_validation(extracted, existing=existing)

        invoice.vendor_name = extracted.vendor_name
        invoice.vendor_address = extracted.vendor_address
        invoice.invoice_number = extracted.invoice_number
        invoice.invoice_date = extracted.invoice_date
        invoice.due_date = extracted.due_date
        invoice.gstin_or_vat = extracted.gstin_or_vat
        invoice.currency = extracted.currency
        invoice.subtotal = extracted.subtotal
        invoice.tax_amount = extracted.tax_amount
        invoice.total = extracted.total
        invoice.line_items = [i.model_dump_jsonable() for i in extracted.line_items]
        invoice.issues = [i.model_dump() for i in issues]
        invoice.llm_provider = llm.provider
        invoice.llm_model = llm.model
        invoice.prompt_version = PROMPT_VERSION
        invoice.llm_latency_ms = llm.latency_ms
        invoice.input_tokens = llm.input_tokens
        invoice.output_tokens = llm.output_tokens
        invoice.error_code = None
        invoice.error_message = None

        tenant = _tenant_or_raise(db, invoice.tenant_id)
        if has_blocking_errors(issues):
            new_status = state.NEEDS_REVIEW
        elif tenant.auto_approve_clean:
            new_status = state.APPROVED
            invoice.reviewed_by = "system"
            invoice.reviewed_at = datetime.now(timezone.utc)
            invoice.review_note = "auto_approve_clean"
        else:
            new_status = state.VALIDATED

        claimed = _claim(db, invoice.id, state.EXTRACTING, new_status)
        if claimed is None:
            raise ConflictError("Lost claim during extraction")

        record_event(
            db,
            tenant_id=invoice.tenant_id,
            actor="system",
            action="invoice.extracted",
            entity_type="invoice",
            entity_id=invoice.id,
            data={
                "status": new_status,
                "issue_codes": [i.code for i in issues],
                "model": llm.model,
                "prompt_version": PROMPT_VERSION,
                "latency_ms": llm.latency_ms,
            },
        )
        record_event(
            db,
            tenant_id=invoice.tenant_id,
            actor="system",
            action="invoice.validated" if new_status != state.NEEDS_REVIEW else "invoice.needs_review",
            entity_type="invoice",
            entity_id=invoice.id,
            data={"status": new_status},
        )
        if new_status == state.APPROVED:
            record_event(
                db,
                tenant_id=invoice.tenant_id,
                actor="system",
                action="invoice.approved",
                entity_type="invoice",
                entity_id=invoice.id,
                data={"note": "auto_approve_clean"},
            )
    except TransientLLMError as exc:
        if (invoice.attempts or 0) < max_attempts:
            invoice.status = state.QUEUED
            invoice.error_code = "LLM_TRANSIENT"
            invoice.error_message = str(exc)
            db.flush()
            get_job_runner().enqueue(
                lambda iid=invoice.id: process_invoice_job(iid), job_id=invoice.id
            )
        else:
            _mark_failed(db, invoice, "LLM_TRANSIENT", str(exc))
    except AppError as exc:
        _mark_failed(db, invoice, exc.code, exc.message)
    except Exception as exc:  # noqa: BLE001
        _mark_failed(db, invoice, "PROCESSING_ERROR", str(exc))


def _mark_failed(db: Session, invoice: Invoice, code: str, message: str) -> None:
    invoice.status = state.FAILED
    invoice.error_code = code
    invoice.error_message = message
    db.flush()
    record_event(
        db,
        tenant_id=invoice.tenant_id,
        actor="system",
        action="invoice.failed",
        entity_type="invoice",
        entity_id=invoice.id,
        data={"error_code": code},
    )


SORT_ALLOWLIST = {
    "created_at": Invoice.created_at,
    "total": Invoice.total,
    "invoice_date": Invoice.invoice_date,
}


def list_invoices(
    db: Session,
    principal: Principal,
    *,
    status: str | None = None,
    q: str | None = None,
    sort: str = "created_at",
    order: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[InvoiceOut], int]:
    from app.core.errors import ValidationAppError

    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    sort_key = (sort or "created_at").lower()
    order_key = (order or "desc").lower()
    if sort_key not in SORT_ALLOWLIST:
        raise ValidationAppError(
            f"Invalid sort '{sort}'. Allowed: {', '.join(sorted(SORT_ALLOWLIST))}",
            code="INVALID_SORT",
        )
    if order_key not in {"asc", "desc"}:
        raise ValidationAppError("Invalid order. Allowed: asc, desc", code="INVALID_SORT")

    query = db.query(Invoice).filter(
        Invoice.tenant_id == principal.tenant_id,
        Invoice.deleted_at.is_(None),
    )
    if status:
        query = query.filter(Invoice.status == status)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        query = query.filter(
            func.lower(func.coalesce(Invoice.vendor_name, "")).like(term)
            | func.lower(func.coalesce(Invoice.invoice_number, "")).like(term)
        )
    total = query.count()
    col = SORT_ALLOWLIST[sort_key]
    query = query.order_by(col.asc() if order_key == "asc" else col.desc())
    rows = query.offset(offset).limit(limit).all()
    return [_to_out(r) for r in rows], total


def get_invoice(db: Session, principal: Principal, invoice_id: str) -> InvoiceOut:
    inv = (
        db.query(Invoice)
        .filter(
            Invoice.id == invoice_id,
            Invoice.tenant_id == principal.tenant_id,
            Invoice.deleted_at.is_(None),
        )
        .one_or_none()
    )
    if inv is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("Invoice not found")
    return _to_out(inv)


def get_invoice_model(db: Session, principal: Principal, invoice_id: str) -> Invoice:
    inv = (
        db.query(Invoice)
        .filter(
            Invoice.id == invoice_id,
            Invoice.tenant_id == principal.tenant_id,
            Invoice.deleted_at.is_(None),
        )
        .one_or_none()
    )
    if inv is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("Invoice not found")
    return inv


def approve(db: Session, principal: Principal, invoice_id: str, note: str | None) -> InvoiceOut:
    inv = get_invoice_model(db, principal, invoice_id)
    if inv.status == state.NEEDS_REVIEW and not (note and note.strip()):
        raise ValidationAppError("A note is required when approving a needs_review invoice")
    state.assert_transition(inv.status, state.APPROVED)
    old = inv.status
    result = db.execute(
        update(Invoice)
        .where(Invoice.id == inv.id, Invoice.status == old)
        .values(
            status=state.APPROVED,
            reviewed_by=principal.actor,
            review_note=note,
            reviewed_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount == 0:
        raise ConflictError("Invoice status changed concurrently")
    record_event(
        db,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="invoice.approved",
        entity_type="invoice",
        entity_id=invoice_id,
        data={"from": old, "to": state.APPROVED, "note": note},
    )
    track(db, name="invoice_approved", tenant_id=principal.tenant_id, props={"from_status": old})
    db.commit()
    return get_invoice(db, principal, invoice_id)


def reject(db: Session, principal: Principal, invoice_id: str, reason: str) -> InvoiceOut:
    if not reason or not reason.strip():
        raise ValidationAppError("A rejection reason is required")
    inv = get_invoice_model(db, principal, invoice_id)
    state.assert_transition(inv.status, state.REJECTED)
    old = inv.status
    result = db.execute(
        update(Invoice)
        .where(Invoice.id == inv.id, Invoice.status == old)
        .values(
            status=state.REJECTED,
            reviewed_by=principal.actor,
            review_note=reason,
            reviewed_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount == 0:
        raise ConflictError("Invoice status changed concurrently")
    record_event(
        db,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="invoice.rejected",
        entity_type="invoice",
        entity_id=invoice_id,
        data={"from": old, "to": state.REJECTED, "reason": reason},
    )
    track(db, name="invoice_rejected", tenant_id=principal.tenant_id, props={"from_status": old})
    db.commit()
    return get_invoice(db, principal, invoice_id)


def retry(db: Session, principal: Principal, invoice_id: str) -> InvoiceOut:
    inv = get_invoice_model(db, principal, invoice_id)
    state.assert_transition(inv.status, state.QUEUED)
    old = inv.status
    result = db.execute(
        update(Invoice)
        .where(Invoice.id == inv.id, Invoice.status == old)
        .values(
            status=state.QUEUED,
            error_code=None,
            error_message=None,
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount == 0:
        raise ConflictError("Invoice status changed concurrently")
    record_event(
        db,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="invoice.retried",
        entity_type="invoice",
        entity_id=invoice_id,
        data={"from": old, "to": state.QUEUED},
    )
    db.commit()
    get_job_runner().enqueue(lambda iid=invoice_id: process_invoice_job(iid), job_id=invoice_id)
    return get_invoice(db, principal, invoice_id)


def delete_invoice(db: Session, principal: Principal, invoice_id: str) -> None:
    inv = get_invoice_model(db, principal, invoice_id)
    if inv.storage_key:
        get_storage().delete(inv.storage_key)
    inv.storage_key = None
    inv.vendor_name = None
    inv.vendor_address = None
    inv.invoice_number = None
    inv.gstin_or_vat = None
    inv.line_items = None
    inv.subtotal = None
    inv.tax_amount = None
    inv.total = None
    # Free the (tenant_id, sha256) unique slot while keeping the audit row
    inv.sha256 = f"deleted-{inv.id}"
    inv.deleted_at = datetime.now(timezone.utc)
    record_event(
        db,
        tenant_id=principal.tenant_id,
        actor=principal.actor,
        action="invoice.deleted",
        entity_type="invoice",
        entity_id=invoice_id,
        data={},
    )
    db.commit()


def stats(db: Session, principal: Principal) -> tuple[dict[str, int], dict[str, str]]:
    """Return (counts_by_status, approved_total_by_currency as strings)."""
    rows = (
        db.query(Invoice.status, func.count(Invoice.id))
        .filter(Invoice.tenant_id == principal.tenant_id, Invoice.deleted_at.is_(None))
        .group_by(Invoice.status)
        .all()
    )
    counts = {status: count for status, count in rows}
    money_rows = (
        db.query(Invoice.currency, func.coalesce(func.sum(Invoice.total), 0))
        .filter(
            Invoice.tenant_id == principal.tenant_id,
            Invoice.deleted_at.is_(None),
            Invoice.status == state.APPROVED,
        )
        .group_by(Invoice.currency)
        .all()
    )
    approved_total = {
        (currency or "INR"): str(Decimal(str(amount)).quantize(Decimal("0.01")))
        for currency, amount in money_rows
    }
    return counts, approved_total


def recover_stuck_jobs(db: Session) -> int:
    """Re-enqueue queued/extracting invoices after crash."""
    stuck = (
        db.query(Invoice)
        .filter(Invoice.status.in_([state.QUEUED, state.EXTRACTING]), Invoice.deleted_at.is_(None))
        .all()
    )
    count = 0
    for inv in stuck:
        if inv.status == state.EXTRACTING:
            inv.status = state.QUEUED
        db.flush()
        get_job_runner().enqueue(lambda iid=inv.id: process_invoice_job(iid), job_id=inv.id)
        count += 1
    db.commit()
    return count
