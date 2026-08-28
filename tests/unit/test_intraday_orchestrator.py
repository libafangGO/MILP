from __future__ import annotations

from datetime import date

from energy_api.repositories.intraday_repository import IntradayReplayExecutionRecord
from energy_api.services.intraday_orchestrator import run_intraday_tick
from energy_core.clock import FixedClock
from energy_core.timegrid import day_grid
from energy_domain import IntradayRequestSource


def test_tick_without_day_ahead_plan_persists_fallback(seeded_session) -> None:
    issue_time = day_grid(date(2026, 8, 5))[48]

    result = run_intraday_tick(
        session=seeded_session,
        clock=FixedClock(issue_time),
        park_id="park_demo_001",
    )

    assert result.request_source is IntradayRequestSource.DAY_AHEAD_FALLBACK
    assert result.issue_time == issue_time
    assert result.intraday_run_id is not None
    assert result.fallback_reason == "DAY_AHEAD_PLAN_MISSING"


def test_historical_tick_uses_the_same_fallback_contract(seeded_session) -> None:
    issue_time = day_grid(date(2026, 8, 6))[48]

    result = run_intraday_tick(
        session=seeded_session,
        clock=FixedClock(issue_time),
        park_id="park_demo_001",
        historical_replay=True,
    )

    assert result.request_source is IntradayRequestSource.DAY_AHEAD_FALLBACK
    assert result.issue_time == issue_time


def test_historical_replay_state_uses_prior_replay_execution() -> None:
    from energy_api.services.intraday_orchestrator import _historical_replay_state

    records = [
        IntradayReplayExecutionRecord(
            intraday_run_id="intraday_001",
            base_plan_id="plan_001",
            ts=day_grid(date(2026, 8, 5))[0],
            command_kw=-800.0,
            start_soc_percent=50.0,
            end_soc_percent=54.75,
            actual_load_kw=1000.0,
            actual_pv_kw=0.0,
            grid_import_kw=1800.0,
            grid_export_kw=0.0,
            status="ON_TRACK",
        )
    ]

    state = _historical_replay_state(records, initial_soc_percent=50.0)

    assert state.current_soc_percent == 54.75
    assert state.previous_state.value == "CHARGE"
    assert state.realized_grid_import_peak_kw == 1800.0
