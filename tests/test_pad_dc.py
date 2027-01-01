"""Tests for analytics/pad_dc.py, on ideal T and pi attenuators designed from
the textbook formulas (K = 10^(dB/20), Z0 = 50 ohms)."""

import math

import pytest

from analytics.pad_dc import dc_attenuation_db, dc_impedance_ohm

Z0 = 50.0


def parallel(a, b):
    return a * b / (a + b)


def t_pad(db, z0=Z0):
    """(R_open, R_short) looking into a T pad: series arms R1, shunt R3."""
    k = 10 ** (db / 20)
    r1 = z0 * (k - 1) / (k + 1)
    r3 = 2 * z0 * k / (k * k - 1)
    return r1 + r3, r1 + parallel(r1, r3)


def pi_pad(db, z0=Z0):
    """(R_open, R_short) looking into a pi pad: shunt arms Rp, series Rs."""
    k = 10 ** (db / 20)
    rp = z0 * (k + 1) / (k - 1)
    rs = z0 * (k * k - 1) / (2 * k)
    return parallel(rp, rs + rp), parallel(rp, rs)


@pytest.mark.parametrize("design", [t_pad, pi_pad])
@pytest.mark.parametrize("db", [1, 2, 3, 6, 10, 20])
def test_an_ideal_pad_gives_its_loss_and_50_ohms(design, db):
    r_open, r_short = design(db)
    assert dc_attenuation_db(r_open, r_short) == pytest.approx(db, abs=1e-9)
    assert dc_impedance_ohm(r_open, r_short) == pytest.approx(Z0, abs=1e-9)


def test_a_75_ohm_pad_reads_75_ohms():
    r_open, r_short = t_pad(6, z0=75.0)
    assert dc_impedance_ohm(r_open, r_short) == pytest.approx(75.0, abs=1e-9)
    assert dc_attenuation_db(r_open, r_short) == pytest.approx(6, abs=1e-9)


def test_the_3_db_pad_is_a_thousandth_of_a_db_per_hundredth_of_an_ohm():
    r_open, r_short = t_pad(3)
    step = dc_attenuation_db(r_open, r_short + 0.01) - dc_attenuation_db(
        r_open, r_short
    )
    assert step == pytest.approx(0.001, abs=0.0002)


@pytest.mark.parametrize(
    "r_open, r_short",
    [(16.6, 150.5), (150.5, 150.5), (150.5, 0.0), (150.5, -1.0), (math.nan, 16.6)],
)
def test_readings_that_cant_be_a_pad_are_refused(r_open, r_short):
    with pytest.raises(ValueError, match="reads more with its far end open"):
        dc_attenuation_db(r_open, r_short)
    with pytest.raises(ValueError):
        dc_impedance_ohm(r_open, r_short)
