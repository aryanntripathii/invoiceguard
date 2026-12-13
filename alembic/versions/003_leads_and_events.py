"""leads + product analytics events

Revision ID: 003
Revises: 002
Create Date: 2026-12-12
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PLATFORM_TENANT_ID = "00000000-0000-4000-8000-000000000001"


def upgrade() -> None:
    op.create_table(
        "leads",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("email_normalized", sa.String(320), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("company", sa.Text(), nullable=True),
        sa.Column("role", sa.String(64), nullable=True),
        sa.Column("use_case", sa.Text(), nullable=True),
        sa.Column("source_product", sa.String(64), nullable=False),
        sa.Column("source_page", sa.String(64), nullable=True),
        sa.Column("consent", sa.Boolean(), nullable=False),
        sa.Column("consent_text_version", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip_hash", sa.String(64), nullable=True),
        sa.Column("user_agent_hash", sa.String(64), nullable=True),
        sa.UniqueConstraint("email_normalized", "source_product", name="uq_leads_email_product"),
    )
    op.create_index("ix_leads_email_normalized", "leads", ["email_normalized"])
    op.create_index("ix_leads_created_at", "leads", ["created_at"])

    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=True),
        sa.Column("session_hash", sa.String(64), nullable=True),
        sa.Column("props", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_events_name", "events", ["name"])
    op.create_index("ix_events_tenant_id", "events", ["tenant_id"])
    op.create_index("ix_events_created_at", "events", ["created_at"])

    # Platform tenant for non-tenant audit rows (lead.created)
    op.execute(
        sa.text(
            "INSERT INTO tenants (id, name, is_demo, auto_approve_clean, retention_days, max_invoices, expires_at, created_at) "
            "VALUES (:id, :name, :is_demo, :auto_approve_clean, 3650, NULL, NULL, CURRENT_TIMESTAMP)"
        ).bindparams(
            sa.bindparam("is_demo", False, type_=sa.Boolean()),
            sa.bindparam("auto_approve_clean", False, type_=sa.Boolean()),
            id=PLATFORM_TENANT_ID,
            name="InvoiceGuard Platform",
        )
    )


def downgrade() -> None:
    op.drop_table("events")
    op.drop_table("leads")
    op.execute(sa.text("DELETE FROM tenants WHERE id = :id").bindparams(id=PLATFORM_TENANT_ID))
