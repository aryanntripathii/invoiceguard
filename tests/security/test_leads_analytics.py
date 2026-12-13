"""Lead capture + first-party analytics — security and product metrics."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest

from app.core.analytics import ProductEvent, purge_old_events
from app.core.db import get_session_factory
from app.core.leads import Lead
from app.core.ratelimit import reset_rate_limiter
from app.invoices.export import escape_csv_cell

pytestmark = pytest.mark.security

ADMIN = "a" * 32
SALT = "test-leads-salt-16"


@pytest.fixture()
def admin_env(app_client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", ADMIN)
    monkeypatch.setenv("LEADS_HASH_SALT", SALT)
    from app.core.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _lead_payload(**over):
    base = {
        "email": "aryan@example.com",
        "company": "Acme Books",
        "role": "ca_accountant",
        "use_case": "AP automation",
        "source_product": "invoiceguard",
        "source_page": "landing",
        "consent": True,
        "website": "",
    }
    base.update(over)
    return base


def test_honeypot_stores_nothing(app_client, admin_env):
    res = app_client.post("/v1/leads", json=_lead_payload(website="http://spam.test"))
    assert res.status_code == 202
    session = get_session_factory()()
    try:
        assert session.query(Lead).count() == 0
    finally:
        session.close()


def test_consent_required(app_client, admin_env):
    res = app_client.post("/v1/leads", json=_lead_payload(consent=False))
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "CONSENT_REQUIRED"


def test_lead_rate_limit_429(app_client, admin_env):
    reset_rate_limiter()
    for i in range(5):
        r = app_client.post("/v1/leads", json=_lead_payload(email=f"u{i}@example.com"))
        assert r.status_code == 202, r.text
    r = app_client.post("/v1/leads", json=_lead_payload(email="overflow@example.com"))
    assert r.status_code == 429


def test_duplicate_email_202_one_row(app_client, admin_env):
    reset_rate_limiter()
    a = app_client.post("/v1/leads", json=_lead_payload(email="dup@Example.com"))
    b = app_client.post("/v1/leads", json=_lead_payload(email="dup@example.com"))
    assert a.status_code == 202
    assert b.status_code == 202
    session = get_session_factory()()
    try:
        assert session.query(Lead).filter(Lead.email_normalized == "dup@example.com").count() == 1
    finally:
        session.close()


def test_raw_ip_email_never_in_logs(app_client, admin_env, caplog):
    reset_rate_limiter()
    email = "secret.person@firm.example"
    with caplog.at_level(logging.DEBUG):
        res = app_client.post("/v1/leads", json=_lead_payload(email=email))
    assert res.status_code == 202
    blob = "\n".join(r.message for r in caplog.records) + caplog.text
    assert email not in blob
    assert "secret.person" not in blob


def test_events_allowlist_rejects_unknown(app_client, auth_headers):
    res = app_client.post(
        "/v1/events",
        headers=auth_headers,
        json={"name": "password_exfiltrated", "props": {}},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_EVENT"


def test_events_client_only_review_opened(app_client, auth_headers):
    res = app_client.post(
        "/v1/events",
        headers=auth_headers,
        json={"name": "invoice_approved", "props": {}},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "EVENT_FORBIDDEN"

    ok = app_client.post(
        "/v1/events",
        headers=auth_headers,
        json={"name": "review_opened", "props": {}},
    )
    assert ok.status_code == 202


def test_admin_routes_401(app_client, admin_env):
    assert app_client.get("/v1/admin/metrics").status_code == 401
    assert app_client.get(
        "/v1/admin/metrics", headers={"Authorization": "Bearer wrong-token-xxxxxxxxxxxxxxxx"}
    ).status_code == 401


def test_admin_metrics_funnel(app_client, auth_headers, admin_env):
    # demo_session_created already from auth_headers fixture
    app_client.post("/v1/demo/samples", headers=auth_headers)
    app_client.post("/v1/events", headers=auth_headers, json={"name": "review_opened", "props": {}})
    reset_rate_limiter()
    app_client.post("/v1/leads", json=_lead_payload(email="metrics@example.com"))

    res = app_client.get("/v1/admin/metrics", headers={"Authorization": f"Bearer {ADMIN}"})
    assert res.status_code == 200, res.text
    totals = res.json()["totals"]
    assert totals["demo_session_created"] >= 1
    assert totals["samples_loaded"] >= 1
    assert totals["review_opened"] >= 1
    assert totals["lead_created"] >= 1


def test_leads_csv_escaping(app_client, admin_env):
    reset_rate_limiter()
    evil = "=cmd|'/c calc'!A1@evil.com"
    # email must still look like an email for validation — use formula in company
    app_client.post(
        "/v1/leads",
        json=_lead_payload(email="safe@example.com", company="=HYPERLINK(\"http://x\")"),
    )
    res = app_client.get("/v1/admin/leads.csv", headers={"Authorization": f"Bearer {ADMIN}"})
    assert res.status_code == 200
    assert "text/csv" in res.headers.get("content-type", "")
    assert "'=HYPERLINK" in res.text or escape_csv_cell("=HYPERLINK(\"http://x\")") in res.text


def test_admin_delete_lead(app_client, admin_env):
    reset_rate_limiter()
    app_client.post("/v1/leads", json=_lead_payload(email="delete.me@example.com"))
    session = get_session_factory()()
    try:
        lead = session.query(Lead).filter(Lead.email_normalized == "delete.me@example.com").one()
        lead_id = lead.id
    finally:
        session.close()

    res = app_client.delete(
        f"/v1/admin/leads/{lead_id}",
        headers={"Authorization": f"Bearer {ADMIN}"},
    )
    assert res.status_code == 204
    session = get_session_factory()()
    try:
        assert session.query(Lead).filter(Lead.id == lead_id).count() == 0
    finally:
        session.close()


def test_events_purge(app_client, auth_headers):
    app_client.post("/v1/events", headers=auth_headers, json={"name": "review_opened", "props": {}})
    session = get_session_factory()()
    try:
        ev = session.query(ProductEvent).order_by(ProductEvent.id.desc()).first()
        assert ev is not None
        ev.created_at = datetime.now(timezone.utc) - timedelta(days=200)
        session.commit()
        n = purge_old_events(session, days=180)
        session.commit()
        assert n >= 1
    finally:
        session.close()


def test_lead_hashes_not_raw(app_client, admin_env):
    reset_rate_limiter()
    app_client.post("/v1/leads", json=_lead_payload(email="hashme@example.com"))
    session = get_session_factory()()
    try:
        lead = session.query(Lead).filter(Lead.email_normalized == "hashme@example.com").one()
        assert lead.ip_hash and len(lead.ip_hash) == 64
        assert lead.user_agent_hash and len(lead.user_agent_hash) == 64
        assert "testclient" not in (lead.ip_hash or "")
    finally:
        session.close()


def test_admin_not_in_openapi(app_client, admin_env):
    spec = app_client.get("/openapi.json").json()
    paths = spec.get("paths", {})
    assert "/v1/admin/metrics" not in paths
    assert "/v1/admin/leads.csv" not in paths


def test_valid_lead_notifies_once(app_client, admin_env):
    reset_rate_limiter()
    app_client.fake_notifier.reset()
    res = app_client.post("/v1/leads", json=_lead_payload(email="notify-once@example.com"))
    assert res.status_code == 202
    assert res.json()["status"] == "accepted"
    assert len(app_client.fake_notifier.leads) == 1
    assert app_client.fake_notifier.leads[0].email == "notify-once@example.com"


def test_duplicate_lead_no_second_notification(app_client, admin_env):
    reset_rate_limiter()
    app_client.fake_notifier.reset()
    assert app_client.post("/v1/leads", json=_lead_payload(email="dup-n@example.com")).status_code == 202
    assert app_client.post("/v1/leads", json=_lead_payload(email="dup-n@example.com")).status_code == 202
    assert len(app_client.fake_notifier.leads) == 1


def test_honeypot_no_notify(app_client, admin_env):
    reset_rate_limiter()
    app_client.fake_notifier.reset()
    res = app_client.post("/v1/leads", json=_lead_payload(website="http://bot.test"))
    assert res.status_code == 202
    assert len(app_client.fake_notifier.leads) == 0


def test_notifier_failure_still_202(app_client, admin_env):
    reset_rate_limiter()
    app_client.fake_notifier.reset()
    app_client.fake_notifier.fail_next = True
    res = app_client.post("/v1/leads", json=_lead_payload(email="still-ok@example.com"))
    assert res.status_code == 202
    session = get_session_factory()()
    try:
        assert session.query(Lead).filter(Lead.email_normalized == "still-ok@example.com").count() == 1
    finally:
        session.close()


def test_lead_rate_limit_per_forwarded_ip(app_client, admin_env):
    """Two different X-Forwarded-For clients must not share one rate-limit bucket."""
    reset_rate_limiter()
    for i in range(5):
        r = app_client.post(
            "/v1/leads",
            json=_lead_payload(email=f"ip-a-{i}@example.com"),
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert r.status_code == 202, r.text
    blocked = app_client.post(
        "/v1/leads",
        json=_lead_payload(email="ip-a-overflow@example.com"),
        headers={"X-Forwarded-For": "203.0.113.10"},
    )
    assert blocked.status_code == 429
    assert "Too many attempts" in blocked.json()["error"]["message"]

    other = app_client.post(
        "/v1/leads",
        json=_lead_payload(email="ip-b-ok@example.com"),
        headers={"X-Forwarded-For": "198.51.100.20"},
    )
    assert other.status_code == 202, other.text
