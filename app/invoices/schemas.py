from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, Field, field_validator


def _to_decimal(value: Any) -> Decimal:
    if value is None or value == "":
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"))
    text = str(value).replace(",", "").replace("₹", "").replace("$", "").strip()
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid money value: {value}") from exc


class LineItem(BaseModel):
    description: str = ""
    quantity: Decimal = Decimal("1")
    unit_price: Decimal = Decimal("0.00")
    amount: Decimal = Decimal("0.00")

    @field_validator("quantity", "unit_price", "amount", mode="before")
    @classmethod
    def coerce_decimal(cls, value: Any) -> Decimal:
        return _to_decimal(value)

    def model_dump_jsonable(self) -> dict[str, str]:
        return {
            "description": self.description,
            "quantity": str(self.quantity),
            "unit_price": str(self.unit_price),
            "amount": str(self.amount),
        }


class ExtractedInvoice(BaseModel):
    vendor_name: str = ""
    vendor_address: str = ""
    invoice_number: str = ""
    invoice_date: date | None = None
    due_date: date | None = None
    gstin_or_vat: str | None = None
    currency: str = "INR"
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    tax_rate: Decimal | None = None
    total: Decimal = Decimal("0.00")
    notes: str | None = None

    @field_validator("subtotal", "tax_amount", "total", mode="before")
    @classmethod
    def coerce_money(cls, value: Any) -> Decimal:
        return _to_decimal(value)

    @field_validator("tax_rate", mode="before")
    @classmethod
    def coerce_rate(cls, value: Any) -> Decimal | None:
        if value is None or value == "":
            return None
        return _to_decimal(value)

    @field_validator("invoice_date", "due_date", mode="before")
    @classmethod
    def parse_date(cls, value: Any) -> date | None:
        if value is None or value == "":
            return None
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        text = str(value).strip()[:10]
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
            try:
                return datetime.strptime(text if len(text) > 10 else str(value).strip(), fmt).date()
            except ValueError:
                continue
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"Invalid date: {value}") from exc

    @field_validator("currency", mode="before")
    @classmethod
    def upper_currency(cls, value: Any) -> str:
        return (str(value or "INR")).strip().upper()[:3] or "INR"


class ValidationIssue(BaseModel):
    code: str
    message: str
    severity: str = "error"


class ApproveRequest(BaseModel):
    note: str | None = None


class RejectRequest(BaseModel):
    reason: str


class InvoiceOut(BaseModel):
    id: str
    status: str
    filename: str
    mime_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    vendor_name: str | None = None
    vendor_address: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    gstin_or_vat: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    total: Decimal | None = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)
    llm_provider: str | None = None
    llm_model: str | None = None
    prompt_version: str | None = None
    llm_latency_ms: int | None = None
    attempts: int = 0
    error_code: str | None = None
    error_message: str | None = None
    reviewed_by: str | None = None
    review_note: str | None = None
    reviewed_at: datetime | None = None
    exported_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deduplicated: bool = False

    model_config = {"from_attributes": True}


class UploadResponse(BaseModel):
    invoices: list[InvoiceOut]
    count: int


class InvoiceListResponse(BaseModel):
    invoices: list[InvoiceOut]
    count: int
    limit: int
    offset: int


class StatsResponse(BaseModel):
    counts: dict[str, int]
    total: int
    approved_total: dict[str, str] = Field(default_factory=dict)  # currency → Decimal string
