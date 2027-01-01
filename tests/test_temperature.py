"""Tests for analytics/temperature.py.

TABLE is IEC 60751's PT100 table, which rounds to 0.01 ohm, so a temperature
from it may be off by the 0.026 °C that 0.01 ohm is worth.
"""

import math

import pytest

from analytics.temperature import pt100_celsius, pt100_resistance_ohm

TABLE = [  # (°C, ohms)
    (0, 100.00),
    (10, 103.90),
    (20, 107.79),
    (25, 109.73),
    (30, 111.67),
    (40, 115.54),
    (50, 119.40),  # a straight line through 0 and 100 °C reads this as 50.39 °C
    (100, 138.51),
]


@pytest.mark.parametrize("celsius, ohms", TABLE)
def test_the_standards_table_gives_its_temperatures(celsius, ohms):
    assert pt100_celsius(ohms) == pytest.approx(celsius, abs=0.026)


@pytest.mark.parametrize("celsius, ohms", TABLE)
def test_the_resistance_matches_the_standards_table(celsius, ohms):
    assert pt100_resistance_ohm(celsius) == pytest.approx(ohms, abs=0.005)


@pytest.mark.parametrize("celsius", [0.0, 0.004, 22.37, 37.0, 199.9, 850.0])
def test_a_temperature_comes_back_from_its_resistance(celsius):
    assert pt100_celsius(pt100_resistance_ohm(celsius)) == pytest.approx(
        celsius, abs=1e-9
    )


def test_another_r0_scales_the_resistance():
    # A PT1000 reads ten times a PT100's ohms at the same temperature.
    assert pt100_celsius(1097.35, r0_ohm=1000.0) == pytest.approx(25.0, abs=0.003)


@pytest.mark.parametrize("ohms", [99.99, 50.0, 390.49, 1000.0, math.nan, math.inf])
def test_readings_outside_0_to_850_degrees_are_refused(ohms):
    with pytest.raises(ValueError, match="isn't a PT100 reading from 0 to 850"):
        pt100_celsius(ohms)


@pytest.mark.parametrize("celsius", [-0.1, 850.1])
def test_temperatures_outside_the_formulas_range_are_refused(celsius):
    with pytest.raises(ValueError, match="outside 0 to 850"):
        pt100_resistance_ohm(celsius)
