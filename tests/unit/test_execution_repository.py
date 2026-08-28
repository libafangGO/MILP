from __future__ import annotations

from datetime import date

import pytest

from energy_api.repositories.execution_repository import (
    ExecutionPointRecord,
    ExecutionRepository,
    evolve_storage_soc,
)
from energy_api.repositories.optimization_repository import OptimizationRepository
from energy_core.timegrid import POINTS_PER_DAY, day_grid
from energy_domain import (
    ExecutionEvidence,
    ExecutionEvidenceSource,
    GridConnection,
    OptimizationParameters,
    SnapshotContent,
    StorageSpec,
)
from energy_optimizer import solve_dispatch


def _storage_spec() -> StorageSpec:
    return StorageSpec(
        asset_id="asset_storage_001",
        capacity_kwh=4000.0,
        soc_min_percent=10.0,
        soc_max_percent=90.0,
        eta_charge=0.95,
        eta_discharge=0.95,
        max_charge_kw=2000.0,
        max_discharge_kw=2000.0,
        degradation_cost_per_kwh=0.015,
    )


def _snapshot(plan_date: date) -> SnapshotContent:
    storage_spec = _storage_spec()
    return SnapshotContent(
        park_id="park_demo_001",
        plan_date=plan_date,
        timestamps=day_grid(plan_date),
        forecast_load_kw=[1200.0] * POINTS_PER_DAY,
        forecast_pv_kw=[0.0] * POINTS_PER_DAY,
        tariff_price_yuan_per_kwh=[0.25] * 32 + [1.4] * 32 + [0.65] * 32,
        export_price_yuan_per_kwh=0.38,
        storage_spec=storage_spec,
        grid_connection=GridConnection(
            id="grid_demo_001",
            park_id="park_demo_001",
            capacity_kw=6000.0,
            export_limit_kw=500.0,
        ),
        initial_soc_percent=50.0,
        available_charge_kw=[storage_spec.max_charge_kw] * POINTS_PER_DAY,
        available_discharge_kw=[storage_spec.max_discharge_kw] * POINTS_PER_DAY,
        parameters=OptimizationParameters(),
    )


def _execution_evidence() -> ExecutionEvidence:
    return ExecutionEvidence(
        actual_load_kw=1200.0,
        actual_pv_kw=300.0,
        planned_grid_import_kw=500.0,
        planned_grid_export_kw=0.0,
        actual_grid_import_kw=580.0,
        actual_grid_export_kw=0.0,
        requested_storage_kw=500.0,
        available_charge_kw=400.0,
        available_discharge_kw=320.0,
        physical_min_kw=-400.0,
        physical_max_kw=400.0,
        terminal_min_kw=-300.0,
        terminal_max_kw=300.0,
        plan_storage_deviation_kw=-180.0,
        plan_grid_deviation_kw=180.0,
        business_target_deviation_kw=0.0,
    )


def test_evolve_storage_soc_applies_charge_and_discharge_efficiency() -> None:
    spec = _storage_spec()

    result = evolve_storage_soc(spec, 50.0, [1000.0, 0.0], [0.0, 1000.0])

    assert result == pytest.approx([55.9375, 49.358553])


def test_evolve_storage_soc_clips_at_soc_bounds() -> None:
    spec = _storage_spec()

    assert evolve_storage_soc(spec, 90.0, [1000.0], [0.0]) == pytest.approx([90.0])
    assert evolve_storage_soc(spec, 10.0, [0.0], [1000.0]) == pytest.approx([10.0])


def test_execution_repository_upserts_replay_records(seeded_session) -> None:
    snapshot = _snapshot(date(2026, 8, 14))
    stored = OptimizationRepository(seeded_session).create_success(
        result=solve_dispatch(snapshot),
        snapshot_id="snap_replay_repo",
        snapshot_checksum="checksum_replay_repo",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=1,
    )
    repo = ExecutionRepository(seeded_session)

    result = repo.upsert_records(
        [
            ExecutionPointRecord(
                plan_id=stored.plan.id,
                asset_id="asset_storage_001",
                ts=stored.plan.points[0].ts,
                planned_kw=0.0,
                actual_kw=300.0,
                planned_soc_percent=50.0,
                actual_soc_percent=48.026316,
                status="ON_TRACK",
            )
        ]
    )

    records = repo.list_by_plan(stored.plan.id)
    assert result.point_count == 1
    assert result.final_soc_percent == pytest.approx(48.026316)
    assert records[0].actual_kw == pytest.approx(300.0)


def test_execution_repository_round_trips_actual_replay_evidence(seeded_session) -> None:
    snapshot = _snapshot(date(2026, 8, 14))
    stored = OptimizationRepository(seeded_session).create_success(
        result=solve_dispatch(snapshot),
        snapshot_id="snap_replay_evidence",
        snapshot_checksum="checksum_replay_evidence",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=1,
    )
    evidence = _execution_evidence()

    ExecutionRepository(seeded_session).upsert_records(
        [
            ExecutionPointRecord(
                plan_id=stored.plan.id,
                asset_id="asset_storage_001",
                ts=stored.plan.points[0].ts,
                planned_kw=500.0,
                actual_kw=320.0,
                planned_soc_percent=50.0,
                actual_soc_percent=49.0,
                status="RECOVERY",
                reason_codes=["SOC_BOUND"],
                evidence_source=ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY,
                evidence=evidence,
                execution_mode="RECOVERY",
            )
        ]
    )

    saved = ExecutionRepository(seeded_session).list_by_plan(stored.plan.id)

    assert saved[0].evidence_source is ExecutionEvidenceSource.ACTUAL_EXECUTION_REPLAY
    assert saved[0].evidence == evidence
    assert saved[0].execution_mode == "RECOVERY"


def test_plan_compatibility_rows_are_not_marked_as_actual_replay(seeded_session) -> None:
    snapshot = _snapshot(date(2026, 8, 14))
    stored = OptimizationRepository(seeded_session).create_success(
        result=solve_dispatch(snapshot),
        snapshot_id="snap_plan_compatibility",
        snapshot_checksum="checksum_plan_compatibility",
        snapshot_payload=snapshot.model_dump(mode="json"),
        sim_time=snapshot.timestamps[0],
        version=1,
    )

    ExecutionRepository(seeded_session).upsert_from_plan(
        stored.plan,
        storage_spec=snapshot.storage_spec,
        initial_soc_percent=snapshot.initial_soc_percent,
    )

    saved = ExecutionRepository(seeded_session).list_by_plan(stored.plan.id)

    assert saved[0].evidence_source is ExecutionEvidenceSource.PLAN_FOLLOW_COMPATIBILITY
    assert saved[0].evidence is None
