"""Pass/fail grading of measured sweeps against limits.

This is analysis code: it works on SweepResult data and never touches hardware.
Limits arrive as arguments (ultimately from config), never as constants here.
"""

from dataclasses import dataclass

import numpy as np

from analytics.limits import AttenuatorLimits, FilterLimits
from core.vna import SweepResult


@dataclass(frozen=True)
class Grade:
    """The outcome of grading one sweep.

    Attributes:
        passed: True if every point in the band is within tolerance.
        worst_error_db: The error with the largest magnitude, sign kept:
            measured attenuation minus nominal. Negative means less loss
            than the label says.
        worst_frequency_hz: The frequency where that worst error occurs.
    """

    passed: bool
    worst_error_db: float
    worst_frequency_hz: float

    def summary(self) -> str:
        """The worst point in words, e.g. "worst error -0.359 dB at 549.019 MHz".

        No PASS or FAIL: the scripts print that from `passed`, in their own
        layout.
        """
        return (
            f"worst error {self.worst_error_db:+.3f} dB "
            f"at {self.worst_frequency_hz / 1e6:.3f} MHz"
        )


@dataclass(frozen=True)
class FilterGrade:
    """The outcome of grading one low-pass filter sweep.

    Attributes:
        passed: True if the passband and the stopband both meet their limits.
        worst_passband_loss_db: The highest loss in the passband.
        worst_passband_frequency_hz: Where that loss occurs.
        worst_stopband_rejection_db: The lowest loss in the stopband.
        worst_stopband_frequency_hz: Where that loss occurs.
    """

    passed: bool
    worst_passband_loss_db: float
    worst_passband_frequency_hz: float
    worst_stopband_rejection_db: float
    worst_stopband_frequency_hz: float

    def summary(self) -> str:
        """Each band's worst point in words: the passband's highest loss and
        the stopband's lowest, e.g. "worst passband loss 0.749 dB at
        117.043 MHz, worst stopband rejection 33.507 dB at 486.023 MHz".

        No PASS or FAIL: the scripts print that from `passed`.
        """
        return (
            f"worst passband loss {self.worst_passband_loss_db:.3f} dB "
            f"at {self.worst_passband_frequency_hz / 1e6:.3f} MHz, "
            f"worst stopband rejection {self.worst_stopband_rejection_db:.3f} dB "
            f"at {self.worst_stopband_frequency_hz / 1e6:.3f} MHz"
        )


def grade_attenuation(
    result: SweepResult,
    nominal_db: float,
    tolerance_db: float,
    band_hz: tuple[float, float],
) -> Grade:
    """Grade an attenuator's S21 against nominal ± tolerance across a band.

    Attenuation is the loss as a positive number: -20 * log10(|S21|).
    A 3 dB pad should measure 3.0, not -3.0.

    Args:
        result: The measured sweep.
        nominal_db: The attenuation printed on the part, e.g. 3.0.
        tolerance_db: The allowed deviation either way, e.g. 0.1.
        band_hz: (low, high) in Hz, both ends included. Points outside the
            band are ignored.

    Returns:
        A Grade. It passes only if |error| <= tolerance_db at every point
        in the band.

    Raises:
        ValueError: if band extends beyond the sweep (on either side).
        ValueError: if band_hz does not contain exactly two boundaries.
        ValueError: if no sweep points fall inside the band. Never pass a
            part you didn't measure.
    """
    if len(band_hz) != 2:
        raise ValueError("band_hz must contain exactly two frequency boundaries.")
    band_low_hz = band_hz[0]
    band_high_hz = band_hz[1]
    sweep_low_hz = result.frequency_hz[0]
    sweep_high_hz = result.frequency_hz[-1]
    if band_low_hz < sweep_low_hz or band_high_hz > sweep_high_hz:
        raise ValueError(
            f"Band {band_low_hz:g} to {band_high_hz:g} Hz extends past the sweep ({sweep_low_hz:g} to {sweep_high_hz:g} Hz)."
        )
    mask = (result.frequency_hz >= band_low_hz) & (result.frequency_hz <= band_high_hz)
    freqs_hz = result.frequency_hz[mask]
    if freqs_hz.size == 0:
        raise ValueError(
            f"Band {band_low_hz:g} to {band_high_hz:g} Hz contains no sampled frequencies."
        )
    measured_db = -20 * np.log10(np.abs(result.s21[mask]))
    error = measured_db - nominal_db
    worst_error_idx = np.argmax(np.abs(error))
    worst_error_db = error[worst_error_idx]
    passed = bool(np.all(np.abs(error) <= tolerance_db))
    worst_frequency_hz = freqs_hz[worst_error_idx]
    return Grade(
        passed=passed,
        worst_error_db=worst_error_db,
        worst_frequency_hz=worst_frequency_hz,
    )


