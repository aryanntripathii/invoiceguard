from __future__ import annotations

import hashlib
import json
import time
from decimal import Decimal
from pathlib import Path

from app.core.llm.base import LLMResponse
from app.core.validation_helpers import generate_valid_gstin

# repo root: app/core/llm/fake.py → parents[3]
_REPO_ROOT = Path(__file__).resolve().parents[3]
_GROUND_TRUTH_DIR = _REPO_ROOT / "eval" / "ground_truth"
_SAMPLES_DIR = _REPO_ROOT / "eval" / "samples"


def load_ground_truth_fixtures(
    truth_dir: Path | None = None,
    samples_dir: Path | None = None,
) -> dict[str, dict]:
    """Map sha256(sample PDF) → ground-truth extraction fields."""
    truth_dir = truth_dir or _GROUND_TRUTH_DIR
    samples_dir = samples_dir or _SAMPLES_DIR
    fixtures: dict[str, dict] = {}
    if not truth_dir.exists():
        return fixtures
    for truth_path in sorted(truth_dir.glob("*.json")):
        truth = json.loads(truth_path.read_text(encoding="utf-8"))
        filename = truth.get("filename")
        fields = truth.get("fields")
        if not filename or not isinstance(fields, dict):
            continue
        pdf_path = samples_dir / filename
        if not pdf_path.exists():
            continue
        digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        fixtures[digest] = fields
    return fixtures


class FakeLLMProvider:
    """Deterministic provider for tests and offline demo.

    On init, loads eval ground truth keyed by sample PDF SHA-256.
    Unknown files fall back to a stable generic fake invoice.
    """

    name = "fake"

    def __init__(self, fixtures: dict[str, dict] | None = None):
        loaded = load_ground_truth_fixtures()
        if fixtures:
            loaded.update(fixtures)
        self.fixtures = loaded

    def extract(self, data: bytes, mime_type: str, prompt: str) -> LLMResponse:
        started = time.perf_counter()
        digest = hashlib.sha256(data).hexdigest()
        if digest in self.fixtures:
            payload = self.fixtures[digest]
        else:
            gstin = generate_valid_gstin()
            total = Decimal("1180.00")
            payload = {
                "vendor_name": f"Fake Vendor {digest[:6].upper()}",
                "vendor_address": "1 Demo Street",
                "invoice_number": f"FAKE-{digest[:8].upper()}",
                "invoice_date": "2024-11-12",
                "due_date": None,
                "gstin_or_vat": gstin,
                "currency": "INR",
                "line_items": [
                    {
                        "description": "Demo line",
                        "quantity": "1",
                        "unit_price": "1000.00",
                        "amount": "1000.00",
                    }
                ],
                "subtotal": "1000.00",
                "tax_amount": "180.00",
                "tax_rate": "18",
                "total": str(total),
                "notes": None,
            }
        latency_ms = int((time.perf_counter() - started) * 1000) or 1
        return LLMResponse(
            text=json.dumps(payload, default=str),
            model="fake-1.0",
            latency_ms=latency_ms,
            input_tokens=10,
            output_tokens=20,
            provider=self.name,
        )
