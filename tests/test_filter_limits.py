"""Tests for filter_limits() in analytics/limits.py.

Same style as test_attenuator_limits.py: most tests parse a TOML snippet written right
here, and the last test reads config/limits.toml.
Run with:  pytest tests/test_filter_limits.py -x
"""

import tomllib

import pytest

from analytics.limits import FilterLimits, filter_limits, load_limits

# Two filters with different numbers everywhere, so a value copied from one
# filter to the other, or typed into the code, gets caught.
TWO_FILTERS = """
[filters.vlf120]
passband_hz = [50e3, 120e6]
max_passband_loss_db = 1.0
stopband_hz = [300e6, 900e6]
min_stopband_rejection_db = 20.0

[filters.lpf50]
description = "extra keys are allowed"
passband_hz = [1e6, 50e6]
max_passband_loss_db = 1.5
stopband_hz = [100e6, 600e6]
min_stopband_rejection_db = 30.0
"""

FOUR_KEYS = [
    "passband_hz",
    "max_passband_loss_db",
    "stopband_hz",
    "min_stopband_rejection_db",
]


def two_filters():
    """A fresh parsed copy for each test, so one test's edits can't leak."""
    return tomllib.loads(TWO_FILTERS)


def test_returns_the_requested_filters_limits():
    config = two_filters()
    assert filter_limits(config, "vlf120") == FilterLimits(
        passband_hz=(50e3, 120e6),
        max_passband_loss_db=1.0,
        stopband_hz=(300e6, 900e6),
        min_stopband_rejection_db=20.0,
    )
    assert filter_limits(config, "lpf50") == FilterLimits(
        passband_hz=(1e6, 50e6),
        max_passband_loss_db=1.5,
        stopband_hz=(100e6, 600e6),
        min_stopband_rejection_db=30.0,
    )


def test_numbers_come_back_as_floats_and_bands_as_tuples():
    config = tomllib.loads("""
[filters.lpf100]
passband_hz = [50_000, 100_000_000]
max_passband_loss_db = 1
stopband_hz = [200_000_000, 900_000_000]
min_stopband_rejection_db = 40
""")
    limits = filter_limits(config, "lpf100")
    assert isinstance(limits.max_passband_loss_db, float)
    assert isinstance(limits.min_stopband_rejection_db, float)
    for band in (limits.passband_hz, limits.stopband_hz):
        assert isinstance(band, tuple)
        assert all(isinstance(edge, float) for edge in band)
    assert limits.stopband_hz == (200e6, 900e6)


def test_unknown_filter_raises_and_lists_the_filters():
    with pytest.raises(ValueError, match="vlf999 is not found") as excinfo:
        filter_limits(two_filters(), "vlf999")
    message = str(excinfo.value)
    assert "vlf120" in message
    assert "lpf50" in message


def test_an_attenuator_is_not_a_filter():
    # Attenuators and filters live in separate tables.
    config = tomllib.loads(
        TWO_FILTERS
        + """
[attenuators.pad_3db]
nominal_db = 3.0
tolerance_db = 0.1
band_hz = [50e3, 675e6]
"""
    )
    with pytest.raises(ValueError, match="pad_3db is not found"):
        filter_limits(config, "pad_3db")


def test_file_without_filters_raises_value_error_not_key_error():
    attenuators_only = tomllib.loads("""
[attenuators.thru]
nominal_db = 0
tolerance_db = 0.15
band_hz = [50e3, 676e6]
""")
    with pytest.raises(ValueError, match="no filters"):
        filter_limits(attenuators_only, "vlf120")
    with pytest.raises(ValueError, match="no filters"):
        filter_limits({}, "vlf120")


@pytest.mark.parametrize("key", FOUR_KEYS)
def test_missing_key_raises_and_names_it(key):
    config = two_filters()
    del config["filters"]["vlf120"][key]
    with pytest.raises(ValueError, match=f"vlf120 is missing {key}"):
        filter_limits(config, "vlf120")


# Two parametrize lines make a grid: every key is tried with every value.
@pytest.mark.parametrize("key", ["max_passband_loss_db", "min_stopband_rejection_db"])
@pytest.mark.parametrize("value", [0, 0.0, -1.0])
def test_loss_limits_must_be_positive(key, value):
    config = two_filters()
    config["filters"]["vlf120"][key] = value
    with pytest.raises(ValueError, match=f"vlf120 {key} must be positive"):
        filter_limits(config, "vlf120")


@pytest.mark.parametrize("band_key", ["passband_hz", "stopband_hz"])
@pytest.mark.parametrize("band", [[300e6], [1e6, 2e6, 3e6], "50e3-120e6", 120e6])
def test_band_must_be_a_list_of_two(band_key, band):
    config = two_filters()
    config["filters"]["vlf120"][band_key] = band
    # The message names the part and the band: whoever reads it is about to
    # edit that line of limits.toml.
    with pytest.raises(
        ValueError, match=f"vlf120 {band_key} must contain exactly two numbers"
    ):
        filter_limits(config, "vlf120")


@pytest.mark.parametrize("band_key", ["passband_hz", "stopband_hz"])
@pytest.mark.parametrize("band", [[50e3, "120e6"], [50e3, True]])
def test_band_edges_must_be_numbers(band_key, band):
    config = two_filters()
    config["filters"]["vlf120"][band_key] = band
    with pytest.raises(ValueError, match="vlf120 limits must be numbers"):
        filter_limits(config, "vlf120")


@pytest.mark.parametrize("band_key", ["passband_hz", "stopband_hz"])
@pytest.mark.parametrize("band", [[120e6, 50e3], [50e3, 50e3]])
def test_band_low_edge_must_be_below_high_edge(band_key, band):
    config = two_filters()
    config["filters"]["vlf120"][band_key] = band
    with pytest.raises(
        ValueError, match=f"vlf120 {band_key} low edge must be less than high edge"
    ):
        filter_limits(config, "vlf120")


@pytest.mark.parametrize(
    ("passband", "stopband"),
    [
        ([50e3, 400e6], [300e6, 900e6]),  # the passband runs into the stopband
        ([50e3, 120e6], [10e6, 900e6]),  # the stopband starts inside the passband
    ],
)
def test_passband_must_not_overlap_stopband(passband, stopband):
    config = two_filters()
    config["filters"]["vlf120"]["passband_hz"] = passband
    config["filters"]["vlf120"]["stopband_hz"] = stopband
    with pytest.raises(
        ValueError, match="vlf120 passband_hz must not overlap stopband_hz"
    ):
        filter_limits(config, "vlf120")


def test_passband_may_end_where_stopband_starts():
    config = two_filters()
    config["filters"]["vlf120"]["stopband_hz"] = [120e6, 900e6]
    assert filter_limits(config, "vlf120").stopband_hz == (120e6, 900e6)


def test_limits_file_has_the_vlf120():
    limits = filter_limits(load_limits(), "vlf120")
    assert limits.passband_hz == (50e3, 120e6)
    assert limits.max_passband_loss_db == 1.0
    assert limits.stopband_hz == (300e6, 900e6)
    assert limits.min_stopband_rejection_db == 20.0
