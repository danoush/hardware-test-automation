"""Usage: python scripts/uncertainty_budget.py <station> [--part PART]
       [--grade FOLDER PATTERN]

Works out the uncertainty budget for attenuation measured on one station in
config/uncertainty.toml (a calibration plus the saved sweeps that are its
evidence), with no hardware. For each pad there it prints the expanded
uncertainty U and the test uncertainty ratio (TUR, the tolerance over U) in
the graded band and above it, for two readings:

- corrected: port 2's bounce taken out offline, the correction
  scripts/mismatch_check.py makes (analytics/mismatch.py), which leaves only
  the pad's own output match against port 2;
- as graded today: the raw reading bench_nanovna.py grades. It still holds the
  bounce, an error worked out from the calibration and the pad's S21, so it
  can be off by that much plus U.

--part prints one pad's terms at its worst point. --grade gives saved sweeps
taken on the station's calibration a verdict on their corrected readings,
with a guard band of U: PASS, CONDITIONAL PASS, CONDITIONAL FAIL or FAIL.

    python scripts/uncertainty_budget.py slot1
    python scripts/uncertainty_budget.py slot1 --part pad_10db
    python scripts/uncertainty_budget.py slot4 --grade data/2026-12-26 "pad_*_30hz_*.csv"
"""

import argparse
import math
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from analytics.grading import grade_part
from analytics.limits import AttenuatorLimits, load_limits, part_limits
from analytics.mismatch import enhanced_response, response_error_db
from analytics.uncertainty import (
    CONDITIONAL_FAIL,
    VERDICTS,
    Term,
    combine,
    coverage_factor,
    expanded,
    mismatch_limit_db,
    pair_sd_db,
    repeat_sd_db,
    rms_about_zero_db,
    verdicts,
)
from core.calibration import NanoVNACalibrationRecord, load_nanovna_calibration
from core.sweep_file import load_sweep
from core.vna import SweepResult

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "config" / "uncertainty.toml"

# The noise, reconnection and reflection evidence is pooled within these
# bands, each from its low edge up to its high one: above 300 MHz the analyzer
# measures on a harmonic, with less signal against a higher floor, and above
# 676 MHz isn't graded.
POOL_BANDS = (
    ("below 300 MHz", 0.0, 300e6),
    ("300-676 MHz", 300e6, 676e6),
    ("above 676 MHz", 676e6, math.inf),
)
ABOVE_GRADED_HZ = 676e6


@dataclass(frozen=True)
class Saved:
    """A sweep from the evidence: the path as the config gives it, and the file."""

    path: str
    sweep: SweepResult
    metadata: dict[str, str]


@dataclass(frozen=True)
class Conditions:
    power: float
    if_bandwidth_hz: float
    warm_minutes: float
    connections: str


@dataclass(frozen=True)
class Budget:
    """One pad's budget on one station, every array one value per frequency."""

    part: str
    limits: AttenuatorLimits
    corrected: "Combined"
    raw: "Combined"
    bounce_db: (
        np.ndarray
    )  # the raw reading's error from the bounce: measured minus true loss


@dataclass(frozen=True)
class Combined:
    """One reading's terms and what they add up to, per frequency."""

    terms: list[Term]
    u_c: np.ndarray
    nu_eff: np.ndarray
    k: np.ndarray
    expanded: np.ndarray


