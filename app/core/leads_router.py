"""Public lead capture endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.leads import LeadCreateRequest, create_lead

router = APIRouter(prefix="/v1/leads", tags=["leads"])


@router.post("", status_code=202)
def submit_lead(
    body: LeadCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    client_ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent") or ""
    return create_lead(db, body, client_ip=client_ip, user_agent=user_agent)
