"""postgres audit append-only + note RLS lives in supabase/rls.sql

Revision ID: 002
Revises: 001
Create Date: 2026-03-11
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        create or replace function public.reject_audit_mutation()
        returns trigger
        language plpgsql
        as $$
        begin
          raise exception 'audit_events is append-only';
        end;
        $$;
        """
    )
    op.execute("drop trigger if exists audit_events_no_update on public.audit_events")
    op.execute("drop trigger if exists audit_events_no_delete on public.audit_events")
    op.execute(
        """
        create trigger audit_events_no_update
          before update on public.audit_events
          for each row execute function public.reject_audit_mutation()
        """
    )
    op.execute(
        """
        create trigger audit_events_no_delete
          before delete on public.audit_events
          for each row execute function public.reject_audit_mutation()
        """
    )
    # Enable RLS (policies applied in supabase/rls.sql for deny-by-default)
    for table in ("tenants", "api_keys", "invoices", "audit_events"):
        op.execute(f"alter table public.{table} enable row level security")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("drop trigger if exists audit_events_no_update on public.audit_events")
    op.execute("drop trigger if exists audit_events_no_delete on public.audit_events")
    op.execute("drop function if exists public.reject_audit_mutation()")
    for table in ("tenants", "api_keys", "invoices", "audit_events"):
        op.execute(f"alter table public.{table} disable row level security")
