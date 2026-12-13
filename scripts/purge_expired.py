#!/usr/bin/env python3
"""Purge expired demo tenants and files past retention.

Schedule daily, e.g. Render Cron Job:
  python scripts/purge_expired.py
or POST /internal/cron/purge with header X-Cron-Secret.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.db import get_session_factory, init_db
from app.core.retention import purge_expired


def main() -> None:
    init_db()
    session = get_session_factory()()
    try:
        result = purge_expired(session)
        print(json.dumps(result.as_dict()))
    finally:
        session.close()


if __name__ == "__main__":
    main()
