from __future__ import annotations

from scripts.run_stage1_acceptance import (
    AcceptanceReport,
    DailyAcceptanceResult,
    evaluate_daily_result,
    evaluate_report,
)


def test_daily_result_passes_only_when_plan_execution_and_benefit_are_valid() -> None:
    day = DailyAcceptanceResult(
        day="2026-08-05",
        plan_id="plan_001",
        plan_status="PUBLISHED_SIMULATION",
        point_count=96,
        execution_point_count=96,
        net_benefit_yuan=120.0,
    )

    assert evaluate_daily_result(day) == []

    broken = day.model_copy(update={"execution_point_count": 95, "net_benefit_yuan": -1.0})
    assert evaluate_daily_result(broken) == [
        "execution_point_count 必须为 96，实际 95",
        "net_benefit_yuan 必须为正，实际 -1.0",
    ]


def test_report_fails_when_any_day_fails() -> None:
    good_day = DailyAcceptanceResult(
        day="2026-08-05",
        plan_id="plan_001",
        plan_status="PUBLISHED_SIMULATION",
        point_count=96,
        execution_point_count=96,
        net_benefit_yuan=120.0,
    )
    bad_day = good_day.model_copy(update={"point_count": 95})

    report = evaluate_report(AcceptanceReport(run_days=2, days=[good_day, bad_day]))

    assert report.passed is False
    assert report.days[1].errors == ["point_count 必须为 96，实际 95"]
