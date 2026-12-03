"""Tests for analytics/grading.py.

Most tests build a synthetic sweep with a known attenuation at every point.
Two pad tests use real 5-point pad readings from Nov 8 and Nov 10, and the
low-pass tests at the end finish with the real VLF-120+ sweeps from Nov 19.
Run with:  pytest tests/test_grading.py -x
"""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from analytics.grading import grade_attenuation, grade_lowpass
from analytics.limits import FilterLimits, filter_limits, load_limits
from core.sweep_file import load_sweep
from core.vna import SweepResult

FREQS = np.linspace(50e3, 900e6, 101)  # the same 101 points used in sweeps


def make_sweep(attenuation_db, freqs=FREQS):
    """A SweepResult whose S21 has the given attenuation (in dB) at each point."""
    attenuation_db = np.asarray(attenuation_db, dtype=float)
    s21 = 10 ** (-attenuation_db / 20) + 0j  # 3 dB of loss -> |S21| = 0.708
    return SweepResult(
        frequency_hz=np.asarray(freqs, dtype=float), s11=np.zeros_like(s21), s21=s21
    )


def flat(attenuation_db):
    """A sweep with the same attenuation at all 101 points."""
    return make_sweep(np.full(FREQS.shape, attenuation_db))


def test_pad_exactly_at_nominal_passes():
    grade = grade_attenuation(
        flat(3.0), nominal_db=3.0, tolerance_db=0.1, band_hz=(50e3, 900e6)
    )
    assert grade.passed
    assert grade.worst_error_db == pytest.approx(0.0, abs=1e-9)


def test_small_errors_within_tolerance_pass():
    attenuation = np.full(FREQS.shape, 3.0)
    attenuation[::2] = 3.09  # every other point 0.09 dB heavy
    attenuation[1::2] = 2.92  # the rest 0.08 dB light
    grade = grade_attenuation(make_sweep(attenuation), 3.0, 0.1, (50e3, 900e6))
    assert grade.passed


def test_too_little_loss_fails():
    # Tolerance applies both ways: a pad that reads light is out of spec as well.
    grade = grade_attenuation(flat(2.85), 3.0, 0.1, (50e3, 900e6))
    assert not grade.passed
    assert grade.worst_error_db == pytest.approx(-0.15)


def test_reports_worst_error_and_its_frequency():
    attenuation = np.full(FREQS.shape, 3.0)
    attenuation[40] = 3.25
    grade = grade_attenuation(make_sweep(attenuation), 3.0, 0.1, (50e3, 900e6))
    assert not grade.passed
    assert grade.worst_error_db == pytest.approx(0.25)
    assert grade.worst_frequency_hz == FREQS[40]


def test_largest_magnitude_wins_and_keeps_its_sign():
    # -0.30 dB beats +0.15 dB: worst means farthest from nominal, either way.
    attenuation = np.full(FREQS.shape, 3.0)
    attenuation[10] = 2.70
    attenuation[20] = 3.15
    grade = grade_attenuation(make_sweep(attenuation), 3.0, 0.1, (50e3, 900e6))
    assert not grade.passed
    assert grade.worst_error_db == pytest.approx(-0.30)
    assert grade.worst_frequency_hz == FREQS[10]


def test_points_outside_the_band_are_ignored():
    attenuation = np.full(FREQS.shape, 3.0)
    attenuation[100] = 3.5  # bad only at 900 MHz
    grade = grade_attenuation(make_sweep(attenuation), 3.0, 0.1, (50e3, 675.013e6))
    assert grade.passed


def test_band_edges_are_included():
    attenuation = np.full(FREQS.shape, 3.0)
    attenuation[50] = 3.5  # exactly on the band's upper edge
    grade = grade_attenuation(make_sweep(attenuation), 3.0, 0.1, (FREQS[10], FREQS[50]))
    assert not grade.passed
    assert grade.worst_frequency_hz == FREQS[50]


def test_out_of_range_band_raises():
    with pytest.raises(ValueError, match="extends past the sweep"):
        grade_attenuation(flat(3.0), 3.0, 0.1, (1e9, 2e9))  # above the whole sweep


# ---------- measured sample data ----------

SAMPLE_FREQS = np.array([50e3, 225.037e6, 450.025e6, 675.013e6, 900e6])


def measured(s21_db):
    """A 5-point sweep built from S21 readings in dB (negative numbers)."""
    return make_sweep(-np.asarray(s21_db), freqs=SAMPLE_FREQS)


