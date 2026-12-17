"""Record query outcome, model, and fallback use on query logs.

Revision ID: a1c7d9e4b2f6
Revises: f3a9d1e5c7b2
Create Date: 2026-12-17
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a1c7d9e4b2f6"
down_revision: str | None = "f3a9d1e5c7b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("query_logs", sa.Column("outcome", sa.String(length=16), nullable=True))
    op.add_column("query_logs", sa.Column("model", sa.String(length=128), nullable=True))
    op.add_column(
        "query_logs",
        sa.Column(
            "fallback_used",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("query_logs", "fallback_used")
    op.drop_column("query_logs", "model")
    op.drop_column("query_logs", "outcome")
