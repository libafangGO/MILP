from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from energy_api.repositories import ParkRepository
from energy_core.timegrid import PARK_TIMEZONE


def _at(day: int) -> datetime:
    return datetime(2026, 8, day, tzinfo=PARK_TIMEZONE)


def test_device_parameter_versions_resolve_by_effective_time(seeded_session: Session) -> None:
    repository = ParkRepository(seeded_session)
    baseline = repository.get_device_parameters("park_demo_001", _at(5))

    created = repository.create_device_parameter_version(
        park_id="park_demo_001",
        effective_from=_at(19),
        created_at=_at(18),
        storage_spec=baseline.storage_spec.model_copy(update={"capacity_kwh": 4500.0}),
        grid_connection=baseline.grid_connection.model_copy(update={"capacity_kw": 6200.0}),
    )

    assert created.version == 1
    before_effective = repository.get_device_parameters("park_demo_001", _at(18))
    after_effective = repository.get_device_parameters("park_demo_001", _at(19))
    assert before_effective.storage_spec.capacity_kwh == 4000.0
    assert after_effective.storage_spec.capacity_kwh == 4500.0
    assert after_effective.grid_connection.capacity_kw == 6200.0
