"""Fingerprints and files for instrument calibrations (Dec 15).

A calibration fingerprint is the first 12 hex digits of a SHA-256 over the
calibration's numbers. Two measurements with the same fingerprint were made
with the same calibration loaded; a different fingerprint means a different
calibration, even when the instrument's status flags look the same (the
NanoVNA's factory calibration sets the same six flags as ours).

The numbers are hashed as little-endian 64-bit floats rather than as the
instrument's text, so spacing or number formatting can't change a
fingerprint; only the values can. One edge: -0.0 and 0.0 hash differently,
because a float keeps its sign. The tinySA prints "-0.0" for a correction just
below zero, so that sign is real information.

config/calibrations.toml says which calibration each NanoVNA slot should hold;
load_calibration_config() reads and checks it (Dec 22).
"""

import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

FINGERPRINT_LENGTH = 12
CALIBRATIONS_PATH = Path(__file__).resolve().parents[1] / "config" / "calibrations.toml"
NANOVNA_SLOTS = range(5)  # the NanoVNA-H's recall slots, 0 to 4


class Calibration(Protocol):
    """What the bench scripts need from any driver's calibration record."""

    @property
    def fingerprint(self) -> str:
        """FINGERPRINT_LENGTH hex digits that identify this calibration."""

    def metadata(self) -> dict[str, str]:
        """Short facts to save with every measurement."""

    def to_text(self, extra: dict[str, str]) -> str:
        """The whole calibration as text for save_calibration()."""


def fingerprint_of(*parts: str | np.ndarray) -> str:
    """Return the first FINGERPRINT_LENGTH hex digits of a SHA-256 over `parts`.

    Strings (names) are hashed as UTF-8 and arrays as little-endian 64-bit
    floats, in the order given. Each part is preceded by its length in bytes,
    so ("ab", "c") and ("a", "bc") give different fingerprints.

    Raises:
        TypeError: for a complex array. Pass its .real and .imag separately,
            because converting complex numbers to floats would silently drop
            the imaginary parts.
    """
    digest = hashlib.sha256()
    for part in parts:
        if isinstance(part, str):
            data = part.encode("utf-8")
        else:
            if np.iscomplexobj(part):
                raise TypeError("Pass a complex array as its .real and .imag parts")
            data = np.ascontiguousarray(part, dtype="<f8").tobytes()
        digest.update(len(data).to_bytes(8, "little"))
        digest.update(data)
    return digest.hexdigest()[:FINGERPRINT_LENGTH]


