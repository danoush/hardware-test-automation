"""Re-correct a saved S21 reading with another calibration's error terms (Dec 31).

The NanoVNA corrects S21 with two of its five error terms, S21a = (S21m - Ex) Et,
where Ex is the isolation and Et the transmission tracking, which the firmware
stores inverted, 1 / (S21m_thru - Ex) (analytics/mismatch.py; DiSlord's
main.c). Our calibrations have enhanced response off (checked Dec 24 and 25),
and the bench script refuses a nonzero electrical delay or S21 offset, so
nothing else touches S21.

Every saved sweep records the fingerprint of the calibration that corrected it,
and data/calibrations/ holds that calibration's terms at full precision. So
the analyzer's raw reading comes back exactly, S21m = S21a / Et + Ex, and can
be corrected again with another calibration made at the same points: what that
calibration would have read at that moment. That separates a change in the
analyzer from a difference between calibrations: slot 4's warm checks read
+0.07 dB from 700 to 900 MHz on Dec 28, and the same sweeps corrected with
slot 1's terms read within 0.002 dB of 0 (scripts/thru_trend.py --recorrect).

There's no way to load chosen error terms into the analyzer itself: in the
firmware sources (DiSlord's NanoVNA-D and hugen79's NanoVNA-H) the `cal`
command only measures standards (load, open, short, thru, isoln), computes
(done), switches correction (on, off) or clears it (reset), and `data 2` to
`data 6` only print the terms.
"""

import numpy as np

from core.calibration import NanoVNACalibrationRecord


def _terms(calibration: NanoVNACalibrationRecord, size: int):
    tracking = calibration.terms["transmission_tracking"]
    isolation = calibration.terms["isolation"]
    if tracking.shape != (size,) or isolation.shape != (size,):
        raise ValueError(
            f"Calibration {calibration.metadata.get('cal_fingerprint', '?')} has "
            f"{tracking.size} points, the reading {size}"
        )
    return tracking, isolation


def uncorrected_s21(
    s21: np.ndarray, calibration: NanoVNACalibrationRecord
) -> np.ndarray:
    """The analyzer's raw S21 under a corrected reading: S21a / Et + Ex.

    Args:
        s21: corrected S21, complex, one per point of the calibration.
        calibration: the record of the calibration that corrected it.

    Raises:
        ValueError: if the reading and the calibration differ in length.
    """
    s21 = np.asarray(s21, dtype=complex)
    tracking, isolation = _terms(calibration, s21.size)
    return s21 / tracking + isolation


def corrected_s21(
    s21_raw: np.ndarray, calibration: NanoVNACalibrationRecord
) -> np.ndarray:
    """Correct a raw S21 reading as the firmware does: (S21m - Ex) Et.

    Raises:
        ValueError: if the reading and the calibration differ in length.
    """
    s21_raw = np.asarray(s21_raw, dtype=complex)
    tracking, isolation = _terms(calibration, s21_raw.size)
    return (s21_raw - isolation) * tracking


def recorrected_s21(
    s21: np.ndarray,
    measured_with: NanoVNACalibrationRecord,
    corrected_with: NanoVNACalibrationRecord,
) -> np.ndarray:
    """A corrected S21 reading as another calibration would have corrected it.

    Args:
        s21: corrected S21 as saved, complex.
        measured_with: the calibration that corrected it.
        corrected_with: the calibration to correct it with instead, made at the
            same points.

    Raises:
        ValueError: if the two calibrations were made at different points, or
            either differs in length from the reading.
    """
    if not np.array_equal(measured_with.frequency_hz, corrected_with.frequency_hz):
        raise ValueError("The two calibrations were made at different frequencies")
    return corrected_s21(uncorrected_s21(s21, measured_with), corrected_with)
