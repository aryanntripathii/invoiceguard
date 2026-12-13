"""Deterministic validation — pure functions over ExtractedInvoice."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable

from app.core.validation_helpers import GSTIN_CHARS, gstin_checksum
from app.invoices.schemas import ExtractedInvoice, ValidationIssue

MATH_TOLERANCE = Decimal("0.05")
MAX_INVOICE_AGE_DAYS = 365 * 3
ISO_4217 = {
    "INR", "USD", "EUR", "GBP", "AUD", "SGD", "CAD", "JPY", "NZD", "CHF", "AED", "HKD"
}


def is_valid_gstin(gstin: str) -> bool:
    if not gstin:
        return False
    value = gstin.strip().upper().replace(" ", "")
    if len(value) != 15:
        return False
    if not value[:2].isdigit():
        return False
    pan = value[2:12]
    if not (pan[:5].isalpha() and pan[5:9].isdigit() and pan[9].isalpha()):
        return False
    if not value[12].isalnum() or value[13] != "Z":
        return False
    try:
        return gstin_checksum(value[:14]) == value[14]
    except ValueError:
        return False


def validate_math(invoice: ExtractedInvoice) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for item in invoice.line_items:
        expected = (item.quantity * item.unit_price).quantize(Decimal("0.01"))
        if abs(expected - item.amount) > MATH_TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="MATH_LINE_ITEM",
                    message=f"Line '{item.description[:40]}': qty×price={expected} but amount={item.amount}",
                    severity="warning",
                )
            )

    if invoice.line_items:
        line_sum = sum((item.amount for item in invoice.line_items), Decimal("0.00"))
        if abs(line_sum - invoice.subtotal) > MATH_TOLERANCE:
            issues.append(
                ValidationIssue(
                    code="MATH_LINE_ITEMS",
                    message=f"Line items sum to {line_sum} but subtotal is {invoice.subtotal}",
                )
            )

    expected_total = (invoice.subtotal + invoice.tax_amount).quantize(Decimal("0.01"))
    if abs(expected_total - invoice.total) > MATH_TOLERANCE:
        issues.append(
            ValidationIssue(
                code="MATH_TOTAL",
                message=(
                    f"Subtotal ({invoice.subtotal}) + tax ({invoice.tax_amount}) "
                    f"= {expected_total}, but total is {invoice.total}"
                ),
            )
        )

    for field, value in (
        ("subtotal", invoice.subtotal),
        ("tax_amount", invoice.tax_amount),
        ("total", invoice.total),
    ):
        if value < 0:
            issues.append(
                ValidationIssue(
                    code="NEGATIVE_AMOUNT",
                    message=f"{field} is negative ({value})",
                )
            )
    return issues


def validate_gstin(invoice: ExtractedInvoice) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    tax_id = (invoice.gstin_or_vat or "").strip()
    if not tax_id:
        issues.append(
            ValidationIssue(
                code="GSTIN_MISSING",
                message="No GSTIN/VAT number found on invoice",
                severity="warning",
            )
        )
        return issues

    cleaned = tax_id.upper().replace(" ", "")
    if len(cleaned) == 15 and cleaned[:2].isdigit():
        if not is_valid_gstin(cleaned):
            issues.append(
                ValidationIssue(
                    code="GSTIN_INVALID",
                    message=f"GSTIN '{tax_id}' failed format or checksum validation",
                )
            )
    return issues


def validate_dates(invoice: ExtractedInvoice, today: date | None = None) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    today = today or date.today()
    if invoice.invoice_date is None:
        issues.append(ValidationIssue(code="DATE_MISSING", message="Invoice date is missing"))
        return issues

    if invoice.invoice_date > today + timedelta(days=1):
        issues.append(
            ValidationIssue(
                code="DATE_FUTURE",
                message=f"Invoice date {invoice.invoice_date.isoformat()} is in the future",
            )
        )
    elif invoice.invoice_date < today - timedelta(days=MAX_INVOICE_AGE_DAYS):
        issues.append(
            ValidationIssue(
                code="DATE_TOO_OLD",
                message=f"Invoice date {invoice.invoice_date.isoformat()} is older than {MAX_INVOICE_AGE_DAYS} days",
            )
        )

    if invoice.due_date and invoice.invoice_date and invoice.due_date < invoice.invoice_date:
        issues.append(
            ValidationIssue(
                code="DUE_BEFORE_INVOICE",
                message="Due date is before invoice date",
                severity="warning",
            )
        )
    return issues


def validate_currency(invoice: ExtractedInvoice) -> list[ValidationIssue]:
    code = (invoice.currency or "").upper()
    if code and code not in ISO_4217:
        return [
            ValidationIssue(
                code="CURRENCY_UNKNOWN",
                message=f"Currency '{code}' is not a recognised ISO 4217 code",
                severity="warning",
            )
        ]
    return []


def validate_duplicates(
    invoice: ExtractedInvoice,
    existing: Iterable[dict],
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    vendor = (invoice.vendor_name or "").strip().lower()
    number = (invoice.invoice_number or "").strip().lower()
    total = invoice.total
    inv_date = invoice.invoice_date

    if not vendor:
        return issues

    for row in existing:
        existing_vendor = (row.get("vendor_name") or "").strip().lower()
        existing_number = (row.get("invoice_number") or "").strip().lower()
        existing_total = Decimal(str(row.get("total") or "0"))
        existing_date = row.get("invoice_date")

        if (
            vendor
            and number
            and existing_vendor == vendor
            and existing_number == number
            and abs(existing_total - total) <= MATH_TOLERANCE
        ):
            issues.append(
                ValidationIssue(
                    code="DUPLICATE",
                    message=(
                        f"Duplicate of existing invoice {row.get('invoice_number')} "
                        f"from {row.get('vendor_name')} for {existing_total}"
                    ),
                )
            )
            break

        if (
            not number
            or existing_number != number
        ) and existing_vendor == vendor and abs(existing_total - total) <= MATH_TOLERANCE:
            same_date = False
            if inv_date and existing_date:
                if isinstance(existing_date, date):
                    same_date = existing_date == inv_date
                else:
                    same_date = str(existing_date)[:10] == inv_date.isoformat()
            if same_date:
                issues.append(
                    ValidationIssue(
                        code="POSSIBLE_DUPLICATE",
                        message="Possible duplicate: same vendor, total and date with a different number",
                        severity="warning",
                    )
                )
                break
    return issues


def run_validation(
    invoice: ExtractedInvoice,
    existing: Iterable[dict] | None = None,
    today: date | None = None,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    issues.extend(validate_math(invoice))
    issues.extend(validate_gstin(invoice))
    issues.extend(validate_dates(invoice, today=today))
    issues.extend(validate_currency(invoice))
    issues.extend(validate_duplicates(invoice, existing or []))
    return issues


def has_blocking_errors(issues: list[ValidationIssue]) -> bool:
    return any(i.severity == "error" for i in issues)
