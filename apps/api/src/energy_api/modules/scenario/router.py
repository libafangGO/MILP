"""Scenario management and simulator run endpoints."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, Field
from starlette import status

from energy_api.deps import RequestIdDep, SessionDep
from energy_api.repositories import ScenarioRepository, TelemetryRepository
from energy_api.response import Envelope, ok
from energy_domain import Scenario, ScenarioParameters
from energy_simulator import generate_scenario_telemetry

router = APIRouter(tags=["scenarios"])


class ScenarioListResult(BaseModel):
    items: list[Scenario]
    total: int


class CreateScenarioRequest(BaseModel):
    id: str
    name: str
    description: str = ""
    created_from: str | None = None
    seed: int
    parameters: ScenarioParameters = Field(default_factory=ScenarioParameters)


class RunScenarioRequest(BaseModel):
    start_date: date
    days: int = Field(default=1, ge=1, le=365)


class RunScenarioResult(BaseModel):
    scenario_id: str
    start_date: date
    days: int
    generated_points: int
    accepted_points: int
    fingerprint: str


@router.get("/scenarios", response_model=Envelope[ScenarioListResult])
def list_scenarios(request_id: RequestIdDep, session: SessionDep) -> Envelope[ScenarioListResult]:
    scenarios = ScenarioRepository(session).list_scenarios()
    return ok(request_id, ScenarioListResult(items=scenarios, total=len(scenarios)))


@router.post(
    "/scenarios",
    response_model=Envelope[Scenario],
    status_code=status.HTTP_201_CREATED,
)
def create_scenario(
    payload: CreateScenarioRequest,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[Scenario]:
    scenario = Scenario(
        id=payload.id,
        name=payload.name,
        description=payload.description,
        is_builtin=False,
        seed=payload.seed,
        parameters=payload.parameters,
        created_from=payload.created_from,
    )
    created = ScenarioRepository(session).create(scenario)
    return ok(request_id, created)


@router.post("/scenarios/{scenario_id}:run", response_model=Envelope[RunScenarioResult])
def run_scenario(
    scenario_id: str,
    payload: RunScenarioRequest,
    request_id: RequestIdDep,
    session: SessionDep,
) -> Envelope[RunScenarioResult]:
    scenario = ScenarioRepository(session).get(scenario_id)
    batch = generate_scenario_telemetry(scenario, payload.start_date, payload.days)
    accepted = TelemetryRepository(session).upsert_many(batch.points)
    return ok(
        request_id,
        RunScenarioResult(
            scenario_id=scenario.id,
            start_date=payload.start_date,
            days=payload.days,
            generated_points=len(batch.points),
            accepted_points=accepted,
            fingerprint=batch.fingerprint,
        ),
    )
