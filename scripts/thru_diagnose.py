"""Usage: python scripts/thru_diagnose.py <check> [--reference FILE] [--config FILE]

Says whether a thru check's change from a warm thru check on the same
calibration looks like a known cause: a cold analyzer, or the synthesizer set
to another MODE than the reference's (CONFIG > EXPERT SETTINGS > MORE > MODE on
the screen). Neither shows in the check's grade: the thru limits stop at
676 MHz, and a cold analyzer and every MODE still pass (Dec 29 and Dec 30
NOTES). No hardware: it reads saved sweeps.

    python scripts/thru_diagnose.py data/2026-12-30/mode_si5351_232748.csv
    python scripts/thru_diagnose.py data/2026-12-25/thru_check_231306.csv --reference data/2026-12-25/thru_check_230158.csv

Without --reference, the check is compared with the warm check that
config/signatures.toml lists for its calibration. The signatures are worked out
from the saved sweeps the config names; docs/thru_diagnosis.md has the method
and how it does on the December data.
"""

import argparse
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from analytics.signatures import Thresholds, diagnose, fit_signatures
from core.sweep_file import load_sweep

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "config" / "signatures.toml"
WARM_UP = "warm-up"
THRESHOLD_KEYS = ("cold", "mode", "max_standard_error", "left_over_db")


@dataclass(frozen=True)
class ThruCheck:
    """A saved, passing thru check.

    Attributes:
        path: where it was read from.
        shown: how to name it in messages: the path as given.
        frequency_hz: its points.
        s21_db: |S21| in dB at each point.
        metadata: its header's "# key: value" lines.
    """

    path: Path
    shown: str
    frequency_hz: np.ndarray
    s21_db: np.ndarray
    metadata: dict[str, str]

    @property
    def time(self) -> datetime:
        return datetime.fromisoformat(self.metadata["time"])

    def described(self) -> str:
        bandwidth = self.metadata.get("if_bandwidth_hz", "?")
        return f"{self.shown}, {self.time:%Y-%m-%d %H:%M:%S}, {bandwidth} Hz"


def load_thru_check(path: Path, shown: str) -> ThruCheck:
    """Read a saved thru check, refusing anything but a passing one.

    Raises:
        SystemExit: if the file is missing, isn't a graded thru check, records
            no calibration fingerprint or failed its grade (a failed thru check
            is a connection to look at first, not a drift to name).
    """
    if not path.is_file():
        raise SystemExit(f"There's no file {shown}")
    sweep, metadata = load_sweep(path)
    part = metadata.get("part")
    if part != "thru":
        raise SystemExit(f"{shown} isn't a graded thru check (part: {part or 'none'})")
    if "cal_fingerprint" not in metadata:
        raise SystemExit(
            f"{shown} records no calibration fingerprint (saved before Dec 15), so "
            "it can't be shown to share a calibration with the reference"
        )
    if metadata.get("result") != "PASS":
        raise SystemExit(
            f"{shown} failed its grade: check that the thru alone is connected "
            "first. Only passing checks are diagnosed."
        )
    s21_db = 20 * np.log10(np.abs(sweep.s21))
    return ThruCheck(path, shown, sweep.frequency_hz, s21_db, metadata)


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def read_config(path: Path) -> dict:
    """Read config/signatures.toml and check its layout.

    Raises:
        SystemExit: if the file is missing or anything in it is the wrong kind.
    """
    try:
        with path.open("rb") as file:
            config = tomllib.load(file)
    except FileNotFoundError:
        raise SystemExit(f"There's no config at {path}") from None
    name = path.name
    mode = config.get("reference_mode")
    if not isinstance(mode, str) or not mode:
        raise SystemExit(
            f'{name}: reference_mode must be the MODE\'s name, e.g. "ZEETK"'
        )
    leave_out = config.get("leave_out_hz", [])
    if not isinstance(leave_out, list) or not all(_number(hz) for hz in leave_out):
        raise SystemExit(f"{name}: leave_out_hz must be a list of frequencies in Hz")
    thresholds = config.get("thresholds")
    if not isinstance(thresholds, dict):
        raise SystemExit(f"{name} has no [thresholds] table")
    for key in THRESHOLD_KEYS:
        value = thresholds.get(key)
        if not _number(value) or value <= 0:
            raise SystemExit(f"{name}: [thresholds] {key} must be a number above 0")
    modes = config.get("modes", {})
    if not isinstance(modes, dict) or not all(
        isinstance(table, dict) for table in modes.values()
    ):
        raise SystemExit(f"{name}: each MODE must be a table, e.g. [modes.Si5351]")
    for where, table in [("[warm_up]", config.get("warm_up"))] + [
        (f"[modes.{mode_name}]", table) for mode_name, table in modes.items()
    ]:
        if not isinstance(table, dict):
            raise SystemExit(f"{name} has no {where} table")
        references = table.get("reference")
        if (
            not isinstance(table.get("measured"), str)
            or not isinstance(table.get("check"), str)
            or not isinstance(references, list)
            or not references
            or not all(isinstance(reference, str) for reference in references)
        ):
            raise SystemExit(
                f"{name}: {where} needs measured (words), check (a file) and "
                "reference (a list of files)"
            )
    listed = config.get("references", {})
    if not isinstance(listed, dict) or not all(
        isinstance(file, str) for file in listed.values()
    ):
        raise SystemExit(f"{name}: [references] maps calibration fingerprints to files")
    return config


