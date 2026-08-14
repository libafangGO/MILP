"""Prepare a CityLearn dataset under the project-local data directory.

Usage:
    uv run python scripts/prepare_citylearn_dataset.py
    uv run python scripts/prepare_citylearn_dataset.py --dataset baeda_3dem

The CityLearn package currently requires an older Python dependency set than the
main backend. This script uses uv's isolated Python 3.10 execution so the backend
can keep running on the project's normal Python while consuming plain CSV files.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = "baeda_3dem"
DEFAULT_OUTPUT = ROOT / "data" / "external" / "citylearn"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare project-local CityLearn CSV data.")
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    destination = args.output_dir / args.dataset
    if destination.exists() and not args.overwrite:
        print(f"CityLearn dataset already exists: {destination}")
        return 0
    if destination.exists():
        shutil.rmtree(destination)

    staging = Path(tempfile.gettempdir()) / "energy_citylearn_download"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    uv_workspace = Path(tempfile.gettempdir()) / "energy_citylearn_uv"
    uv_workspace.mkdir(parents=True, exist_ok=True)
    uv_executable = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv.exe")

    inline = (
        "from citylearn.data import DataSet\n"
        "from pathlib import Path\n"
        f"DataSet().copy({args.dataset!r}, {str(staging)!r})\n"
        "print(Path(" + repr(str(staging)) + ").resolve())\n"
    )
    command = [
        uv_executable,
        "run",
        "--directory",
        str(uv_workspace),
        "--python",
        "3.10",
        "--with",
        "citylearn",
        "python",
        "-c",
        inline,
    ]
    print(f"Downloading CityLearn dataset: {args.dataset}")
    subprocess.run(command, check=True)

    copied_dataset = staging / args.dataset
    if not copied_dataset.exists():
        nested = list(staging.glob(f"**/{args.dataset}"))
        if not nested:
            raise FileNotFoundError(f"CityLearn did not create expected dataset: {copied_dataset}")
        copied_dataset = nested[0]

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(copied_dataset, destination)
    print(f"CityLearn dataset ready: {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
