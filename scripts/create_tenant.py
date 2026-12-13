#!/usr/bin/env python3
"""Create a tenant and print a one-time API key."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.db import get_session_factory, init_db
from app.core.security import generate_api_key, hash_api_key, key_prefix
from app.tenants.models import ApiKey, Tenant


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--key-name", default="Owner")
    parser.add_argument("--auto-approve", action="store_true")
    parser.add_argument("--max-invoices", type=int, default=None)
    args = parser.parse_args()

    init_db()
    session = get_session_factory()()
    try:
        tenant = Tenant(
            name=args.name,
            is_demo=False,
            auto_approve_clean=args.auto_approve,
            max_invoices=args.max_invoices,
        )
        session.add(tenant)
        session.flush()
        plaintext = generate_api_key(demo=False)
        session.add(
            ApiKey(
                tenant_id=tenant.id,
                name=args.key_name,
                prefix=key_prefix(plaintext),
                key_hash=hash_api_key(plaintext),
            )
        )
        session.commit()
        print(f"tenant_id={tenant.id}")
        print(f"api_key={plaintext}")
        print("Store the API key now — it will not be shown again.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
