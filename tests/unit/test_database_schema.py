from __future__ import annotations

from energy_api.db.models import (
    BenefitResultRow,
    IntradayDispatchProposalPointRow,
    IntradayOptimizationRunRow,
    TelemetryRow,
)


def test_telemetry_source_column_accepts_citylearn_dataset_source_marker() -> None:
    source_column = TelemetryRow.__table__.c.source
    length = getattr(source_column.type, "length", None)

    assert length is not None
    assert length >= len("CITYLEARN:baeda_3dem:scn_S01")


def test_benefit_result_persists_start_counts_and_costs() -> None:
    columns = BenefitResultRow.__table__.c

    assert {"charge_start_count", "discharge_start_count"} <= set(columns.keys())
    assert {
        "charge_start_cost_yuan",
        "discharge_start_cost_yuan",
        "storage_start_cost_yuan",
    } <= set(columns.keys())


def test_intraday_runs_are_separate_from_day_ahead_dispatch_points() -> None:
    run_columns = IntradayOptimizationRunRow.__table__.c
    point_columns = IntradayDispatchProposalPointRow.__table__.c

    assert {"park_id", "base_plan_id", "snapshot_id", "issue_time", "data_cutoff_time"} <= set(
        run_columns.keys()
    )
    assert {"run_id", "ts", "charge_kw", "discharge_kw", "day_ahead_deviation_kw"} <= set(
        point_columns.keys()
    )


def test_intraday_execution_decision_has_request_provenance_columns() -> None:
    from energy_api.db.models import IntradayExecutionDecisionRow

    columns = IntradayExecutionDecisionRow.__table__.c
    assert {"base_plan_id", "ts", "requested_storage_kw", "controller_command_kw"} <= set(
        columns.keys()
    )
