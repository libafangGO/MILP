"""加宽 telemetry.source：CityLearn 数据集来源标识超过 32 字符

Revision ID: 0002_widen_telemetry_source
Revises: 0001_initial
Create Date: 2026-08-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_widen_telemetry_source"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "telemetry",
        "source",
        existing_type=sa.String(32),
        type_=sa.String(128),
        existing_nullable=False,
        existing_server_default="SIMULATOR",
    )


def downgrade() -> None:
    op.alter_column(
        "telemetry",
        "source",
        existing_type=sa.String(128),
        type_=sa.String(32),
        existing_nullable=False,
        existing_server_default="SIMULATOR",
    )
