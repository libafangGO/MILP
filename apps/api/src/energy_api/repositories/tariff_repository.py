"""电价方案仓储。

方案只增不改：新增方案会自动关闭上一版本的生效期，历史计划仍按当时方案复算。
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from energy_api.db.models import TariffPeriodRow, TariffPlanRow
from energy_core.errors import DomainError, NotFoundError
from energy_domain import TariffLabel, TariffPeriod, TariffPlan


def _to_plan(row: TariffPlanRow) -> TariffPlan:
    return TariffPlan(
        id=row.id,
        park_id=row.park_id,
        name=row.name,
        export_price_yuan_per_kwh=row.export_price_yuan_per_kwh,
        is_demo=row.is_demo,
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        source=row.source,
        periods=[
            TariffPeriod(
                plan_id=period.plan_id,
                label=TariffLabel(period.label),
                start_time=period.start_time,
                end_time=period.end_time,
                price_yuan_per_kwh=period.price_yuan_per_kwh,
                season=period.season,
            )
            for period in row.periods
        ],
    )


class TariffRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_plans(self, park_id: str) -> list[TariffPlan]:
        rows = self._session.scalars(
            select(TariffPlanRow)
            .where(TariffPlanRow.park_id == park_id)
            .order_by(TariffPlanRow.effective_from.desc())
        ).all()
        return [_to_plan(row) for row in rows]

    def get_plan(self, plan_id: str) -> TariffPlan:
        row = self._session.get(TariffPlanRow, plan_id)
        if row is None:
            raise NotFoundError(f"电价方案 {plan_id} 不存在", plan_id=plan_id)
        return _to_plan(row)

    def get_effective_plan(self, park_id: str, day: date) -> TariffPlan:
        rows = self._session.scalars(
            select(TariffPlanRow)
            .where(TariffPlanRow.park_id == park_id)
            .order_by(TariffPlanRow.effective_from.desc())
        ).all()
        for row in rows:
            plan = _to_plan(row)
            if plan.is_effective_on(day):
                return plan
        raise NotFoundError(
            f"园区 {park_id} 在 {day.isoformat()} 没有生效的电价方案",
            park_id=park_id,
            date=day.isoformat(),
        )

    def create_plan(self, plan: TariffPlan) -> TariffPlan:
        if self._session.get(TariffPlanRow, plan.id) is not None:
            raise DomainError(f"电价方案 {plan.id} 已存在，方案不可覆盖", plan_id=plan.id)

        self._close_overlapping(plan)

        row = TariffPlanRow(
            id=plan.id,
            park_id=plan.park_id,
            name=plan.name,
            export_price_yuan_per_kwh=plan.export_price_yuan_per_kwh,
            is_demo=plan.is_demo,
            effective_from=plan.effective_from,
            effective_to=plan.effective_to,
            source=plan.source,
            periods=[
                TariffPeriodRow(
                    plan_id=plan.id,
                    label=period.label.value,
                    start_time=period.start_time,
                    end_time=period.end_time,
                    price_yuan_per_kwh=period.price_yuan_per_kwh,
                    season=period.season,
                )
                for period in plan.periods
            ],
        )
        self._session.add(row)
        self._session.flush()
        return _to_plan(row)

    def _close_overlapping(self, plan: TariffPlan) -> None:
        """新方案生效时，把此前仍开放的方案在新方案生效日截止。"""
        rows = self._session.scalars(
            select(TariffPlanRow).where(
                TariffPlanRow.park_id == plan.park_id,
                TariffPlanRow.effective_to.is_(None),
                TariffPlanRow.effective_from < plan.effective_from,
            )
        ).all()
        for row in rows:
            row.effective_to = plan.effective_from
