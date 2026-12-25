"""Port-2 mismatch on the NanoVNA: a model of the error and an offline fix (Dec 24).

The NanoVNA-H drives port 1 only (one path, two ports). Its S21 correction is
response plus isolation, S21a = (S21m - Ex) / (S21m_thru - Ex), per DiSlord's
NanoVNA-D firmware (main.c: apply_CH1_error_term and eterm_calc_et). An
optional "enhanced response" also multiplies by (1 - Es S11a), but `cal`
doesn't report it (its flag is bit 10 of the status, and `cal` prints bits 0
to 8; the screen shows an E), and our calibrations have it off, as
thru_follows_enhanced_response() checks.

No error term describes port 2's own reflection, EL. With the thru connected,
port 2 is what port 1 sees, so EL is a thru check's S11. The textbook one-path
flow graph gives a reciprocal part (S12 = S21) as

    S21a = S21 (1 - Es EL) / ((1 - Es S11)(1 - EL S22) - Es EL S21^2),

with Es port 1's source match, one of the terms in every calibration record.
For a matched part that's S21 (1 - Es EL) / (1 - Es EL S21^2): no error on a
thru and the most on a large attenuation, a bounce between the two ports that
the thru calibration absorbed only for the thru. Multiplying by (1 - Es S11a),
which is what enhanced response does, and dividing by (1 - Es EL), the bounce
the thru calibration absorbed, leaves S21 / (1 - EL S22): only the part's own
output match against port 2.

All arrays are complex, one value per frequency, on the calibration's grid.
"""

import numpy as np


def response_error_db(
    source_match: np.ndarray, load_match: np.ndarray, s21: np.ndarray
) -> np.ndarray:
    """The error the response correction leaves on a matched, reciprocal part.

    Args:
        source_match: port 1's source match Es, from the calibration record.
        load_match: port 2's reflection EL, a thru check's S11.
        s21: the part's S21. The measured one is close enough: the error it
            makes in the prediction is second order.

    Returns:
        Measured minus true S21, in dB: positive reads high, so an attenuator
        reads light.
    """
    bounce = source_match * load_match
    return 20 * np.log10(np.abs((1 - bounce) / (1 - bounce * s21**2)))


def enhanced_response(
    s11: np.ndarray, s21: np.ndarray, source_match: np.ndarray, load_match: np.ndarray
) -> np.ndarray:
    """Remove the source-load bounce from response-corrected data, offline.

    Args:
        s11, s21: a part's sweep, as the NanoVNA corrected it.
        source_match: port 1's Es, from the calibration the sweep was taken on.
        load_match: port 2's reflection EL, from thru checks on that calibration.

    Returns:
        S21 (1 - Es S11) / (1 - Es EL), equal to the true S21 / (1 - EL S22).
        Don't apply it to data taken with enhanced response on: that would
        remove the bounce twice.
    """
    return s21 * (1 - source_match * s11) / (1 - source_match * load_match)


def thru_follows_enhanced_response(
    thru_s11: np.ndarray, thru_s21: np.ndarray, source_match: np.ndarray
) -> float:
    """How closely a thru check follows the pattern enhanced response leaves.

    The firmware works out its transmission term from the thru without the
    (1 - Es S11a) factor and applies the factor afterwards, so with enhanced
    response on, a thru reads |1 - Es EL| instead of 1: a ripple of about
    ±0.17 dB on our calibration. With it off, a thru reads 1 plus drift.

    Returns:
        The correlation between the thru's |S21| in dB and that pattern: near 1
        if enhanced response is on, near 0 if it's off.
    """
    pattern_db = 20 * np.log10(np.abs(1 - source_match * thru_s11))
    measured_db = 20 * np.log10(np.abs(thru_s21))
    return float(np.corrcoef(measured_db, pattern_db)[0, 1])