def test_3db_pad_fails_its_spec():
    # Nov 10, NanoVNA barrel, run 1
    pad = measured([-2.74, -2.78, -2.81, -2.80, -2.51])
    grade = grade_attenuation(pad, 3.0, 0.1, (50e3, 675.013e6))
    assert not grade.passed
    assert grade.worst_error_db == pytest.approx(-0.26)
    assert grade.worst_frequency_hz == 50e3


def test_10db_pad_passes_up_to_450_mhz():
    # Nov 8, first calibration
    pad = measured([-9.91, -9.99, -9.95, -9.86, -9.39])
    grade = grade_attenuation(pad, 10.0, 0.1, (50e3, 450.025e6))
    assert grade.passed
    assert grade.worst_error_db == pytest.approx(-0.09)


# ---------- More tests ----------


def test_for_incorrect_hardcoding():
    grade = grade_attenuation(flat(3.2), 3.0, 0.3, (50e3, 900e6))
    assert grade.passed
    assert grade.worst_error_db == pytest.approx(0.2)


def test_band_past_sweep_raises():
    with pytest.raises(ValueError, match="extends past the sweep"):
        grade_attenuation(flat(3.0), 3.0, 0.1, (50e3, 1e9))


def test_empty_band_raises():
    pad = measured([-2.74, -2.78, -2.81, -2.80, -2.51])
    with pytest.raises(ValueError, match="contains no sampled frequencies"):
        grade_attenuation(pad, 3.0, 0.1, (1e6, 2e6))


@pytest.mark.parametrize("band_hz", [(), (50e3,)])
def test_band_without_two_edges_raises(band_hz):
    with pytest.raises(ValueError, match="exactly two frequency boundaries"):
        grade_attenuation(flat(3.0), 3.0, 0.1, band_hz)


# ---------- grade_lowpass: low-pass filters like the VLF-120+ ----------

# Seven points: three in the passband, one between the bands, three in the
# stopband. GOOD_FILTER is the loss in dB at each of them.
LOWPASS_FREQS = [50e3, 60e6, 120e6, 200e6, 300e6, 600e6, 900e6]
GOOD_FILTER = [0.2, 0.5, 0.8, 3.0, 25.0, 40.0, 30.0]

