"""Usage: python scripts/thru_trend.py <folder> <pattern>

Shows how saved thru checks move over time, with no hardware: one row per
file, in the order they were measured, with the mean |S21| in four bands, in
dB (0 is right). Made for the Dec 28 warm-up log:

    python scripts/thru_trend.py data/2026-12-28 "warmup_*.csv"

It only reads graded thru checks that record a calibration fingerprint, and it
refuses checks on different calibrations (a calibration change would look like
drift) or swept at different frequencies.
"""

import argparse
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import numpy as np

from core.sweep_file import load_sweep
from core.vna import SweepResult

# (column, lowest Hz, highest Hz), both included. On our 101-point sweep the
# second band is 9.05-297.03 MHz: below the 300 MHz switch to harmonic mode.
BANDS = (
    ("50 kHz", 50e3, 50e3),
    ("<300 MHz", 100e3, 299e6),
    ("300-676 MHz", 300e6, 676e6),
    ("700-900 MHz", 700e6, 900e6),
)


def band_means_db(sweep: SweepResult) -> list[float]:
    """Mean |S21| in dB in each of BANDS (NaN where a band has no points)."""
    s21_db = 20 * np.log10(np.abs(sweep.s21))
    means = []
    for _, low_hz, high_hz in BANDS:
        in_band = (sweep.frequency_hz >= low_hz) & (sweep.frequency_hz <= high_hz)
        means.append(float(s21_db[in_band].mean()) if in_band.any() else float("nan"))
    return means


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Show saved thru checks over time.")
    parser.add_argument("folder", help="folder of saved sweeps, e.g. data/2026-12-28")
    parser.add_argument("pattern", help='the thru checks, e.g. "warmup_*.csv"')
    args = parser.parse_args(argv)

    files = sorted(Path(args.folder).glob(args.pattern))
    if not files:
        raise SystemExit(f"No files match {args.pattern!r} in {args.folder}")

    checks = []  # (time, file name, sweep, metadata)
    for file in files:
        sweep, metadata = load_sweep(file)
        part = metadata.get("part")
        if part != "thru":
            raise SystemExit(
                f"{file.name} isn't a graded thru check (part: {part or 'none'})"
            )
        if "cal_fingerprint" not in metadata:
            raise SystemExit(
                f"{file.name} records no calibration fingerprint (saved before "
                "Dec 15), so it can't be shown to share a calibration with the others"
            )
        checks.append(
            (datetime.fromisoformat(metadata["time"]), file.name, sweep, metadata)
        )
    checks.sort(key=lambda check: check[0])

    counts: dict[str, int] = {}
    for _, _, _, metadata in checks:
        fingerprint = metadata["cal_fingerprint"]
        counts[fingerprint] = counts.get(fingerprint, 0) + 1
    if len(counts) > 1:
        listed = ", ".join(
            f"{fingerprint}: {count} file{'s' if count > 1 else ''}"
            for fingerprint, count in sorted(counts.items())
        )
        raise SystemExit(
            f"These thru checks were measured on {len(counts)} calibrations "
            f"({listed}); a trend across calibrations would mix a calibration "
            "change with drift"
        )

    first_time, first_name, first_sweep, _ = checks[0]
    for _, name, sweep, _ in checks[1:]:
        if not np.array_equal(sweep.frequency_hz, first_sweep.frequency_hz):
            raise SystemExit(f"{name} was swept at other frequencies than {first_name}")

    last_time = checks[-1][0]
    if last_time.date() == first_time.date():
        until = f"{last_time:%H:%M:%S}"
    else:
        until = f"{last_time:%Y-%m-%d %H:%M:%S}"
    print(
        f"Calibration {checks[0][3]['cal_fingerprint']}: {len(checks)} thru "
        f"checks, {first_time:%Y-%m-%d %H:%M:%S} to {until}; mean |S21| in dB, "
        "0 is right"
    )
    columns = [label for label, _, _ in BANDS]
    print(
        "time      minutes  IF bandwidth  result  "
        + "  ".join(f"{column:>11}" for column in columns)
    )
    for time, _, sweep, metadata in checks:
        minutes = (time - first_time).total_seconds() / 60
        bandwidth = f"{metadata.get('if_bandwidth_hz', '?')} Hz"
        result = metadata.get("result", "-")
        means = "  ".join(f"{mean:>+11.3f}" for mean in band_means_db(sweep))
        print(f"{time:%H:%M:%S}  {minutes:7.1f}  {bandwidth:>12}  {result:<6}  {means}")


if __name__ == "__main__":
    main()
