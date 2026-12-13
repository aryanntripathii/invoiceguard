"""Smoke: critical happy paths must work end-to-end (free stack)."""

from __future__ import annotations

import pytest

from tests.conftest import SAMPLE_OK, upload_pdf

pytestmark = [pytest.mark.smoke, pytest.mark.slow]


@pytest.mark.skipif(not SAMPLE_OK.exists(), reason="sample PDF missing")
def test_smoke_health_demo_upload_list_export(app_client, auth_headers):
    health = app_client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["db"] is True
    assert body["status"] in ("ok", "degraded")

    me = app_client.get("/v1/me", headers=auth_headers)
    assert me.status_code == 200
    assert me.json()["tenant_id"]

    up = upload_pdf(app_client, auth_headers, SAMPLE_OK)
    assert up.status_code == 202
    inv = up.json()["invoices"][0]
    assert inv["id"]
    assert inv["status"] in {"validated", "needs_review", "approved", "queued", "extracting"}

    listed = app_client.get("/v1/invoices", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()["count"] >= 1

    detail = app_client.get(f"/v1/invoices/{inv['id']}", headers=auth_headers)
    assert detail.status_code == 200

    stats = app_client.get("/v1/invoices/stats", headers=auth_headers)
    assert stats.status_code == 200
    assert stats.json()["total"] >= 1

    # Approve if possible
    status = detail.json()["status"]
    if status in ("validated", "needs_review"):
        note = "smoke approve" if status == "needs_review" else None
        apr = app_client.post(
            f"/v1/invoices/{inv['id']}/approve",
            headers=auth_headers,
            json={"note": note},
        )
        assert apr.status_code == 200
        assert apr.json()["status"] == "approved"

    export = app_client.get("/v1/invoices/export.csv?status=approved", headers=auth_headers)
    assert export.status_code == 200
    assert "text/csv" in export.headers.get("content-type", "")
    assert "Invoice Number" in export.text

    ui = app_client.get("/")
    assert ui.status_code == 200
    assert b"InvoiceGuard" in ui.content


def test_smoke_static_assets(app_client):
    for path in (
        "/static/css/tokens.css",
        "/static/css/base.css",
        "/static/css/components.css",
        "/static/css/layout.css",
        "/static/js/main.js",
        "/static/js/api.js",
        "/static/styleguide.html",
        "/static/favicon.svg",
        "/static/img/review.png",
    ):
        res = app_client.get(path)
        assert res.status_code == 200, path

    index = app_client.get("/")
    assert index.status_code == 200
    assert b'type="module"' in index.content
    assert b"/static/js/main.js" in index.content
    assert b"/static/favicon.svg" in index.content
    assert b"app.css" not in index.content
    assert b"<script src=" not in index.content or b'type="module"' in index.content
