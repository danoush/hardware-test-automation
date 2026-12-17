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
"""

import hashlib
from pathlib import Path
from typing import Protocol

import numpy as np

FINGERPRINT_LENGTH = 12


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
