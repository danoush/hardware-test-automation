"""Tests for core/usmu.py, built from the Dec 31 capture (project doc
microSMU_terminal.txt, COM9). The capture sent "CH1:MEA:VOL 0.5"; the driver
sends "CH1:MEA:VOL 0.500", which the firmware's atof reads the same, so the
replies below are mapped to the driver's spelling."""

import pytest

from core.usmu import GAP_S, USMU, OverCurrentError

PAD = b"\x00"
IDN = b"uSMU version 1.0 ID:1857522565\n" + PAD * 33
OPEN = {  # clips apart
    b"CH1:MEA:VOL 0.000\n": b"-0.009,1.372795e-08\n" + PAD * 12,
    b"CH1:MEA:VOL 0.500\n": b"0.493,-3.374633e-08\n" + PAD * 12,
    b"CH1:MEA:VOL 1.000\n": b"0.991,-3.431169e-08\n" + PAD * 12,
}
SHORT = {  # clips together, CH1:CUR 1
    b"CH1:MEA:VOL 0.000\n": b"0.003,-1.259229e-03\n" + PAD * 12,
    b"CH1:MEA:VOL 0.500\n": b"0.004,1.370762e-03\n" + PAD * 13,
    b"CH1:MEA:VOL 1.000\n": b"0.004,1.370975e-03\n" + PAD * 13,
}
SILENT = {
    b"CH1:CUR 1\n": b"",
    b"CH1:CUR 2.5\n": b"",
    b"CH1:ENA\n": b"",
    b"CH1:VOL 0\n": b"",
    b"CH1:DIS\n": b"",
}
ALLOWED = (
    "*IDN?\n",
    "CH1:CUR ",
    "CH1:ENA\n",
    "CH1:MEA:VOL ",
    "CH1:VOL 0\n",
    "CH1:DIS\n",
)


class FakeUSMUPort:
    """Stands in for serial.Serial: each write queues its canned reply, and
    read(size) returns up to `size` bytes, fewer if fewer are queued (what a
    real port returns when its timeout runs out)."""

    def __init__(self, replies):
        self.replies = {b"*IDN?\n": IDN, **SILENT, **replies}
        self.written = []
        self.is_open = True
        self._unread = b""

    def write(self, data):
        assert self.is_open, "wrote to a closed port"
        self.written.append(data)
        if data not in self.replies:
            raise AssertionError(
                f"driver wrote {data!r}, which this test doesn't expect"
            )
        self._unread += self.replies[data]
        return len(data)

    def read(self, size):
        data, self._unread = self._unread[:size], self._unread[size:]
        return data

    def reset_input_buffer(self):
        self._unread = b""

    def close(self):
        self.is_open = False


# What connect() sends: the identity check, then the output off at 0 V.
CONNECTED = [b"*IDN?\n", b"CH1:VOL 0\n", b"CH1:DIS\n"]


def make(replies=OPEN, **caps):
    port = FakeUSMUPort(replies)
    sleeps = []
    caps.setdefault("max_current_ma", 2.0)
    smu = USMU("COM9", serial_factory=lambda *a, **k: port, sleep=sleeps.append, **caps)
    return smu, port, sleeps


def test_connect_reads_the_identity():
    smu, port, sleeps = make()
    smu.connect()
    assert smu.identity == "uSMU version 1.0 ID:1857522565"
    assert port.written == CONNECTED
    assert sleeps == [GAP_S] * 3


def test_connect_switches_the_output_off_whatever_a_dead_session_left():
    # The µSMU can't say whether its output is on: connect() sets 0 V and
    # switches it off before anything else can happen.
    smu, port, _ = make()
    smu.connect()
    assert port.written[1:] == [b"CH1:VOL 0\n", b"CH1:DIS\n"]
    assert not smu.enabled


def test_the_output_comes_on_at_0_v():
    smu, port, _ = make()
    smu.connect()
    smu.enable()
    assert port.written[len(CONNECTED) :] == [b"CH1:VOL 0\n", b"CH1:ENA\n"]
    assert smu.enabled


def test_an_open_output_reads_as_captured():
    smu, port, _ = make(OPEN)
    smu.connect()
    smu.set_current_limit_ma(1)
    smu.enable()
    readings = [smu.measure_at(v) for v in (0.0, 0.5, 1.0)]
    assert [(r.set_volts, r.volts, r.amps) for r in readings] == [
        (0.0, -0.009, 1.372795e-08),
        (0.5, 0.493, -3.374633e-08),
        (1.0, 0.991, -3.431169e-08),
    ]
    assert port.written[3:6] == [b"CH1:CUR 1\n", b"CH1:VOL 0\n", b"CH1:ENA\n"]


@pytest.mark.parametrize(
    "cap, stops", [(1.0, True), (1.37, True), (1.372, False), (2.0, False)]
)
def test_a_reading_over_the_cap_switches_the_output_off_first(cap, stops):
    # The short read 1.370762 mA at 0.5 V with the hardware limit at 1 mA.
    smu, port, _ = make(SHORT, max_current_ma=cap)
    smu.connect()
    smu.set_current_limit_ma(1)
    smu.enable()
    if stops:
        with pytest.raises(OverCurrentError, match=r"1\.371 mA at 0\.5 V is over the"):
            smu.measure_at(0.5)
        assert port.written[-3:] == [
            b"CH1:MEA:VOL 0.500\n",
            b"CH1:VOL 0\n",
            b"CH1:DIS\n",
        ]
        assert not smu.enabled
    else:
        assert smu.measure_at(0.5).amps == pytest.approx(1.370762e-03)
        assert port.written[-1] == b"CH1:MEA:VOL 0.500\n"


