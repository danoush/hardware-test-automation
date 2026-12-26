"""Tests for core/calibration.py: fingerprints, the once-per-calibration file,
and config/calibrations.toml (which calibration each slot should hold)."""

import hashlib
import struct

import numpy as np
import pytest

from core.calibration import (
    FINGERPRINT_LENGTH,
    ExpectedCalibration,
    fingerprint_of,
    load_calibration_config,
    parse_calibration_config,
    save_calibration,
)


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


# ---------- config/calibrations.toml ----------


def test_the_repos_config_expects_the_factory_and_cable_end_calibrations():
    # Slot 0's and slot 2's fingerprints as bench_nanovna.py printed them on
    # Dec 15 and 16 (and as tests/test_bench_nanovna.py computes them from the
    # captured terms).
    # Other slots come and go (slot 4 held the lowest-drive calibration on
    # Dec 25); these two are the ones the README and the tests rely on.
    config = load_calibration_config()
    assert config.verification_part == "thru"
    assert config.slots[0].fingerprint == "7b0741b17163"
    assert config.slots[2].fingerprint == "0ae4dddd085c"
    assert all(entry.note for entry in config.slots.values())


def test_the_repos_config_marks_the_factory_calibration_unverified():
    # It fails the thru (Dec 16: +0.26 dB at 396 MHz), so only the thru runs on it.
    config = load_calibration_config()
    assert config.slots[0].verified is False
    assert all(entry.verified for slot, entry in config.slots.items() if slot != 0)


@pytest.mark.parametrize("table, verified", [({}, True), ({"verified": False}, False)])
def test_verified_is_true_unless_set_to_false(table, verified):
    config = parse_calibration_config(slot_config(fingerprint="0ae4dddd085c", **table))
    assert config.slots[2].verified is verified


def test_a_note_is_optional_and_other_keys_are_ignored():
    config = parse_calibration_config(
        {
            "verification_part": "thru",
            "nanovna": {
                "slots": {
                    "3": {"fingerprint": "0123456789ab", "calibrated_by": "me"},
                    "4": {"fingerprint": "ba9876543210", "note": "port 2 padded"},
                }
            },
        }
    )
    assert config.slots == {
        3: ExpectedCalibration("0123456789ab", ""),
        4: ExpectedCalibration("ba9876543210", "port 2 padded"),
    }


def test_no_slots_means_no_slot_has_an_expected_calibration():
    assert parse_calibration_config({"verification_part": "thru"}).slots == {}


def slot_config(slot="2", **table):
    """A parsed calibrations.toml with one slot's table."""
    return {"verification_part": "thru", "nanovna": {"slots": {slot: table}}}


@pytest.mark.parametrize(
    "config, message",
    [
        ({}, "needs a verification_part"),
        ({"verification_part": ""}, "needs a verification_part"),
        ({"verification_part": 3}, "needs a verification_part"),
        ({"verification_part": "thru", "nanovna": 5}, r"\[nanovna.slots\] must"),
        (
            {"verification_part": "thru", "nanovna": {"slots": ["2"]}},
            r"\[nanovna.slots\] must",
        ),
        (slot_config("5", fingerprint="0ae4dddd085c"), "'5' .* isn't a NanoVNA slot"),
        (slot_config("-1", fingerprint="0ae4dddd085c"), "isn't a NanoVNA slot"),
        (slot_config("two", fingerprint="0ae4dddd085c"), "isn't a NanoVNA slot"),
        (
            {"verification_part": "thru", "nanovna": {"slots": {"2": "0ae4dddd085c"}}},
            r"\[nanovna.slots.2\] must be a table",
        ),
        (slot_config(), "got None"),  # no fingerprint
        (slot_config(fingerprint="0AE4DDDD085C"), "lowercase hex"),  # capitals
        (slot_config(fingerprint="0ae4dddd085"), "12 lowercase hex"),  # 11 digits
        (slot_config(fingerprint="0ae4dddd085cc"), "12 lowercase hex"),  # 13
        (slot_config(fingerprint="0ae4dddd085g"), "12 lowercase hex"),  # not hex
        (slot_config(fingerprint=123456789012), "got 123456789012"),  # a number
        (slot_config(fingerprint="0ae4dddd085c", note=5), "note must be text"),
        # TOML's false, not a word or a number standing in for it
        (slot_config(fingerprint="0ae4dddd085c", verified="no"), "true or false"),
        (slot_config(fingerprint="0ae4dddd085c", verified=0), "got 0"),
    ],
)
def test_a_bad_calibration_config_is_refused(config, message):
    # A fingerprint that can never match would silently block its slot, so a
    # typo is an error here rather than a refusal at the bench.
    with pytest.raises(ValueError, match=message):
        parse_calibration_config(config)
