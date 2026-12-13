#!/usr/bin/env python3
"""Field-level accuracy eval against hand-checked ground truth."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.invoices.schemas import ExtractedInvoice
from app.invoices.validation import has_blocking_errors, run_validation
from app.invoices import state

SAMPLES = Path(__file__).parent / "samples"
TRUTH = Path(__file__).parent / "ground_truth"

COMPARE_FIELDS = [
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "gstin_or_vat",
    "currency",
    "subtotal",
    "tax_amount",
    "total",
]
NUMERIC_FIELDS = {"subtotal", "tax_amount", "total"}
NUM_TOLERANCE = Decimal("0.5")


def load_truth() -> list[dict]:
    files = sorted(TRUTH.glob("*.json"))
    if not files:
        raise SystemExit("No ground-truth JSON. Run: python scripts/generate_samples.py")
    return [json.loads(p.read_text(encoding="utf-8")) for p in files]


def expected_status(truth: dict, issues) -> str:
    if has_blocking_errors(issues):
        return state.NEEDS_REVIEW
    return state.VALIDATED


def run_validation_eval(truths: list[dict]) -> None:
    seen: list[dict] = []
    status_ok = 0
    breaks_ok = 0
    break_total = 0
    print("Validation engine eval (deterministic)")
    for truth in truths:
        fields = truth["fields"]
        extracted = ExtractedInvoice.model_validate(fields)
        issues = run_validation(extracted, existing=seen)
        got = expected_status(truth, issues)
        # Map old expected labels
        expected = truth["expected_status"]
        if expected == "Approved":
            expected = state.VALIDATED
        elif expected == "Needs review":
            expected = state.NEEDS_REVIEW
        codes = {i.code for i in issues}
        match = got == expected
        status_ok += int(match)
        print(f"  [{'OK' if match else 'MISS'}] {truth['key']}: expected={expected} got={got} issues={sorted(codes)}")

        reason = truth.get("break_reason")
        if reason:
            break_total += 1
            caught = (
                (reason == "wrong_total" and "MATH_TOTAL" in codes)
                or (reason == "invalid_gstin" and "GSTIN_INVALID" in codes)
                or (reason == "duplicate" and "DUPLICATE" in codes)
            )
            breaks_ok += int(caught)
            if not caught:
                print(f"       !! failed to catch break_reason={reason}")

        seen.append(
            {
                "id": truth["key"],
                "vendor_name": fields.get("vendor_name"),
                "invoice_number": fields.get("invoice_number"),
                "total": fields.get("total"),
                "invoice_date": fields.get("invoice_date"),
            }
        )

    n = len(truths)
    print()
    print(f"status_correct {status_ok}/{n} ({status_ok/n*100:.1f}%)")
    print(f"break_caught   {breaks_ok}/{break_total}")


def field_match(field: str, expected, actual) -> bool:
    if field in NUMERIC_FIELDS:
        try:
            return abs(Decimal(str(expected or 0)) - Decimal(str(actual or 0))) <= NUM_TOLERANCE
        except Exception:
            return False
    if field == "invoice_date":
        return str(expected)[:10] == str(actual)[:10]
    if field == "gstin_or_vat":
        return str(expected or "").replace(" ", "").lower() == str(actual or "").replace(" ", "").lower()
    return " ".join(str(expected or "").lower().split()) == " ".join(str(actual or "").lower().split())


def run_extraction_eval(truths: list[dict]) -> None:
    from app.core.config import get_settings
    from app.core.llm.factory import get_llm_provider
    from app.invoices.extraction import extract_invoice

    settings = get_settings()
    if settings.llm_provider == "gemini" and not settings.gemini_api_key:
        print("Skipping extraction eval — GEMINI_API_KEY not set.")
        return

    provider = get_llm_provider()
    field_scores = {f: [0, 0] for f in COMPARE_FIELDS}
    overall_ok = overall_total = 0
    print("Extraction eval")
    for truth in truths:
        pdf = SAMPLES / truth["filename"]
        if not pdf.exists():
            continue
        try:
            extracted, _ = extract_invoice(provider, pdf.read_bytes(), "application/pdf")
        except Exception as exc:
            print(f"  FAIL {truth['key']}: {exc}")
            for field in COMPARE_FIELDS:
                field_scores[field][1] += 1
                overall_total += 1
            continue
        pred = extracted.model_dump()
        expected = truth["fields"]
        marks = []
        for field in COMPARE_FIELDS:
            field_scores[field][1] += 1
            overall_total += 1
            hit = field_match(field, expected.get(field), pred.get(field))
            if hit:
                field_scores[field][0] += 1
                overall_ok += 1
            marks.append(f"{field}{'✓' if hit else '✗'}")
        print(f"  {truth['key']}: {' '.join(marks)}")

    print()
    print(f"{'Field':<20}{'Correct':>10}{'Total':>10}{'Accuracy':>12}")
    for field, (ok, total) in field_scores.items():
        pct = ok / total * 100 if total else 0
        print(f"{field:<20}{ok:>10}{total:>10}{pct:>11.1f}%")
    pct = overall_ok / overall_total * 100 if overall_total else 0
    print(f"{'OVERALL':<20}{overall_ok:>10}{overall_total:>10}{pct:>11.1f}%")
    print(f"Headline accuracy: {pct:.1f}%")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["validation", "extraction", "all"], default="validation")
    args = parser.parse_args()
    truths = load_truth()
    print(f"Loaded {len(truths)} ground-truth invoices")
    if args.mode in ("validation", "all"):
        run_validation_eval(truths)
    if args.mode in ("extraction", "all"):
        run_extraction_eval(truths)


if __name__ == "__main__":
    main()
