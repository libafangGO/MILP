from __future__ import annotations

from collections import defaultdict
from datetime import date

import numpy as np
import pytest

from energy_domain import Scenario, ScenarioParameters
from energy_simulator import generate_scenario_telemetry
from energy_simulator.europe_provider import CityLearnDatasetNotFound, DEFAULT_DATASET_DIR


def test_default_citylearn_dataset_is_european_baeda_3dem() -> None:
    assert DEFAULT_DATASET_DIR.name == "baeda_3dem"


def _scenario(
    scenario_id: str,
    *,
    seed: int = 20260805,
    weather_type: str = "PARTLY_CLOUDY",
    temperature_offset_c: float = 0.0,
    load_growth_factor: float = 1.0,
    pv_availability: float = 1.0,
) -> Scenario:
    return Scenario(
        id=scenario_id,
        name=scenario_id,
        seed=seed,
        parameters=ScenarioParameters(
            weather_type=weather_type,
            temperature_offset_c=temperature_offset_c,
            load_growth_factor=load_growth_factor,
            pv_availability=pv_availability,
        ),
    )


def _series(batch_points: list, point_id: str) -> list[float]:
    return [point.value for point in batch_points if point.point_id == point_id]


def test_missing_project_citylearn_dataset_fails_instead_of_generating_fake_data(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENERGY_CITYLEARN_DATASET_DIR", str(tmp_path / "missing_citylearn"))
    scenario = _scenario("scn_S01")

    with pytest.raises(CityLearnDatasetNotFound):
        generate_scenario_telemetry(scenario, date(2026, 8, 5), days=1)


def test_reads_citylearn_csv_dataset_and_normalizes_standard_backend_points() -> None:
    scenario = _scenario("scn_S01")

    batch = generate_scenario_telemetry(scenario, date(2026, 8, 5), days=1)

    counts = defaultdict(int)
    for point in batch.points:
        counts[point.point_id] += 1
    assert counts == {
        "mp_weather_irradiance": 96,
        "mp_weather_temperature": 96,
        "mp_weather_cloud_cover": 96,
        "mp_load_total": 96,
        "mp_pv_power": 96,
        "mp_grid_import": 96,
        "mp_grid_export": 96,
        "mp_storage_power": 96,
        "mp_storage_soc": 96,
    }
    assert batch.points[0].source == "CITYLEARN:baeda_3dem:scn_S01"
    assert max(_series(batch.points, "mp_pv_power")) > 0.0
    assert all(value == 0.0 for value in _series(batch.points, "mp_storage_power"))


def test_same_scenario_seed_and_version_produce_identical_fingerprint() -> None:
    scenario = _scenario("scn_S01", seed=3101)

    first = generate_scenario_telemetry(scenario, date(2026, 8, 5), days=2)
    second = generate_scenario_telemetry(scenario, date(2026, 8, 5), days=2)

    assert first.fingerprint == second.fingerprint
    assert [point.model_dump(mode="json") for point in first.points] == [
        point.model_dump(mode="json") for point in second.points
    ]


def test_generates_96_points_per_day_for_each_stage_one_metric() -> None:
    scenario = _scenario("scn_S01")

    batch = generate_scenario_telemetry(scenario, date(2026, 8, 5), days=1)

    counts = defaultdict(int)
    for point in batch.points:
        counts[point.point_id] += 1
    assert counts == {
        "mp_weather_irradiance": 96,
        "mp_weather_temperature": 96,
        "mp_weather_cloud_cover": 96,
        "mp_load_total": 96,
        "mp_pv_power": 96,
        "mp_grid_import": 96,
        "mp_grid_export": 96,
        "mp_storage_power": 96,
        "mp_storage_soc": 96,
    }


def test_european_provider_uses_berlin_time_and_source_metadata() -> None:
    scenario = _scenario("scn_S01")

    batch = generate_scenario_telemetry(scenario, date(2026, 8, 5), days=1)

    first = batch.points[0]
    assert first.ts.tzinfo is not None
    assert first.ts.tzname() == "Europe/Berlin-Stage1Fixed"
    assert first.ts.isoformat().endswith("+01:00")
    assert first.source == "CITYLEARN:baeda_3dem:scn_S01"


def test_short_european_dataset_cycles_to_full_year() -> None:
    scenario = _scenario("scn_S01")

    batch = generate_scenario_telemetry(scenario, date(2026, 1, 1), days=365)

    assert len(batch.points) == 365 * 96 * 9
    assert batch.days == 365
    assert {point.source for point in batch.points} == {"CITYLEARN:baeda_3dem:scn_S01"}


def test_pv_is_zero_at_night_and_tracks_irradiance() -> None:
    scenario = _scenario("scn_S03", weather_type="CLEAR")

    batch = generate_scenario_telemetry(scenario, date(2026, 8, 5), days=1)

    irradiance = np.array(_series(batch.points, "mp_weather_irradiance"))
    pv = np.array(_series(batch.points, "mp_pv_power"))
    assert all(value == 0.0 for value, ghi in zip(pv, irradiance, strict=True) if ghi == 0.0)

    daylight = irradiance > 0
    assert np.corrcoef(irradiance[daylight], pv[daylight])[0, 1] > 0.95


def test_high_temperature_scenario_has_higher_workday_load_than_normal() -> None:
    normal = _scenario("scn_S01", weather_type="PARTLY_CLOUDY")
    hot = _scenario(
        "scn_S02",
        weather_type="HOT_CLEAR",
        temperature_offset_c=8.0,
        load_growth_factor=1.08,
    )

    normal_batch = generate_scenario_telemetry(normal, date(2026, 8, 5), days=1)
    hot_batch = generate_scenario_telemetry(hot, date(2026, 8, 5), days=1)

    assert np.mean(_series(hot_batch.points, "mp_load_total")) > np.mean(
        _series(normal_batch.points, "mp_load_total")
    )


def test_low_pv_availability_scenario_reduces_citylearn_pv_output() -> None:
    normal = _scenario("scn_S01")
    derated = _scenario("scn_S06", pv_availability=0.4)

    normal_batch = generate_scenario_telemetry(normal, date(2026, 8, 5), days=1)
    derated_batch = generate_scenario_telemetry(derated, date(2026, 8, 5), days=1)

    assert max(_series(derated_batch.points, "mp_pv_power")) < max(
        _series(normal_batch.points, "mp_pv_power")
    )
