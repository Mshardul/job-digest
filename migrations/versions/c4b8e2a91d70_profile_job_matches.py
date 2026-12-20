"""profile job matches

Revision ID: c4b8e2a91d70
Revises: 9f3a2c1b8e70
Create Date: 2026-12-20 22:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4b8e2a91d70"
down_revision: str | None = "9f3a2c1b8e70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "profile_job_matches",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("profile_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=True),
        sa.Column("job_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("user_id", "profile_id", "job_id"),
    )


def downgrade() -> None:
    op.drop_table("profile_job_matches")
