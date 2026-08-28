"""Causally replay the latest completed day-ahead plan for each historical day.

默认范围是已确认的 2026-01-01 至 2026-08-26。每个日期独立事务：
失败日会回滚并在摘要中列出，不影响已完成日期；日前计划和既有执行事实均不会被改写。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "apps" / "api" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "apps" / "api" / "src"))

from bootstrap import run_migrations  # noqa: E402

from energy_api.db.session import dispose_engine, init_engine, session_scope  # noqa: E402
from energy_api.repositories.optimization_repository import OptimizationRepository  # noqa: E402
from energy_api.services.historical_intraday_replay import replay_historical_plan  # noqa: E402
from energy_core.settings import get_settings  # noqa: E402

PARK_ID = "park_demo_001"
DEFAULT_START_DATE = date(2026, 1, 1)
DEFAULT_END_DATE = date(2026, 8, 26)


@dataclass(frozen=True)
class ReplayBatchSummary:
    plan_count: int
    completed_days: int
    completed_intervals: int
    failed_days: list[str]


def main() -> int:
    start_date, end_date, dry_run = _arguments(sys.argv[1:])
    settings = get_settings()
    run_migrations()
    init_engine(settings)
    try:
        with session_scope() as session:
            plan_refs = OptimizationRepository(session).latest_plan_refs_by_day(
                park_id=PARK_ID,
                start_date=start_date,
                end_date=end_date,
            )
        print(
            "历史日内回放目标："
            f"range={start_date.isoformat()}~{end_date.isoformat()}, "
            f"latest_plans={len(plan_refs)}, dry_run={dry_run}",
            flush=True,
        )
        if dry_run:
            return 0

        completed_days = 0
        completed_intervals = 0
        failed_days: list[str] = []
        for index, ref in enumerate(plan_refs, start=1):
            try:
                with session_scope() as session:
                    result = replay_historical_plan(
                        session=session,
                        park_id=PARK_ID,
                        plan_id=ref.plan_id,
                        plan_date=ref.plan_date,
                    )
                completed_days += 1
                completed_intervals += result.interval_count
                print(
                    f"[{index}/{len(plan_refs)}] {ref.plan_date.isoformat()} "
                    f"plan={ref.plan_id} intervals={result.interval_count}",
                    flush=True,
                )
            except Exception as exc:
                failed_days.append(f"{ref.plan_date.isoformat()}:{type(exc).__name__}")
                print(
                    f"[{index}/{len(plan_refs)}] {ref.plan_date.isoformat()} "
                    f"FAILED {type(exc).__name__}: {exc}",
                    flush=True,
                )
        summary = ReplayBatchSummary(
            plan_count=len(plan_refs),
            completed_days=completed_days,
            completed_intervals=completed_intervals,
            failed_days=failed_days,
        )
        print(
            "历史日内回放完成："
            f"plans={summary.plan_count}, completed_days={summary.completed_days}, "
            f"completed_intervals={summary.completed_intervals}, "
            f"failed_days={','.join(summary.failed_days) if summary.failed_days else 'none'}",
            flush=True,
        )
        return 1 if failed_days else 0
    finally:
        dispose_engine()


def _arguments(args: list[str]) -> tuple[date, date, bool]:
    dry_run = "--dry-run" in args
    positional = [value for value in args if value != "--dry-run"]
    if len(positional) > 2:
        raise SystemExit("用法：replay_historical_intraday.py [start_date] [end_date] [--dry-run]")
    start_date = date.fromisoformat(positional[0]) if positional else DEFAULT_START_DATE
    end_date = date.fromisoformat(positional[1]) if len(positional) == 2 else DEFAULT_END_DATE
    if start_date > end_date:
        raise SystemExit("start_date 不能晚于 end_date")
    return start_date, end_date, dry_run


if __name__ == "__main__":
    raise SystemExit(main())
