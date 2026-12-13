"""Helpers for SQLite URL handling shared by db.py and alembic/env.py."""

from __future__ import annotations

from pathlib import Path


def sqlite_path_from_url(database_url: str) -> Path | None:
    """Return the filesystem path for a SQLite URL, or None if not SQLite."""
    if not database_url.startswith("sqlite"):
        return None
    # sqlite:///./data/x.db  or  sqlite:////tmp/x.db  or  sqlite:///:memory:
    rest = database_url.split("sqlite:///", 1)[-1]
    if rest == ":memory:" or rest.startswith("file::memory:"):
        return None
    return Path(rest)


def ensure_sqlite_parent_dir(database_url: str) -> Path | None:
    """Create the parent directory of a SQLite DB file before connecting."""
    path = sqlite_path_from_url(database_url)
    if path is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
