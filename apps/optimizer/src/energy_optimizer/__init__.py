"""优化引擎。

实现见工作包 S1-06。约束校验器必须独立于建模代码复算物理量
（docs/07 ADR-005），这份重复是刻意为之，不得合并。
"""

from energy_optimizer.intraday import (
    IntradayOptimizationResult,
    IntradayOptimizationSolveError,
    solve_intraday_dispatch,
)
from energy_optimizer.model import OptimizationSolveError, solve_dispatch
from energy_optimizer.result import OptimizationResult

__version__ = "0.1.0"

__all__ = [
    "IntradayOptimizationResult",
    "IntradayOptimizationSolveError",
    "OptimizationResult",
    "OptimizationSolveError",
    "solve_dispatch",
    "solve_intraday_dispatch",
]
