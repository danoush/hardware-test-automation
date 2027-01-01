"""Tests for the OWON XDM1041 driver in core/owon_xdm1041.py.

The fake resource replays replies captured from the real meter on Dec 5
(firmware V4.5.0), including the "\\r" that ends each one.
Run with:  pytest tests/test_owon_xdm1041.py -x
"""

import pytest
from pyvisa.constants import StatusCode
from pyvisa.errors import VisaIOError

from core.owon_xdm1041 import RESISTANCE_FUNCTION, OwonXDM1041, visa_resource

IDN = "OWON,XDM1041,26362371,V4.5.0,3\r"  # captured


class FakeResource:
    """Stands in for an open PyVISA resource: answers queries from a script.

    replies maps each command to the replies it gives, in order. A command
    with no reply left times out, the way a silent meter would.
    """

    def __init__(self, replies):
        self.replies = {command: list(answers) for command, answers in replies.items()}
        self.sent = []
        self.closed = False

    def query(self, command):
        self.sent.append(command)
        answers = self.replies.get(command)
        if not answers:
            raise VisaIOError(StatusCode.error_timeout)
        return answers.pop(0)

    def close(self):
        self.closed = True


def connected_meter(replies):
    """Return (meter, fake): a meter already connected to a FakeResource."""
    script = {"*IDN?": [IDN]}
    script.update(replies)
    fake = FakeResource(script)
    meter = OwonXDM1041("ASRL4::INSTR", open_resource=lambda name, **settings: fake)
    meter.connect()
    return meter, fake


# ---------- connecting ----------


@pytest.mark.parametrize(
    ("resource_name", "timeout_ms"), [("ASRL4::INSTR", 3000), ("ASRL7::INSTR", 500)]
)
def test_connect_opens_the_port_with_the_meters_settings(resource_name, timeout_ms):
    opened = {}

    def factory(name, **settings):
        opened["name"] = name
        opened["settings"] = settings
        return FakeResource({"*IDN?": [IDN]})

    OwonXDM1041(resource_name, timeout_ms=timeout_ms, open_resource=factory).connect()
    assert opened["name"] == resource_name
    assert opened["settings"] == {
        "baud_rate": 115200,
        "read_termination": "\n",
        "write_termination": "\n",
        "timeout": timeout_ms,
    }


def test_identify_strips_the_carriage_return():
    meter, _ = connected_meter({"*IDN?": [IDN, IDN]})
    assert meter.identify() == "OWON,XDM1041,26362371,V4.5.0,3"


@pytest.mark.parametrize(
    "reply",
    [
        "Keysight Technologies,34465A,MY12345678,A.03.03\r",
        "OWON,XDM2041,23250412,V3.1.0,3\r",
        "\r",
    ],
)
def test_connect_refuses_another_instrument_and_closes_the_port(reply):
    fake = FakeResource({"*IDN?": [reply]})
    meter = OwonXDM1041("ASRL3::INSTR", open_resource=lambda name, **settings: fake)
    with pytest.raises(ConnectionError, match="ASRL3::INSTR is not an OWON XDM1041"):
        meter.connect()
    assert fake.closed


def test_connect_closes_the_port_when_nothing_answers():
    fake = FakeResource({})
    meter = OwonXDM1041("ASRL4::INSTR", open_resource=lambda name, **settings: fake)
    with pytest.raises(ConnectionError, match="No meter answered on ASRL4::INSTR"):
        meter.connect()
    assert fake.closed


def test_connect_turns_a_failed_open_into_connection_error():
    def factory(name, **settings):
        raise VisaIOError(StatusCode.error_resource_not_found)

    meter = OwonXDM1041("ASRL9::INSTR", open_resource=factory)
    with pytest.raises(ConnectionError, match="Failed to open ASRL9::INSTR"):
        meter.connect()


