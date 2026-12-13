"""Unit/integration: alembic creates missing SQLite parent directories."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.sqlite_util import ensure_sqlite_parent_dir

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def test_ensure_sqlite_parent_dir_creates_nested_path(tmp_path):
    nested = tmp_path / "a" / "b" / "c"
    assert not nested.exists()
    url = f"sqlite:///{nested / 'invoiceguard.db'}"
    path = ensure_sqlite_parent_dir(url)
    assert path is not None
    assert path.parent.exists()
    assert path.parent == nested


def test_alembic_upgrade_head_creates_missing_directory(tmp_path, monkeypatch):
    db_dir = tmp_path / "does" / "not" / "exist" / "yet"
    db_file = db_dir / "migrate.db"
    assert not db_dir.exists()

    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    env["DATABASE_URL"] = f"sqlite:///{db_file}"
    env["LLM_PROVIDER"] = "fake"
    env["APP_ENV"] = "development"
    env["CRON_SECRET"] = ""

    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert db_dir.exists()
    assert db_file.exists()
