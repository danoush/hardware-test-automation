"""Tests for part_limits() in analytics/limits.py.

part_limits finds a part in either section of the limits file and hands it
to attenuator_limits or filter_limits, so the scripts don't need to know
which kind of part they were given.
Run with:  pytest tests/test_part_limits.py -x
"""

import tomllib

import pytest

from analytics.limits import (
    AttenuatorLimits,
    FilterLimits,
    attenuator_limits,
    filter_limits,
    load_limits,
    part_limits,
)

# Two attenuators, then two filters. The "not found" test expects the names
# in exactly this order: attenuators first, each section in file order.
FOUR_PARTS = """
[attenuators.pad_6db]
nominal_db = 6.0
tolerance_db = 0.2
band_hz = [1e6, 500e6]

[attenuators.thru]
nominal_db = 0.0
tolerance_db = 0.15
band_hz = [50e3, 676e6]

[filters.vlf120]
passband_hz = [50e3, 120e6]
max_passband_loss_db = 1.0
stopband_hz = [300e6, 900e6]
min_stopband_rejection_db = 20.0

[filters.lpf_50]
passband_hz = [1e6, 50e6]
max_passband_loss_db = 1.5
stopband_hz = [100e6, 800e6]
min_stopband_rejection_db = 30.0
"""


def four_parts():
    """A fresh dict each time, so a test can change it without affecting others."""
    return tomllib.loads(FOUR_PARTS)


@pytest.mark.parametrize("part", ["pad_6db", "thru"])
def test_an_attenuator_gets_what_attenuator_limits_returns(part):
    config = four_parts()
    assert part_limits(config, part) == attenuator_limits(config, part)


@pytest.mark.parametrize("part", ["vlf120", "lpf_50"])
def test_a_filter_gets_what_filter_limits_returns(part):
    config = four_parts()
    assert part_limits(config, part) == filter_limits(config, part)


def test_an_unknown_part_lists_every_part_attenuators_first():
    with pytest.raises(ValueError) as excinfo:
        part_limits(four_parts(), "pad_7db")
    assert str(excinfo.value) == (
        "pad_7db is not found in part database. Please select from:\n"
        "pad_6db\nthru\nvlf120\nlpf_50"
    )


@pytest.mark.parametrize(
    "config",
    [{}, {"attenuators": {}}, {"filters": {}}, {"attenuators": {}, "filters": {}}],
)
def test_missing_sections_raise_value_error_not_key_error(config):
    with pytest.raises(ValueError, match="lpf_50 is not found in part database"):
        part_limits(config, "lpf_50")


@pytest.mark.parametrize("part", ["thru", "vlf120"])
def test_a_part_in_both_sections_is_refused(part):
    # Grading it with either section's limits could pass a part that the
    # other section would fail, so refuse to guess.
    config = four_parts()
    config["attenuators"][part] = {
        "nominal_db": 1.0,
        "tolerance_db": 0.1,
        "band_hz": [1e6, 2e6],
    }
    config["filters"][part] = {
        "passband_hz": [50e3, 10e6],
        "max_passband_loss_db": 0.5,
        "stopband_hz": [20e6, 900e6],
        "min_stopband_rejection_db": 25.0,
    }
    with pytest.raises(ValueError, match=f"{part} is in both attenuators and filters"):
        part_limits(config, part)


def test_a_bad_table_is_still_checked():
    config = four_parts()
    config["attenuators"]["thru"]["tolerance_db"] = 0
    with pytest.raises(ValueError, match="thru tolerance_db must be positive"):
        part_limits(config, "thru")
    config["filters"]["lpf_50"]["stopband_hz"] = [100e6]
    with pytest.raises(
        ValueError, match="lpf_50 stopband_hz must contain exactly two numbers"
    ):
        part_limits(config, "lpf_50")


def test_every_part_in_the_limits_file_resolves():
    config = load_limits()
    for part in config["attenuators"]:
        assert isinstance(part_limits(config, part), AttenuatorLimits)
    for part in config["filters"]:
        assert isinstance(part_limits(config, part), FilterLimits)


@pytest.mark.parametrize("section", ["attenuators", "filters"])
def test_a_section_that_isnt_a_table_is_refused(section):
    # In TOML, `attenuators = 5` instead of [attenuators.x] tables. Without
    # this check, `part in 5` would raise a TypeError that names no section.
    config = four_parts()
    config[section] = 5
    with pytest.raises(ValueError, match=rf"\[{section}\] in the limits file"):
        part_limits(config, "thru")