def test_queries_before_connect_raise():
    meter = OwonXDM1041("ASRL4::INSTR")
    with pytest.raises(ConnectionError, match="Not connected"):
        meter.identify()


def test_close_twice_is_safe():
    meter, fake = connected_meter({})
    meter.close()
    meter.close()
    assert fake.closed


def test_with_block_closes_the_port_even_when_it_raises():
    fake = FakeResource({"*IDN?": [IDN]})
    with pytest.raises(RuntimeError, match="boom"):
        with OwonXDM1041("ASRL4::INSTR", open_resource=lambda name, **settings: fake):
            raise RuntimeError("boom")
    assert fake.closed


# ---------- reading ----------


@pytest.mark.parametrize(
    ("reply", "expected"), [('"VOLT"\r', "VOLT"), ('"RES"\r', "RES")]
)
def test_function_strips_the_quotes(reply, expected):
    meter, _ = connected_meter({"FUNC?": [reply]})
    assert meter.function() == expected


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("1.548426E+00\r", 1.548426),  # captured: leads touched, ohms
        ("2.193315E+01\r", 21.93315),  # captured: leads touched, ohms
        ("4.755336E-04\r", 4.755336e-4),  # captured: leads touched, volts
        ("-5.224652E-04\r", -5.224652e-4),  # captured: leads open, volts
    ],
)
def test_read_parses_captured_readings(reply, expected):
    meter, _ = connected_meter({"MEAS?": [reply]})
    assert meter.read() == expected


@pytest.mark.parametrize("reply", ["1E+9\r", "-1E+9\r"])
def test_read_refuses_the_overload_value(reply):
    # "1E+9" is captured: resistance with the leads open.
    meter, _ = connected_meter({"MEAS?": [reply]})
    with pytest.raises(ValueError, match="overload"):
        meter.read()


@pytest.mark.parametrize("reply", ["nOK\r", "\r", "OVLD\r"])
def test_read_refuses_replies_that_are_not_numbers(reply):
    meter, _ = connected_meter({"MEAS?": [reply]})
    with pytest.raises(ValueError, match="Unreadable reply to MEAS"):
        meter.read()


def test_read_refuses_two_readings():
    meter, _ = connected_meter({"MEAS?": ["1.548426E+00,2.193315E+01\r"]})
    with pytest.raises(ValueError, match="dual display"):
        meter.read()


def test_a_silent_meter_raises_timeout_error():
    meter, _ = connected_meter({})
    with pytest.raises(TimeoutError, match="MEAS"):
        meter.read()


@pytest.mark.parametrize("reply", ['"VOLT"\r', '"CURR"\r', '"CAP"\r'])
def test_read_resistance_refuses_other_functions_before_reading(reply):
    meter, fake = connected_meter({"FUNC?": [reply], "MEAS?": ["1.548426E+00\r"]})
    with pytest.raises(ValueError, match="not resistance"):
        meter.read_resistance_ohm()
    assert "MEAS?" not in fake.sent


@pytest.mark.parametrize(
    ("reply", "expected"), [("1.185820E+00\r", 1.18582), ("2.404018E+00\r", 2.404018)]
)
def test_read_resistance_returns_ohms(reply, expected):
    meter, _ = connected_meter(
        {"FUNC?": [f'"{RESISTANCE_FUNCTION}"\r'], "MEAS?": [reply]}
    )
    assert meter.read_resistance_ohm() == expected


@pytest.mark.parametrize(
    "port, resource",
    [
        ("COM4", "ASRL4::INSTR"),
        ("com12", "ASRL12::INSTR"),
        ("ASRL7::INSTR", "ASRL7::INSTR"),
    ],
)
def test_a_port_becomes_its_pyvisa_name(port, resource):
    assert visa_resource(port) == resource


@pytest.mark.parametrize("port", ["4", "COM", "COM4a", ""])
def test_a_port_that_isnt_one_is_refused(port):
    with pytest.raises(ValueError, match="isn't a port"):
        visa_resource(port)
