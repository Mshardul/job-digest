"""widen source_job_id for listing URLs

Revision ID: 7c2e1a9b4d10
Revises: 0599129d5d9b
Create Date: 2026-12-20 19:25:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c2e1a9b4d10"
down_revision: str | None = "0599129d5d9b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        batch_op.alter_column(
            "source_job_id",
            existing_type=sa.String(length=128),
            type_=sa.Text(),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch_op:
        batch_op.alter_column(
            "source_job_id",
            existing_type=sa.Text(),
            type_=sa.String(length=128),
            existing_nullable=False,
        )
