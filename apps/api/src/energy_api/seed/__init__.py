"""默认演示数据与种子写入。S1-03 起由迁移后的 bootstrap 流程调用。"""

from energy_api.seed.default_park import (
    DEFAULT_ASSETS,
    DEFAULT_GRID,
    DEFAULT_METER_POINTS,
    DEFAULT_PARK,
    DEFAULT_PARK_ID,
    DEFAULT_PV_SPEC,
    DEFAULT_STORAGE_SPEC,
    DEFAULT_TARIFF,
)
from energy_api.seed.seeder import seed_default_park

__all__ = [
    "DEFAULT_ASSETS",
    "DEFAULT_GRID",
    "DEFAULT_METER_POINTS",
    "DEFAULT_PARK",
    "DEFAULT_PARK_ID",
    "DEFAULT_PV_SPEC",
    "DEFAULT_STORAGE_SPEC",
    "DEFAULT_TARIFF",
    "seed_default_park",
]