def main(argv: Sequence[str] | None = None, repo_root: Path = REPO_ROOT) -> None:
    """Print the budget. Tests pass in the folder the config's paths start from."""
    parser = argparse.ArgumentParser(
        description="Work out the uncertainty budget for attenuation on one station."
    )
    parser.add_argument(
        "station", help="a station in config/uncertainty.toml, e.g. slot1"
    )
    shown = parser.add_mutually_exclusive_group()
    shown.add_argument("--part", help="print one pad's terms, e.g. pad_10db")
    shown.add_argument(
        "--grade",
        nargs=2,
        metavar=("FOLDER", "PATTERN"),
        help='grade saved sweeps, e.g. data/2026-12-26 "pad_*_30hz_*.csv"',
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="the budget's evidence (default: config/uncertainty.toml)",
    )
    args = parser.parse_args(argv)

    config_path = args.config or CONFIG_PATH
    if not config_path.is_file():
        raise SystemExit(f"{config_path}: no such config")
    with config_path.open("rb") as file:
        config = tomllib.load(file)
    conditions = read_conditions(config)
    stations = table(config, "stations")
    if args.station not in stations:
        raise SystemExit(
            f"No station {args.station!r} in {config_path.name}: {', '.join(stations)}"
        )
    record, zero_db, load_match, checks = load_station(
        stations[args.station], args.station, conditions, repo_root
    )
    frequency_hz = record.frequency_hz
    source_match = record.terms["source_match"]
    limits_config = load_limits()
    parts = table(config, "parts")
    for part in parts:
        if not isinstance(part_limits(limits_config, part), AttenuatorLimits):
            raise SystemExit(
                f"{part} isn't an attenuator: the budget is for matched pads"
            )
    if args.part and args.part not in parts:
        raise SystemExit(
            f"No part {args.part!r} in {config_path.name}: {', '.join(parts)}"
        )

    warm_up_db = load_warm_up(config, conditions, frequency_hz, repo_root)
    noise, reflection, pair_s21, notes = load_parts(
        parts, conditions, frequency_hz, repo_root
    )
    reconnection_db, reconnection_dof, runs = load_reconnection(
        config, conditions, frequency_hz, noise, repo_root
    )

    budgets = {
        part: build_budget(
            part,
            part_limits(limits_config, part),
            frequency_hz,
            source_match,
            load_match,
            zero_db,
            noise[part],
            reflection[part],
            reconnection_db,
            reconnection_dof,
            warm_up_db,
            pair_s21[part],
        )
        for part in parts
    }

    print(
        f"Uncertainty budget: {args.station}, calibration "
        f"{record.metadata['cal_fingerprint']} (slot {record.metadata.get('slot', '?')})"
    )
    print(
        f"Covers: power setting {conditions.power:g}, {conditions.if_bandwidth_hz:g} Hz IF bandwidth, "
        f"{conditions.warm_minutes:g}+ minutes warm, connections {conditions.connections}"
    )
    print(
        f"Evidence: {plural(len(checks), 'warm thru check')} ({dates(checks)}), "
        f"{plural(runs, 'reconnection run')} of {config['reconnection']['part']}, "
        "a back-to-back pair and reflection sweeps of each pad, a cold and a warm thru check"
    )
    print(
        "U = k u_c, k for 95.45% at the effective degrees of freedom; TUR = tolerance / U"
    )

    if args.grade:
        grade_files(args.grade, budgets, record, conditions, source_match, load_match)
    elif args.part:
        print_terms(budgets[args.part], frequency_hz)
    else:
        print_summary(budgets, frequency_hz)
    for note in notes:
        print(note)


def table(config: dict, key: str) -> dict:
    """A section of the config that must be a table of tables."""
    section = config.get(key)
    if not isinstance(section, dict) or not section:
        raise SystemExit(f"The config needs a [{key}.<name>] section")
    return section


def read_conditions(config: dict) -> Conditions:
    section = config.get("conditions")
    if not isinstance(section, dict):
        raise SystemExit("The config needs a [conditions] section")
    try:
        return Conditions(
            float(section["power"]),
            float(section["if_bandwidth_hz"]),
            float(section["warm_minutes"]),
            str(section["connections"]),
        )
    except KeyError as missing:
        raise SystemExit(f"[conditions] needs {missing}") from None


def load(repo_root: Path, relative: str) -> Saved:
    path = repo_root / relative
    if not path.is_file():
        raise SystemExit(f"{relative}: no such file")
    return Saved(relative, *load_sweep(path))


def check_grid(saved: Saved, frequency_hz: np.ndarray) -> None:
    if not np.array_equal(saved.sweep.frequency_hz, frequency_hz):
        raise SystemExit(
            f"{saved.path} was swept at other frequencies than the calibration"
        )


