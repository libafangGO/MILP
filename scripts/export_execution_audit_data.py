"""Export a read-only interval audit dataset for the execution review document."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from bootstrap import run_migrations

from energy_api.db.session import dispose_engine, init_engine, session_scope
from energy_api.repositories.execution_repository import ExecutionRepository
from energy_api.repositories.optimization_repository import OptimizationRepository
from energy_api.repositories.telemetry_repository import TelemetryRepository
from energy_api.services.execution_controller import _commitment_min_power, control_interval
from energy_api.services.historical_execution_replay import _p_plan_following_commitments
from energy_api.services.execution_replay import replay_execution
from energy_core.settings import get_settings
from energy_domain import SnapshotContent

PARK_ID = "park_demo_001"
START_DATE = date(2026, 8, 8)
END_DATE = date(2026, 8, 16)
OUTPUT = Path("docs/generated/execution_audit_2026-08-08_to_16.json")


def _actual_series(repo: TelemetryRepository, plan: object, point_id: str) -> list[float]:
    points = plan.points  # type: ignore[attr-defined]
    records = repo.query(
        point_ids=[point_id],
        start=points[0].ts,
        end=points[-1].ts + timedelta(minutes=15),
        limit=10_000,
    )
    values = {record.ts: record.value for record in records}
    return [float(values[point.ts]) for point in points]


def _finite_or_label(value: float) -> float | str:
    if value == float("inf"):
        return "+∞"
    if value == -float("inf"):
        return "-∞"
    return round(value, 2)


def main() -> int:
    run_migrations()
    init_engine(get_settings())
    try:
        with session_scope() as session:
            optimization_repo = OptimizationRepository(session)
            execution_repo = ExecutionRepository(session)
            telemetry_repo = TelemetryRepository(session)
            stored_plans = optimization_repo.latest_plans_by_day(
                park_id=PARK_ID,
                start_date=START_DATE,
                end_date=END_DATE,
            )
            all_rows: list[dict[str, object]] = []
            daily_summaries: list[dict[str, object]] = []
            reason_counter: Counter[str] = Counter()
            simulation: dict[str, object] | None = None

            for stored in stored_plans:
                snapshot = SnapshotContent.model_validate(stored.snapshot_payload)
                plan = stored.plan
                execution = execution_repo.list_by_plan(plan.id)
                actual_load = _actual_series(telemetry_repo, plan, "mp_load_total")
                actual_pv = _actual_series(telemetry_repo, plan, "mp_pv_power")
                commitments = _p_plan_following_commitments(snapshot.execution_commitments)

                previous_day = plan.plan_date - timedelta(days=1)
                previous_plans = optimization_repo.latest_plans_by_day(
                    park_id=PARK_ID,
                    start_date=previous_day,
                    end_date=previous_day,
                )
                if previous_plans:
                    previous_execution = execution_repo.list_by_plan(previous_plans[0].plan.id)
                    initial_soc = previous_execution[-1].actual_soc_percent
                else:
                    initial_soc = snapshot.initial_soc_percent
                energy_kwh = snapshot.storage_spec.energy_at(initial_soc)

                adjusted = 0
                for index, (plan_point, execution_point) in enumerate(zip(plan.points, execution, strict=True)):
                    control = control_interval(
                        planned_storage_kw=plan_point.storage_power_kw,
                        planned_grid_net_kw=plan_point.grid_import_kw - plan_point.grid_export_kw,
                        planned_soc_percent=plan_point.planned_soc_percent,
                        actual_load_kw=actual_load[index],
                        actual_pv_kw=actual_pv[index],
                        energy_kwh=energy_kwh,
                        storage_spec=snapshot.storage_spec,
                        available_charge_kw=snapshot.available_charge_kw[index],
                        available_discharge_kw=snapshot.available_discharge_kw[index],
                        remaining_available_charge_kw=snapshot.available_charge_kw[index + 1 :],
                        remaining_available_discharge_kw=snapshot.available_discharge_kw[index + 1 :],
                        commitments=commitments,
                        interval_index=index,
                    )
                    commitment_min_kw, _ = _commitment_min_power(
                        actual_load_kw=actual_load[index],
                        actual_pv_kw=actual_pv[index],
                        commitments=commitments,
                        interval_index=index,
                    )
                    feasible_min_kw = max(
                        control.physical_min_kw,
                        commitment_min_kw,
                        control.terminal_min_kw,
                    )
                    feasible_max_kw = min(
                        control.physical_max_kw,
                        control.terminal_max_kw,
                    )
                    is_adjusted = abs(execution_point.actual_kw - execution_point.planned_kw) > 1e-4
                    adjusted += int(is_adjusted)
                    reason_codes = execution_point.reason_codes or ["PLAN_FOLLOWED"]
                    reason_counter.update(reason_codes)
                    all_rows.append(
                        {
                            "day": plan.plan_date.isoformat(),
                            "time": f"{index // 4:02d}:{(index % 4) * 15:02d}",
                            "forecast_load_kw": round(snapshot.forecast_load_kw[index], 2),
                            "forecast_pv_kw": round(snapshot.forecast_pv_kw[index], 2),
                            "actual_load_kw": round(actual_load[index], 2),
                            "actual_pv_kw": round(actual_pv[index], 2),
                            "load_deviation_kw": round(
                                actual_load[index] - snapshot.forecast_load_kw[index], 2
                            ),
                            "pv_deviation_kw": round(
                                actual_pv[index] - snapshot.forecast_pv_kw[index], 2
                            ),
                            "planned_power_kw": round(execution_point.planned_kw, 2),
                            "executed_power_kw": round(execution_point.actual_kw, 2),
                            "planned_soc_percent": round(execution_point.planned_soc_percent, 2),
                            "executed_soc_percent": round(execution_point.actual_soc_percent, 2),
                            "physical_range": [
                                _finite_or_label(control.physical_min_kw),
                                _finite_or_label(control.physical_max_kw),
                            ],
                            "business_min_kw": _finite_or_label(
                                commitment_min_kw
                            ),
                            "terminal_range": [
                                _finite_or_label(control.terminal_min_kw),
                                _finite_or_label(control.terminal_max_kw),
                            ],
                            "feasible_range": [
                                _finite_or_label(feasible_min_kw),
                                _finite_or_label(feasible_max_kw),
                            ],
                            "adjusted": is_adjusted,
                            "reason_codes": reason_codes,
                            "status": execution_point.status,
                        }
                    )
                    energy_kwh = snapshot.storage_spec.energy_at(
                        execution_point.actual_soc_percent
                    )
                daily_summaries.append(
                    {
                        "day": plan.plan_date.isoformat(),
                        "plan_id": plan.id,
                        "objective_profile": stored.run.objective_profile.value,
                        "adjusted_points": adjusted,
                    }
                )
                if plan.plan_date == END_DATE:
                    simulated_load = [
                        round(
                            value
                            * (
                                1.60
                                if index < 24 or 64 <= index < 84
                                else 1.25 if 36 <= index < 64 else 1.0
                            ),
                            2,
                        )
                        for index, value in enumerate(snapshot.forecast_load_kw)
                    ]
                    simulated_pv = [
                        round(value * (0.35 if 36 <= index < 64 else 1.0), 2)
                        for index, value in enumerate(snapshot.forecast_pv_kw)
                    ]
                    replay = replay_execution(
                        plan,
                        storage_spec=snapshot.storage_spec,
                        initial_soc_percent=initial_soc,
                        actual_load_kw=simulated_load,
                        actual_pv_kw=simulated_pv,
                        available_charge_kw=snapshot.available_charge_kw,
                        available_discharge_kw=snapshot.available_discharge_kw,
                        commitments=commitments,
                    )
                    simulation_rows: list[dict[str, object]] = []
                    simulation_energy_kwh = snapshot.storage_spec.energy_at(initial_soc)
                    for index, point in enumerate(replay.points):
                        control = control_interval(
                            planned_storage_kw=point.planned_kw,
                            planned_grid_net_kw=(
                                point.planned_grid_import_kw - point.planned_grid_export_kw
                            ),
                            planned_soc_percent=point.planned_soc_percent,
                            actual_load_kw=simulated_load[index],
                            actual_pv_kw=simulated_pv[index],
                            energy_kwh=simulation_energy_kwh,
                            storage_spec=snapshot.storage_spec,
                            available_charge_kw=snapshot.available_charge_kw[index],
                            available_discharge_kw=snapshot.available_discharge_kw[index],
                            remaining_available_charge_kw=snapshot.available_charge_kw[index + 1 :],
                            remaining_available_discharge_kw=snapshot.available_discharge_kw[index + 1 :],
                            commitments=commitments,
                            interval_index=index,
                        )
                        business_min_kw, _ = _commitment_min_power(
                            actual_load_kw=simulated_load[index],
                            actual_pv_kw=simulated_pv[index],
                            commitments=commitments,
                            interval_index=index,
                        )
                        feasible_min_kw = max(
                            control.physical_min_kw,
                            business_min_kw,
                            control.terminal_min_kw,
                        )
                        feasible_max_kw = min(
                            control.physical_max_kw,
                            control.terminal_max_kw,
                        )
                        requested_outside_range = (
                            point.requested_storage_kw < feasible_min_kw - 1e-4
                            or point.requested_storage_kw > feasible_max_kw + 1e-4
                        )
                        simulation_rows.append(
                            {
                                "time": f"{index // 4:02d}:{(index % 4) * 15:02d}",
                                "forecast_load_kw": round(snapshot.forecast_load_kw[index], 2),
                                "simulated_load_kw": simulated_load[index],
                                "load_deviation_kw": round(
                                    simulated_load[index] - snapshot.forecast_load_kw[index], 2
                                ),
                                "forecast_pv_kw": round(snapshot.forecast_pv_kw[index], 2),
                                "simulated_pv_kw": simulated_pv[index],
                                "pv_deviation_kw": round(
                                    simulated_pv[index] - snapshot.forecast_pv_kw[index], 2
                                ),
                                "planned_power_kw": round(point.planned_kw, 2),
                                "requested_power_kw": round(point.requested_storage_kw, 2),
                                "physical_range": [
                                    _finite_or_label(control.physical_min_kw),
                                    _finite_or_label(control.physical_max_kw),
                                ],
                                "business_min_kw": _finite_or_label(business_min_kw),
                                "terminal_range": [
                                    _finite_or_label(control.terminal_min_kw),
                                    _finite_or_label(control.terminal_max_kw),
                                ],
                                "feasible_range": [
                                    _finite_or_label(feasible_min_kw),
                                    _finite_or_label(feasible_max_kw),
                                ],
                                "requested_outside_range": requested_outside_range,
                                "executed_power_kw": round(point.executed_kw, 2),
                                "planned_grid_import_kw": round(point.planned_grid_import_kw, 2),
                                "simulated_grid_import_kw": round(point.actual_grid_import_kw, 2),
                                "adjusted": abs(point.executed_kw - point.planned_kw) > 1e-4,
                                "reason_codes": point.reason_codes,
                            }
                        )
                        simulation_energy_kwh = control.next_energy_kwh
                    simulation = {
                        "day": plan.plan_date.isoformat(),
                        "scenario": "00:00-06:00 和 16:00-21:00 负荷上浮 60%；09:00-16:00 负荷上浮 25%、光伏下调 65%。",
                        "adjusted_points": sum(
                            abs(point.executed_kw - point.planned_kw) > 1e-4
                            for point in replay.points
                        ),
                        "rows": simulation_rows,
                    }
    finally:
        dispose_engine()

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(
            {
                "park_id": PARK_ID,
                "start_date": START_DATE.isoformat(),
                "end_date": END_DATE.isoformat(),
                "daily_summaries": daily_summaries,
                "reason_counts": dict(reason_counter),
                "rows": all_rows,
                "simulation": simulation,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Exported {len(all_rows)} rows to {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
