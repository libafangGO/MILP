"""Persist traceable evidence for each execution point."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_execution_evidence"
down_revision: str | None = "0006_backfill_dr_reference_plans"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "execution_points",
        sa.Column(
            "evidence_source",
            sa.String(length=40),
            nullable=False,
            server_default="LEGACY_UNKNOWN",
        ),
    )
    op.add_column(
        "execution_points",
        sa.Column("evidence_payload", sa.JSON(), nullable=True),
    )
    op.add_column(
        "execution_points",
        sa.Column("execution_mode", sa.String(length=24), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("execution_points", "execution_mode")
    op.drop_column("execution_points", "evidence_payload")
    op.drop_column("execution_points", "evidence_source")
