"""Usage: python scripts/thru_trend.py <folder> <pattern> [--plot <png>] [--recorrect <record>]

Shows how saved thru checks move over time, with no hardware: one row per
file, in the order they were measured, with the mean |S21| in four bands, in
dB (0 is right). `--plot` also draws the four bands against time as a PNG.
Made for the Dec 28 warm-up logs. File names end in the time saved, as
HHMMSS, and the four ?s make the pattern match its hour: "*_1[01]*.csv"
would also take the morning's checks numbered 10 and 11.

    python scripts/thru_trend.py data/2026-12-28 "warmup_*_0[45]????.csv"
    python scripts/thru_trend.py data/2026-12-28 "*_1[01]????.csv" --plot docs/warmup_dec28.png

It only reads graded thru checks that record a calibration fingerprint, and it
refuses checks on different calibrations (a calibration change would look like
drift) or swept at different frequencies.

Checks made with bench_nanovna.py's --probe record a PT100's resistance; when
any check does, a last column gives it in °C (IEC 60751, leads included), and
"-" for checks without one.

`--recorrect` first corrects every check again with one calibration's error
terms (analytics/recorrect.py), undoing its own with that calibration's record
in the same folder, so checks on different calibrations can share one trend
and a calibration's own offset drops out. Checks at another drive than the
record's are refused: the terms depend on the drive.

    python scripts/thru_trend.py data/2026-12-28 "restart_*.csv" --recorrect data/calibrations/nanovna_3e90090552e7.csv
"""

import argparse
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import numpy as np

from analytics.recorrect import recorrected_s21
from analytics.temperature import pt100_celsius
from core.calibration import NanoVNACalibrationRecord, load_nanovna_calibration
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

# Chart colors: categorical slots 1 to 4 (one per band, in BANDS order), then
# ink, axis and grid grays, as in scripts/plot_nov19.py.
COLORS = ("#257de0", "#f47230", "#00b894", "#f2a600")
INK, SECONDARY_INK = "#191919", "#666666"
GRID, AXIS = "#e7e7e7", "#c2c2c2"


def band_means_db(sweep: SweepResult) -> list[float]:
    """Mean |S21| in dB in each of BANDS (NaN where a band has no points)."""
    s21_db = 20 * np.log10(np.abs(sweep.s21))
    means = []
    for _, low_hz, high_hz in BANDS:
        in_band = (sweep.frequency_hz >= low_hz) & (sweep.frequency_hz <= high_hz)
        means.append(float(s21_db[in_band].mean()) if in_band.any() else float("nan"))
    return means


