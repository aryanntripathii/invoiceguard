"""Security / penetration-style checks (free, local, no real exploits).

These assert defensive controls: auth required, tenant isolation, injection
hardening, abuse limits, and secret-gated internals.
"""

from __future__ import annotations

import pytest

from tests.conftest import SAMPLE_OK, upload_pdf

pytestmark = pytest.mark.security


def test_all_v1_routes_require_auth(app_client):
    paths = [
        ("GET", "/v1/me"),
        ("GET", "/v1/invoices"),
        ("GET", "/v1/invoices/stats"),
        ("GET", "/v1/invoices/export.csv"),
    ]
    for method, path in paths:
        res = app_client.request(method, path)
        assert res.status_code == 401, path
        assert res.json()["error"]["code"] == "UNAUTHORIZED"


def test_invalid_api_key_formats(app_client):
    for bad in ("Bearer sk-openai-fake", "Bearer ig_x_bad", "Bearer ", "Token abc"):
        res = app_client.get("/v1/me", headers={"Authorization": bad})
        assert res.status_code == 401


def test_cross_tenant_id_returns_404_not_403(app_client, auth_headers, second_tenant_headers):
    if not SAMPLE_OK.exists():
        pytest.skip("sample missing")
    up = upload_pdf(app_client, auth_headers, SAMPLE_OK)
    invoice_id = up.json()["invoices"][0]["id"]

    other = app_client.get(f"/v1/invoices/{invoice_id}", headers=second_tenant_headers)
    assert other.status_code == 404  # must not leak existence via 403

    other_file = app_client.get(f"/v1/invoices/{invoice_id}/file", headers=second_tenant_headers)
    assert other_file.status_code == 404

    other_audit = app_client.get(f"/v1/invoices/{invoice_id}/audit", headers=second_tenant_headers)
    assert other_audit.status_code == 404

    other_approve = app_client.post(
        f"/v1/invoices/{invoice_id}/approve",
        headers=second_tenant_headers,
        json={"note": "steal"},
    )
    assert other_approve.status_code == 404


def test_csv_export_escapes_formula_cells(app_client, auth_headers):
    from app.core.db import get_session_factory
    from app.invoices.models import Invoice

    me = app_client.get("/v1/me", headers=auth_headers).json()
    session = get_session_factory()()
    session.add(
        Invoice(
            tenant_id=me["tenant_id"],
            status="approved",
            filename="x.pdf",
            sha256="sec-csv-1",
            vendor_name="=HYPERLINK(\"http://evil\")",
            invoice_number="+cmd",
            total=None,
        )
    )
    session.commit()
    session.close()

    export = app_client.get("/v1/invoices/export.csv?status=approved", headers=auth_headers)
    assert export.status_code == 200
    # Escaped cells start with single quote
    assert "'=HYPERLINK" in export.text or "'=HYPERLINK" in export.text.replace('"', "")
    assert "'+cmd" in export.text


def test_error_envelope_never_leaks_stack(app_client):
    res = app_client.get("/v1/invoices")
    body = res.json()
    assert set(body.keys()) == {"error"}
    assert set(body["error"].keys()) >= {"code", "message", "request_id"}
    dumped = str(body).lower()
    assert "traceback" not in dumped
    assert "sqlalchemy" not in dumped


def test_security_headers_present(app_client):
    res = app_client.get("/health")
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("Referrer-Policy") == "no-referrer"
    assert "default-src" in res.headers.get("Content-Security-Policy", "")


def test_request_id_echoed(app_client):
    res = app_client.get("/health", headers={"X-Request-ID": "pentest-req-1"})
    assert res.headers.get("X-Request-ID") == "pentest-req-1"


def test_cron_purge_secret_gate(app_client):
    assert app_client.post("/internal/cron/purge").status_code == 401
    assert (
        app_client.post(
            "/internal/cron/purge", headers={"X-Cron-Secret": "wrong"}
        ).status_code
        == 401
    )
    ok = app_client.post(
        "/internal/cron/purge", headers={"X-Cron-Secret": "test-cron-secret"}
    )
    assert ok.status_code == 200


def test_public_surfaces_only(app_client):
    """Only health, UI, static, and demo session are public."""
    assert app_client.get("/health").status_code == 200
    assert app_client.get("/").status_code == 200
    assert app_client.post("/v1/demo/sessions").status_code == 200
    assert app_client.get("/v1/invoices").status_code == 401


def test_rate_limit_on_upload(app_client, auth_headers, monkeypatch):
    from app.core.ratelimit import reset_rate_limiter
    from app.core.config import get_settings

    # Rebuild limiter with tiny limit by checking directly
    reset_rate_limiter()
    from app.core.ratelimit import get_rate_limiter

    limiter = get_rate_limiter()
    key = "upload:pentest"
    for _ in range(3):
        limiter.check(key, limit=3, window_seconds=60)
    with pytest.raises(Exception):
        limiter.check(key, limit=3, window_seconds=60)


def test_api_keys_are_hashed_not_stored_plaintext(app_client):
    from app.core.db import get_session_factory
    from app.core.security import hash_api_key
    from app.tenants.models import ApiKey

    res = app_client.post("/v1/demo/sessions")
    plaintext = res.json()["api_key"]
    session = get_session_factory()()
    rows = session.query(ApiKey).all()
    session.close()
    assert rows
    for row in rows:
        assert row.key_hash == hash_api_key(plaintext) or len(row.key_hash) == 64
        assert plaintext not in row.key_hash
        assert not row.key_hash.startswith("ig_")
