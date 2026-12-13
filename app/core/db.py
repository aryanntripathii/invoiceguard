from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, event, types
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Money(types.TypeDecorator):
    """Store money as NUMERIC(14,2); expose as Decimal in Python."""

    impl = types.Numeric(14, 2)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> Decimal | None:
        if value is None:
            return None
        return Decimal(str(value)).quantize(Decimal("0.01"))

    def process_result_value(self, value: Any, dialect) -> Decimal | None:
        if value is None:
            return None
        return Decimal(str(value)).quantize(Decimal("0.01"))


class Base(DeclarativeBase):
    pass


_engine = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine():
    global _engine, _SessionLocal
    if _engine is not None:
        return _engine

    settings = get_settings()
    connect_args = {}
    if settings.database_url.startswith("sqlite"):
        from app.core.sqlite_util import ensure_sqlite_parent_dir

        connect_args["check_same_thread"] = False
        ensure_sqlite_parent_dir(settings.database_url)

    _engine = create_engine(settings.database_url, connect_args=connect_args, future=True)

    if settings.database_url.startswith("sqlite"):

        @event.listens_for(_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):  # noqa: ANN001
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, future=True)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Ensure schema exists. Prefer `alembic upgrade head` in production.

    Dev convenience: create_all if the DB has no tables yet. If Alembic already
    managed the schema, this is a no-op.
    """
    engine = get_engine()
    from app.core import analytics as _analytics  # noqa: F401
    from app.core import audit as _audit  # noqa: F401
    from app.core import leads as _leads  # noqa: F401
    from app.invoices import models as _inv  # noqa: F401
    from app.tenants import models as _ten  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # Platform tenant for lead.created audit rows (also seeded in alembic 003)
    from datetime import datetime, timezone

    from app.core.leads import PLATFORM_TENANT_ID
    from app.tenants.models import Tenant

    session = get_session_factory()()
    try:
        if session.get(Tenant, PLATFORM_TENANT_ID) is None:
            session.add(
                Tenant(
                    id=PLATFORM_TENANT_ID,
                    name="InvoiceGuard Platform",
                    is_demo=False,
                    auto_approve_clean=False,
                    retention_days=3650,
                    max_invoices=None,
                    created_at=datetime.now(timezone.utc),
                )
            )
            session.commit()
    finally:
        session.close()