def signature_db(
    table: dict, name: str, repo_root: Path, check: ThruCheck
) -> np.ndarray:
    """One signature: its check minus the mean of its references, in dB.

    Raises:
        SystemExit: if its files aren't passing thru checks on one calibration,
            at the check's frequencies and drive level.
    """
    files = [table["check"], *table["reference"]]
    loaded = [load_thru_check(repo_root / file, file) for file in files]
    power = check.metadata.get("power", "?")
    for signature_check in loaded:
        if not np.array_equal(signature_check.frequency_hz, check.frequency_hz):
            raise SystemExit(
                f"The {name} signature's {signature_check.shown} was swept at other "
                f"frequencies than {check.shown}"
            )
        measured_at = signature_check.metadata.get("power", "?")
        if measured_at != power:
            raise SystemExit(
                f"The {name} signature was measured at power {measured_at} and "
                f"{check.shown} at power {power}: the changes haven't been "
                "measured at that drive"
            )
    fingerprints = sorted({file.metadata["cal_fingerprint"] for file in loaded})
    if len(fingerprints) > 1:
        raise SystemExit(
            f"The {name} signature's files are on {len(fingerprints)} calibrations "
            f"({', '.join(fingerprints)}); it has to be one"
        )
    return loaded[0].s21_db - np.mean([file.s21_db for file in loaded[1:]], axis=0)


def main(argv: Sequence[str] | None = None, repo_root: Path = REPO_ROOT) -> None:
    parser = argparse.ArgumentParser(
        description="Name known causes of a thru check's change from a warm check."
    )
    parser.add_argument("check", type=Path, help="a saved thru check")
    parser.add_argument(
        "--reference",
        type=Path,
        metavar="FILE",
        help="a warm thru check on the same calibration "
        "(default: the one config/signatures.toml lists)",
    )
    parser.add_argument(
        "--config", type=Path, metavar="FILE", help="default: config/signatures.toml"
    )
    args = parser.parse_args(argv)
    config = read_config(args.config or CONFIG_PATH)

    check = load_thru_check(args.check, str(args.check))
    fingerprint = check.metadata["cal_fingerprint"]
    if args.reference is not None:
        reference = load_thru_check(args.reference, str(args.reference))
    else:
        listed = config.get("references", {}).get(fingerprint)
        if listed is None:
            raise SystemExit(
                f"The config lists no warm reference for calibration {fingerprint}; "
                "give one with --reference"
            )
        reference = load_thru_check(repo_root / listed, listed)
    if check.path.resolve() == reference.path.resolve():
        raise SystemExit("The check and the reference are the same file")
    if reference.metadata["cal_fingerprint"] != fingerprint:
        raise SystemExit(
            f"{check.shown} was measured on calibration {fingerprint} and "
            f"{reference.shown} on {reference.metadata['cal_fingerprint']}: a change "
            "of calibration would look like a change in the analyzer"
        )
    if not np.array_equal(reference.frequency_hz, check.frequency_hz):
        raise SystemExit(
            f"{reference.shown} was swept at other frequencies than {check.shown}"
        )
    power = check.metadata.get("power", "?")
    if reference.metadata.get("power", "?") != power:
        raise SystemExit(
            f"{check.shown} was measured at power {power} and {reference.shown} at "
            f"power {reference.metadata.get('power', '?')}"
        )

    tables = {WARM_UP: config["warm_up"], **config.get("modes", {})}
    signatures = {
        name: signature_db(table, name, repo_root, check)
        for name, table in tables.items()
    }

    fitted = np.ones(check.frequency_hz.size, dtype=bool)
    for hz in config.get("leave_out_hz", []):
        at = check.frequency_hz == hz
        if not at.any():
            raise SystemExit(f"leave_out_hz {hz} isn't one of the sweep's points")
        fitted &= ~at
    left_out = ", ".join(f"{hz / 1e6:.4f} MHz" for hz in config.get("leave_out_hz", []))

    fit = fit_signatures(check.s21_db - reference.s21_db, signatures, fitted)
    thresholds = Thresholds(
        **{key: config["thresholds"][key] for key in THRESHOLD_KEYS}
    )

    print(f"Check:      {check.described()}")
    print(f"Reference:  {reference.described()}")
    print(
        f"Calibration {fingerprint}, power {power}: {fit.points} of "
        f"{check.frequency_hz.size} points fitted"
        + (f" (left out: {left_out})" if left_out else "")
    )
    print(f"Change from the reference: {fit.change_db:.4f} dB rms")
    print()
    print("signature     amplitude  std. error  measured as")
    for name, table in tables.items():
        print(
            f"{name:<12}  {fit.amplitudes[name]:>+9.2f}  "
            f"{fit.standard_errors[name]:>10.2f}  {table['measured']}"
        )
    print(f"{'flat offset':<12}  {fit.offset_db:>+9.4f} dB")
    print(f"{'left over':<12}  {fit.left_over_db:>9.4f} dB rms")
    print()
    modes = list(config.get("modes", {}))
    for finding in diagnose(fit, WARM_UP, modes, config["reference_mode"], thresholds):
        print(finding)


if __name__ == "__main__":
    main()
