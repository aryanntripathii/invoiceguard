from __future__ import annotations

import csv
import io
from typing import Iterable

from app.core.csv_safe import escape_csv_cell
from app.invoices.models import Invoice

CSV_COLUMNS = [
    "Invoice Number",
    "Invoice Date",
    "Vendor Name",
    "GSTIN/VAT",
    "Currency",
    "Subtotal",
    "Tax Amount",
    "Total",
    "Status",
    "Issues",
    "Source File",
    "InvoiceGuard ID",
]


def invoices_to_csv(invoices: Iterable[Invoice]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for inv in invoices:
        issues = inv.issues or []
        issue_text = " | ".join(f"{i.get('code')}: {i.get('message')}" for i in issues)
        writer.writerow(
            {
                "Invoice Number": escape_csv_cell(inv.invoice_number),
                "Invoice Date": escape_csv_cell(inv.invoice_date),
                "Vendor Name": escape_csv_cell(inv.vendor_name),
                "GSTIN/VAT": escape_csv_cell(inv.gstin_or_vat),
                "Currency": escape_csv_cell(inv.currency),
                "Subtotal": escape_csv_cell(inv.subtotal),
                "Tax Amount": escape_csv_cell(inv.tax_amount),
                "Total": escape_csv_cell(inv.total),
                "Status": escape_csv_cell(inv.status),
                "Issues": escape_csv_cell(issue_text),
                "Source File": escape_csv_cell(inv.filename),
                "InvoiceGuard ID": escape_csv_cell(inv.id),
            }
        )
    return buffer.getvalue()
