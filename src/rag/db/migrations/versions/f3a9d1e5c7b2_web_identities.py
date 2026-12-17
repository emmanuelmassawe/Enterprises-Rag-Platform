"""Add web identity columns (role, api_key, api_key_id) to users.

Revision ID: f3a9d1e5c7b2
Revises: e86a1d7c4b29
Create Date: 2026-12-17
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f3a9d1e5c7b2"
down_revision: str | None = "e86a1d7c4b29"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("role", sa.String(length=16), nullable=True))
    op.add_column("users", sa.Column("api_key", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("api_key_id", sa.UUID(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "api_key_id")
    op.drop_column("users", "api_key")
    op.drop_column("users", "role")