def grade_lowpass(result: SweepResult, limits: FilterLimits) -> FilterGrade:
    """Grade a low-pass filter's S21 against one-sided limits in two bands.

    Loss is -20 * log10(|S21|), the same as in grade_attenuation. Both band
    edges are included, and points between the bands are ignored.

    Args:
        result: The measured sweep.
        limits: The filter's limits, from filter_limits().

    Returns:
        A FilterGrade. The passband's worst point is its highest loss, which
        must be at most limits.max_passband_loss_db. The stopband's worst
        point is its lowest loss, which must be at least
        limits.min_stopband_rejection_db. It passes only if both do.

    Raises:
        ValueError: if either band extends beyond the sweep or contains no
            sweep points. Never pass a part you didn't measure.
    """

    sweep_low_hz = result.frequency_hz[0]
    sweep_high_hz = result.frequency_hz[-1]
    passband_low_hz = limits.passband_hz[0]
    passband_high_hz = limits.passband_hz[1]
    stopband_low_hz = limits.stopband_hz[0]
    stopband_high_hz = limits.stopband_hz[1]
    max_passband_loss_db = limits.max_passband_loss_db
    min_stopband_rejection_db = limits.min_stopband_rejection_db

    for band_name, band_low_hz, band_high_hz in (
        ("passband_hz", passband_low_hz, passband_high_hz),
        ("stopband_hz", stopband_low_hz, stopband_high_hz),
    ):
        if band_low_hz < sweep_low_hz or band_high_hz > sweep_high_hz:
            raise ValueError(
                f"{band_name} {band_low_hz:g} to {band_high_hz:g} Hz extends past the sweep ({sweep_low_hz:g} to {sweep_high_hz:g} Hz)."
            )
    passband_mask = (result.frequency_hz >= passband_low_hz) & (
        result.frequency_hz <= passband_high_hz
    )
    passband_freqs_hz = result.frequency_hz[passband_mask]
    if passband_freqs_hz.size == 0:
        raise ValueError(
            f"passband_hz {passband_low_hz:g} to {passband_high_hz:g} Hz contains no sampled frequencies."
        )
    stopband_mask = (result.frequency_hz >= stopband_low_hz) & (
        result.frequency_hz <= stopband_high_hz
    )
    stopband_freqs_hz = result.frequency_hz[stopband_mask]
    if stopband_freqs_hz.size == 0:
        raise ValueError(
            f"stopband_hz {stopband_low_hz:g} to {stopband_high_hz:g} Hz contains no sampled frequencies."
        )

    passband_measured_db = -20 * np.log10(np.abs(result.s21[passband_mask]))
    worst_passband_loss_idx = np.argmax(passband_measured_db)
    worst_passband_loss_db = passband_measured_db[worst_passband_loss_idx]
    worst_passband_frequency_hz = passband_freqs_hz[worst_passband_loss_idx]

    stopband_measured_db = -20 * np.log10(np.abs(result.s21[stopband_mask]))
    worst_stopband_rejection_idx = np.argmin(stopband_measured_db)
    worst_stopband_rejection_db = stopband_measured_db[worst_stopband_rejection_idx]
    worst_stopband_frequency_hz = stopband_freqs_hz[worst_stopband_rejection_idx]

    passed = bool(
        (worst_passband_loss_db <= max_passband_loss_db)
        & (worst_stopband_rejection_db >= min_stopband_rejection_db)
    )

    return FilterGrade(
        passed=passed,
        worst_passband_loss_db=worst_passband_loss_db,
        worst_passband_frequency_hz=worst_passband_frequency_hz,
        worst_stopband_rejection_db=worst_stopband_rejection_db,
        worst_stopband_frequency_hz=worst_stopband_frequency_hz,
    )


def grade_part(
    result: SweepResult, limits: AttenuatorLimits | FilterLimits
) -> Grade | FilterGrade:
    """Grade a sweep with whichever grader fits the part's limits.

    part_limits() returns AttenuatorLimits or FilterLimits; this picks
    grade_attenuation() or grade_lowpass() to match, so a script can grade
    any part the limits file names.

    Args:
        result: The measured sweep.
        limits: The part's limits, from part_limits().

    Returns:
        A Grade for an attenuator, a FilterGrade for a filter. Both have
        `passed` and `summary()`.

    Raises:
        TypeError: for any other kind of limits.
        ValueError: whatever the grader raises (a band the sweep doesn't
            cover, or one with no points).
    """
    if isinstance(limits, AttenuatorLimits):
        return grade_attenuation(
            result, limits.nominal_db, limits.tolerance_db, limits.band_hz
        )
    if isinstance(limits, FilterLimits):
        return grade_lowpass(result, limits)
    raise TypeError(f"No grader for {type(limits).__name__}.")
