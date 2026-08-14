"""默认欧洲演示园区。

当前后端采用欧洲 CityLearn + ENTSO-E 风格模拟数据。
金额字段名仍沿用既有 API 的 yuan 后缀，值按 EUR 口径解释，待后续契约升级统一重命名。
"""

from __future__ import annotations

from datetime import date, datetime, time

from energy_core.timegrid import PARK_TIMEZONE
from energy_domain import (
    Asset,
    AssetType,
    GridConnection,
    MeterPoint,
    MetricCode,
    Park,
    PvSpec,
    Scenario,
    ScenarioParameters,
    StorageSpec,
    TariffLabel,
    TariffPeriod,
    TariffPlan,
)

DEFAULT_PARK_ID = "park_demo_001"
_EFFECTIVE_FROM = datetime(2025, 1, 1, tzinfo=PARK_TIMEZONE)

DEFAULT_PARK = Park(
    id=DEFAULT_PARK_ID,
    code="EU-DE-LU-001",
    name="德国 DE-LU 演示工商业园区",
    timezone="Europe/Berlin",
)

DEFAULT_GRID = GridConnection(
    id="grid_demo_001",
    park_id=DEFAULT_PARK_ID,
    capacity_kw=6000.0,
    export_limit_kw=500.0,
)

STORAGE_ASSET = Asset(
    id="asset_storage_001",
    park_id=DEFAULT_PARK_ID,
    type=AssetType.STORAGE,
    name="储能系统 #1",
    rated_power_kw=2000.0,
    effective_from=_EFFECTIVE_FROM,
)

PV_ASSET = Asset(
    id="asset_pv_001",
    park_id=DEFAULT_PARK_ID,
    type=AssetType.PV,
    name="屋顶光伏",
    rated_power_kw=2000.0,
    effective_from=_EFFECTIVE_FROM,
)

LOAD_ASSET = Asset(
    id="asset_load_001",
    park_id=DEFAULT_PARK_ID,
    type=AssetType.LOAD,
    name="园区总负荷",
    rated_power_kw=5000.0,
    effective_from=_EFFECTIVE_FROM,
)

DEFAULT_STORAGE_SPEC = StorageSpec(
    asset_id=STORAGE_ASSET.id,
    capacity_kwh=4000.0,
    soc_min_percent=10.0,
    soc_max_percent=90.0,
    eta_charge=0.95,
    eta_discharge=0.95,
    max_charge_kw=2000.0,
    max_discharge_kw=2000.0,
    degradation_cost_per_kwh=0.015,
)

DEFAULT_PV_SPEC = PvSpec(
    asset_id=PV_ASSET.id,
    installed_kwp=2000.0,
    inverter_limit_kw=1800.0,
)

DEFAULT_TARIFF = TariffPlan(
    id="tariff_eu_de_lu_demo_2026",
    park_id=DEFAULT_PARK_ID,
    name="DE-LU 演示日前电价（EUR/kWh）",
    export_price_yuan_per_kwh=0.06,
    is_demo=True,
    effective_from=date(2020, 1, 1),
    source="SEED",
    periods=[
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.VALLEY,
            start_time=time(0, 0),
            end_time=time(6, 0),
            price_yuan_per_kwh=0.08,
        ),
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.FLAT,
            start_time=time(6, 0),
            end_time=time(8, 0),
            price_yuan_per_kwh=0.16,
        ),
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.PEAK,
            start_time=time(8, 0),
            end_time=time(11, 0),
            price_yuan_per_kwh=0.24,
        ),
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.FLAT,
            start_time=time(11, 0),
            end_time=time(17, 0),
            price_yuan_per_kwh=0.14,
        ),
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.PEAK,
            start_time=time(17, 0),
            end_time=time(19, 0),
            price_yuan_per_kwh=0.28,
        ),
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.SHARP,
            start_time=time(19, 0),
            end_time=time(21, 0),
            price_yuan_per_kwh=0.36,
        ),
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.PEAK,
            start_time=time(21, 0),
            end_time=time(22, 0),
            price_yuan_per_kwh=0.24,
        ),
        TariffPeriod(
            plan_id="tariff_eu_de_lu_demo_2026",
            label=TariffLabel.FLAT,
            start_time=time(22, 0),
            end_time=time(0, 0),
            price_yuan_per_kwh=0.12,
        ),
    ],
)

DEFAULT_ASSETS = [STORAGE_ASSET, PV_ASSET, LOAD_ASSET]

