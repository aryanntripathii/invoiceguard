from __future__ import annotations

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import UnauthorizedError
from app.core.retention import purge_expired

router = APIRouter(prefix="/internal/cron", tags=["cron"])


def _require_cron_secret(x_cron_secret: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if not settings.cron_secret:
        raise UnauthorizedError("CRON_SECRET is not configured")
    if not x_cron_secret or x_cron_secret != settings.cron_secret:
        raise UnauthorizedError("Invalid cron secret")


@router.post("/purge")
def cron_purge(
    _: None = Depends(_require_cron_secret),
    db: Session = Depends(get_db),
) -> dict:
    result = purge_expired(db)
    return {"status": "ok", **result.as_dict()}
