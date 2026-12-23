"""Measure a signal's harmonics with the tinySA, saving every raw scan.

Usage:
    python scripts/bench_tinysa.py <label> [port] <fundamental_mhz> --lna off
        [--atten-check] [--harmonics 7] [--atten-db 10] [--rbw-khz 30]
        [--span-mhz 2] [--points 201]

Without a port, the script finds the tinySA itself: it asks every port with
the tinySA's and NanoVNA's shared USB ID for "info" (core/serial_shell.py's
find_port). With a port, it uses that one, and the driver still refuses
anything there that isn't a tinySA Ultra.

For each harmonic n = 1 .. --harmonics, scan a narrow window (--span-mhz wide,
--points points) centered on n times the fundamental. Each scan is saved to
data/<date>/<label>_<time>/ the moment it arrives, before any analysis, so a
later failure can't lose it. Then report each harmonic's peak in dBm and in
dBc (dB relative to the fundamental).

With --atten-check, every scan is repeated with 10 dB more input attenuation,
and each line's move relative to the fundamental says whether it's real or
made inside the analyzer (see analytics/harmonics.py).

Before measuring, the script sets the external gain (--ext-gain-db, default
0), which the tinySA can't report, and reads the calibration. Every scan
records the calibration's fingerprint, the code version and how long the scan
took, and the first run with a new calibration saves its tables to
data/calibrations/tinysa_<fingerprint>.csv.
"""

import argparse
import csv
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from time import perf_counter

from analytics.harmonics import (
    attenuation_verdict,
    find_peak,
    level_at,
    noise_floor_dbm,
    scans_disagree,
)
from core.calibration import save_calibration
from core.provenance import code_version
from core.scan_file import save_scan
from core.serial_shell import find_port, shell_ports
from core.spectrum_analyzer import SpectrumAnalyzer, SpectrumScan
from core.tinysa import EXT_GAIN_RANGE_DB, MAX_ATTENUATION_DB, TinySA

REPO_ROOT = Path(__file__).resolve().parents[1]
ATTEN_STEP_DB = 10
# A scan this slow gets a note on screen. Dec 14 to 16, 14 scans took about
# 6 s in all; one stalled scan on Dec 16 took over 30 s.
SLOW_SCAN_S = 5.0


