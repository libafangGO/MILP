"""确保「禁止直接读取系统时间」这条红线本身有测试保护。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from check_clock_usage import scan  # noqa: E402


def test_no_direct_system_time_usage() -> None:
    violations = scan()
    assert violations == [], "发现直接读取系统时间的代码：\n" + "\n".join(violations)
