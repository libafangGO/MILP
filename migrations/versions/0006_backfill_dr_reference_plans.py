"""Backfill explicit DR reference markers for legacy non-DR economic plans.

Revision ID: 0006_backfill_dr_reference_plans
Revises: 0005_execution_point_notes
Create Date: 2026-08-20
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0006_backfill_dr_reference_plans"
down_revision: str | None = "0005_execution_point_notes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT dispatch_plans.id, optimization_runs.objective_profile, snapshots.payload
            FROM dispatch_plans
            JOIN optimization_runs ON optimization_runs.id = dispatch_plans.run_id
            JOIN snapshots ON snapshots.id = optimization_runs.snapshot_id
            WHERE optimization_runs.objective_profile IN ('STAGE_1_ARBITRAGE', 'ECONOMIC_OPTIMAL')
              AND dispatch_plans.is_dr_reference = FALSE
            """
        )
    ).all()

    for plan_id, _profile, payload in rows:
        parsed_payload: dict[str, Any] = (
            json.loads(payload) if isinstance(payload, str) else payload or {}
        )
        commitments = parsed_payload.get("execution_commitments") or {}
        if commitments.get("demand_response") is None:
            connection.execute(
                sa.text(
                    "UPDATE dispatch_plans SET is_dr_reference = TRUE WHERE id = :plan_id"
                ),
                {"plan_id": plan_id},
            )


def downgrade() -> None:
    # The backfill is retained because the marker is now part of the plan's history.
    return
