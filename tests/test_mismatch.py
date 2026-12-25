"""Tests for analytics/mismatch.py.

Most tests run a SIMULATED NanoVNA: the textbook one-path flow graph with
made-up error terms and parts, corrected the way the firmware does it. They
check the algebra, not the instrument. The last test uses real thru checks.
"""

from pathlib import Path

import numpy as np
import pytest

from analytics.mismatch import (
    enhanced_response,
    response_error_db,
    thru_follows_enhanced_response,
)
from core.calibration import load_nanovna_calibration
from core.sweep_file import load_sweep

REPO = Path(__file__).resolve().parents[1]
POINTS = 101
rng = np.random.default_rng(24)


def phasors(magnitude, turns):
    """`magnitude` with a phase that winds `turns` times across the sweep."""
    return magnitude * np.exp(2j * np.pi * turns * np.linspace(0, 1, POINTS))


def simulated_nanovna(part, terms):
    """What a SIMULATED NanoVNA reports for `part` after its own correction.

    part: {"s11", "s21", "s22"} (reciprocal, so S12 = S21).
    terms: {"ed", "es", "er", "et", "ex", "el"}: directivity, source match,
        reflection tracking, transmission tracking, isolation and port 2's
        reflection.
    Returns the response-corrected (s11a, s21a), as the firmware computes them
    with enhanced response off.
    """
    s11, s21, s22 = part["s11"], part["s21"], part["s22"]
    ed, es, er, et, ex, el = (terms[k] for k in ("ed", "es", "er", "et", "ex", "el"))
    # Raw readings, from the flow graph.
    gamma_in = s11 + s21 * s21 * el / (1 - s22 * el)
    s11m = ed + er * gamma_in / (1 - es * gamma_in)
    d = (1 - es * s11) * (1 - el * s22) - es * el * s21 * s21
    s21m = ex + et * s21 / d
    s21m_thru = ex + et / (1 - es * el)  # the thru seen while calibrating
    # The firmware's correction (main.c): 3-term S11, response plus isolation S21.
    s11a = (s11m - ed) / (er + es * (s11m - ed))
    s21a = (s21m - ex) / (s21m_thru - ex)
    return s11a, s21a


TERMS = {
    "ed": phasors(0.01, 3),
    "es": phasors(0.2, 5),
    "er": phasors(0.7, 2),
    "et": phasors(0.8, 7),
    "ex": phasors(1e-4, 1),
    "el": phasors(0.1, 4),
}


def attenuator(s21_magnitude, match=0.0):
    """A pad with some electrical length, and an optional mismatch on each end."""
    return {
        "s11": phasors(match, 6),
        "s21": phasors(s21_magnitude, -1.5),
        "s22": phasors(match, -6),
    }


@pytest.mark.parametrize("s21_magnitude", [1.0, 0.316, 0.1])
@pytest.mark.parametrize("match", [0.0, 0.03, 0.09])
def test_the_correction_leaves_only_the_parts_output_match(s21_magnitude, match):
    part = attenuator(s21_magnitude, match)
    s11a, s21a = simulated_nanovna(part, TERMS)
    corrected = enhanced_response(s11a, s21a, TERMS["es"], TERMS["el"])
    expected = part["s21"] / (1 - TERMS["el"] * part["s22"])
    np.testing.assert_allclose(corrected, expected, rtol=1e-12)


def test_a_matched_part_comes_back_exactly():
    part = attenuator(0.1)
    s11a, s21a = simulated_nanovna(part, TERMS)
    assert not np.allclose(s21a, part["s21"], rtol=1e-3)  # there was an error
    corrected = enhanced_response(s11a, s21a, TERMS["es"], TERMS["el"])
    np.testing.assert_allclose(corrected, part["s21"], rtol=1e-12)


def test_with_a_matched_port_2_even_a_mismatched_part_comes_back_exactly():
    terms = {**TERMS, "el": np.zeros(POINTS)}
    part = attenuator(0.316, match=0.09)
    s11a, s21a = simulated_nanovna(part, terms)
    corrected = enhanced_response(s11a, s21a, terms["es"], terms["el"])
    np.testing.assert_allclose(corrected, part["s21"], rtol=1e-12)