def records(value: str | None, wanted: float) -> bool:
    """A header value is the number wanted ("auto" and a missing line aren't)."""
    try:
        return value is not None and float(value) == wanted
    except ValueError:
        return False


def check_conditions(saved: Saved, conditions: Conditions) -> None:
    for key, wanted in (
        ("power", conditions.power),
        ("if_bandwidth_hz", conditions.if_bandwidth_hz),
    ):
        recorded = saved.metadata.get(key)
        if not records(recorded, wanted):
            raise SystemExit(
                f"{saved.path} records {key} {recorded}, and the budget covers {wanted:g}"
            )


def check_part(saved: Saved, part: str) -> None:
    """The file is the part's: its part line, or for files saved before parts
    were recorded, a label starting with the part's name."""
    if "part" in saved.metadata:
        named = saved.metadata["part"] == part
    else:
        named = saved.metadata.get("label", "").startswith(f"{part}_")
    if not named:
        raise SystemExit(f"{saved.path} isn't a sweep of {part}")


def loss_db(sweep: SweepResult) -> np.ndarray:
    return -20 * np.log10(np.abs(sweep.s21))


def pool_masks(frequency_hz: np.ndarray) -> list[np.ndarray]:
    return [
        (frequency_hz >= low) & (frequency_hz < high) for _, low, high in POOL_BANDS
    ]


def per_point(values: Sequence[float], masks: list[np.ndarray]) -> np.ndarray:
    """Spread one value per pooling band over that band's points."""
    out = np.zeros(masks[0].shape)
    for value, mask in zip(values, masks):
        out[mask] = value
    return out


def load_station(
    station: dict, name: str, conditions: Conditions, repo_root: Path
) -> tuple[NanoVNACalibrationRecord, np.ndarray, np.ndarray, list[Saved]]:
    """The calibration, the warm thru checks' readings in dB, and port 2's
    reflection, their mean S11."""
    try:
        record = load_nanovna_calibration(repo_root / station["calibration"])
        files = station["warm_thru_checks"]
    except KeyError as missing:
        raise SystemExit(f"[stations.{name}] needs {missing}") from None
    if not records(record.metadata.get("power"), conditions.power):
        raise SystemExit(
            f"{station['calibration']} was made at power {record.metadata.get('power')}, "
            f"and the budget covers {conditions.power:g}"
        )
    if not files:
        raise SystemExit(f"[stations.{name}] lists no warm thru checks")
    fingerprint = record.metadata["cal_fingerprint"]
    checks = [load(repo_root, path) for path in files]
    for check in checks:
        check_grid(check, record.frequency_hz)
        check_conditions(check, conditions)
        check_part(check, "thru")
        if check.metadata.get("cal_fingerprint") != fingerprint:
            raise SystemExit(f"{check.path} wasn't taken on calibration {fingerprint}")
        if check.metadata.get("result") != "PASS":
            raise SystemExit(f"{check.path} didn't pass its thru limits")
    zero_db = np.array([20 * np.log10(np.abs(check.sweep.s21)) for check in checks])
    load_match = np.mean([check.sweep.s11 for check in checks], axis=0)
    return record, zero_db, load_match, checks


def load_warm_up(
    config: dict, conditions: Conditions, frequency_hz: np.ndarray, repo_root: Path
) -> np.ndarray:
    """The half-width of what the warm-up leaves after warm_minutes, per point."""
    section = config.get("warm_up", {})
    try:
        cold, warm = load(repo_root, section["cold"]), load(repo_root, section["warm"])
        time_constant = float(section["time_constant_minutes"])
    except KeyError as missing:
        raise SystemExit(f"[warm_up] needs {missing}") from None
    for check in (cold, warm):
        check_grid(check, frequency_hz)
        check_part(check, "thru")
    if cold.metadata.get("cal_fingerprint") != warm.metadata.get("cal_fingerprint"):
        raise SystemExit("[warm_up]'s cold and warm checks must be on one calibration")
    climb_db = 20 * np.log10(np.abs(warm.sweep.s21)) - 20 * np.log10(
        np.abs(cold.sweep.s21)
    )
    return np.abs(climb_db) * math.exp(-conditions.warm_minutes / time_constant)


