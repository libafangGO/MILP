from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from energy_api.repositories import TelemetryRepository
from energy_core.timegrid import PARK_TIMEZONE
from energy_domain import TelemetryPoint


def test_latest_by_point_ids_excludes_future_telemetry(
    db_session: Session,
) -> None:
    repository = TelemetryRepository(db_session)
    current_time = datetime(2026, 8, 19, 10, 10, tzinfo=PARK_TIMEZONE)
    earlier_time = current_time - timedelta(minutes=10)
    later_time = current_time + timedelta(minutes=5)
    repository.upsert_many(
        [
            TelemetryPoint(
                point_id="mp_load_total",
                ts=earlier_time,
                value=860.0,
                received_at=earlier_time,
            ),
            TelemetryPoint(
                point_id="mp_load_total",
                ts=later_time,
                value=1240.0,
                received_at=later_time,
            ),
        ]
    )
    db_session.flush()

    latest = repository.latest_by_point_ids(
        ["mp_load_total"],
        as_of=current_time,
    )

    assert latest["mp_load_total"].ts == earlier_time
    assert latest["mp_load_total"].value == 860.0


def test_query_completed_prefix_excludes_cutoff_and_future_telemetry(
    db_session: Session,
) -> None:
    repository = TelemetryRepository(db_session)
    start = datetime(2026, 8, 19, 10, 0, tzinfo=PARK_TIMEZONE)
    cutoff = start + timedelta(minutes=30)
    repository.upsert_many(
        [
            TelemetryPoint(
                point_id="mp_load_total",
                ts=start + timedelta(minutes=15 * index),
                value=float(index),
                received_at=start + timedelta(minutes=15 * index),
            )
            for index in range(4)
        ]
    )
    db_session.flush()

    points = repository.query_completed_prefix(
        point_ids=["mp_load_total"],
        start=start,
        cutoff=cutoff,
    )

    assert [point.ts for point in points] == [start, start + timedelta(minutes=15)]
