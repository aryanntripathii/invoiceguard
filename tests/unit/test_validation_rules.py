"""Unit: deterministic validation rules (no HTTP, no LLM)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.core.errors import InvalidTransitionError
from app.core.validation_helpers import generate_valid_gstin
from app.invoices.export import escape_csv_cell
from app.invoices.schemas import ExtractedInvoice, LineItem
from app.invoices.state import APPROVED, NEEDS_REVIEW, QUEUED, REJECTED, VALIDATED, assert_transition
from app.invoices.validation import has_blocking_errors, is_valid_gstin, run_validation

pytestmark = pytest.mark.unit


def _inv(**overrides):
    base = dict(
        vendor_name="CloudStack Solutions Pvt Ltd",
        invoice_number="CS-2024-1001",
        invoice_date=date(2024, 11, 12),
        gstin_or_vat=generate_valid_gstin(),
        line_items=[
            LineItem(
                description="Hosting",
                quantity=Decimal("1"),
                unit_price=Decimal("1000"),
                amount=Decimal("1000"),
            )
        ],
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("180.00"),
        total=Decimal("1180.00"),
        currency="INR",
    )
    base.update(overrides)
    return ExtractedInvoice(**base)


def test_gstin_checksum_roundtrip():
    g = generate_valid_gstin("27", "AAPFU0939F", "1")
    assert is_valid_gstin(g)
    assert is_valid_gstin("27AAPFU0939F1ZV")
    assert not is_valid_gstin("29AABCU9603R1Z0")
    assert not is_valid_gstin("SHORT")


def test_clean_invoice_has_no_blocking_errors():
    assert not has_blocking_errors(run_validation(_inv()))


def test_math_total_and_line_items():
    issues = run_validation(_inv(total=Decimal("1.00")))
    assert any(i.code == "MATH_TOTAL" for i in issues)
    issues2 = run_validation(_inv(subtotal=Decimal("500.00"), tax_amount=Decimal("90"), total=Decimal("590")))
    assert any(i.code == "MATH_LINE_ITEMS" for i in issues2)


def test_negative_amounts():
    issues = run_validation(_inv(subtotal=Decimal("-1"), tax_amount=Decimal("0"), total=Decimal("-1")))
    assert any(i.code == "NEGATIVE_AMOUNT" for i in issues)


def test_dates_and_currency():
    assert any(i.code == "DATE_FUTURE" for i in run_validation(_inv(invoice_date=date(2099, 1, 1))))
    assert any(i.code == "DATE_MISSING" for i in run_validation(_inv(invoice_date=None)))
    assert any(
        i.code == "DUE_BEFORE_INVOICE"
        for i in run_validation(_inv(due_date=date(2024, 1, 1)))
        if i.severity == "warning"
    )
    assert any(i.code == "CURRENCY_UNKNOWN" for i in run_validation(_inv(currency="XXX")))


def test_duplicates():
    existing = [
        {
            "id": "1",
            "vendor_name": "CloudStack Solutions Pvt Ltd",
            "invoice_number": "CS-2024-1001",
            "total": Decimal("1180.00"),
            "invoice_date": date(2024, 11, 12),
        }
    ]
    assert any(i.code == "DUPLICATE" for i in run_validation(_inv(), existing=existing))


def test_state_machine_table():
    assert_transition(QUEUED, "extracting")
    assert_transition(VALIDATED, APPROVED)
    assert_transition(NEEDS_REVIEW, REJECTED)
    with pytest.raises(InvalidTransitionError):
        assert_transition(REJECTED, APPROVED)
    with pytest.raises(InvalidTransitionError):
        assert_transition(APPROVED, NEEDS_REVIEW)


def test_csv_formula_injection_escape():
    for dangerous in ("=1+1", "+cmd", "-2+3", "@SUM(A1)", "\tTAB", "\rCR"):
        assert escape_csv_cell(dangerous).startswith("'")
    assert escape_csv_cell("Acme Ltd") == "Acme Ltd"


def test_decimal_parsing_in_schema():
    inv = ExtractedInvoice.model_validate(
        {
            "vendor_name": "A",
            "invoice_number": "1",
            "invoice_date": "2024-01-02",
            "subtotal": "1,000.50",
            "tax_amount": "₹180.00",
            "total": "1180.50",
            "currency": "inr",
            "line_items": [],
        }
    )
    assert inv.subtotal == Decimal("1000.50")
    assert inv.currency == "INR"
