"""Usage: python scripts/mismatch_check.py <part> <folder> <pattern> --thru <pattern>
       [--calibration <record>] [--band <low_hz> <high_hz>]

Checks saved attenuator sweeps against the model of the NanoVNA's uncorrected
port-2 mismatch (analytics/mismatch.py) and shows what the offline
enhanced-response correction does to them. No hardware needed.

Port 2's reflection is the mean S11 of the thru checks matching --thru in the
same folder; a thru check that fails the thru limits is skipped. The
calibration record is --calibration, or the one in data/calibrations/ that the
files' cal_fingerprint names. Files saved before Dec 15 record no fingerprint,
so they're matched to the record by slot only, and the output says so; that
can't catch an older calibration in the same slot (on Nov 19, thru_115311 was
taken on slot 2's previous calibration, so leave it out).

The Nov 19 pads, for example:

    python scripts/mismatch_check.py pad_20db data/2026-11-19 "pad_20db_run*.csv"
        --thru "thru_1[23]*.csv" --calibration data/calibrations/nanovna_0ae4dddd085c.csv
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from analytics.grading import grade_part
from analytics.limits import AttenuatorLimits, load_limits, part_limits
from analytics.mismatch import (
    enhanced_response,
    response_error_db,
    thru_follows_enhanced_response,
)
from core.calibration import NanoVNACalibrationRecord, load_nanovna_calibration
from core.sweep_file import load_sweep
from core.vna import SweepResult

REPO_ROOT = Path(__file__).resolve().parents[1]
# Thru checks that correlate with enhanced response's pattern above this look
# like it was on (it gives about 1; ours give -0.24 to +0.04).
ENHANCED_RESPONSE_R = 0.5

SavedSweep = tuple[str, SweepResult, dict[str, str]]  # (file name, sweep, metadata)


def main(argv: Sequence[str] | None = None, repo_root: Path = REPO_ROOT) -> None:
    """Run the check. Tests pass in where data/calibrations/ is."""
    parser = argparse.ArgumentParser(
        description="Check attenuator sweeps against the port-2 mismatch model."
    )
    parser.add_argument(
        "part", help="an attenuator in config/limits.toml, e.g. pad_20db"
    )
    parser.add_argument("folder", help="folder of saved sweeps, e.g. data/2026-11-19")
    parser.add_argument("pattern", help='the part\'s sweeps, e.g. "pad_20db_run*.csv"')
    parser.add_argument(
        "--thru",
        required=True,
        help='thru checks in that folder, e.g. "thru_1[23]*.csv"',
    )
    parser.add_argument(
        "--calibration",
        help="the calibration record (default: the one the files' cal_fingerprint names)",
    )
    parser.add_argument(
        "--band",
        nargs=2,
        type=float,
        metavar=("LOW_HZ", "HIGH_HZ"),
        help="the frequencies to report on (default: the part's band)",
    )
    args = parser.parse_args(argv)

    config = load_limits()
    limits = part_limits(config, args.part)
    if not isinstance(limits, AttenuatorLimits):
        raise SystemExit(
            f"{args.part} isn't an attenuator: the model assumes a matched part"
        )
    thru_limits = part_limits(config, "thru")

    folder = Path(args.folder)
    sweeps = load_files(folder, args.pattern)
    thrus = load_files(folder, args.thru)
    if args.calibration:
        record_path = Path(args.calibration)
    else:
        record_path = find_record(sweeps + thrus, repo_root)
    record = load_nanovna_calibration(record_path)
    fingerprint = record.metadata["cal_fingerprint"]
    unmarked = sum(check_file(saved, record) for saved in sweeps + thrus)
    print(f"Calibration {fingerprint} (slot {record.metadata.get('slot', '?')})")
    if unmarked:
        print(
            f"{unmarked} files record no fingerprint (saved before Dec 15): matched by slot only"
        )

    source_match = record.terms["source_match"]
    used, r_values = [], []
    for name, sweep, _ in thrus:
        grade = grade_part(sweep, thru_limits)
        r = thru_follows_enhanced_response(sweep.s11, sweep.s21, source_match)
        if grade.passed:
            used.append(sweep)
            r_values.append(r)
            continue
        note = f"{name}: skipped, fails the thru limits ({grade.summary()})"
        if r > ENHANCED_RESPONSE_R:  # on our calibration it pushes a thru past 0.15 dB
            note += f"; it follows enhanced response's pattern (r = {r:+.2f}), so that may be on"
        print(note)
    if not used:
        raise SystemExit(
            "No thru check passes the thru limits, so port 2's reflection is unknown"
        )
    r_on = float(np.mean(r_values))
    if r_on > ENHANCED_RESPONSE_R:
        raise SystemExit(
            f"The thru checks follow the pattern enhanced response leaves (r = {r_on:+.2f}): "
            "it looks on, and this correction would apply it twice"
        )
    load_match = np.mean([t.s11 for t in used], axis=0)
    frequency_hz = record.frequency_hz
    peak = int(np.argmax(np.abs(load_match)))
    print(
        f"Port 2's reflection: the mean S11 of {len(used)} thru checks, largest "
        f"{20 * np.log10(abs(load_match[peak])):.1f} dB at {frequency_hz[peak] / 1e6:.3f} MHz"
    )
    print(
        f"Enhanced response looks off: the thru checks follow its pattern with r = {r_on:+.2f}"
    )

    low, high = args.band if args.band else limits.band_hz
    band = (frequency_hz >= low) & (frequency_hz <= high)
    if not frequency_hz[0] <= low < high <= frequency_hz[-1] or band.sum() < 3:
        raise SystemExit(
            f"The band must lie within the sweep ({frequency_hz[0]:g} to "
            f"{frequency_hz[-1]:g} Hz) and hold at least 3 points"
        )
    nominal_db = limits.nominal_db
    print(
        f"{args.part}: nominal {nominal_db:g} dB, {low / 1e6:.3f} to {high / 1e6:.3f} MHz; "
        "errors are measured loss minus nominal"
    )
    for name, sweep, _ in sweeps:
        error = -20 * np.log10(np.abs(sweep.s21)) - nominal_db
        corrected = enhanced_response(sweep.s11, sweep.s21, source_match, load_match)
        error_corrected = -20 * np.log10(np.abs(corrected)) - nominal_db
        predicted = -response_error_db(source_match, load_match, sweep.s21)
        print(f"{name} (at {frequency_hz[0] / 1e6:.3f} MHz: {error[0]:+.3f} dB)")
        print(f"  as measured: {describe(error, frequency_hz, band)}")
        print(f"  corrected:   {describe(error_corrected, frequency_hz, band)}")
        r = np.corrcoef(error[band], predicted[band])[0, 1]
        print(
            f"  model: predicts {predicted[band].min():+.3f} to "
            f"{predicted[band].max():+.3f} dB, r = {r:+.2f}"
        )


def load_files(folder: Path, pattern: str) -> list[SavedSweep]:
    """Every sweep in `folder` matching `pattern`, sorted by name."""
    files = sorted(folder.glob(pattern))
    if not files:
        raise SystemExit(f"No files match {pattern!r} in {folder}")
    return [(file.name, *load_sweep(file)) for file in files]


def find_record(files: list[SavedSweep], repo_root: Path) -> Path:
    """The record in data/calibrations/ that all the files' fingerprints name."""
    fingerprints = set()
    for name, _, metadata in files:
        if "cal_fingerprint" not in metadata:
            raise SystemExit(
                f"{name} records no calibration fingerprint (saved before Dec 15), "
                "so pass --calibration"
            )
        fingerprints.add(metadata["cal_fingerprint"])
    if len(fingerprints) > 1:
        raise SystemExit(
            f"The files were taken on more than one calibration: {', '.join(sorted(fingerprints))}"
        )
    return repo_root / "data" / "calibrations" / f"nanovna_{fingerprints.pop()}.csv"


