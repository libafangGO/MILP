from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from energy_core.timegrid import PARK_TIMEZONE


def write_minimal_citylearn_dataset(dataset_dir: Path) -> Path:
    dataset_dir.mkdir(parents=True)
    building_header = (
        "Month,Hour,Day Type,Daylight Savings Status,"
        "Equipment Electric Power [kWh],Solar Generation [W/kW]\n"
    )
    weather_header = (
        "Outdoor Drybulb Temperature [C],"
        "Diffuse Solar Radiation [W/m2],Direct Solar Radiation [W/m2]\n"
    )
    pricing_header = "Electricity Pricing [$/kWh]\n"
    building_rows: list[str] = []
    weather_rows: list[str] = []
    pricing_rows: list[str] = []
    for hour in range(24):
        daylight = max(0.0, 1.0 - abs(hour - 12) / 6.0)
        load = 40.0 + (60.0 if 8 <= hour < 18 else 10.0)
        building_rows.append(f"8,{hour},3,0,{load:.3f},{700.0 * daylight:.3f}\n")
        weather_rows.append(
            f"{18.0 + daylight * 7.0:.3f},"
            f"{120.0 * daylight:.3f},{620.0 * daylight:.3f}\n"
        )
        price = 0.09 if hour < 6 else 0.30 if 18 <= hour < 22 else 0.16
        pricing_rows.append(f"{price:.3f}\n")

    (dataset_dir / "Building_1.csv").write_text(
        building_header + "".join(building_rows), encoding="utf-8"
    )
    (dataset_dir / "weather.csv").write_text(
        weather_header + "".join(weather_rows), encoding="utf-8"
    )
    (dataset_dir / "pricing.csv").write_text(
        pricing_header + "".join(pricing_rows), encoding="utf-8"
    )
    (dataset_dir / "schema.json").write_text(
        '{"buildings":{"Building_1":{"pv":{"nominal_power":5.0}}}}',
        encoding="utf-8",
    )
    return dataset_dir


@pytest.fixture(autouse=True)
def citylearn_test_dataset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    dataset_dir = write_minimal_citylearn_dataset(
        tmp_path / "baeda_3dem"
    )
    monkeypatch.setenv("ENERGY_CITYLEARN_DATASET_DIR", str(dataset_dir))
    yield dataset_dir


@pytest.fixture
def sim_start() -> datetime:
    """阶段一默认演示日的起点。"""
    return datetime(2026, 8, 5, 0, 0, tzinfo=PARK_TIMEZONE)


class FakeMonotonic:
    """可控的单调时钟，用于确定性地测试倍速推进。"""

    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value

    def tick(self, seconds: float) -> None:
        self.value += seconds


@pytest.fixture
def fake_monotonic() -> FakeMonotonic:
    return FakeMonotonic()


@pytest.fixture
def db_session(tmp_path: Path) -> Iterator[Session]:
    """独立的临时数据库会话。

    单元与契约测试用 SQLite 保持零依赖；PostgreSQL 专属的 hypertable
    在迁移中按方言跳过，另由集成测试覆盖。
    """
    from energy_api.db.models import Base
    from energy_api.db.session import dispose_engine, init_engine, session_scope
    from energy_core.settings import Settings

    settings = Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}")  # type: ignore[arg-type]
    engine = init_engine(settings)
    Base.metadata.create_all(engine)

    with session_scope() as session:
        yield session

    dispose_engine()


@pytest.fixture
def seeded_session(db_session: Session) -> Session:
    """已写入默认园区的会话。"""
    from energy_api.seed import seed_default_park

    seed_default_park(db_session)
    db_session.flush()
    return db_session


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """带独立数据库与默认园区种子的 API 客户端。"""
    from energy_api.db.models import Base
    from energy_api.db.session import get_engine, session_scope
    from energy_api.main import create_app
    from energy_api.seed import seed_default_park
    from energy_core.settings import get_settings

    monkeypatch.setenv("ENERGY_DATABASE_URL", f"sqlite:///{tmp_path / 'api.db'}")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as test_client:
        Base.metadata.create_all(get_engine())
        with session_scope() as session:
            seed_default_park(session)
        yield test_client

    get_settings.cache_clear()


@pytest.fixture
def seed_telemetry() -> Iterator[Callable[[date, int], None]]:
    """返回向当前测试库预置 CityLearn 遥测的辅助函数。

    替代已移除的 `/scenarios/{id}:run` 数据预置路径。
    """
    from energy_api.db.session import session_scope
    from energy_api.repositories import TelemetryRepository
    from energy_simulator import default_scenario, generate_scenario_telemetry

    def _seed(start_date: date, days: int) -> None:
        batch = generate_scenario_telemetry(default_scenario(), start_date, days)
        with session_scope() as session:
            TelemetryRepository(session).upsert_many(batch.points)

    yield _seed
