"""静态检查：禁止直接读取系统时间。

对应 docs/06 D-09。业务、算法、任务调度代码必须通过注入的 Clock 获取时间，
唯一例外是 energy_core/clock.py。

用法：uv run python scripts/check_clock_usage.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCAN_DIRS = ["apps", "packages"]
ALLOWED = {Path("packages/platform-core/src/energy_core/clock.py")}

PATTERNS = [
    (re.compile(r"\bdatetime\.now\s*\("), "datetime.now()"),
    (re.compile(r"\bdatetime\.utcnow\s*\("), "datetime.utcnow()"),
    (re.compile(r"\bdatetime\.today\s*\("), "datetime.today()"),
    (re.compile(r"\btime\.time\s*\("), "time.time()"),
    (re.compile(r"\bdate\.today\s*\("), "date.today()"),
]


def scan() -> list[str]:
    violations: list[str] = []
    for directory in SCAN_DIRS:
        for path in sorted((ROOT / directory).rglob("*.py")):
            relative = path.relative_to(ROOT)
            if Path(*relative.parts) in ALLOWED:
                continue
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                for pattern, label in PATTERNS:
                    if pattern.search(line):
                        violations.append(
                            f"{relative.as_posix()}:{lineno} 直接调用 {label}，"
                            f"请改用注入的 Clock（docs/06 D-09）"
                        )
    return violations


def main() -> int:
    violations = scan()
    if violations:
        print("发现直接读取系统时间的代码：\n", file=sys.stderr)
        for item in violations:
            print(f"  {item}", file=sys.stderr)
        print(f"\n共 {len(violations)} 处违规。", file=sys.stderr)
        return 1
    print("时钟使用检查通过：未发现直接读取系统时间的代码。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
