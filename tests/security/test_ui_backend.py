"""Backend support for UI v2 — samples, search isolation, sort, CSP, inline file."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import SAMPLE_OK, upload_pdf

pytestmark = pytest.mark.security
ROOT = Path(__file__).resolve().parents[2]


def test_demo_samples_forbidden_for_non_demo(app_client, auth_headers, monkeypatch):
    # Create a live (non-demo) tenant via create_tenant script logic
    from app.core.db import get_session_factory
    from app.core.security import generate_api_key, hash_api_key, key_prefix
    from app.tenants.models import ApiKey, Tenant

    session = get_session_factory()()
    tenant = Tenant(name="Live Co", is_demo=False, max_invoices=100)
    session.add(tenant)
    session.flush()
    key = generate_api_key(demo=False)
    session.add(
        ApiKey(
            tenant_id=tenant.id,
            name="Owner",
            prefix=key_prefix(key),
            key_hash=hash_api_key(key),
        )
    )
    session.commit()
    session.close()

    res = app_client.post("/v1/demo/samples", headers={"Authorization": f"Bearer {key}"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "DEMO_ONLY"


def test_demo_samples_ok_for_sandbox(app_client, auth_headers):
    samples = ROOT / "eval" / "samples"
    needed = [
        "01_cloudstack_ok.pdf",
        "08_wrong_total.pdf",
        "09_invalid_gstin.pdf",
        "10_duplicate_of_01.pdf",
    ]
    if not all((samples / n).exists() for n in needed):
        pytest.skip("sample PDFs missing")
    res = app_client.post("/v1/demo/samples", headers=auth_headers)
    assert res.status_code == 202
    assert res.json()["count"] == 4


def test_search_is_tenant_scoped(app_client, auth_headers, second_tenant_headers):
    if not SAMPLE_OK.exists():
        pytest.skip("sample missing")
    upload_pdf(app_client, auth_headers, SAMPLE_OK)
    # Tenant B searches for CloudStack — must not see A's invoice
    res = app_client.get("/v1/invoices?q=CloudStack", headers=second_tenant_headers)
    assert res.status_code == 200
    assert res.json()["count"] == 0

    own = app_client.get("/v1/invoices?q=CloudStack", headers=auth_headers)
    assert own.status_code == 200
    assert own.json()["count"] >= 1


def test_invalid_sort_returns_422(app_client, auth_headers):
    res = app_client.get("/v1/invoices?sort=password", headers=auth_headers)
    assert res.status_code == 422
    assert res.json()["error"]["code"] in ("INVALID_SORT", "VALIDATION_ERROR")


def test_inline_file_only_for_allowed_types(app_client, auth_headers):
    if not SAMPLE_OK.exists():
        pytest.skip("sample missing")
    up = upload_pdf(app_client, auth_headers, SAMPLE_OK)
    invoice_id = up.json()["invoices"][0]["id"]
    inline = app_client.get(
        f"/v1/invoices/{invoice_id}/file?inline=1",
        headers=auth_headers,
    )
    assert inline.status_code == 200
    assert "inline" in inline.headers.get("content-disposition", "")


def test_csp_allows_blob_frame_src(app_client):
    res = app_client.get("/health")
    csp = res.headers.get("Content-Security-Policy", "")
    assert "frame-src" in csp
    assert "blob:" in csp
    assert "object-src 'none'" in csp


def test_me_includes_expires_at_for_demo(app_client, auth_headers):
    me = app_client.get("/v1/me", headers=auth_headers)
    assert me.status_code == 200
    body = me.json()
    assert body["is_demo"] is True
    assert body["expires_at"]
    assert "invoice_count" in body
    assert body["max_invoices"] == 25


def test_stats_include_approved_total(app_client, auth_headers):
    res = app_client.get("/v1/invoices/stats", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert "counts" in body
    assert "approved_total" in body
    assert isinstance(body["approved_total"], dict)