def test_the_negative_clamp_counts_against_the_cap_too():
    smu, port, _ = make(SHORT, max_current_ma=1.0)
    smu.connect()
    smu.set_current_limit_ma(1)
    smu.enable()
    with pytest.raises(OverCurrentError, match=r"-1\.259 mA at 0 V"):
        smu.measure_at(0.0)
    assert port.written[-2:] == [b"CH1:VOL 0\n", b"CH1:DIS\n"]


@pytest.mark.parametrize("volts", [-0.1, 2.6, 5.0])
def test_voltages_outside_the_range_are_refused_before_anything_is_sent(volts):
    smu, port, _ = make(max_volts=2.5)
    smu.connect()
    smu.enable()
    before = list(port.written)
    with pytest.raises(ValueError, match="outside the 0 to 2.5 V"):
        smu.measure_at(volts)
    assert port.written == before


def test_a_measurement_needs_the_output_on():
    smu, port, _ = make()
    smu.connect()
    with pytest.raises(RuntimeError, match="enable"):
        smu.measure_at(0.5)
    assert port.written == CONNECTED


@pytest.mark.parametrize("limit", [0, -1, 2.01, 10])
def test_current_limits_above_the_cap_or_not_above_zero_are_refused(limit):
    smu, port, _ = make(max_current_ma=2.0)
    smu.connect()
    with pytest.raises(ValueError, match="2 mA cap"):
        smu.set_current_limit_ma(limit)
    assert port.written == CONNECTED


def test_a_limit_is_sent_as_written():
    smu, port, _ = make(max_current_ma=5.0)
    smu.connect()
    smu.set_current_limit_ma(2.5)
    assert port.written[-1] == b"CH1:CUR 2.5\n"


def test_close_sets_0_v_and_switches_off_then_closes():
    smu, port, _ = make()
    smu.connect()
    smu.enable()
    smu.close()
    assert port.written[-2:] == [b"CH1:VOL 0\n", b"CH1:DIS\n"]
    assert not port.is_open
    sent = len(port.written)
    smu.close()  # a second close does nothing
    assert len(port.written) == sent


def test_an_error_inside_with_still_switches_the_output_off():
    smu, port, _ = make()
    with pytest.raises(KeyError):
        with smu:
            smu.enable()
            raise KeyError("something in the caller")
    assert port.written[-2:] == [b"CH1:VOL 0\n", b"CH1:DIS\n"]
    assert not port.is_open


def test_a_port_that_isnt_a_usmu_is_refused_and_closed():
    port = FakeUSMUPort({})
    port.replies[b"*IDN?\n"] = b"OWON,XDM1041,26362371,V4.5.0,3\n" + PAD * 33
    smu = USMU("COM4", 2.0, serial_factory=lambda *a, **k: port, sleep=lambda s: None)
    with pytest.raises(
        ConnectionError, match="COM4 isn't a µSMU: \\*IDN\\? answered 'OWON"
    ):
        smu.connect()
    assert not port.is_open
    assert port.written == [b"*IDN?\n"]  # nothing else goes to another instrument


def test_a_short_reply_is_a_timeout_and_closes_the_port():
    # What a NanoVNA on that port would send back, per its firmware's
    # VNAShell_readLine (DiSlord's main.c): it echoes printable characters,
    # skips "\n" and runs a line only on "\r", so just the echo arrives. The
    # NanoVNA driver's first command, an empty one, later runs "*IDN?" as an
    # unknown command, whose reply connect() ignores.
    port = FakeUSMUPort({})
    port.replies[b"*IDN?\n"] = b"*IDN?"
    smu = USMU("COM3", 2.0, serial_factory=lambda *a, **k: port, sleep=lambda s: None)
    with pytest.raises(TimeoutError, match="5 of 64 bytes arrived"):
        smu.connect()
    assert not port.is_open


@pytest.mark.parametrize(
    "reply, message",
    [
        (b"0.493,-3.37e-08\nX" + PAD * 15, "Garbled reply"),
        (b"0.493,-3.374633e-08" + PAD * 13, "Garbled reply"),
        (b"0.493;-3.374633e-08\n" + PAD * 12, "Can't read a measurement"),
        (b"nan,1.0\n" + PAD * 24, "Can't read a measurement"),
        (b"0.493,-3.3e-08,7\n" + PAD * 15, "Can't read a measurement"),
        (b"0.49\xb3,-3.374633e-08\n" + PAD * 12, "Non-text bytes"),
    ],
)
def test_bad_measurement_replies_are_refused(reply, message):
    smu, port, _ = make({b"CH1:MEA:VOL 0.500\n": reply})
    smu.connect()
    smu.enable()
    with pytest.raises(ConnectionError, match=message):
        smu.measure_at(0.5)


def test_every_command_sent_is_a_safe_one_and_each_is_followed_by_the_gap():
    smu, port, sleeps = make(OPEN)
    with smu:
        smu.set_current_limit_ma(1)
        smu.enable()
        for v in (0.0, 0.5, 1.0):
            smu.measure_at(v)
    sent = [data.decode("ascii") for data in port.written]
    assert all(command.startswith(ALLOWED) for command in sent), sent
    assert sleeps == [GAP_S] * len(sent)


@pytest.mark.parametrize(
    "caps",
    [
        {"max_current_ma": 0},
        {"max_current_ma": 60},
        {"max_current_ma": 2, "min_volts": 1.0, "max_volts": 1.0},
        {"max_current_ma": 2, "max_volts": 5.5},
        {"max_current_ma": 2, "min_volts": -6.0},
    ],
)
def test_impossible_caps_are_refused(caps):
    with pytest.raises(ValueError):
        USMU("COM9", serial_factory=lambda *a, **k: None, sleep=lambda s: None, **caps)
