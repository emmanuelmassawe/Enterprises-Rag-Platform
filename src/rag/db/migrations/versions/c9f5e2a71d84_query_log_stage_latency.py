"""Record per-stage latency (retrieval, generation) on query logs.

Revision ID: c9f5e2a71d84
Revises: a1c7d9e4b2f6
Create Date: 2026-12-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c9f5e2a71d84"
down_revision: str | None = "a1c7d9e4b2f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("query_logs", sa.Column("retrieval_ms", sa.Integer(), nullable=True))
    op.add_column("query_logs", sa.Column("generation_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("query_logs", "generation_ms")
    op.drop_column("query_logs", "retrieval_ms")
