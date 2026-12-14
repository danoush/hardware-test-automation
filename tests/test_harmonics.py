"""Tests for analytics/harmonics.py."""

import numpy as np
import pytest

from analytics.harmonics import (
    attenuation_verdict,
    find_peak,
    level_at,
    noise_floor_dbm,
)
from core.spectrum_analyzer import SpectrumScan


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
