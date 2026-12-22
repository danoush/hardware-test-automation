"""Run a NanoVNA sweep and save its raw data and measurement metadata.

Usage: python scripts/bench_nanovna.py <label> <slot> [part]

The part, if given, can be an attenuator (e.g. thru) or a filter (e.g.
vlf120) from config/limits.toml. Each sweep's file records how it was made:
the slot, the calibration's fingerprint and settings, the code version and,
with a part, the limits it was graded against. The sweep is saved even if
grading fails.

main() takes the analyzer and the repo folder as arguments, so
tests/test_bench_nanovna.py can run it against replies captured from ours.
"""

import argparse
import dataclasses
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from time import perf_counter

import numpy as np

from analytics.grading import grade_part
from analytics.limits import AttenuatorLimits, FilterLimits, load_limits, part_limits
from core.calibration import save_calibration
from core.nanovna import NanoVNA, missing_cal_flags
from core.provenance import code_version, config_fingerprint
from core.sweep_file import save_sweep

REPO_ROOT = Path(__file__).resolve().parents[1]
# The sweep, which must land on the calibration's own frequency points.
START_HZ, STOP_HZ, POINTS = 50e3, 900e6, 101


def limits_metadata(limits: AttenuatorLimits | FilterLimits) -> dict[str, str]:
    """The limits as header lines, named like their fields in limits.toml:
    dB values as written (0, 0.15), bands as "low to high" in whole hertz."""
    metadata = {}
    for field in dataclasses.fields(limits):
        value = getattr(limits, field.name)
        if isinstance(value, tuple):
            metadata[field.name] = f"{value[0]:.0f} to {value[1]:.0f}"
        else:
            metadata[field.name] = f"{value:g}"
    return metadata


def main(
    argv: Sequence[str] | None = None,
    open_vna: Callable[[str], NanoVNA] = NanoVNA,
    repo_root: Path = REPO_ROOT,
) -> None:
    """Run one sweep. Tests pass in a fake NanoVNA and a temporary folder."""
    parser = argparse.ArgumentParser(description="Run NanoVNA bench sweep.")
    parser.add_argument("label", help="Test or measurement name (e.g., thru_check)")
    parser.add_argument(
        "slot",
        type=int,
        choices=range(5),
        metavar="slot",
        help="Saved calibration/recall slot number (0-4)",
    )
    parser.add_argument(
        "part",
        nargs="?",
        default=None,
        help="Optional part from config/limits.toml (e.g., thru or vlf120)",
    )
    args = parser.parse_args(argv)
    label = args.label
    slot = args.slot
    part = args.part  # None when no part is given

    config = None
    limits = None

    if part is not None:
        config = load_limits()
        limits = part_limits(config, part)

    with open_vna("COM3") as vna:
        try:
            recall_reply = vna._query(f"recall {slot}")
            if recall_reply:
                raise SystemExit(
                    f"Could not recall calibration slot {slot!r}: {recall_reply}"
                )

            firmware_version = vna.identify()
            print(firmware_version)

            cal_status = vna._query("cal")
            missing_cals = missing_cal_flags(cal_status)
            if missing_cals:
                raise SystemExit(
                    f"Missing calibration flags: {', '.join(sorted(missing_cals))}; "
                    f"raw calibration status: {cal_status!r}"
                )

            # The flags can't tell calibrations apart (the factory one sets all
            # six too), so record the calibration itself, and refuse settings
            # that would shift the data without any warning.
            calibration = vna.calibration()
            problems = calibration.setting_problems()
            if problems:
                raise SystemExit("Refusing to measure: " + "; ".join(problems) + ".")
            planned_hz = np.linspace(START_HZ, STOP_HZ, POINTS)
            if len(calibration.frequency_hz) != POINTS or not np.allclose(
                calibration.frequency_hz, planned_hz, rtol=0, atol=1.0
            ):
                raise SystemExit(
                    f"Slot {slot} was calibrated at other frequencies "
                    f"({calibration.frequency_hz[0]:.0f} to "
                    f"{calibration.frequency_hz[-1]:.0f} Hz, "
                    f"{len(calibration.frequency_hz)} points), so the sweep wouldn't "
                    "land on its calibrated points"
                )
            print(f"Calibration fingerprint: {calibration.fingerprint}")

            start = perf_counter()
            result = vna.measure(START_HZ, STOP_HZ, POINTS)
            end = perf_counter()
            print(f"Measurement took {end - start:.3f} seconds.")
            measurement_time = datetime.now().astimezone()

            metadata = {
                "label": label,
                "slot": str(slot),
                "cal_status": cal_status,
                "firmware_version": firmware_version,
                "time": measurement_time.isoformat(timespec="seconds"),
                "code_version": code_version(REPO_ROOT),
                **calibration.metadata(),
            }
            output_path = (
                repo_root
                / "data"
                / measurement_time.strftime("%Y-%m-%d")
                / f"{label}_{measurement_time.strftime('%H%M%S')}.csv"
            )
            try:
                if limits is not None:
                    metadata.update(
                        {
                            "part": part,
                            "limits_fingerprint": config_fingerprint(config),
                            **limits_metadata(limits),
                        }
                    )
                    grade = grade_part(result, limits)
                    grade_outcome = "PASS" if grade.passed else "FAIL"
                    metadata["result"] = grade_outcome
            finally:
                # The raw sweep is saved even if grading fails; the grading
                # error still stops the script, after this.
                save_sweep(output_path, result, metadata)
                print(f"Saved sweep to {output_path}")
            cal_path = (
                repo_root
                / "data"
                / "calibrations"
                / f"nanovna_{calibration.fingerprint}.csv"
            )
            cal_extra = {
                "first_seen": metadata["time"],
                "slot": str(slot),
                "firmware_version": firmware_version,
            }
            if save_calibration(cal_path, calibration.to_text(cal_extra)):
                print(f"New calibration: saved its error terms to {cal_path}")

            # Calculate S21 in dB (Insertion Loss / Attenuation)
            s21_db = 20 * np.log10(np.abs(result.s21))

            # Specify S21 in dB at 0.05 MHz, 450.025 MHz, and 900 MHz (given above, just isolated here)
            # Automatically pick 5 evenly-spaced sample points across the 101-point sweep
            num_samples = 5
            indices = np.linspace(
                0, len(result.frequency_hz) - 1, num_samples, dtype=int
            )
            s21_db_samples = s21_db[indices]

            # Calculate S11 in dB (Reflection / Return Loss)
            s11_db = 20 * np.log10(np.abs(result.s11))

            # Find the maximum (worst) S11 value across the sweep
            # (Since they are negative numbers, max() finds the number closest to 0 / least negative)
            worst_s11 = np.max(s11_db)

            print("S21 in dB:")
            for freq, db in zip(result.frequency_hz, s21_db):
                print(f"{freq / 1e6:8.3f} MHz: {db:.2f} dB")
            print("\nS21 samples at target frequencies:")
            for freq, val in zip(result.frequency_hz[indices], s21_db_samples):
                print(f"{freq / 1e6:8.3f} MHz: {val:.2f} dB")
            print(f"\nWorst S11 (Reflection):\n{worst_s11:.2f} dB")
            print("\nCalibration data:", cal_status)
            print("\nIF Bandwidth:", vna._query("bandwidth"))
            if limits is not None:
                print(f"\nLimits for {part}:")
                for name, value in limits_metadata(limits).items():
                    print(f"  {name}: {value}")
                print(f"{grade_outcome}: {grade.summary()}")
        finally:
            vna._query("resume")


if __name__ == "__main__":
    main()
