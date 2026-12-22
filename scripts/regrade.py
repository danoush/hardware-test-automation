"""Usage: python scripts/regrade.py <part> <folder> <pattern>.

Grades saved sweeps against the part's limits in config/limits.toml, without
hardware. The part can be an attenuator (e.g. thru, pad_3db) or a filter
(e.g. vlf120).
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from analytics.grading import grade_part
from analytics.limits import load_limits, part_limits
from core.sweep_file import load_sweep


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Regrade NanoVNA bench sweep.")
    parser.add_argument(
        "part", help="part name from config/limits.toml, e.g. thru or vlf120"
    )
    parser.add_argument("folder", help="folder of saved sweeps, e.g. data/2026-11-19")
    parser.add_argument("pattern", help='file pattern, e.g. "thru_*.csv"')

    args = parser.parse_args(argv)
    part = args.part
    folder = args.folder
    pattern = args.pattern
    config = load_limits()
    limits = part_limits(config, part)
    file_list = sorted(Path(folder).glob(pattern))
    if not file_list:
        raise SystemExit(f"No files match {pattern!r} in {folder}")
    pass_count = 0
    fail_count = 0

    for file in file_list:
        sweep, _ = load_sweep(file)
        grade = grade_part(sweep, limits)
        grade_outcome = "PASS" if grade.passed else "FAIL"
        pass_count += grade.passed
        print(f"{file.name}  {grade_outcome}  {grade.summary()}")

    fail_count = len(file_list) - pass_count
    print(f"{pass_count} PASS, {fail_count} FAIL")


if __name__ == "__main__":
    main()