def main(
    argv: Sequence[str] | None = None,
    open_analyzer: Callable[[str], SpectrumAnalyzer] = TinySA,
    data_root: Path = REPO_ROOT / "data",
    list_ports: Callable[[], list[str]] = shell_ports,
) -> None:
    """Run the measurement. Tests pass in a fake analyzer, a temporary folder
    and the ports to search."""
    parser = argparse.ArgumentParser(description="Measure harmonics with the tinySA.")
    parser.add_argument("label", help="name for this run, e.g. vna_cw600")
    parser.add_argument(
        "port",
        nargs="?",
        default=None,
        help="the tinySA's serial port, e.g. COM3 (default: find it by asking "
        "each NanoVNA/tinySA USB port for 'info')",
    )
    parser.add_argument(
        "fundamental_mhz", type=float, help="the signal's fundamental in MHz, e.g. 200"
    )
    parser.add_argument(
        "--lna",
        required=True,
        choices=("on", "off"),
        help="the LNA setting on the tinySA's screen. Recorded, not changed: "
        "keep it off for cabled signals.",
    )
    parser.add_argument(
        "--harmonics",
        type=int,
        default=7,
        help="how many, counting the fundamental (default 7)",
    )
    parser.add_argument(
        "--atten-db", type=int, default=10, help="input attenuation in dB (default 10)"
    )
    parser.add_argument(
        "--rbw-khz",
        type=int,
        default=30,
        help="resolution bandwidth in kHz (default 30)",
    )
    parser.add_argument(
        "--span-mhz",
        type=float,
        default=2.0,
        help="width of each scan window in MHz (default 2)",
    )
    parser.add_argument(
        "--points", type=int, default=201, help="points per window (default 201)"
    )
    parser.add_argument(
        "--ext-gain-db",
        type=float,
        default=0.0,
        help="external gain (or loss) for the tinySA to compensate, in dB "
        "(default 0: a direct connection). Sent on every run, since the tinySA "
        "can't report it.",
    )
    parser.add_argument(
        "--atten-check",
        action="store_true",
        help=f"repeat every scan with {ATTEN_STEP_DB} dB more attenuation "
        "to catch analyzer-made lines",
    )
    args = parser.parse_args(argv)

    # Check everything that can be checked before touching the instrument.
    fundamental_hz = args.fundamental_mhz * 1e6
    span_hz = args.span_mhz * 1e6
    if args.harmonics < 1:
        parser.error("--harmonics must be at least 1")
    if span_hz <= 0 or fundamental_hz - span_hz / 2 <= 0:
        parser.error(
            "the span must be positive, and the fundamental's window "
            "must start above 0 Hz"
        )
    attenuations = [args.atten_db]
    if args.atten_check:
        attenuations.append(args.atten_db + ATTEN_STEP_DB)
    if args.atten_db < 0 or attenuations[-1] > MAX_ATTENUATION_DB:
        parser.error(
            f"attenuation must stay within 0 to {MAX_ATTENUATION_DB} dB, "
            f"including the check's extra {ATTEN_STEP_DB} dB"
        )
    low_db, high_db = EXT_GAIN_RANGE_DB
    if not low_db <= args.ext_gain_db <= high_db:
        parser.error(f"--ext-gain-db must be from {low_db:g} to {high_db:g}")

    started = datetime.now().astimezone()
    run_folder = (
        data_root
        / started.strftime("%Y-%m-%d")
        / f"{args.label}_{started.strftime('%H%M%S')}"
    )
    if run_folder.exists():
        raise SystemExit(
            f"{run_folder} already exists; never mix two runs in one folder"
        )

    # Measure. Each scan is saved as soon as it arrives.
    # (attenuation_db, harmonic) -> scan
    scans: dict[tuple[int, int], SpectrumScan] = {}
    version = code_version(REPO_ROOT)
    port = args.port
    if port is None:
        port = find_port(open_analyzer, list_ports(), "tinySA Ultra")
        print(f"Found the tinySA Ultra on {port}")
    with open_analyzer(port) as analyzer:
        instrument = analyzer.identify()
        print(instrument)
        analyzer.set_external_gain(args.ext_gain_db)
        calibration = analyzer.calibration()
        print(f"Calibration fingerprint: {calibration.fingerprint}")
        cal_path = data_root / "calibrations" / f"tinysa_{calibration.fingerprint}.csv"
        cal_extra = {
            "first_seen": started.isoformat(timespec="seconds"),
            "instrument": instrument,
        }
        if save_calibration(cal_path, calibration.to_text(cal_extra)):
            print(f"New calibration: saved its tables to {cal_path}")
        analyzer.set_rbw(args.rbw_khz)
        for atten_db in attenuations:
            analyzer.set_attenuation(atten_db)
            for harmonic in range(1, args.harmonics + 1):
                center_hz = harmonic * fundamental_hz
                start_hz = round(center_hz - span_hz / 2)
                stop_hz = round(center_hz + span_hz / 2)
                scan_started = perf_counter()
                scan = analyzer.scan(start_hz, stop_hz, args.points)
                scan_seconds = perf_counter() - scan_started
                if scan_seconds > SLOW_SCAN_S:
                    print(
                        f"Note: harmonic {harmonic} at {atten_db} dB took "
                        f"{scan_seconds:.1f} s"
                    )
                metadata = {
                    "label": args.label,
                    "time": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "instrument": instrument,
                    "port": port,
                    "fundamental_hz": f"{fundamental_hz:.0f}",
                    "harmonic": str(harmonic),
                    "start_hz": str(start_hz),
                    "stop_hz": str(stop_hz),
                    "points": str(args.points),
                    "attenuation_db": str(atten_db),
                    "rbw_khz": str(args.rbw_khz),
                    "lna": f"{args.lna} (set by hand on the screen)",
                    "ext_gain_db": f"{args.ext_gain_db:g}",
                    "scan_seconds": f"{scan_seconds:.2f}",
                    "code_version": version,
                    **calibration.metadata(),
                }
                save_scan(
                    run_folder / f"h{harmonic}_att{atten_db}db.csv", scan, metadata
                )
                scans[(atten_db, harmonic)] = scan
    print(f"Saved {len(scans)} scans to {run_folder}")

    # Analyze, from the saved scans' data only.
    rows = analyze(scans, attenuations, args.harmonics)
    print_report(rows, args, attenuations)
    write_summary(run_folder / "summary.csv", rows)


