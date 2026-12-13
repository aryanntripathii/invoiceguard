"""Regression: guarantees that must never regress (eval + product contracts)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.invoices import state
from app.invoices.schemas import ExtractedInvoice
from app.invoices.validation import has_blocking_errors, run_validation
from tests.conftest import SAMPLE_OK, upload_pdf

pytestmark = pytest.mark.regression

ROOT = Path(__file__).resolve().parents[2]
TRUTH = ROOT / "eval" / "ground_truth"


def test_eval_validation_still_perfect():
    files = sorted(TRUTH.glob("*.json"))
    assert len(files) == 15, "Expected 15 ground-truth invoices"
    seen: list[dict] = []
    breaks = {"wrong_total": False, "invalid_gstin": False, "duplicate": False}

    for path in files:
        truth = json.loads(path.read_text(encoding="utf-8"))
        extracted = ExtractedInvoice.model_validate(truth["fields"])
        issues = run_validation(extracted, existing=seen)
        codes = {i.code for i in issues}
        got = state.NEEDS_REVIEW if has_blocking_errors(issues) else state.VALIDATED
        expected = truth["expected_status"]
        if expected == "Approved":
            expected = state.VALIDATED
        elif expected == "Needs review":
            expected = state.NEEDS_REVIEW
        assert got == expected, f"{truth['key']}: {got} != {expected} ({codes})"

        reason = truth.get("break_reason")
        if reason == "wrong_total":
            assert "MATH_TOTAL" in codes
            breaks["wrong_total"] = True
        elif reason == "invalid_gstin":
            assert "GSTIN_INVALID" in codes
            breaks["invalid_gstin"] = True
        elif reason == "duplicate":
            assert "DUPLICATE" in codes
            breaks["duplicate"] = True

        fields = truth["fields"]
        seen.append(
            {
                "id": truth["key"],
                "vendor_name": fields.get("vendor_name"),
                "invoice_number": fields.get("invoice_number"),
                "total": fields.get("total"),
                "invoice_date": fields.get("invoice_date"),
            }
        )

    assert all(breaks.values()), breaks


def test_approve_rejected_still_409(app_client, auth_headers):
    from app.core.db import get_session_factory
    from app.invoices.models import Invoice

    me = app_client.get("/v1/me", headers=auth_headers).json()
    session = get_session_factory()()
    inv = Invoice(
        tenant_id=me["tenant_id"],
        status="rejected",
        filename="r.pdf",
        sha256="reg-409",
        review_note="nope",
    )
    session.add(inv)
    session.commit()
    invoice_id = inv.id
    session.close()

    res = app_client.post(
        f"/v1/invoices/{invoice_id}/approve",
        headers=auth_headers,
        json={"note": "try again"},
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "INVALID_TRANSITION"


@pytest.mark.skipif(not SAMPLE_OK.exists(), reason="sample missing")
def test_audit_trail_written_on_upload(app_client, auth_headers):
    up = upload_pdf(app_client, auth_headers, SAMPLE_OK)
    invoice_id = up.json()["invoices"][0]["id"]
    audit = app_client.get(f"/v1/invoices/{invoice_id}/audit", headers=auth_headers)
    assert audit.status_code == 200
    actions = {e["action"] for e in audit.json()["events"]}
    assert "invoice.uploaded" in actions


def test_money_never_uses_float_in_schema():
    from decimal import Decimal

    inv = ExtractedInvoice.model_validate(
        {
            "vendor_name": "A",
            "invoice_number": "1",
            "invoice_date": "2024-06-01",
            "subtotal": 0.1 + 0.2,  # classic float trap input
            "tax_amount": 0,
            "total": 0.3,
            "line_items": [],
        }
    )
    assert isinstance(inv.subtotal, Decimal)
    assert isinstance(inv.total, Decimal)
