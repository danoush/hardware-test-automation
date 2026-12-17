"""Tests for core/calibration.py: fingerprints and the once-per-calibration file."""

import hashlib
import struct

import numpy as np
import pytest

from core.calibration import FINGERPRINT_LENGTH, fingerprint_of, save_calibration


def test_fingerprint_is_12_lowercase_hex_digits():
    result = fingerprint_of("directivity", np.array([0.003043160, -0.003728005]))
    assert len(result) == FINGERPRINT_LENGTH == 12
    assert set(result) <= set("0123456789abcdef")


def test_fingerprint_follows_the_documented_scheme():
    # Each part: its length in bytes (8 bytes, little-endian), then its bytes.
    # Arrays are little-endian 64-bit floats. Pinning the scheme here means a
    # change to it can't slip through and orphan every saved fingerprint.
    expected = hashlib.sha256(
        (1).to_bytes(8, "little")
        + b"a"
        + (16).to_bytes(8, "little")
        + struct.pack("<2d", 1.5, -0.25)
    ).hexdigest()[:12]
    assert fingerprint_of("a", np.array([1.5, -0.25])) == expected


def test_fingerprint_depends_on_values_not_on_how_they_were_typed():
    as_ints = np.array([50000, 9049500])
    as_floats = np.array([50000.0, 9049500.0])
    assert fingerprint_of(as_ints) == fingerprint_of(as_floats)


@pytest.mark.parametrize(
    "parts_a, parts_b",
    [
        (("ab", "c"), ("a", "bc")),  # where one part ends matters
        (("a", np.array([1.0])), (np.array([1.0]), "a")),  # order matters
        ((np.array([0.003043160]),), (np.array([0.003043161]),)),  # last digit
        ((np.array([1.0, 2.0]),), (np.array([1.0, 2.0, 0.0]),)),  # an extra point
        ((np.array([-0.0]),), (np.array([0.0]),)),  # the tinySA prints "-0.0"
    ],
)
def test_any_change_gives_a_different_fingerprint(parts_a, parts_b):
    assert fingerprint_of(*parts_a) != fingerprint_of(*parts_b)


def test_complex_arrays_are_refused():
    with pytest.raises(TypeError, match="real and .imag"):
        fingerprint_of(np.array([0.1 + 0.2j]))


def test_save_calibration_writes_once_and_never_overwrites(tmp_path):
    path = tmp_path / "calibrations" / "nanovna_a0e191a3156e.csv"  # folder is new
    assert save_calibration(path, "first\n") is True
    assert save_calibration(path, "second\n") is False
    assert path.read_text(encoding="utf-8") == "first\n"
