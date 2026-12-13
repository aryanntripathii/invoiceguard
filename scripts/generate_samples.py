#!/usr/bin/env python3
"""Generate 15 sample invoice PDFs + ground-truth JSON for eval.

10 custom InvoiceGuard-format invoices (3 deliberately broken) +
5 public-style templates with fake data.
Never uses real client invoices.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app.core.validation_helpers import generate_valid_gstin

SAMPLES = ROOT / "eval" / "samples"
TRUTH = ROOT / "eval" / "ground_truth"


def draw_header(c: canvas.Canvas, vendor: str, address: str, gstin: str) -> None:
    c.setFont("Helvetica-Bold", 16)
    c.drawString(25 * mm, 270 * mm, vendor)
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#444444"))
    c.drawString(25 * mm, 263 * mm, address)
    c.drawString(25 * mm, 258 * mm, f"GSTIN: {gstin}")
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 18)
    c.drawRightString(185 * mm, 270 * mm, "TAX INVOICE")


def draw_meta(c: canvas.Canvas, number: str, inv_date: str, bill_to: str) -> None:
    c.setFont("Helvetica", 10)
    c.drawString(25 * mm, 245 * mm, f"Invoice No: {number}")
    c.drawString(25 * mm, 239 * mm, f"Invoice Date: {inv_date}")
    c.drawString(25 * mm, 228 * mm, "Bill To:")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(25 * mm, 222 * mm, bill_to)


def draw_lines(c: canvas.Canvas, lines: list[dict], y_start: float = 205) -> float:
    y = y_start * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(25 * mm, y, "Description")
    c.drawRightString(120 * mm, y, "Qty")
    c.drawRightString(150 * mm, y, "Rate")
    c.drawRightString(185 * mm, y, "Amount")
    c.line(25 * mm, y - 2 * mm, 185 * mm, y - 2 * mm)
    y -= 8 * mm
    c.setFont("Helvetica", 9)
    for item in lines:
        c.drawString(25 * mm, y, item["description"][:48])
        c.drawRightString(120 * mm, y, f'{item["quantity"]:g}')
        c.drawRightString(150 * mm, y, f'{item["unit_price"]:.2f}')
        c.drawRightString(185 * mm, y, f'{item["amount"]:.2f}')
        y -= 6 * mm
    return y


def draw_totals(
    c: canvas.Canvas,
    y: float,
    subtotal: float,
    tax: float,
    total: float,
    tax_label: str = "GST 18%",
) -> None:
    c.line(120 * mm, y + 3 * mm, 185 * mm, y + 3 * mm)
    c.setFont("Helvetica", 10)
    c.drawRightString(150 * mm, y - 2 * mm, "Subtotal")
    c.drawRightString(185 * mm, y - 2 * mm, f"{subtotal:.2f}")
    c.drawRightString(150 * mm, y - 9 * mm, tax_label)
    c.drawRightString(185 * mm, y - 9 * mm, f"{tax:.2f}")
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(150 * mm, y - 18 * mm, "Total")
    c.drawRightString(185 * mm, y - 18 * mm, f"{total:.2f}")


def write_pdf(path: Path, data: dict, style: str = "standard") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)

    if style == "public_us":
        c.setFont("Helvetica-Bold", 20)
        c.drawString(25 * mm, 270 * mm, data["vendor_name"])
        c.setFont("Helvetica", 9)
        c.drawString(25 * mm, 262 * mm, data.get("vendor_address", ""))
        c.setFont("Helvetica-Bold", 14)
        c.drawRightString(185 * mm, 270 * mm, "INVOICE")
        c.setFont("Helvetica", 10)
        c.drawString(25 * mm, 245 * mm, f"Invoice #: {data['invoice_number']}")
        c.drawString(25 * mm, 239 * mm, f"Date: {data['invoice_date']}")
        if data.get("gstin_or_vat"):
            c.drawString(25 * mm, 233 * mm, f"VAT/EIN: {data['gstin_or_vat']}")
        c.drawString(25 * mm, 222 * mm, f"Bill To: {data.get('bill_to', 'Acme Buyer LLC')}")
        y = draw_lines(c, data["line_items"], y_start=200)
        draw_totals(
            c,
            y,
            data["subtotal"],
            data["tax_amount"],
            data["total"],
            tax_label=f"Tax {data.get('tax_rate', 0)}%",
        )
        c.setFont("Helvetica-Oblique", 8)
        c.drawString(25 * mm, 20 * mm, "Sample public-style invoice for InvoiceGuard eval — fake data only.")
    else:
        draw_header(
            c,
            data["vendor_name"],
            data.get("vendor_address", ""),
            data.get("gstin_or_vat") or "N/A",
        )
        draw_meta(
            c,
            data["invoice_number"],
            data["invoice_date"],
            data.get("bill_to", "InvoiceGuard Demo Client Pvt Ltd"),
        )
        y = draw_lines(c, data["line_items"])
        draw_totals(c, y, data["subtotal"], data["tax_amount"], data["total"])
        if data.get("notes"):
            c.setFont("Helvetica-Oblique", 8)
            c.drawString(25 * mm, 40 * mm, data["notes"])
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.grey)
        c.drawString(25 * mm, 15 * mm, "Synthetic sample — not a real tax invoice.")

    c.save()


def make_line(description: str, qty: float, rate: float) -> dict:
    return {
        "description": description,
        "quantity": qty,
        "unit_price": rate,
        "amount": round(qty * rate, 2),
    }


def build_invoice(
    *,
    key: str,
    vendor: str,
    number: str,
    inv_date: str,
    gstin: str | None,
    lines: list[dict],
    tax_rate: float = 18.0,
    currency: str = "INR",
    address: str = "",
    bill_to: str = "InvoiceGuard Demo Client Pvt Ltd",
    style: str = "standard",
    subtotal: float | None = None,
    tax_amount: float | None = None,
    total: float | None = None,
    notes: str | None = None,
    expected_status: str = "Approved",
    break_reason: str | None = None,
) -> dict:
    computed_sub = round(sum(i["amount"] for i in lines), 2)
    sub = computed_sub if subtotal is None else subtotal
    tax = round(sub * tax_rate / 100, 2) if tax_amount is None else tax_amount
    tot = round(sub + tax, 2) if total is None else total
    return {
        "key": key,
        "filename": f"{key}.pdf",
        "style": style,
        "expected_status": expected_status,
        "break_reason": break_reason,
        "extraction": {
            "vendor_name": vendor,
            "vendor_address": address,
            "invoice_number": number,
            "invoice_date": inv_date,
            "due_date": None,
            "gstin_or_vat": gstin,
            "currency": currency,
            "line_items": lines,
            "subtotal": sub,
            "tax_amount": tax,
            "tax_rate": tax_rate,
            "total": tot,
            "notes": notes,
            "bill_to": bill_to,
        },
    }


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    TRUTH.mkdir(parents=True, exist_ok=True)

    g1 = generate_valid_gstin("29", "AABCU9603R", "1")
    g2 = generate_valid_gstin("27", "AAACW1234F", "1")
    g3 = generate_valid_gstin("07", "AAGCM4521N", "1")
    g4 = generate_valid_gstin("33", "AABCT1332L", "1")
    g5 = generate_valid_gstin("19", "AADCS0472N", "1")
    g6 = generate_valid_gstin("24", "AAECP9087Q", "1")
    g7 = generate_valid_gstin("36", "AABCR5521P", "1")
    g8 = generate_valid_gstin("09", "AABCN4412K", "1")
    invalid_gstin = "29AABCU9603R1Z0"  # wrong checksum (last digit)

    invoices = [
        build_invoice(
            key="01_cloudstack_ok",
            vendor="CloudStack Solutions Pvt Ltd",
            address="12 MG Road, Bengaluru, KA 560001",
            number="CS-2024-1001",
            inv_date="2024-11-12",
            gstin=g1,
            lines=[
                make_line("Managed cloud hosting — Nov 2024", 1, 45000),
                make_line("SSL certificates (pack of 5)", 5, 1200),
            ],
        ),
        build_invoice(
            key="02_officeworks_ok",
            vendor="OfficeWorks India",
            address="88 Linking Road, Mumbai, MH 400050",
            number="OW-77821",
            inv_date="2024-10-03",
            gstin=g2,
            lines=[
                make_line("Ergonomic chairs", 4, 8500),
                make_line("Standing desks", 2, 14500),
            ],
        ),
        build_invoice(
            key="03_printlab_ok",
            vendor="PrintLab Delhi",
            address="Okhla Phase II, New Delhi 110020",
            number="PL-5520",
            inv_date="2024-09-18",
            gstin=g3,
            lines=[make_line("Business card print run", 1000, 2.5), make_line("Letterheads", 500, 4)],
        ),
        build_invoice(
            key="04_chennai_logistics_ok",
            vendor="Chennai Freight Co",
            address="Guindy Industrial Estate, Chennai",
            number="CFC-441",
            inv_date="2024-12-01",
            gstin=g4,
            lines=[make_line("Interstate freight — Nov", 1, 22000)],
        ),
        build_invoice(
            key="05_kolkata_tea_ok",
            vendor="Hooghly Tea Traders",
            address="Burrabazar, Kolkata, WB",
            number="HTT-908",
            inv_date="2024-08-22",
            gstin=g5,
            lines=[
                make_line("Assam CTC — 50kg bags", 20, 650),
                make_line("Packaging materials", 1, 1800),
            ],
        ),
        build_invoice(
            key="06_ahmedabad_textiles_ok",
            vendor="Sabarmati Textiles",
            address="Naroda GIDC, Ahmedabad",
            number="ST-1204",
            inv_date="2024-07-15",
            gstin=g6,
            lines=[make_line("Cotton fabric rolls", 12, 3200)],
        ),
        build_invoice(
            key="07_hyderabad_saas_ok",
            vendor="Deccan SaaS Labs",
            address="HITEC City, Hyderabad",
            number="DSL-2024-88",
            inv_date="2024-11-28",
            gstin=g7,
            lines=[
                make_line("CRM seats (annual)", 10, 4800),
                make_line("Onboarding workshop", 1, 15000),
            ],
        ),
        # Deliberately broken: wrong total
        build_invoice(
            key="08_wrong_total",
            vendor="MathFail Supplies",
            address="Sector 62, Noida, UP",
            number="MF-333",
            inv_date="2024-10-10",
            gstin=g8,
            lines=[make_line("Toner cartridges", 6, 2200)],
            total=99999.0,  # should be subtotal+tax
            expected_status="Needs review",
            break_reason="wrong_total",
            notes="DEMO: total intentionally wrong",
        ),
        # Deliberately broken: invalid GSTIN
        build_invoice(
            key="09_invalid_gstin",
            vendor="Checksum Fail Traders",
            address="Whitefield, Bengaluru",
            number="CFT-19",
            inv_date="2024-09-05",
            gstin=invalid_gstin,
            lines=[make_line("Consulting hours", 20, 2500)],
            expected_status="Needs review",
            break_reason="invalid_gstin",
            notes="DEMO: GSTIN checksum invalid",
        ),
        # Deliberately broken: duplicate of invoice 01
        build_invoice(
            key="10_duplicate_of_01",
            vendor="CloudStack Solutions Pvt Ltd",
            address="12 MG Road, Bengaluru, KA 560001",
            number="CS-2024-1001",
            inv_date="2024-11-12",
            gstin=g1,
            lines=[
                make_line("Managed cloud hosting — Nov 2024", 1, 45000),
                make_line("SSL certificates (pack of 5)", 5, 1200),
            ],
            expected_status="Needs review",
            break_reason="duplicate",
            notes="DEMO: duplicate of 01_cloudstack_ok",
        ),
        # 5 public-style samples (fake data, Western/VAT layouts)
        build_invoice(
            key="11_public_acme_us",
            vendor="Acme Office Depot",
            address="500 Market St, San Francisco, CA",
            number="AOD-10045",
            inv_date="2024-06-14",
            gstin="US-94-1234567",
            currency="USD",
            tax_rate=8.5,
            style="public_us",
            bill_to="Northwind Traders",
            lines=[
                make_line("Laptop docking stations", 3, 189.99),
                make_line("USB-C hubs", 8, 49.5),
            ],
        ),
        build_invoice(
            key="12_public_berlin_vat",
            vendor="Berlin Büro GmbH",
            address="Friedrichstraße 12, Berlin",
            number="BB-7781",
            inv_date="2024-05-20",
            gstin="DE123456789",
            currency="EUR",
            tax_rate=19.0,
            style="public_us",
            bill_to="InvoiceGuard EU Demo",
            lines=[make_line("Standing desk frame", 2, 320), make_line("Cable trays", 4, 45)],
        ),
        build_invoice(
            key="13_public_london_vat",
            vendor="Thames Print Co Ltd",
            address="14 Shoreditch High St, London",
            number="TPC-2201",
            inv_date="2024-04-08",
            gstin="GB123456789",
            currency="GBP",
            tax_rate=20.0,
            style="public_us",
            bill_to="InvoiceGuard UK Demo",
            lines=[make_line("Brochure print (A5)", 2000, 0.35)],
        ),
        build_invoice(
            key="14_public_sydney",
            vendor="Harbour IT Services",
            address="Level 4, 1 Circular Quay, Sydney",
            number="HIT-554",
            inv_date="2024-03-30",
            gstin="ABN 51 824 753 556",
            currency="AUD",
            tax_rate=10.0,
            style="public_us",
            bill_to="InvoiceGuard AU Demo",
            lines=[
                make_line("Managed firewall — Q1", 1, 2400),
                make_line("Helpdesk retainer", 1, 1800),
            ],
        ),
        build_invoice(
            key="15_public_singapore",
            vendor="Lion City Supplies Pte Ltd",
            address="10 Anson Road, Singapore",
            number="LCS-8890",
            inv_date="2024-02-19",
            gstin="M2-1234567-A",
            currency="SGD",
            tax_rate=9.0,
            style="public_us",
            bill_to="InvoiceGuard SG Demo",
            lines=[make_line("Workstation monitors", 6, 280), make_line("HDMI cables", 12, 15)],
        ),
    ]

    manifest = []
    for inv in invoices:
        pdf_path = SAMPLES / inv["filename"]
        write_pdf(pdf_path, inv["extraction"], style=inv["style"])
        truth_path = TRUTH / f"{inv['key']}.json"
        truth_payload = {
            "key": inv["key"],
            "filename": inv["filename"],
            "expected_status": inv["expected_status"],
            "break_reason": inv["break_reason"],
            "fields": {
                k: v
                for k, v in inv["extraction"].items()
                if k != "bill_to"
            },
        }
        truth_path.write_text(json.dumps(truth_payload, indent=2), encoding="utf-8")
        manifest.append(
            {
                "key": inv["key"],
                "filename": inv["filename"],
                "expected_status": inv["expected_status"],
                "break_reason": inv["break_reason"],
            }
        )
        print(f"Wrote {pdf_path.name}")

    (SAMPLES / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nGenerated {len(invoices)} invoices → {SAMPLES}")
    print(f"Ground truth → {TRUTH}")


if __name__ == "__main__":
    main()
