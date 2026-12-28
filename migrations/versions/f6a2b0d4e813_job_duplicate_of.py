"""job duplicate_of

Revision ID: f6a2b0d4e813
Revises: e5f1a9c3d702
Create Date: 2026-12-29 00:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6a2b0d4e813"
down_revision: str | None = "e5f1a9c3d702"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Batch mode, because SQLite cannot add a constraint in place.
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("duplicate_of", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_jobs_duplicate_of", "jobs", ["duplicate_of"], ["id"]
        )
        batch.create_index("ix_jobs_duplicate_of", ["duplicate_of"])


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch:
        batch.drop_index("ix_jobs_duplicate_of")
        batch.drop_constraint("fk_jobs_duplicate_of", type_="foreignkey")
        batch.drop_column("duplicate_of")
