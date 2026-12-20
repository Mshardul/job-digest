"""widen source-provided job strings

Revision ID: 9f3a2c1b8e70
Revises: 7c2e1a9b4d10
Create Date: 2026-12-20 19:40:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9f3a2c1b8e70"
down_revision: str | None = "7c2e1a9b4d10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, sa.String], ...] = (
    ("employment_type", sa.String(length=32)),
    ("seniority", sa.String(length=32)),
    ("currency", sa.String(length=8)),
    ("pay_period", sa.String(length=16)),
)


def upgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        for name, existing in _COLUMNS:
            batch_op.alter_column(
                name,
                existing_type=existing,
                type_=sa.Text(),
                existing_nullable=True,
            )


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        for name, existing in _COLUMNS:
            batch_op.alter_column(
                name,
                existing_type=sa.Text(),
                type_=existing,
                existing_nullable=True,
            )
