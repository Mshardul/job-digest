"""job_id foreign keys

Revision ID: a7c3e9f15b26
Revises: f6a2b0d4e813
Create Date: 2026-12-29 00:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "a7c3e9f15b26"
down_revision: str | None = "f6a2b0d4e813"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "profile_job_matches",
    "job_evaluations",
    "sent_history",
    "job_status",
    "job_status_history",
    "job_verdicts",
    "fill_attempts",
)


def upgrade() -> None:
    # Rows naming a missing job make this fail; nothing is deleted to fit.
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.create_foreign_key(f"fk_{table}_job_id", "jobs", ["job_id"], ["id"])


def downgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"fk_{table}_job_id", type_="foreignkey")
