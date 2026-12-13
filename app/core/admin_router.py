"""Admin metrics and lead export — excluded from OpenAPI."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.analytics import daily_funnel
from app.core.db import get_db
from app.core.leads import delete_lead, leads_to_csv, verify_admin_token

router = APIRouter(prefix="/v1/admin", tags=["admin"], include_in_schema=False)


def require_admin(authorization: str | None = Header(default=None)) -> None:
    verify_admin_token(authorization)


@router.get("/metrics")
def admin_metrics(
    _: None = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    return daily_funnel(db, days=30)


@router.get("/leads.csv")
def admin_leads_csv(
    _: None = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    csv_text = leads_to_csv(db)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="leads.csv"'},
    )


@router.delete("/leads/{lead_id}", status_code=204)
def admin_delete_lead(
    lead_id: str,
    _: None = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    delete_lead(db, lead_id)
    return Response(status_code=204)
