#!/usr/bin/env python3
"""Seed a local demo tenant from ground-truth JSON using FakeLLM (no Gemini)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.core.db import get_session_factory, init_db
from app.core.jobs import reset_job_runner
from app.core.llm.factory import set_llm_provider
from app.core.llm.fake import FakeLLMProvider
from app.core.security import generate_api_key, hash_api_key, key_prefix
from app.core.storage import get_storage, reset_storage
from app.invoices.service import ingest_files
from app.tenants.models import ApiKey, Tenant

SAMPLES = ROOT / "eval" / "samples"
TRUTH = ROOT / "eval" / "ground_truth"


def main() -> None:
    # Force offline-friendly settings for this script
    import os

    os.environ["LLM_PROVIDER"] = "fake"
    os.environ["JOBS_MODE"] = "inline"
    get_settings.cache_clear()
    reset_job_runner()
    reset_storage()

    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        db_path = Path(settings.database_url.replace("sqlite:///", ""))
        if db_path.exists():
            db_path.unlink()

    init_db()
    session = get_session_factory()()

    fixtures: dict[str, dict] = {}
    files: list[tuple[str, bytes]] = []
    for truth_path in sorted(TRUTH.glob("*.json")):
        truth = json.loads(truth_path.read_text(encoding="utf-8"))
        pdf_path = SAMPLES / truth["filename"]
        if not pdf_path.exists():
            print(f"skip missing {pdf_path.name}")
            continue
        content = pdf_path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        fixtures[digest] = truth["fields"]
        files.append((truth["filename"], content))

    set_llm_provider(FakeLLMProvider(fixtures=fixtures))

    tenant = Tenant(
        name="Local Demo",
        is_demo=True,
        auto_approve_clean=False,
        max_invoices=100,
    )
    session.add(tenant)
    session.flush()
    plaintext = generate_api_key(demo=True)
    session.add(
        ApiKey(
            tenant_id=tenant.id,
            name="Demo User",
            prefix=key_prefix(plaintext),
            key_hash=hash_api_key(plaintext),
        )
    )
    session.commit()

    from app.core.security import Principal

    principal = Principal(
        tenant_id=tenant.id,
        key_id="seed",
        actor="api_key:Demo User",
        is_demo=True,
    )

    # Inline jobs process immediately; order matters for duplicate detection
    for filename, content in files:
        outs = ingest_files(session, principal, [(filename, content)])
        status = outs[0].status if outs else "?"
        print(f"{status:14} {filename}")
        session = get_session_factory()()

    print()
    print(f"tenant_id={tenant.id}")
    print(f"api_key={plaintext}")
    print("Open http://127.0.0.1:8000 and paste the API key (or use Try sandbox).")
    session.close()


if __name__ == "__main__":
    main()