def load_parts(
    parts: dict, conditions: Conditions, frequency_hz: np.ndarray, repo_root: Path
) -> tuple[dict, dict, dict, list[str]]:
    """Each pad's noise and worst |S11| per pooling band, and its pair's first S21."""
    masks = pool_masks(frequency_hz)
    noise, reflection, pair_s21, notes = {}, {}, {}, []
    for part, entry in parts.items():
        try:
            pair = [load(repo_root, path) for path in entry["pair"]]
            reflections = [load(repo_root, path) for path in entry["reflection"]]
        except KeyError as missing:
            raise SystemExit(f"[parts.{part}] needs {missing}") from None
        if len(pair) != 2 or not reflections:
            raise SystemExit(
                f"[parts.{part}] needs a pair of sweeps and reflection sweeps"
            )
        for saved in pair:
            check_grid(saved, frequency_hz)
            check_conditions(saved, conditions)
            check_part(saved, part)
        for saved in reflections:
            check_grid(saved, frequency_hz)
            check_part(saved, part)
        first, second = (loss_db(saved.sweep) for saved in pair)
        noise[part] = [pair_sd_db(first, second, mask) for mask in masks]
        worst = np.max([np.abs(saved.sweep.s11) for saved in reflections], axis=0)
        reflection[part] = [float(worst[mask].max()) for mask in masks]
        pair_s21[part] = pair[0].sweep.s21
        if entry.get("reconnected", False):
            notes.append(
                f"{part}'s pair was reconnected between its runs, so its noise term "
                "includes a reconnection, counted twice"
            )
    return noise, reflection, pair_s21, notes


def load_reconnection(
    config: dict,
    conditions: Conditions,
    frequency_hz: np.ndarray,
    noise: dict,
    repo_root: Path,
) -> tuple[list[float], int, int]:
    """The reconnection term per pooling band (the runs' spread less the part's
    noise), its degrees of freedom and the number of runs."""
    section = config.get("reconnection", {})
    try:
        part, files = section["part"], section["files"]
    except KeyError as missing:
        raise SystemExit(f"[reconnection] needs {missing}") from None
    if part not in noise:
        raise SystemExit(
            f"[reconnection]'s part {part} needs a [parts.{part}] entry for its noise"
        )
    runs = [load(repo_root, path) for path in files]
    if len(runs) < 2:
        raise SystemExit("[reconnection] needs at least two runs")
    for saved in runs:
        check_grid(saved, frequency_hz)
        check_conditions(saved, conditions)
        check_part(saved, part)
    runs_db = np.array([loss_db(saved.sweep) for saved in runs])
    spread = [repeat_sd_db(runs_db, mask) for mask in pool_masks(frequency_hz)]
    terms = [math.sqrt(max(s**2 - n**2, 0.0)) for s, n in zip(spread, noise[part])]
    # A reconnection moves a smooth curve, not each point on its own, so the
    # runs count as degrees of freedom, not the points.
    return terms, len(runs) - 1, len(runs)