@pytest.mark.parametrize("s21_magnitude", [0.891, 0.316, 0.1])
def test_the_predicted_error_is_the_simulated_one_on_a_matched_part(s21_magnitude):
    part = attenuator(s21_magnitude)
    _, s21a = simulated_nanovna(part, TERMS)
    simulated_db = 20 * np.log10(np.abs(s21a / part["s21"]))
    predicted_db = response_error_db(TERMS["es"], TERMS["el"], part["s21"])
    np.testing.assert_allclose(predicted_db, simulated_db, atol=1e-12)


@pytest.mark.parametrize(
    "bounce, s21, expected_db",
    [
        (0.02, 1.0, 0.0),  # a thru: the calibration absorbed exactly this bounce
        (0.02, 0.1, 20 * np.log10(0.98 / 0.9998)),  # about -0.174 dB: reads heavy
        (-0.01, 0.1, 20 * np.log10(1.01 / 1.0001)),  # about +0.086 dB: reads light
        (0.02j, 0.5, 20 * np.log10(abs((1 - 0.02j) / (1 - 0.005j)))),
    ],
)
def test_no_error_on_a_thru_and_the_most_on_a_big_attenuation(bounce, s21, expected_db):
    # Es * EL = bounce, split as Es = bounce / 0.1 and EL = 0.1.
    predicted = response_error_db(
        np.array([bounce / 0.1]), np.array([0.1]), np.array([s21])
    )
    assert predicted[0] == pytest.approx(expected_db, abs=1e-12)


def test_no_source_match_means_nothing_to_correct():
    part = attenuator(0.316, match=0.05)
    s11a, s21a = simulated_nanovna(part, {**TERMS, "es": np.zeros(POINTS)})
    zeros = np.zeros(POINTS)
    np.testing.assert_array_equal(
        enhanced_response(s11a, s21a, zeros, TERMS["el"]), s21a
    )
    np.testing.assert_array_equal(response_error_db(zeros, TERMS["el"], s21a), zeros)


def test_a_thru_with_enhanced_response_on_follows_its_pattern():
    # SIMULATED: with the flag on, the firmware multiplies the thru by (1 - Es S11a).
    # A zero-length thru, like ours (cable 2 straight onto the barrel): S11a = EL.
    zeros = np.zeros(POINTS)
    thru = {"s11": zeros, "s21": np.ones(POINTS), "s22": zeros}
    s11a, s21a = simulated_nanovna(thru, TERMS)
    np.testing.assert_allclose(s11a, TERMS["el"], rtol=1e-12)
    on = s21a * (1 - TERMS["es"] * s11a)
    assert thru_follows_enhanced_response(s11a, on, TERMS["es"]) == pytest.approx(1.0)
    drift = 1 + 0.002 * rng.standard_normal(POINTS)  # off: 1 plus a little drift
    assert abs(thru_follows_enhanced_response(s11a, drift, TERMS["es"])) < 0.5


def test_our_thru_checks_say_enhanced_response_is_off():
    # Real data: every passing thru check on slot 2's calibration, Nov 19 and Dec 22.
    record = load_nanovna_calibration(
        REPO / "data/calibrations/nanovna_0ae4dddd085c.csv"
    )
    names = [
        "thru_120501",
        "thru_124329",
        "thru_125148",
        "thru_130257",
        "thru_slot2_173853",
    ]
    files = [REPO / "data/2026-11-19" / f"{name}.csv" for name in names]
    files += sorted((REPO / "data/2026-12-22").glob("thru_check_*.csv"))
    assert len(files) == 7
    for file in files:
        sweep, _ = load_sweep(file)
        r = thru_follows_enhanced_response(
            sweep.s11, sweep.s21, record.terms["source_match"]
        )
        assert abs(r) < 0.3, file.name  # on would give about 1