def save_calibration(path: Path, text: str) -> bool:
    """Write a calibration's full detail to a new file, once.

    Name the file after the fingerprint, so each calibration is saved the
    first time it's seen and never again.

    Returns:
        True if the file was written, False if it already existed. An existing
        file is left untouched.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as file:
            file.write(text)
    except FileExistsError:
        return False
    return True


@dataclass(frozen=True)
class NanoVNACalibrationRecord:
    """A NanoVNA calibration read back from data/calibrations/.

    Attributes:
        frequency_hz: the calibration's points.
        terms: {name: complex array}, in the file's column order. The NanoVNA's
            are directivity, source_match, reflection_tracking,
            transmission_tracking and isolation; the firmware stores
            transmission_tracking inverted (1 / Et).
        metadata: the "# key: value" lines, e.g. cal_fingerprint and slot.
    """

    frequency_hz: np.ndarray
    terms: dict[str, np.ndarray]
    metadata: dict[str, str]


def load_nanovna_calibration(path: Path) -> NanoVNACalibrationRecord:
    """Read a NanoVNA calibration record and check it against its fingerprint.

    The numbers are saved at full precision, so hashing them again the way the
    driver did (the frequencies, then each term's name, real and imaginary
    parts) must give the cal_fingerprint in the header. A file whose numbers
    were edited or damaged doesn't.

    Raises:
        ValueError: if the header has no cal_fingerprint, the columns aren't
            frequency_hz followed by <name>_re, <name>_im pairs, or the numbers
            don't give the recorded fingerprint.
    """
    metadata: dict[str, str] = {}
    columns: list[str] = []
    with path.open(encoding="utf-8") as file:
        for line in file:
            if not line.startswith("# "):
                break
            comment = line[2:].rstrip("\r\n")
            if ": " in comment:
                key, value = comment.split(": ", 1)
                metadata[key] = value
            else:
                columns = comment.split(",")
                break
    if "cal_fingerprint" not in metadata:
        raise ValueError(f"{path.name} has no cal_fingerprint line")
    pairs = columns[1:]
    names = [column.removesuffix("_re") for column in pairs[::2]]
    if (
        columns[:1] != ["frequency_hz"]
        or len(pairs) % 2
        or pairs != [f"{name}{part}" for name in names for part in ("_re", "_im")]
    ):
        raise ValueError(
            f"{path.name} isn't a calibration record: expected frequency_hz, then "
            "<name>_re,<name>_im pairs"
        )
    data = np.loadtxt(path, delimiter=",", comments="#", ndmin=2)
    if data.shape[1] != len(columns):
        raise ValueError(
            f"{path.name}: {len(columns)} columns named, {data.shape[1]} found"
        )
    frequency_hz = data[:, 0]
    terms = {
        name: data[:, 1 + 2 * i] + 1j * data[:, 2 + 2 * i]
        for i, name in enumerate(names)
    }
    parts: list[str | np.ndarray] = [frequency_hz]
    for name in names:
        parts += [name, terms[name].real, terms[name].imag]
    if fingerprint_of(*parts) != metadata["cal_fingerprint"]:
        raise ValueError(
            f"{path.name}: its numbers don't give its fingerprint "
            f"{metadata['cal_fingerprint']}, so the file was changed"
        )
    return NanoVNACalibrationRecord(frequency_hz, terms, metadata)


@dataclass(frozen=True)
class ExpectedCalibration:
    """The calibration a slot should hold: its fingerprint, a note saying
    what it is (where it was calibrated, when), and whether it passed the
    verification part's check. An unverified calibration is known, so a change
    to it is still caught, but only the verification part is measured on it."""

    fingerprint: str
    note: str
    verified: bool = True


@dataclass(frozen=True)
class CalibrationConfig:
    """config/calibrations.toml, checked.

    Attributes:
        verification_part: the part that may be measured on a slot whose
            calibration isn't the expected one, to vet a new calibration.
        slots: {slot number: ExpectedCalibration}; a slot not listed has no
            expected calibration yet.
    """

    verification_part: str
    slots: dict[int, ExpectedCalibration]


def parse_calibration_config(config: dict) -> CalibrationConfig:
    """Check the parsed contents of config/calibrations.toml.

    Each slot is a table under [nanovna.slots], named by its number:

        [nanovna.slots.2]
        fingerprint = "0ae4dddd085c"
        note = "SOLT at the cable ends, 50 kHz to 900 MHz, Nov 19"

    The note is optional; other keys are ignored. `verified = false` marks a
    calibration that failed the verification part's check (verified is true
    when left out, since an entry is added after the check passes).

    Raises:
        ValueError: for the first problem found: no verification_part, a slot
            number outside 0 to 4, or a fingerprint that isn't exactly
            FINGERPRINT_LENGTH lowercase hex digits (what fingerprint_of
            returns, so a typo can't ever match and would block the slot).
    """
    part = config.get("verification_part")
    if not isinstance(part, str) or not part:
        raise ValueError('calibrations.toml needs a verification_part, e.g. "thru"')

    nanovna = config.get("nanovna", {})
    tables = nanovna.get("slots", {}) if isinstance(nanovna, dict) else None
    if not isinstance(tables, dict):
        raise ValueError("[nanovna.slots] must hold one table per slot")
    slots = {}
    for name, table in tables.items():
        if not name.isdigit() or int(name) not in NANOVNA_SLOTS:
            raise ValueError(
                f"Slot {name!r} in calibrations.toml isn't a NanoVNA slot (0 to 4)"
            )
        if not isinstance(table, dict):
            raise ValueError(f"[nanovna.slots.{name}] must be a table")
        fingerprint = table.get("fingerprint")
        if not isinstance(fingerprint, str) or not re.fullmatch(
            f"[0-9a-f]{{{FINGERPRINT_LENGTH}}}", fingerprint
        ):
            raise ValueError(
                f"Slot {name}'s fingerprint must be {FINGERPRINT_LENGTH} lowercase "
                f"hex digits, got {fingerprint!r}"
            )
        note = table.get("note", "")
        if not isinstance(note, str):
            raise ValueError(f"Slot {name}'s note must be text")
        verified = table.get("verified", True)
        if not isinstance(verified, bool):
            raise ValueError(
                f"Slot {name}'s verified must be true or false, got {verified!r}"
            )
        slots[int(name)] = ExpectedCalibration(fingerprint, note, verified)
    return CalibrationConfig(verification_part=part, slots=slots)


def load_calibration_config(path: Path = CALIBRATIONS_PATH) -> CalibrationConfig:
    """Read and check config/calibrations.toml (or `path`).

    Raises:
        ValueError: if its contents fail parse_calibration_config's checks.
        FileNotFoundError, tomllib.TOMLDecodeError: left to the caller.
    """
    with path.open("rb") as file:
        return parse_calibration_config(tomllib.load(file))