VLF120_LIMITS = FilterLimits(
    passband_hz=(50e3, 120e6),
    max_passband_loss_db=1.0,
    stopband_hz=(300e6, 900e6),
    min_stopband_rejection_db=20.0,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "2026-11-19"


def lowpass(loss_db):
    """A seven-point sweep with the given loss (in dB) at LOWPASS_FREQS."""
    return make_sweep(loss_db, freqs=LOWPASS_FREQS)


def test_lowpass_within_limits_passes_and_reports_both_worst_points():
    grade = grade_lowpass(lowpass(GOOD_FILTER), VLF120_LIMITS)
    assert grade.passed
    assert grade.worst_passband_loss_db == pytest.approx(0.8)
    assert grade.worst_passband_frequency_hz == 120e6
    assert grade.worst_stopband_rejection_db == pytest.approx(25.0)
    assert grade.worst_stopband_frequency_hz == 300e6


def test_lowpass_with_too_much_passband_loss_fails():
    sweep = lowpass([0.2, 1.2, 0.8, 3.0, 25.0, 40.0, 30.0])
    grade = grade_lowpass(sweep, VLF120_LIMITS)
    assert not grade.passed
    assert grade.worst_passband_loss_db == pytest.approx(1.2)
    assert grade.worst_passband_frequency_hz == 60e6


def test_lowpass_with_too_little_stopband_rejection_fails():
    sweep = lowpass([0.2, 0.5, 0.8, 3.0, 25.0, 15.0, 30.0])
    grade = grade_lowpass(sweep, VLF120_LIMITS)
    assert not grade.passed
    assert grade.worst_stopband_rejection_db == pytest.approx(15.0)
    assert grade.worst_stopband_frequency_hz == 600e6


def test_lowpass_ignores_points_between_the_bands():
    # 10 dB at 200 MHz would fail the passband limit, and the stopband limit
    # too, if either band wrongly included that point.
    sweep = lowpass([0.2, 0.5, 0.8, 10.0, 25.0, 40.0, 30.0])
    grade = grade_lowpass(sweep, VLF120_LIMITS)
    assert grade.passed
    assert grade.worst_passband_loss_db == pytest.approx(0.8)
    assert grade.worst_stopband_rejection_db == pytest.approx(25.0)


# replace() copies a frozen dataclass with the fields you name changed.
@pytest.mark.parametrize(
    ("limits", "expected_pass"),
    [
        (VLF120_LIMITS, True),
        (replace(VLF120_LIMITS, max_passband_loss_db=0.7), False),  # 0.8 too much
        (
            replace(VLF120_LIMITS, min_stopband_rejection_db=26.0),
            False,
        ),  # 25 too little
    ],
)
def test_lowpass_uses_the_limits_it_is_given(limits, expected_pass):
    assert grade_lowpass(lowpass(GOOD_FILTER), limits).passed == expected_pass


def test_lowpass_uses_the_bands_it_is_given():
    limits = replace(
        VLF120_LIMITS, passband_hz=(50e3, 60e6), stopband_hz=(600e6, 900e6)
    )
    grade = grade_lowpass(lowpass(GOOD_FILTER), limits)
    assert grade.worst_passband_loss_db == pytest.approx(0.5)
    assert grade.worst_passband_frequency_hz == 60e6
    assert grade.worst_stopband_rejection_db == pytest.approx(30.0)
    assert grade.worst_stopband_frequency_hz == 900e6


@pytest.mark.parametrize(
    ("passband_hz", "stopband_hz", "message"),
    [
        ((10e3, 120e6), (300e6, 900e6), "extends past the sweep"),
        ((50e3, 120e6), (300e6, 1.85e9), "extends past the sweep"),
        ((70e6, 110e6), (300e6, 900e6), "contains no sampled frequencies"),
        ((50e3, 120e6), (650e6, 850e6), "contains no sampled frequencies"),
    ],
)
def test_lowpass_refuses_a_band_it_cannot_grade(passband_hz, stopband_hz, message):
    limits = replace(VLF120_LIMITS, passband_hz=passband_hz, stopband_hz=stopband_hz)
    with pytest.raises(ValueError, match=message):
        grade_lowpass(lowpass(GOOD_FILTER), limits)


@pytest.mark.parametrize(
    ("name", "passband_db", "passband_mhz", "stopband_db", "stopband_mhz"),
    [
        ("vlf120_run1_175300.csv", 0.749, 117.0435, 33.507, 486.023),
        ("vlf120_run2_175835.csv", 0.748, 117.0435, 33.429, 495.0225),
    ],
)
def test_lowpass_passes_the_real_vlf120_sweeps(
    name, passband_db, passband_mhz, stopband_db, stopband_mhz
):
    sweep, _ = load_sweep(DATA_DIR / name)
    grade = grade_lowpass(sweep, filter_limits(load_limits(), "vlf120"))
    assert grade.passed
    assert grade.worst_passband_loss_db == pytest.approx(passband_db, abs=0.001)
    assert grade.worst_passband_frequency_hz / 1e6 == pytest.approx(passband_mhz)
    assert grade.worst_stopband_rejection_db == pytest.approx(stopband_db, abs=0.001)
    assert grade.worst_stopband_frequency_hz / 1e6 == pytest.approx(stopband_mhz)


# ---------- one-sided limits: the worst point keeps its sign ----------


def test_lowpass_passband_gain_does_not_hide_the_highest_loss():
    # Near 0 dB this station reads within about 0.1 dB either way, so a
    # low-loss part can read slightly negative loss (gain). -0.15 is farther
    # from zero than 0.12, but 0.12 dB is the most loss, so it's the worst
    # point, and it's over this 0.1 dB limit.
    sweep = lowpass([-0.15, 0.12, 0.05, 3.0, 25.0, 40.0, 30.0])
    limits = replace(VLF120_LIMITS, max_passband_loss_db=0.1)
    grade = grade_lowpass(sweep, limits)
    assert not grade.passed
    assert grade.worst_passband_loss_db == pytest.approx(0.12)
    assert grade.worst_passband_frequency_hz == 60e6


def test_lowpass_on_a_thru_reports_the_lowest_signed_stopband_loss():
    # The wrong part in the fixture: a thru graded as a VLF-120+. Every point
    # reads near 0 dB. The stopband's worst point is the least loss, -0.08 dB
    # at 600 MHz, not the reading closest to zero.
    sweep = lowpass([0.02, 0.05, 0.08, 0.06, 0.05, -0.08, 0.1])
    grade = grade_lowpass(sweep, VLF120_LIMITS)
    assert not grade.passed
    assert grade.worst_stopband_rejection_db == pytest.approx(-0.08)
    assert grade.worst_stopband_frequency_hz == 600e6


@pytest.mark.parametrize(
    "loss_db", [GOOD_FILTER, [0.2, 1.2, 0.8, 3.0, 25.0, 40.0, 30.0]]
)
def test_lowpass_passed_is_a_plain_bool(loss_db):
    # A NumPy bool isn't a bool: isinstance() and `is True` both say no.
    grade = grade_lowpass(lowpass(loss_db), VLF120_LIMITS)
    assert isinstance(grade.passed, bool)
