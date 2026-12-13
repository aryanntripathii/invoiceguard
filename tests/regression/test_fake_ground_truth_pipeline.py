"""Regression: FakeLLM loads ground truth by PDF sha256 — broken samples flagged."""

from __future__ import annotations

import pytest

from tests.conftest import (
    SAMPLE_BAD_GSTIN,
    SAMPLE_DUP,
    SAMPLE_OK,
    SAMPLE_WRONG_TOTAL,
    upload_pdf,
)

pytestmark = [pytest.mark.regression, pytest.mark.slow]


@pytest.mark.skipif(
    not all(p.exists() for p in (SAMPLE_OK, SAMPLE_WRONG_TOTAL, SAMPLE_BAD_GSTIN, SAMPLE_DUP)),
    reason="sample PDFs missing — run scripts/generate_samples.py",
)
def test_fake_mode_flags_math_gstin_and_duplicate(app_client, auth_headers):
    """Upload 01 → validated; 08 MATH_TOTAL; 09 GSTIN_INVALID; 10 DUPLICATE."""
    r1 = upload_pdf(app_client, auth_headers, SAMPLE_OK)
    assert r1.status_code == 202
    inv1 = r1.json()["invoices"][0]
    assert inv1["status"] == "validated", inv1
    assert not any(i["severity"] == "error" for i in inv1.get("issues", []))

    r8 = upload_pdf(app_client, auth_headers, SAMPLE_WRONG_TOTAL)
    assert r8.status_code == 202
    inv8 = r8.json()["invoices"][0]
    assert inv8["status"] == "needs_review"
    assert any(i["code"] == "MATH_TOTAL" for i in inv8["issues"])

    r9 = upload_pdf(app_client, auth_headers, SAMPLE_BAD_GSTIN)
    assert r9.status_code == 202
    inv9 = r9.json()["invoices"][0]
    assert inv9["status"] == "needs_review"
    assert any(i["code"] == "GSTIN_INVALID" for i in inv9["issues"])

    r10 = upload_pdf(app_client, auth_headers, SAMPLE_DUP)
    assert r10.status_code == 202
    inv10 = r10.json()["invoices"][0]
    assert inv10["status"] == "needs_review"
    assert any(i["code"] == "DUPLICATE" for i in inv10["issues"])
