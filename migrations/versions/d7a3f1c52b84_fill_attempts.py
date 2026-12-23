"""fill attempts

Revision ID: d7a3f1c52b84
Revises: c4b8e2a91d70
Create Date: 2026-12-24 02:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7a3f1c52b84"
down_revision: str | None = "c4b8e2a91d70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "fill_attempts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("profile_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(length=32), nullable=False),
        sa.Column("host", sa.Text(), nullable=False),
        sa.Column("live", sa.Boolean(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("humanizer", sa.String(length=32), nullable=True),
        sa.Column("seed", sa.BigInteger(), nullable=True),
        sa.Column("fields_match", sa.Integer(), nullable=False),
        sa.Column("fields_unsure", sa.Integer(), nullable=False),
        sa.Column("fields_no_match", sa.Integer(), nullable=False),
        sa.Column("blockers", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_fill_attempts_job",
        "fill_attempts",
        ["user_id", "profile_id", "job_id"],
    )
    op.create_index("ix_fill_attempts_host", "fill_attempts", ["host"])


def downgrade() -> None:
    op.drop_index("ix_fill_attempts_host", table_name="fill_attempts")
    op.drop_index("ix_fill_attempts_job", table_name="fill_attempts")
    op.drop_table("fill_attempts")
