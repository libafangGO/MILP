"""初始化数据库：执行迁移并写入默认园区。

用法：uv run python scripts/bootstrap.py
重复执行安全：迁移幂等，种子已存在时跳过。
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from energy_api.db.session import dispose_engine, init_engine, session_scope
from energy_api.seed import seed_default_park
from energy_core.settings import get_settings

ROOT = Path(__file__).resolve().parent.parent


def run_migrations() -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")


def main() -> int:
    settings = get_settings()
    print(f"数据库：{settings.database_url}")

    run_migrations()
    print("迁移完成")

    init_engine(settings)
    try:
        with session_scope() as session:
            created = seed_default_park(session)
    finally:
        dispose_engine()

    print("默认园区已写入" if created else "默认园区已存在，跳过种子")
    return 0


if __name__ == "__main__":
    sys.exit(main())
