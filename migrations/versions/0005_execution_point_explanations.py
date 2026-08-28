"""Persist execution-correction explanations.

Revision ID: 0005_execution_point_notes
Revises: 0004_execution_commitments
Create Date: 2026-08-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_execution_point_notes"
down_revision: str | None = "0004_execution_commitments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "execution_points",
        sa.Column("reason_codes", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "execution_points",
        sa.Column("commitment_deviation_kw", sa.Float(), nullable=False, server_default="0"),
    )
    op.add_column(
        "execution_points",
        sa.Column(
            "terminal_soc_deviation_percent", sa.Float(), nullable=False, server_default="0"
        ),
    )


def downgrade() -> None:
    op.drop_column("execution_points", "terminal_soc_deviation_percent")
    op.drop_column("execution_points", "commitment_deviation_kw")
    op.drop_column("execution_points", "reason_codes")
