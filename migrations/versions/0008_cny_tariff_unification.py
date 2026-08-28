"""Create a CNY tariff version without overwriting the legacy EUR tariff."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_cny_tariff_unification"
down_revision: str | None = "0007_execution_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY_TARIFF_ID = "tariff_eu_de_lu_demo_2026"
CNY_TARIFF_ID = "tariff_eu_de_lu_demo_2026_cny_v2"
EFFECTIVE_FROM = "2026-01-01"
EUR_TO_CNY_RATE = 7.80


def upgrade() -> None:
    connection = op.get_bind()
    existing = connection.execute(
        sa.text("SELECT 1 FROM tariff_plans WHERE id = :tariff_id"),
        {"tariff_id": CNY_TARIFF_ID},
    ).first()
    if existing is not None:
        return

    legacy = connection.execute(
        sa.text("SELECT 1 FROM tariff_plans WHERE id = :tariff_id"),
        {"tariff_id": LEGACY_TARIFF_ID},
    ).first()
    if legacy is None:
        return

    connection.execute(
        sa.text(
            """
            INSERT INTO tariff_plans (
                id, park_id, name, export_price_yuan_per_kwh, is_demo,
                effective_from, effective_to, source
            )
            SELECT
                :cny_tariff_id, park_id, 'DE-LU 演示日前电价（元/kWh）',
                export_price_yuan_per_kwh * :exchange_rate, is_demo,
                :effective_from, NULL, source
            FROM tariff_plans
            WHERE id = :legacy_tariff_id
            """
        ),
        {
            "cny_tariff_id": CNY_TARIFF_ID,
            "legacy_tariff_id": LEGACY_TARIFF_ID,
            "exchange_rate": EUR_TO_CNY_RATE,
            "effective_from": EFFECTIVE_FROM,
        },
    )
    connection.execute(
        sa.text(
            """
            INSERT INTO tariff_periods (
                plan_id, label, start_time, end_time, price_yuan_per_kwh, season
            )
            SELECT
                :cny_tariff_id, label, start_time, end_time,
                price_yuan_per_kwh * :exchange_rate, season
            FROM tariff_periods
            WHERE plan_id = :legacy_tariff_id
            """
        ),
        {
            "cny_tariff_id": CNY_TARIFF_ID,
            "legacy_tariff_id": LEGACY_TARIFF_ID,
            "exchange_rate": EUR_TO_CNY_RATE,
        },
    )
    connection.execute(
        sa.text(
            """
            UPDATE tariff_plans
            SET effective_to = :effective_from
            WHERE id = :legacy_tariff_id AND effective_to IS NULL
            """
        ),
        {"legacy_tariff_id": LEGACY_TARIFF_ID, "effective_from": EFFECTIVE_FROM},
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        sa.text("DELETE FROM tariff_plans WHERE id = :tariff_id"),
        {"tariff_id": CNY_TARIFF_ID},
    )
    connection.execute(
        sa.text(
            """
            UPDATE tariff_plans
            SET effective_to = NULL
            WHERE id = :tariff_id AND effective_to = :effective_from
            """
        ),
        {"tariff_id": LEGACY_TARIFF_ID, "effective_from": EFFECTIVE_FROM},
    )