def build_budget(
    part: str,
    limits: AttenuatorLimits,
    frequency_hz: np.ndarray,
    source_match: np.ndarray,
    load_match: np.ndarray,
    zero_db: np.ndarray,
    noise: list[float],
    reflection: list[float],
    reconnection_db: list[float],
    reconnection_dof: int,
    warm_up_db: np.ndarray,
    s21: np.ndarray,
) -> Budget:
    masks = pool_masks(frequency_hz)
    points = per_point([mask.sum() for mask in masks], masks)
    gamma = per_point(reflection, masks)
    common = [
        Term("noise", "A", "normal", per_point(noise, masks), points),
        Term(
            "reconnection",
            "A",
            "normal",
            per_point(reconnection_db, masks),
            float(reconnection_dof),
        ),
        Term(
            "zero (warm thru checks)",
            "A",
            "normal",
            rms_about_zero_db(zero_db),
            float(len(zero_db)),
        ),
        Term(
            "warm-up left after the rule",
            "B",
            "rectangular",
            warm_up_db / math.sqrt(3),
            math.inf,
        ),
        Term(
            "port 2 x pad S22",
            "B",
            "U-shaped",
            mismatch_limit_db(load_match, gamma) / math.sqrt(2),
            math.inf,
        ),
    ]
    source_term = Term(
        "source match x pad S11",
        "B",
        "U-shaped",
        mismatch_limit_db(source_match, gamma) / math.sqrt(2),
        math.inf,
    )
    bounce = -response_error_db(source_match, load_match, s21)
    corrected = add_up(common)
    # A Type B term raises the effective degrees of freedom, so on its own the
    # raw reading's k could come out smaller than the corrected reading's: the
    # raw reading keeps the larger k, so an extra term never shrinks U.
    raw = add_up(common + [source_term], at_least=corrected.k)
    return Budget(part, limits, corrected, raw, bounce)


def add_up(terms: list[Term], at_least: np.ndarray | None = None) -> Combined:
    u_c, nu_eff = combine(terms)
    _, k = expanded(u_c, nu_eff)
    if at_least is not None:
        k = np.maximum(k, at_least)
    return Combined(terms, u_c, nu_eff, k, k * u_c)


def bands(
    limits: AttenuatorLimits, frequency_hz: np.ndarray
) -> list[tuple[str, np.ndarray]]:
    low, high = limits.band_hz
    graded = (frequency_hz >= low) & (frequency_hz <= high)
    return [
        (f"{mhz(low)} to {mhz(high)} MHz, graded", graded),
        (
            f"above {mhz(ABOVE_GRADED_HZ)} MHz, not graded",
            frequency_hz > ABOVE_GRADED_HZ,
        ),
    ]


def print_summary(budgets: dict[str, Budget], frequency_hz: np.ndarray) -> None:
    """For each band: every pad's worst corrected U and worst raw allowance."""
    first = next(iter(budgets.values()))
    for title, _ in bands(first.limits, frequency_hz):
        print(f"{title}:")
        print(
            f"  {'part':9} {'corrected: U (k), worst point':36} {'TUR':7} "
            f"{'accept within':14} {'as graded: bounce + U, worst point':36} TUR"
        )
        for budget in budgets.values():
            band = dict(bands(budget.limits, frequency_hz))[title]
            tolerance = budget.limits.tolerance_db
            i = worst(budget.corrected.expanded, band)
            u = budget.corrected.expanded[i]
            accept = f"±{tolerance - u:.3f} dB" if u < tolerance else "none"
            allowance = raw_allowance(budget)
            j = worst(allowance, band)
            corrected = f"{u:.3f} dB ({budget.corrected.k[i]:.2f}) at {mhz(frequency_hz[i])} MHz"
            raw = f"{allowance[j]:.3f} dB at {mhz(frequency_hz[j])} MHz"
            print(
                f"  {budget.part:9} {corrected:36} {ratio(tolerance / u):7} {accept:14} "
                f"{raw:36} {ratio(tolerance / allowance[j])}"
            )


def print_terms(budget: Budget, frequency_hz: np.ndarray) -> None:
    """One pad's terms at its worst point in each band, corrected and raw."""
    for title, band in bands(budget.limits, frequency_hz):
        i = worst(budget.corrected.expanded, band)
        print(
            f"{budget.part}, {title}: corrected reading, worst at {mhz(frequency_hz[i])} MHz"
        )
        print_term_table(budget.corrected, i)
        allowance = raw_allowance(budget)
        j = worst(allowance, band)
        print(
            f"{budget.part}, {title}: as graded today, worst at {mhz(frequency_hz[j])} MHz"
        )
        print_term_table(budget.raw, j)
        print(f"    {'port-2 bounce, a known error':34} {budget.bounce_db[j]:+.4f}")
        print(f"    {'bounce + U':34} {allowance[j]:.4f}")


