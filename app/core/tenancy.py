from __future__ import annotations

from typing import Generic, TypeVar

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError

T = TypeVar("T")


class TenantScopedRepository(Generic[T]):
    """Every query is filtered by tenant_id. Cross-tenant → 404."""

    model: type[T]

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def base_query(self):
        return self.db.query(self.model).filter(self.model.tenant_id == self.tenant_id)  # type: ignore[attr-defined]

    def get_or_404(self, entity_id: str) -> T:
        row = self.base_query().filter(self.model.id == entity_id).one_or_none()  # type: ignore[attr-defined]
        if row is None:
            raise NotFoundError("Invoice not found")
        return row
