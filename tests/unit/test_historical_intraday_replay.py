from __future__ import annotations

from datetime import date

from energy_core.timegrid import fixed_demo_day_grid


def test_replay_plan_runs_all_96_boundaries_in_order() -> None:
    from energy_api.services.historical_intraday_replay import replay_historical_plan

    observed = []

    def tick_runner(*, session, clock, park_id, base_plan_id, historical_replay):
        observed.append(
            (clock.now_interval(), park_id, base_plan_id, historical_replay)
        )

    result = replay_historical_plan(
        session=object(),
        park_id="park_demo_001",
        plan_id="plan_20260805_latest",
        plan_date=date(2026, 8, 5),
        tick_runner=tick_runner,
    )

    assert result.interval_count == 96
    assert [item[0] for item in observed] == fixed_demo_day_grid(date(2026, 8, 5))
    assert all(item[1:] == ("park_demo_001", "plan_20260805_latest", True) for item in observed)