def plot_trend(
    minutes: Sequence[float], means: Sequence[Sequence[float]], title: str, path: Path
):
    """Draw each band's mean |S21| against time and save the chart as a PNG.

    Args:
        minutes: Minutes since the first check, one per check.
        means: band_means_db() of each check, in the same order.
        title: The chart's title.
        path: Where to write the PNG; its folder is created if needed.

    Returns:
        The matplotlib Figure, so tests can read what was drawn.
    """
    from matplotlib.figure import Figure  # draws to a file, no window

    fig = Figure(figsize=(8, 4.5), dpi=150)
    ax = fig.subplots()
    ax.axhline(0, color=AXIS, lw=0.8, zorder=1)
    ends = []  # (last value, band) for the labels at the right
    for (band, _, _), color, values in zip(BANDS, COLORS, np.transpose(means)):
        if np.all(np.isnan(values)):
            continue
        ax.plot(
            minutes, values, color=color, lw=1.5, marker="o", ms=4, label=band, zorder=3
        )
        ends.append((values[-1], band))
    # Room at the right for the labels.
    span = (max(minutes) - min(minutes)) or 1.0
    ax.set_xlim(min(minutes) - 0.03 * span, max(minutes) + 0.17 * span)
    # Label each line at its last point, nudged apart so close lines stay readable.
    low, high = ax.get_ylim()
    gap = 0.05 * (high - low)
    placed = []
    for value, band in sorted(ends):
        y = max(value, placed[-1] + gap) if placed else value
        placed.append(y)
        ax.annotate(
            band,
            xy=(minutes[-1], y),
            xytext=(8, 0),
            textcoords="offset points",
            va="center",
            fontsize=8.5,
            color=INK,
        )
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.set_xlabel("Minutes since the first check", fontsize=9.5, color=SECONDARY_INK)
    ax.set_ylabel("Mean |S21| (dB), 0 is right", fontsize=9.5, color=SECONDARY_INK)
    ax.grid(axis="y", color=GRID, lw=0.6, zorder=0)
    ax.tick_params(colors=SECONDARY_INK, labelsize=8.5, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.legend(loc="best", frameon=False, fontsize=8.5, labelcolor=INK)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white")
    return fig


def _record(path: Path) -> NanoVNACalibrationRecord:
    try:
        return load_nanovna_calibration(path)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Can't use {path} as a calibration record: {error}") from None


def recorrect(checks: list, record_path: Path) -> tuple[str, list]:
    """Each check's S21 as the calibration in record_path would have corrected it.

    Returns:
        The record's fingerprint and the checks, in the same order, with their
        S21 re-corrected (S11 is left as measured: only S21 is shown).

    Raises:
        SystemExit: if a record can't be read or checked against its
            fingerprint, a check's own calibration has no record in that
            folder, or a check was swept at other frequencies or another drive.
    """
    target = _record(record_path)
    target_fingerprint = target.metadata["cal_fingerprint"]
    records: dict[str, NanoVNACalibrationRecord] = {}
    recorrected = []
    for time, name, sweep, metadata in checks:
        fingerprint = metadata["cal_fingerprint"]
        if fingerprint not in records:
            own = record_path.parent / f"nanovna_{fingerprint}.csv"
            if not own.is_file():
                raise SystemExit(
                    f"{name} was measured on calibration {fingerprint}, and "
                    f"{record_path.parent} has no record of it"
                )
            records[fingerprint] = _record(own)
        if not np.array_equal(sweep.frequency_hz, target.frequency_hz):
            raise SystemExit(
                f"{name} was swept at other frequencies than calibration "
                f"{target_fingerprint} was made at"
            )
        power, target_power = metadata.get("power"), target.metadata.get("power")
        if power != target_power:
            raise SystemExit(
                f"{name} was measured at power {power} and calibration "
                f"{target_fingerprint} was made at power {target_power}: the error "
                "terms depend on the drive"
            )
        s21 = recorrected_s21(sweep.s21, records[fingerprint], target)
        recorrected.append(
            (
                time,
                name,
                SweepResult(frequency_hz=sweep.frequency_hz, s11=sweep.s11, s21=s21),
                metadata,
            )
        )
    return target_fingerprint, recorrected


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Show saved thru checks over time.")
    parser.add_argument("folder", help="folder of saved sweeps, e.g. data/2026-12-28")
    parser.add_argument("pattern", help='the thru checks, e.g. "warmup_*.csv"')
    parser.add_argument(
        "--plot", type=Path, metavar="PNG", help="also draw the bands over time here"
    )
    parser.add_argument(
        "--recorrect",
        type=Path,
        metavar="RECORD",
        help="correct every check with this calibration record's terms first",
    )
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

    probe_celsius = {}  # file name: °C, for checks that read the probe
    for _, name, _, metadata in checks:
        if "probe_ohm" in metadata:
            try:
                probe_celsius[name] = pt100_celsius(float(metadata["probe_ohm"]))
            except ValueError as err:
                raise SystemExit(f"{name}'s probe_ohm can't be used: {err}") from None

    counts: dict[str, int] = {}
    for _, _, _, metadata in checks:
        fingerprint = metadata["cal_fingerprint"]
        counts[fingerprint] = counts.get(fingerprint, 0) + 1
    calibration = f"Calibration {checks[0][3]['cal_fingerprint']}"
    if args.recorrect is not None:
        target, checks = recorrect(checks, args.recorrect)
        measured_on = ", ".join(
            f"{fingerprint}: {count}" for fingerprint, count in sorted(counts.items())
        )
        calibration = f"Calibration {target} (re-corrected; measured on {measured_on})"
    elif len(counts) > 1:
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
    span = f"{first_time:%Y-%m-%d %H:%M:%S} to {until}"
    print(
        f"{calibration}: {len(checks)} thru "
        f"check{'s' if len(checks) > 1 else ''}, {span}; mean |S21| in dB, 0 is right"
    )
    columns = [label for label, _, _ in BANDS]
    probe_header = "  probe °C" if probe_celsius else ""
    print(
        "time      minutes  IF bandwidth  result  "
        + "  ".join(f"{column:>11}" for column in columns)
        + probe_header
    )
    all_minutes, all_means = [], []
    for time, name, sweep, metadata in checks:
        minutes = (time - first_time).total_seconds() / 60
        bandwidth = f"{metadata.get('if_bandwidth_hz', '?')} Hz"
        result = metadata.get("result", "-")
        means = band_means_db(sweep)
        shown = "  ".join(f"{mean:>+11.3f}" for mean in means)
        probe = ""
        if probe_celsius:
            celsius = probe_celsius.get(name)
            probe = f"  {celsius:>8.2f}" if celsius is not None else f"  {'-':>8}"
        print(
            f"{time:%H:%M:%S}  {minutes:7.1f}  {bandwidth:>12}  {result:<6}  "
            f"{shown}{probe}"
        )
        all_minutes.append(minutes)
        all_means.append(means)

    if args.plot is not None:
        title = f"Thru checks: {calibration[0].lower()}{calibration[1:]}, {span}"
        plot_trend(all_minutes, all_means, title, args.plot)
        print(f"Saved the plot to {args.plot}")


if __name__ == "__main__":
    main()
