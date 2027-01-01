"""Tests for scripts/pad_dc_check.py, with a stand-in meter and SIMULATED
resistances: an ideal 50 ohm pad of a chosen loss, plus 0.150 ohms of leads."""

import math

import pytest

from core.multimeter import Multimeter
from scripts.pad_dc_check import STEPS, main

LEADS = [0.150, 0.151, 0.149]  # mean 0.150


def pad_ohms(loss_db, z0=50.0):
    """(R_open, R_short) of an ideal pad with this loss, leads excluded."""
    u = math.tanh(loss_db / (20 / math.log(10)))
    return z0 / u, z0 * u


def pad_readings(loss_db, z0=50.0):
    r_open, r_short = pad_ohms(loss_db, z0)
    return [LEADS, [r_open + 0.150] * 3, [r_short + 0.150] * 3]


class FakeMeter(Multimeter):
    def __init__(self):
        self.connected = False
        self.closed = False

    def connect(self):
        self.connected = True

    def close(self):
        self.closed = True

    def identify(self):
        return "OWON,XDM1041,26362371,V4.5.0,3"

    def read_resistance_ohm(self):
        raise AssertionError("the script reads through `read`")


def run(tmp_path, part, readings, *args):
    """Run main() with each `read` call answering the next list in `readings`;
    return (the meter, the prompts asked, the calls in order)."""
    meter = FakeMeter()
    opened = []
    calls = []

    def open_meter(name):
        opened.append(name)
        return meter

    def ask(prompt):
        calls.append(("ask", prompt))
        return ""

    def read(m):
        assert m is meter
        calls.append(("read",))
        return readings.pop(0)

    main([part, *args], open_meter=open_meter, ask=ask, read=read, repo_root=tmp_path)
    return meter, opened, calls


def test_a_light_3_db_pad_is_measured_and_recorded(tmp_path, capsys):
    meter, opened, calls = run(tmp_path, "pad_3db", pad_readings(2.781))
    assert opened == ["ASRL4::INSTR"]
    assert meter.closed
    out = capsys.readouterr().out.splitlines()
    assert out[3:7] == [
        "Leads: 0.150 ohms, subtracted from both",
        "Far end open: 161.465 ohms; shorted: 15.483 ohms",
        "pad_3db at DC: 2.781 dB (nominal 3, -0.219 dB), impedance 50.00 ohms",
        "Within ±0.1 dB of nominal at DC: no",
    ]
    (record,) = tmp_path.glob("data/*/dc_pad_3db_*.txt")
    assert out[7] == f"Saved to {record}"
    lines = record.read_text(encoding="utf-8").splitlines()
    assert "# leads_readings_ohm: 0.15 0.151 0.149" in lines
    assert "# attenuation_db: 2.7810" in lines
    assert "# impedance_ohm: 50.000" in lines
    assert "# meter: OWON,XDM1041,26362371,V4.5.0,3" in lines


@pytest.mark.parametrize(
    "part, loss_db, within", [("pad_1db", 1.05, "yes"), ("pad_6db", 5.75, "no")]
)
def test_other_pads_are_judged_against_their_own_nominal(
    tmp_path, capsys, part, loss_db, within
):
    run(tmp_path, part, pad_readings(loss_db))
    out = capsys.readouterr().out
    nominal = int(part[4])
    assert (
        f"{part} at DC: {loss_db:.3f} dB (nominal {nominal}, {loss_db - nominal:+.3f} dB)"
        in out
    )
    assert f"Within ±0.1 dB of nominal at DC: {within}" in out


def test_each_reading_waits_for_its_prompt(tmp_path):
    _, _, calls = run(tmp_path, "pad_3db", pad_readings(3.0))
    assert calls == [
        ("ask", STEPS[0][1]),
        ("read",),
        ("ask", STEPS[1][1]),
        ("read",),
        ("ask", STEPS[2][1]),
        ("read",),
    ]
    assert "SHORT onto the barrel" in STEPS[0][1]
    assert "far end open" in STEPS[1][1]
    assert "SHORT onto the pad" in STEPS[2][1]


def test_the_meter_port_can_be_given(tmp_path):
    _, opened, _ = run(tmp_path, "pad_3db", pad_readings(3.0), "--meter", "COM5")
    assert opened == ["ASRL5::INSTR"]


@pytest.mark.parametrize(
    "part, message",
    [
        ("vlf120", "vlf120 isn't an attenuator with loss to check at DC."),
        ("thru", "thru isn't an attenuator with loss to check at DC."),
        ("pad_7db", "pad_7db"),
    ],
)
def test_parts_without_loss_to_check_are_refused_before_the_meter_opens(
    tmp_path, part, message
):
    def never(name):
        raise AssertionError("the meter was opened")

    with pytest.raises(SystemExit) as stop:
        main([part], open_meter=never, ask=input, read=None, repo_root=tmp_path)
    assert message in str(stop.value)


def test_a_bad_meter_port_is_refused_before_the_meter_opens(tmp_path):
    def never(name):
        raise AssertionError("the meter was opened")

    with pytest.raises(SystemExit, match="isn't a port"):
        main(["pad_3db", "--meter", "4"], open_meter=never, repo_root=tmp_path)


def refused(tmp_path, readings, part="pad_3db"):
    with pytest.raises(SystemExit) as stop:
        run(tmp_path, part, readings)
    assert not list(tmp_path.glob("data/*/*.txt"))
    return str(stop.value)


def test_leads_over_an_ohm_are_refused(tmp_path):
    readings = pad_readings(3.0)
    readings[0] = [1.2] * 3
    assert refused(tmp_path, readings).startswith("The leads read 1.200 ohms, over 1:")


def test_a_short_reading_not_below_the_open_one_is_refused(tmp_path):
    # The SHORT never went on the pad: both pad readings are open readings.
    readings = pad_readings(3.0)
    readings[2] = readings[1]
    assert "is the pad on, and the SHORT on its far end?" in refused(tmp_path, readings)


def test_readings_that_arent_a_50_ohm_pad_are_refused(tmp_path):
    message = refused(tmp_path, pad_readings(3.0, z0=75.0))
    assert message.startswith("These readings give 75.0 ohms, not a 50 ohm pad")


def test_a_reading_the_meter_refuses_stops_the_run_and_closes_the_meter(tmp_path):
    meter = FakeMeter()

    def read(m):
        raise ValueError("The meter reads overload (1E+9): the input is open")

    with pytest.raises(SystemExit) as stop:
        main(
            ["pad_3db"],
            open_meter=lambda name: meter,
            ask=lambda p: "",
            read=read,
            repo_root=tmp_path,
        )
    assert (
        str(stop.value)
        == "The leads reading: The meter reads overload (1E+9): the input is open"
    )
    assert meter.closed
