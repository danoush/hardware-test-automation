"""Pass/fail grading of measured sweeps against limits.

This is analysis code: it works on SweepResult data and never touches hardware.
Limits arrive as arguments (ultimately from config), never as constants here.
"""

from dataclasses import dataclass

import numpy as np

from analytics.limits import FilterLimits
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
    """Loss is -20 * log10(|S21|), the same as in grade_attenuation.
    Passband, edges included: the worst point is the highest loss, and it must be at most max_passband_loss_db.
    Stopband, edges included: the worst point is the lowest loss, and it must be at least
    min_stopband_rejection_db.
    passed means both bands pass. Points between the bands are ignored.
    Each band gets grade_attenuation's two checks: "extends past the sweep" and "contains no sampled frequencies".

    Hint: you need grade_attenuation's band check twice, so make it a small helper function that both bands use.
    grade_attenuation can use it too if you like; its tests protect it.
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
    worst_passband_loss_idx = np.argmax(np.abs(passband_measured_db))
    worst_passband_loss_db = passband_measured_db[worst_passband_loss_idx]
    worst_passband_frequency_hz = passband_freqs_hz[worst_passband_loss_idx]

    stopband_measured_db = -20 * np.log10(np.abs(result.s21[stopband_mask]))
    worst_stopband_rejection_idx = np.argmin(np.abs(stopband_measured_db))
    worst_stopband_rejection_db = stopband_measured_db[worst_stopband_rejection_idx]
    worst_stopband_frequency_hz = stopband_freqs_hz[worst_stopband_rejection_idx]

    passed = bool(worst_passband_loss_db <= max_passband_loss_db) & (
        worst_stopband_rejection_db >= min_stopband_rejection_db
    )

    return FilterGrade(
        passed=passed,
        worst_passband_loss_db=worst_passband_loss_db,
        worst_passband_frequency_hz=worst_passband_frequency_hz,
        worst_stopband_rejection_db=worst_stopband_rejection_db,
        worst_stopband_frequency_hz=worst_stopband_frequency_hz,
    )