# external_code 为演示用的外部系统编码示例，真实接入时按实际 EMS/电表编码更新
DEFAULT_METER_POINTS = [
    MeterPoint(
        id="mp_load_total",
        asset_id=LOAD_ASSET.id,
        code="park.load.total",
        metric=MetricCode.PARK_LOAD_TOTAL,
        unit="kW",
        external_code="EMS.PARK.LOAD.TOTAL",
    ),
    MeterPoint(
        id="mp_pv_power",
        asset_id=PV_ASSET.id,
        code="pv.power.active",
        metric=MetricCode.PV_POWER_ACTIVE,
        unit="kW",
        external_code="EMS.PV.P",
    ),
    MeterPoint(
        id="mp_grid_import",
        asset_id=LOAD_ASSET.id,
        code="grid.power.import",
        metric=MetricCode.GRID_POWER_IMPORT,
        unit="kW",
        external_code="METER.GRID.IMPORT",
    ),
    MeterPoint(
        id="mp_grid_export",
        asset_id=LOAD_ASSET.id,
        code="grid.power.export",
        metric=MetricCode.GRID_POWER_EXPORT,
        unit="kW",
        external_code="METER.GRID.EXPORT",
    ),
    MeterPoint(
        id="mp_storage_power",
        asset_id=STORAGE_ASSET.id,
        code="storage.power",
        metric=MetricCode.STORAGE_POWER,
        unit="kW",
        external_code="BMS.P",
    ),
    MeterPoint(
        id="mp_storage_soc",
        asset_id=STORAGE_ASSET.id,
        code="storage.soc",
        metric=MetricCode.STORAGE_SOC,
        unit="%",
        external_code="BMS.SOC",
    ),
    MeterPoint(
        id="mp_weather_irradiance",
        asset_id=PV_ASSET.id,
        code="weather.irradiance",
        metric=MetricCode.WEATHER_IRRADIANCE,
        unit="W/m2",
        external_code="WEATHER.GHI",
    ),
    MeterPoint(
        id="mp_weather_temperature",
        asset_id=PV_ASSET.id,
        code="weather.temperature",
        metric=MetricCode.WEATHER_TEMPERATURE,
        unit="C",
        external_code="WEATHER.TEMP",
    ),
    MeterPoint(
        id="mp_weather_cloud_cover",
        asset_id=PV_ASSET.id,
        code="weather.cloud_cover",
        metric=MetricCode.WEATHER_CLOUD_COVER,
        unit="%",
        external_code="WEATHER.CLOUD",
    ),
]

DEFAULT_SCENARIOS = [
    Scenario(
        id="scn_S01",
        name="DE-LU 正常工作日",
        description="德国工作日负荷、晴间多云、DE-LU 演示日前电价",
        is_builtin=True,
        seed=3101,
        parameters=ScenarioParameters(weather_type="PARTLY_CLOUDY"),
    ),
    Scenario(
        id="scn_S02",
        name="DE-LU 高温高负荷",
        description="欧洲夏季高温，园区制冷负荷显著增加",
        is_builtin=True,
        seed=3102,
        parameters=ScenarioParameters(
            weather_type="HOT_CLEAR",
            temperature_offset_c=8.0,
            load_growth_factor=1.08,
        ),
    ),
    Scenario(
        id="scn_S03",
        name="DE-LU 高光伏日",
        description="低云量，光伏接近满发",
        is_builtin=True,
        seed=3103,
        parameters=ScenarioParameters(weather_type="CLEAR"),
    ),
    Scenario(
        id="scn_S04",
        name="DE-LU 阴雨骤降",
        description="云团导致光伏短时大幅下降",
        is_builtin=True,
        seed=3104,
        parameters=ScenarioParameters(weather_type="RAINY_DROP"),
    ),
    Scenario(
        id="scn_S05",
        name="DE-LU 预测偏差日",
        description="预留给欧洲日前预测偏差评估的演示场景",
        is_builtin=True,
        seed=3105,
        parameters=ScenarioParameters(
            weather_type="PARTLY_CLOUDY",
            tariff_plan_id="tariff_eu_de_lu_demo_2026",
        ),
    ),
    Scenario(
        id="scn_S06",
        name="DE-LU 储能降额",
        description="储能可用容量与功率下降",
        is_builtin=True,
        seed=3106,
        parameters=ScenarioParameters(
            weather_type="PARTLY_CLOUDY",
            storage_available_capacity_ratio=0.65,
            storage_available_power_ratio=0.55,
        ),
    ),
]
