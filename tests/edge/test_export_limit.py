"""Edge: export refuses >1000 rows instead of silent truncation."""

from __future__ import annotations

import pytest

from app.core.db import get_session_factory
from app.invoices.models import Invoice

pytestmark = pytest.mark.edge


def test_export_too_many_rows_returns_400(app_client, auth_headers):
    me = app_client.get("/v1/me", headers=auth_headers).json()
    session = get_session_factory()()
    for i in range(1001):
        session.add(
            Invoice(
                tenant_id=me["tenant_id"],
                status="approved",
                filename=f"f{i}.pdf",
                sha256=f"export-sha-{i:04d}",
            )
        )
    session.commit()
    session.close()

    res = app_client.get("/v1/invoices/export.csv?status=approved", headers=auth_headers)
    assert res.status_code == 400
    body = res.json()
    assert body["error"]["code"] == "EXPORT_TOO_LARGE"
    assert "1000" in body["error"]["message"]
