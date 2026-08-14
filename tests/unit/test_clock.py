"""Clock 单元测试。

仿真时钟是阶段一验收的基础设施（docs/07 ADR-001），
因此对其行为的约束比普通模块更严格。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from energy_core.clock import ClockMode, FixedClock, RealClock, SimulationClock
from energy_core.settings import Settings


def test_default_clock_mode_is_real_for_realtime_2026_demo() -> None:
    settings = Settings(_env_file=None)

    assert settings.clock_mode is ClockMode.REAL
from energy_core.timegrid import PARK_TIMEZONE


class TestRealClock:
    def test_now_is_timezone_aware(self) -> None:
        clock = RealClock()
        assert clock.now().tzinfo is not None
        assert clock.state().mode is ClockMode.REAL

    def test_now_interval_is_aligned(self) -> None:
        clock = RealClock()
        moment = clock.now_interval()
        assert moment.minute % 15 == 0
        assert moment.second == 0
        assert moment.microsecond == 0


class TestFixedClock:
    def test_time_does_not_move(self, sim_start: datetime) -> None:
        clock = FixedClock(sim_start)
        assert clock.now() == sim_start
        assert clock.now() == sim_start

    def test_rejects_naive_datetime(self) -> None:
        with pytest.raises(ValueError, match="必须带时区"):
            FixedClock(datetime(2026, 8, 5))

    def test_normalizes_to_park_timezone(self) -> None:
        utc_moment = datetime(2026, 8, 4, 22, 0, tzinfo=UTC)
        clock = FixedClock(utc_moment)
        assert clock.now() == datetime(2026, 8, 5, 0, 0, tzinfo=PARK_TIMEZONE)

    def test_advance_and_sleep_until(self, sim_start: datetime) -> None:
        clock = FixedClock(sim_start)
        clock.advance(timedelta(minutes=15))
        assert clock.now() == sim_start + timedelta(minutes=15)

        clock.sleep_until(sim_start + timedelta(hours=1))
        assert clock.now() == sim_start + timedelta(hours=1)

        clock.sleep_until(sim_start)  # 过去时刻不应回退
        assert clock.now() == sim_start + timedelta(hours=1)


class TestSimulationClockManualMode:
    def test_speed_zero_requires_explicit_step(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=0.0, monotonic=fake_monotonic)
        fake_monotonic.tick(3600)
        assert clock.now() == sim_start, "手动模式下真实时间流逝不应推进仿真时间"

        clock.step_interval()
        assert clock.now() == sim_start + timedelta(minutes=15)

        clock.step_interval(steps=4)
        assert clock.now() == sim_start + timedelta(minutes=75)

    def test_one_simulated_day_is_96_steps(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=0.0, monotonic=fake_monotonic)
        for _ in range(96):
            clock.step_interval()
        assert clock.now() == sim_start + timedelta(days=1)

    def test_step_must_be_positive(self, sim_start: datetime) -> None:
        clock = SimulationClock(sim_start)
        with pytest.raises(ValueError, match="steps 必须"):
            clock.step_interval(steps=0)

    def test_time_cannot_go_backwards(self, sim_start: datetime) -> None:
        clock = SimulationClock(sim_start)
        with pytest.raises(ValueError, match="不可回退"):
            clock.advance(timedelta(minutes=-15))


class TestSimulationClockSpeedMode:
    def test_advances_by_speed_factor(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=60.0, monotonic=fake_monotonic)
        fake_monotonic.tick(60)  # 真实 60 秒 → 仿真 3600 秒
        assert clock.now() == sim_start + timedelta(hours=1)

    def test_seven_simulated_days_in_seconds(self, sim_start: datetime, fake_monotonic) -> None:
        """7 个仿真日的验收必须在秒级完成，这是 ADR-001 的核心诉求。"""
        speed = 86400.0  # 1 真实秒 = 1 仿真日
        clock = SimulationClock(sim_start, speed=speed, monotonic=fake_monotonic)
        fake_monotonic.tick(7)
        assert clock.now() == sim_start + timedelta(days=7)

    def test_pause_freezes_time(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=60.0, monotonic=fake_monotonic)
        fake_monotonic.tick(60)
        clock.pause()
        frozen = clock.now()
        fake_monotonic.tick(600)
        assert clock.now() == frozen

        clock.resume()
        fake_monotonic.tick(60)
        assert clock.now() == frozen + timedelta(hours=1)

    def test_set_speed_preserves_elapsed_time(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=60.0, monotonic=fake_monotonic)
        fake_monotonic.tick(60)
        clock.set_speed(120.0)
        assert clock.now() == sim_start + timedelta(hours=1)

        fake_monotonic.tick(60)
        assert clock.now() == sim_start + timedelta(hours=3)

    def test_negative_speed_rejected(self, sim_start: datetime) -> None:
        with pytest.raises(ValueError, match="speed 不能为负"):
            SimulationClock(sim_start, speed=-1.0)

    def test_reset(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=60.0, monotonic=fake_monotonic)
        fake_monotonic.tick(600)
        clock.reset(sim_start)
        assert clock.now() == sim_start

    def test_sleep_until_jumps_without_waiting(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=0.0, monotonic=fake_monotonic)
        target = sim_start + timedelta(days=1)
        clock.sleep_until(target)
        assert clock.now() == target
        assert fake_monotonic.value == 0.0, "仿真模式不得真实等待"

    def test_state_reports_speed_and_running(self, sim_start: datetime, fake_monotonic) -> None:
        clock = SimulationClock(sim_start, speed=30.0, monotonic=fake_monotonic)
        state = clock.state()
        assert state.mode is ClockMode.SIMULATION
        assert state.speed == 30.0
        assert state.is_running is True
        assert state.interval_minutes == 15
