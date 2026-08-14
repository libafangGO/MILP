"""Scenario repository."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from energy_api.db.models import ScenarioRow
from energy_core.errors import DomainError, NotFoundError
from energy_domain import Scenario, ScenarioParameters


def _to_domain(row: ScenarioRow) -> Scenario:
    return Scenario(
        id=row.id,
        name=row.name,
        description=row.description,
        is_builtin=row.is_builtin,
        seed=row.seed,
        parameters=ScenarioParameters.model_validate(row.parameters),
        version=row.version,
        created_from=row.created_from,
    )


class ScenarioRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_scenarios(self) -> list[Scenario]:
        rows = self._session.scalars(select(ScenarioRow).order_by(ScenarioRow.id)).all()
        return [_to_domain(row) for row in rows]

    def get(self, scenario_id: str) -> Scenario:
        row = self._session.get(ScenarioRow, scenario_id)
        if row is None:
            raise NotFoundError(f"场景不存在：{scenario_id}", scenario_id=scenario_id)
        return _to_domain(row)

    def create(self, scenario: Scenario) -> Scenario:
        if self._session.get(ScenarioRow, scenario.id) is not None:
            raise DomainError(f"场景 ID 已存在：{scenario.id}", scenario_id=scenario.id)

        if scenario.created_from is not None:
            source = self.get(scenario.created_from)
            merged_parameters = source.parameters.model_dump()
            merged_parameters.update(scenario.parameters.model_dump(exclude_unset=True))
            scenario = scenario.model_copy(
                update={
                    "parameters": ScenarioParameters.model_validate(merged_parameters),
                    "is_builtin": False,
                }
            )

        row = ScenarioRow(
            id=scenario.id,
            name=scenario.name,
            description=scenario.description,
            is_builtin=False,
            seed=scenario.seed,
            parameters=scenario.parameters.model_dump(mode="json"),
            version=scenario.version,
            created_from=scenario.created_from,
        )
        self._session.add(row)
        self._session.flush()
        return _to_domain(row)