def analyze(
    scans: dict[tuple[int, int], SpectrumScan],
    attenuations: list[int],
    harmonic_count: int,
) -> list[dict]:
    """One row per harmonic: peak, dBc and, with a second attenuation, the
    verdict, plus a note when that harmonic's two scans can't both be right."""
    base_db = attenuations[0]
    peaks = {n: find_peak(scans[(base_db, n)]) for n in range(1, harmonic_count + 1)}
    fundamental = peaks[1]
    rows = []
    for n, peak in peaks.items():
        row = {
            "harmonic": n,
            "frequency_hz": peak.frequency_hz,
            "level_dbm": peak.level_dbm,
            "dbc": peak.level_dbm - fundamental.level_dbm,
            "margin_db": peak.margin_db,
        }
        rows.append(row)

    if len(attenuations) == 2:
        high_db = attenuations[1]
        shifts_db = {}  # harmonic -> level change once attenuation was added
        margins_db = {}  # harmonic -> height above the floor in the repeat
        for n, peak in peaks.items():
            # Follow the same frequency point from the base scan into the repeat.
            repeat = scans[(high_db, n)]
            level = level_at(repeat, peak.frequency_hz)
            shifts_db[n] = level - peak.level_dbm
            margins_db[n] = level - noise_floor_dbm(repeat)
        # Every other line is judged against the fundamental, so check its
        # two scans first.
        fundamental_problem = scans_disagree(
            scans[(base_db, 1)], scans[(high_db, 1)], 0.0
        )
        for row in rows:
            n = row["harmonic"]
            row["relative_shift_db"] = shifts_db[n] - shifts_db[1]
            row["repeat_margin_db"] = margins_db[n]
            problem = None
            if n == 1:
                problem = fundamental_problem
                row["verdict"] = "reference"
            elif fundamental_problem:
                row["verdict"] = "no reference"
            else:
                problem = scans_disagree(
                    scans[(base_db, n)], scans[(high_db, n)], shifts_db[1]
                )
                row["verdict"] = attenuation_verdict(
                    shifts_db[n], shifts_db[1], margins_db[n]
                )
            if problem:
                row["verdict"] = "scans disagree"
            row["note"] = problem or ""
    return rows


def print_report(
    rows: list[dict], args: argparse.Namespace, attenuations: list[int]
) -> None:
    print(
        f"\nHarmonics of {args.fundamental_mhz:.3f} MHz "
        f"at {attenuations[0]} dB attenuation "
        f"(RBW {args.rbw_khz} kHz, {args.span_mhz:g} MHz windows):"
    )
    print("  n   freq MHz  level dBm      dBc  above floor dB")
    for row in rows:
        print(
            f"{row['harmonic']:3d} {row['frequency_hz'] / 1e6:10.3f}"
            f" {row['level_dbm']:10.2f} {row['dbc']:8.2f} {row['margin_db']:15.1f}"
        )
    if len(attenuations) == 2:
        print(
            f"\nAttenuation check, {attenuations[0]} -> {attenuations[1]} dB "
            "(each line's move relative to the fundamental's):"
        )
        print("  n  move dB  above floor dB  verdict")
        for row in rows:
            print(
                f"{row['harmonic']:3d} {row['relative_shift_db']:+8.2f}"
                f" {row['repeat_margin_db']:15.1f}  {row['verdict']}"
            )
        for row in rows:
            if row["note"]:
                print(
                    f"\nHarmonic {row['harmonic']}: {row['note']}. One of its two "
                    "scans is wrong; re-run before using this harmonic."
                )


def write_summary(path: Path, rows: list[dict]) -> None:
    """Write the report's numbers to a new CSV next to the raw scans."""
    with path.open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nSummary saved to {path}")


if __name__ == "__main__":
    main()