def print_term_table(combined: Combined, i: int) -> None:
    print(f"    {'term':34} {'u (dB)':8} {'type':4} {'distribution':12} dof")
    for term in combined.terms:
        dof = np.broadcast_to(np.asarray(term.dof, dtype=float), combined.u_c.shape)[i]
        print(
            f"    {term.name:34} {term.u_db[i]:.4f}   {term.kind:4} "
            f"{term.distribution:12} {dof_text(dof)}"
        )
    print(
        f"    {'combined u_c':34} {combined.u_c[i]:.4f}   effective dof {dof_text(combined.nu_eff[i])}"
    )
    k = combined.k[i]
    whose = (
        ""
        if k == coverage_factor(combined.nu_eff[i])
        else "   (the corrected reading's k)"
    )
    print(f"    {f'expanded U (k = {k:.2f})':34} {combined.expanded[i]:.4f}{whose}")


def raw_allowance(budget: Budget) -> np.ndarray:
    """How far a raw reading can be off: the bounce it holds, plus U."""
    return np.abs(budget.bounce_db) + budget.raw.expanded


def grade_files(
    folder_pattern: Sequence[str],
    budgets: dict[str, Budget],
    record: NanoVNACalibrationRecord,
    conditions: Conditions,
    source_match: np.ndarray,
    load_match: np.ndarray,
) -> None:
    """Each sweep's verdict on its corrected reading, with a guard band of U."""
    folder, pattern = Path(folder_pattern[0]), folder_pattern[1]
    files = sorted(folder.glob(pattern))
    if not files:
        raise SystemExit(f"No files match {pattern!r} in {folder}")
    fingerprint = record.metadata["cal_fingerprint"]
    print(
        "Verdicts on the corrected readings, guard band U (non-binary, ILAC-G8:09/2019):"
    )
    for path in files:
        saved = Saved(path.name, *load_sweep(path))
        check_grid(saved, record.frequency_hz)
        check_conditions(saved, conditions)
        if saved.metadata.get("cal_fingerprint") != fingerprint:
            raise SystemExit(f"{path.name} wasn't taken on calibration {fingerprint}")
        part = saved.metadata.get("part")
        if part not in budgets:
            raise SystemExit(f"{path.name}: no budget for its part {part}")
        budget = budgets[part]
        low, high = budget.limits.band_hz
        graded = (record.frequency_hz >= low) & (record.frequency_hz <= high)
        corrected = enhanced_response(
            saved.sweep.s11, saved.sweep.s21, source_match, load_match
        )
        error = -20 * np.log10(np.abs(corrected)) - budget.limits.nominal_db
        u = budget.corrected.expanded
        each = np.where(graded, verdicts(error, budget.limits.tolerance_db, u), -1)
        verdict = int(each.max())
        # The point nearest the next verdict down (or furthest past it): for a
        # fail, the largest |error| - U; for a pass, the largest |error| + U.
        candidates = np.flatnonzero(each == verdict)
        sign = -1 if verdict >= CONDITIONAL_FAIL else 1
        score = np.abs(error[candidates]) + sign * u[candidates]
        i = int(candidates[np.argmax(score)])
        today = "PASS" if grade_part(saved.sweep, budget.limits).passed else "FAIL"
        print(
            f"  {path.name} ({part}): {VERDICTS[verdict]}: {error[i]:+.3f} dB at "
            f"{mhz(record.frequency_hz[i])} MHz, U there {u[i]:.3f} dB; bench script: {today}"
        )


def worst(values: np.ndarray, band: np.ndarray) -> int:
    """The index of the largest value inside the band."""
    return int(np.flatnonzero(band)[np.argmax(values[band])])


def mhz(hz: float) -> str:
    return f"{hz / 1e6:.3f}"


def ratio(value: float) -> str:
    return f"{value:.2g}:1"


def dof_text(dof: float) -> str:
    return "inf" if math.isinf(dof) else f"{math.floor(dof)}"


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


def dates(checks: list[Saved]) -> str:
    days = sorted({check.metadata.get("time", "")[:10] for check in checks})
    return ", ".join(days)


if __name__ == "__main__":
    main()
