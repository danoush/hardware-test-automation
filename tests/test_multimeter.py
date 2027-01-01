"""Tests for steady_resistance_ohm in core/multimeter.py, on a scripted meter."""

import pytest

from core.multimeter import Multimeter, steady_resistance_ohm


class ScriptedMeter(Multimeter):
    """Answers read_resistance_ohm() with the given readings, in order."""

    def __init__(self, readings):
        self.readings = list(readings)
        self.taken = 0

    def connect(self):
        pass

    def close(self):
        pass

    def identify(self):
        return "scripted"

    def read_resistance_ohm(self):
        self.taken += 1
        return self.readings.pop(0)


def test_readings_that_agree_come_back_in_order_half_a_second_apart():
    waits = []
    meter = ScriptedMeter([109.52, 109.53, 109.51])
    assert steady_resistance_ohm(meter, sleep=waits.append) == [109.52, 109.53, 109.51]
    assert waits == [0.5, 0.5]  # between the readings, none before the first


@pytest.mark.parametrize(
    "readings, max_spread_ohm, agree",
    [
        ([109.50, 109.54, 109.52], 0.05, True),
        ([109.50, 109.56, 109.52], 0.05, False),
        ([109.50, 109.65, 109.52], 0.2, True),
        ([109.50, 109.75, 109.52], 0.2, False),
    ],
)
def test_the_spread_between_highest_and_lowest_decides(readings, max_spread_ohm, agree):
    meter = ScriptedMeter(readings)
    if agree:
        assert (
            steady_resistance_ohm(
                meter, max_spread_ohm=max_spread_ohm, sleep=lambda s: None
            )
            == readings
        )
    else:
        with pytest.raises(ValueError, match="disagree"):
            steady_resistance_ohm(
                meter, max_spread_ohm=max_spread_ohm, sleep=lambda s: None
            )


def test_a_disagreement_lists_every_reading():
    meter = ScriptedMeter([109.51, 109.52, 110.30])
    with pytest.raises(ValueError) as stop:
        steady_resistance_ohm(meter, sleep=lambda s: None)
    assert str(stop.value) == (
        "The resistance readings disagree: 109.510, 109.520, 110.300 ohms "
        "(spread 0.790, allowed 0.05). Check the connections and try again."
    )


def test_the_number_of_readings_and_the_wait_are_used():
    waits = []
    meter = ScriptedMeter([1.0] * 5)
    readings = steady_resistance_ohm(
        meter, readings=5, interval_s=0.2, sleep=waits.append
    )
    assert readings == [1.0] * 5
    assert waits == [0.2] * 4


def test_fewer_than_two_readings_are_refused_before_reading():
    meter = ScriptedMeter([1.0])
    with pytest.raises(ValueError, match="at least 2"):
        steady_resistance_ohm(meter, readings=1, sleep=lambda s: None)
    assert meter.taken == 0


def test_a_reading_the_driver_refuses_stops_it():
    class OnVolts(ScriptedMeter):
        def read_resistance_ohm(self):
            raise ValueError("The meter is set to 'VOLT', not resistance")

    with pytest.raises(ValueError, match="set to 'VOLT'"):
        steady_resistance_ohm(OnVolts([]), sleep=lambda s: None)
