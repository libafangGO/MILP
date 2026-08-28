from __future__ import annotations

from contextlib import nullcontext
from datetime import date, timedelta

from energy_core.clock import FixedClock
from energy_core.timegrid import day_grid


def test_coordinator_processes_current_then_crossed_boundaries() -> None:
    from energy_api.services.intraday_scheduler import IntradayTickCoordinator

    clock = FixedClock(day_grid(date(2026, 8, 5))[0])
    observed_boundaries = []

    def tick_runner(*, session, clock, park_id):
        observed_boundaries.append(clock.now_interval())

    coordinator = IntradayTickCoordinator(
        clock=clock,
        park_id="park_demo_001",
        session_scope_factory=lambda: nullcontext(object()),
        tick_runner=tick_runner,
    )

    coordinator.run_due_boundaries()
    clock.advance(timedelta(minutes=45))
    coordinator.run_due_boundaries()

    assert observed_boundaries == day_grid(date(2026, 8, 5))[:4]
