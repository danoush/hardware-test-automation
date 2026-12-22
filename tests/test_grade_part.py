"""Tests for grade_part() and the summary() methods in analytics/grading.py.

grade_part hands a sweep to grade_attenuation or grade_lowpass, whichever
fits the part's limits, so the scripts can grade any part in limits.toml.
summary() puts a grade's worst points into the words the scripts print.
The sweeps here are SIMULATED, built in each test; the real Nov 19 sweeps
are graded end to end in tests/test_regrade.py.
Run with:  pytest tests/test_grade_part.py -x
"""

import numpy as np
import pytest

from analytics.grading import (
    FilterGrade,
    Grade,
    grade_attenuation,
    grade_lowpass,
    grade_part,
)
from analytics.limits import AttenuatorLimits, FilterLimits
from core.vna import SweepResult

FREQS = np.linspace(50e3, 900e6, 101)  # the same 101 points the bench sweeps


def sweep_with_loss(loss_db):
    """A SIMULATED sweep with loss_db(frequency in Hz) of loss at each point."""
    s21 = 10 ** (-loss_db(FREQS) / 20) + 0j
    return SweepResult(frequency_hz=FREQS, s11=np.zeros_like(s21), s21=s21)


# A 3 dB pad reading 3.05 dB, rising to 3.2 dB above 600 MHz.
PAD = sweep_with_loss(lambda hz: np.where(hz > 600e6, 3.2, 3.05))
# A low-pass filter: 0.4 dB of loss to 150 MHz, 35 dB from 300 MHz up,
# and 25 dB in its first stopband point.
LOWPASS = sweep_with_loss(
    lambda hz: np.where(hz < 150e6, 0.4, np.where(hz < 310e6, 25.0, 35.0))
)


@pytest.mark.parametrize(
    "limits",
    [
        AttenuatorLimits(nominal_db=3.0, tolerance_db=0.1, band_hz=(50e3, 676e6)),
        AttenuatorLimits(nominal_db=3.0, tolerance_db=0.25, band_hz=(50e3, 900e6)),
        AttenuatorLimits(nominal_db=3.1, tolerance_db=0.1, band_hz=(1e6, 500e6)),
    ],
)
def test_an_attenuator_gets_grade_attenuation(limits):
    expected = grade_attenuation(
        PAD, limits.nominal_db, limits.tolerance_db, limits.band_hz
    )
    assert grade_part(PAD, limits) == expected


@pytest.mark.parametrize(
    "limits",
    [
        FilterLimits((50e3, 120e6), 1.0, (300e6, 900e6), 20.0),
        FilterLimits((50e3, 120e6), 0.3, (300e6, 900e6), 20.0),  # passband fails
        FilterLimits((50e3, 120e6), 1.0, (300e6, 900e6), 30.0),  # stopband fails
    ],
)
def test_a_filter_gets_grade_lowpass(limits):
    assert grade_part(LOWPASS, limits) == grade_lowpass(LOWPASS, limits)


def test_other_limits_are_refused():
    with pytest.raises(TypeError, match="No grader for dict"):
        grade_part(PAD, {"nominal_db": 3.0, "tolerance_db": 0.1})


def test_a_graders_own_error_comes_through():
    limits = AttenuatorLimits(nominal_db=3.0, tolerance_db=0.1, band_hz=(50e3, 2e9))
    with pytest.raises(ValueError, match="extends past the sweep"):
        grade_part(PAD, limits)


@pytest.mark.parametrize(
    "grade, text",
    [
        (Grade(True, 0.0614, 504.0224e6), "worst error +0.061 dB at 504.022 MHz"),
        (Grade(False, -0.35912, 549.0186e6), "worst error -0.359 dB at 549.019 MHz"),
        (Grade(False, 97.1349, 63.0466e6), "worst error +97.135 dB at 63.047 MHz"),
    ],
)
def test_an_attenuator_summary_gives_the_worst_point(grade, text):
    assert grade.summary() == text


@pytest.mark.parametrize(
    "grade, text",
    [
        (
            FilterGrade(True, 0.74912, 117.0436e6, 33.50712, 486.0229e6),
            "worst passband loss 0.749 dB at 117.044 MHz, "
            "worst stopband rejection 33.507 dB at 486.023 MHz",
        ),
        (
            FilterGrade(False, 1.2504, 99.0451e6, 19.2496, 306.0331e6),
            "worst passband loss 1.250 dB at 99.045 MHz, "
            "worst stopband rejection 19.250 dB at 306.033 MHz",
        ),
    ],
)
def test_a_filter_summary_gives_each_bands_worst_point(grade, text):
    assert grade.summary() == text


@pytest.mark.parametrize(
    "grade",
    [Grade(True, 0.01, 1e6), FilterGrade(False, 2.0, 1e6, 10.0, 400e6)],
)
def test_a_summary_leaves_the_verdict_to_the_script(grade):
    assert "PASS" not in grade.summary() and "FAIL" not in grade.summary()


def test_the_summary_follows_the_grade_it_came_from():
    limits = FilterLimits((50e3, 120e6), 1.0, (300e6, 900e6), 20.0)
    grade = grade_part(LOWPASS, limits)
    assert grade.passed
    assert grade.summary() == (
        "worst passband loss 0.400 dB at 0.050 MHz, "
        "worst stopband rejection 25.000 dB at 306.033 MHz"
    )