def check_file(saved: SavedSweep, record: NanoVNACalibrationRecord) -> bool:
    """Refuse a file swept at other frequencies or on another calibration.

    Returns:
        True if the file records no fingerprint, so only its slot was checked.
    """
    name, sweep, metadata = saved
    fingerprint = record.metadata["cal_fingerprint"]
    if not np.array_equal(sweep.frequency_hz, record.frequency_hz):
        raise SystemExit(
            f"{name} was swept at other frequencies than calibration {fingerprint}"
        )
    if "cal_fingerprint" in metadata:
        if metadata["cal_fingerprint"] != fingerprint:
            raise SystemExit(
                f"{name} was taken on calibration {metadata['cal_fingerprint']}, "
                f"not {fingerprint}"
            )
        return False
    slot = record.metadata.get("slot")
    if metadata.get("slot") != slot:
        raise SystemExit(
            f"{name} was taken on slot {metadata.get('slot')}, and calibration "
            f"{fingerprint} is slot {slot}'s"
        )
    return True


def describe(error: np.ndarray, frequency_hz: np.ndarray, band: np.ndarray) -> str:
    """The band's mean, worst point (sign kept) and spread, in words."""
    in_band = error[band]
    worst = int(np.argmax(np.abs(in_band)))
    return (
        f"mean {in_band.mean():+.3f}, worst {in_band[worst]:+.3f} at "
        f"{frequency_hz[band][worst] / 1e6:.3f} MHz, spread {np.ptp(in_band):.3f} dB"
    )


if __name__ == "__main__":
    main()
