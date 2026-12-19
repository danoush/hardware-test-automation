"""Tests for analytics/harmonics.py."""

from pathlib import Path

import numpy as np
import pytest

from analytics.harmonics import (
    attenuation_verdict,
    find_peak,
    level_at,
    noise_floor_dbm,
    scans_disagree,
)
from core.scan_file import load_scan
from core.spectrum_analyzer import SpectrumScan

FIXTURES = Path(__file__).parent / "fixtures"


def scan_with_line(line_dbm, floor_dbm, line_index=4, points=11):
    """A scan of `points` points 10 kHz apart: a flat floor plus one line."""
    level = np.full(points, floor_dbm)
    level[line_index] = line_dbm
    frequency_hz = 199.95e6 + 10e3 * np.arange(points)
    return SpectrumScan(frequency_hz=frequency_hz, level_dbm=level)


@pytest.mark.parametrize(
    "line_dbm, floor_dbm, line_index",
    [(-11.9, -96.0, 4), (-47.5, -88.0, 7)],
)
def test_find_peak_reports_line_floor_and_margin(line_dbm, floor_dbm, line_index):
    peak = find_peak(scan_with_line(line_dbm, floor_dbm, line_index))
    assert peak.level_dbm == line_dbm
    assert peak.floor_dbm == floor_dbm
    assert peak.margin_db == pytest.approx(line_dbm - floor_dbm)
    assert peak.frequency_hz == pytest.approx(199.95e6 + 10e3 * line_index)


def test_noise_floor_is_the_median_not_the_mean():
    scan = scan_with_line(-10.0, -95.0)
    assert noise_floor_dbm(scan) == -95.0  # one strong line doesn't drag it up


def test_level_at_takes_the_nearest_point():
    scan = scan_with_line(-20.0, -90.0, line_index=4)
    assert level_at(scan, 199.99e6 + 3e3) == -20.0  # 3 kHz from the line's point
    assert level_at(scan, 199.95e6) == -90.0


@pytest.mark.parametrize(
    "shift_db, fundamental_shift_db, margin_db, max_shift_db, min_margin_db, expected",
    [
        (0.0, 0.0, 30.0, 5.0, 10.0, "real"),
        (
            -0.4,
            -0.4,
            30.0,
            5.0,
            10.0,
            "real",
        ),  # attenuator error moves every line alike
        (2.3, -0.4, 30.0, 5.0, 10.0, "real"),  # Dec 9's 4th harmonic: +2.7 dB relative
        (-10.0, 0.0, 30.0, 5.0, 10.0, "analyzer-made"),  # overload product drops
        (+10.0, 0.0, 30.0, 5.0, 10.0, "analyzer-made"),  # internal spur rises
        (4.0, 0.0, 30.0, 5.0, 10.0, "real"),
        (4.0, 0.0, 30.0, 3.0, 10.0, "analyzer-made"),  # a tighter threshold
        (-10.0, 0.0, 8.0, 5.0, 10.0, "near floor"),
        (-10.0, 0.0, 8.0, 5.0, 6.0, "analyzer-made"),  # a lower margin requirement
    ],
)
def test_attenuation_verdict(
    shift_db, fundamental_shift_db, margin_db, max_shift_db, min_margin_db, expected
):
    verdict = attenuation_verdict(
        shift_db,
        fundamental_shift_db,
        margin_db,
        max_shift_db=max_shift_db,
        min_margin_db=min_margin_db,
    )
    assert verdict == expected


# scans_disagree: the levels below are made up unless a test says otherwise.
# Each case is one window scanned twice: first with less attenuation, then
# with more, where the floor reads 10 dB higher.


def window(line_dbm, floor_dbm):
    """A window with a flat floor and, unless line_dbm is None, one line."""
    if line_dbm is None:
        return scan_with_line(floor_dbm, floor_dbm)
    return scan_with_line(line_dbm, floor_dbm)


@pytest.mark.parametrize(
    "first_line_dbm, repeat_line_dbm, fundamental_shift_db",
    [
        (-44.6, -44.6, 0.0),  # a real line stays put
        (-44.6, -43.6, 1.0),  # ...and moves with the fundamental
        (-60.0, -80.0, 0.0),  # a 3rd-order product drops 20 dB
        (-80.0, -70.0, 0.0),  # an internal spur rises 10 dB
        (None, None, 0.0),  # noise only
    ],
)
def test_moves_that_some_cause_explains_pass(
    first_line_dbm, repeat_line_dbm, fundamental_shift_db
):
    first = window(first_line_dbm, -98.0)
    repeat = window(repeat_line_dbm, -88.0)
    assert scans_disagree(first, repeat, fundamental_shift_db) is None


def test_a_line_only_the_repeat_shows_is_flagged():
    # The Dec 17 pattern: the first scan misses the line entirely.
    problem = scans_disagree(window(None, -103.0), window(-43.8, -88.0), 1.0)
    assert problem == (
        "the scan with more attenuation shows a line at 199.990 MHz (-43.80 dBm) "
        "that the other reads 58.2 dB lower, and more attenuation can't reveal "
        "a line"
    )


def test_a_line_that_falls_further_than_any_product_is_flagged():
    problem = scans_disagree(window(-44.6, -98.0), window(None, -88.0), 0.0)
    assert problem == (
        "the line at 199.990 MHz (-44.60 dBm) reads 43.4 dB lower with more "
        "attenuation, further than any analyzer-made product drops"
    )


@pytest.mark.parametrize(
    "first_line_dbm, fundamental_shift_db, max_rise_db, flagged",
    [
        (-86.0, 0.0, 15.0, True),  # rises 16 dB
        (-86.0, 2.0, 15.0, False),  # 14 dB once the fundamental's 2 dB is taken out
        (-86.0, 0.0, 20.0, False),  # a looser limit
        (-82.0, 0.0, 10.0, True),  # rises 12 dB against a tighter limit
    ],
)
def test_the_rise_limit_and_the_fundamentals_move_are_used(
    first_line_dbm, fundamental_shift_db, max_rise_db, flagged
):
    first = window(first_line_dbm, -98.0)
    repeat = window(-70.0, -88.0)
    problem = scans_disagree(
        first, repeat, fundamental_shift_db, max_rise_db=max_rise_db
    )
    assert (problem is not None) == flagged


@pytest.mark.parametrize("max_drop_db, flagged", [(25.0, True), (50.0, False)])
def test_the_drop_limit_is_used(max_drop_db, flagged):
    problem = scans_disagree(
        window(-44.6, -98.0), window(None, -88.0), 0.0, max_drop_db=max_drop_db
    )
    assert (problem is not None) == flagged


def test_a_point_below_the_margin_isnt_treated_as_a_line():
    # 8 dB above the floor: with min_margin_db=10 it isn't a line, at 5 it is.
    first, repeat = window(None, -98.0), window(-80.0, -88.0)
    assert scans_disagree(first, repeat, 0.0) is None
    assert scans_disagree(first, repeat, 0.0, min_margin_db=5.0) is not None


def real_scans(day):
    """The 4th harmonic's two scans from a real run (copied from data/)."""
    return (
        load_scan(FIXTURES / f"tinysa_{day}_h4_att10db.csv")[0],
        load_scan(FIXTURES / f"tinysa_{day}_h4_att20db.csv")[0],
    )


def test_dec17s_missed_line_is_flagged():
    # Real scans: the fundamental moved +1.03 dB in that run (its h1 scans).
    problem = scans_disagree(*real_scans("dec17"), 1.03125)
    assert problem is not None
    assert problem.startswith(
        "the scan with more attenuation shows a line at 800.000 MHz (-43.78 dBm)"
    )


def test_dec16s_scans_of_the_same_line_agree():
    # Real scans from the day before; the fundamental moved +1.0 dB.
    assert scans_disagree(*real_scans("dec16"), 1.0) is None
