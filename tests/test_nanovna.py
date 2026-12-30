"""Tests for core/nanovna.py.

The fixture and the canned replies below are real output from our NanoVNA-H
(firmware 1.2.50), captured with nothing connected to either port. The shell
replies ("info", "version", an unknown command) come from tests/fixtures/
nanovna_shell.txt, captured Dec 14, and the tinySA's "info" from our tinySA.
The calibration fixtures (Dec 15) hold the replies with slots 2 and 0
recalled; the error terms are stored in the analyzer, so they don't depend on
what was connected.
Run with:  pytest tests/test_nanovna.py -x   (-x stops at the first failure)
"""

import re
from pathlib import Path

import numpy as np
import pytest
import serial
from serial_fakes import (
    LateFakeSerial,
    TimeoutRecordingSerial,
    factory_for,
    replies_from_capture,
)

from core.nanovna import (
    ERROR_TERMS,
    IF_BANDWIDTH_BASE_HZ,
    MENU_IF_BANDWIDTHS,
    NanoVNA,
    NanoVNACalibration,
    SyncError,
    bandwidth_index,
    calibration_advice,
    missing_cal_flags,
    parse_battery_mv,
    parse_scan,
    sweep_timeout_s,
)
from core.serial_shell import UnknownCommandError
from core.vna import SweepResult

FIXTURES = Path(__file__).parent / "fixtures"
SCAN_TEXT = (FIXTURES / "scan_11pt_ports_open.txt").read_text(encoding="utf-8")

SHELL = replies_from_capture(FIXTURES / "nanovna_shell.txt")
WAKE = b"\r"  # an empty command
WAKE_REPLY = SHELL[WAKE]  # the shell just prints a fresh prompt
INFO = b"info\r"
INFO_REPLY = SHELL[INFO]  # starts "Board: NanoVNA-H"
HANDSHAKE = [WAKE, INFO]  # what connect() sends, in order
# Our tinySA's real "info" (tests/test_tinysa.py): same prompt, another device.
TINYSA_INFO_REPLY = (
    b"info\r\ntinySA ULTRA+ ZS406\r\n2019-2024 Copyright @Erik Kaashoek\r\nch> "
)
SCAN_COMMAND = b"scan 50000 900000000 11 0b111\r"
SCAN_REPLY = (
    b"scan 50000 900000000 11 0b111\r\n"  # the echo
    + SCAN_TEXT.replace("\n", "\r\n").encode("ascii")  # the data lines
    + b"ch> "  # the prompt
)


class FakeSerial:
    """Stands in for serial.Serial: replies to each known command with canned bytes."""

    def __init__(self, replies):
        self.replies = replies  # {bytes written: bytes the device sends back}
        self.written = []  # every write(), in order
        self.is_open = True
        self._unread = b""

    def write(self, data):
        if not self.is_open:
            raise serial.PortNotOpenError()  # what real pyserial does
        self.written.append(data)
        if data not in self.replies:
            raise AssertionError(
                f"driver wrote {data!r}, which this test doesn't expect. "
                f"Known commands: {list(self.replies)}"
            )
        self._unread += self.replies[data]
        return len(data)

    def read_until(self, expected=b"\n", size=None):
        # Like pyserial: return right after `expected`. If it never arrives, a
        # real port returns whatever it got once the timeout runs out; the fake
        # returns that immediately.
        end = self._unread.find(expected)
        end = len(self._unread) if end == -1 else end + len(expected)
        data, self._unread = self._unread[:end], self._unread[end:]
        return data

    def reset_input_buffer(self):
        self._unread = b""

    def reset_output_buffer(self):
        pass

    def flush(self):
        pass

    def close(self):
        self.is_open = False


def connected_vna(replies):
    """A NanoVNA wired to a FakeSerial, already connected."""
    fake = FakeSerial({WAKE: WAKE_REPLY, INFO: INFO_REPLY, **replies})
    vna = NanoVNA("COM_TEST", serial_factory=lambda *args, **kwargs: fake)
    vna.connect()
    return vna, fake


# ---------- parse_scan: pure parsing, no serial port involved ----------


def test_parse_scan_reads_real_capture():
    result = parse_scan(SCAN_TEXT, expected_points=11)

    assert isinstance(result, SweepResult)
    assert len(result.frequency_hz) == 11
    assert result.frequency_hz[0] == 50_000
    assert result.frequency_hz[-1] == 900_000_000
    assert result.s11[0] == pytest.approx(complex(1.001013517, -0.001039236))
    assert result.s21[-1] == pytest.approx(complex(0.000328795, 0.000155340))


def test_parse_scan_matches_the_physics_of_open_ports():
    result = parse_scan(SCAN_TEXT, expected_points=11)

    assert np.iscomplexobj(result.s11) and np.iscomplexobj(result.s21)
    # An open port reflects almost everything, and nothing reaches port 2.
    assert np.all(np.abs(result.s11) > 0.95)
    assert np.all(np.abs(result.s21) < 0.01)


def test_parse_scan_rejects_wrong_point_count():
    with pytest.raises(ValueError):
        parse_scan(SCAN_TEXT, expected_points=101)


def test_parse_scan_rejects_garbage_line():
    # The old driver skipped lines like this. The garbage is inserted as an
    # extra line, so a parser that skips it would still count 11 good points
    # and wrongly pass.
    lines = SCAN_TEXT.splitlines()
    lines.insert(3, "ERROR_BUS_HALT")
    with pytest.raises(ValueError):
        parse_scan("\n".join(lines), expected_points=11)


def test_parse_scan_rejects_line_with_missing_value():
    lines = SCAN_TEXT.splitlines()
    lines.insert(5, "450025000 0.995685248 0.005025715 -0.000153075")  # S21 imag lost
    with pytest.raises(ValueError):
        parse_scan("\n".join(lines), expected_points=11)


def test_parse_scan_rejects_empty_output():
    with pytest.raises(ValueError):
        parse_scan("", expected_points=11)


# ---------- connect ----------


def test_connect_opens_port_with_a_timeout_and_wakes_the_shell():
    # Without a timeout, a missing prompt would hang the program forever.
    calls = []
    fake = FakeSerial({WAKE: WAKE_REPLY, INFO: INFO_REPLY})

    def factory(*args, **kwargs):
        calls.append((args, kwargs))
        return fake

    vna = NanoVNA("COM_TEST", timeout_s=2.5, serial_factory=factory)
    vna.connect()

    args, kwargs = calls[0]
    assert (args[0] if args else kwargs.get("port")) == "COM_TEST"
    assert kwargs.get("timeout") == 2.5
    assert fake.written == HANDSHAKE
    assert vna.board == "Board: NanoVNA-H"


def test_connect_raises_connection_error_when_port_wont_open():
    def broken_factory(*args, **kwargs):
        raise serial.SerialException("could not open port 'COM_TEST'")

    vna = NanoVNA("COM_TEST", serial_factory=broken_factory)
    with pytest.raises(ConnectionError):
        vna.connect()


def test_connect_raises_and_closes_port_when_no_prompt_arrives():
    # Wrong device on the port: it answers, but never with "ch> ".
    fake = FakeSerial({WAKE: b"garbage"})
    vna = NanoVNA("COM_TEST", serial_factory=lambda *args, **kwargs: fake)
    with pytest.raises(ConnectionError):
        vna.connect()
    assert fake.is_open is False


# ---------- identify ----------


def test_identify_returns_firmware_version():
    vna, fake = connected_vna({b"version\r": b"version\r\n1.2.50\r\nch> "})
    assert vna.identify() == "1.2.50"
    assert fake.written[-1] == b"version\r"


def test_identify_raises_timeout_when_prompt_never_arrives():
    # The reply stops before "ch> ", like a device that hung mid-response.
    vna, fake = connected_vna({b"version\r": b"version\r\n1.2.50\r\n"})
    with pytest.raises(TimeoutError):
        vna.identify()


# ---------- measure ----------


def test_measure_sends_scan_and_returns_parsed_sweep():
    vna, fake = connected_vna({SCAN_COMMAND: SCAN_REPLY})

    # Engineers write 50e3 and 900e6; the command must still use plain integers.
    result = vna.measure(50e3, 900e6, 11)

    assert fake.written[-1] == SCAN_COMMAND
    assert len(result.frequency_hz) == 11
    assert result.s11[0] == pytest.approx(complex(1.001013517, -0.001039236))


def test_measure_waits_longer_for_the_sweep_only():
    fake = TimeoutRecordingSerial(
        {
            WAKE: WAKE_REPLY,
            INFO: INFO_REPLY,
            SCAN_COMMAND: SCAN_REPLY,
            b"version\r": b"version\r\n1.2.50\r\nch> ",
        },
        timeout=10.0,  # NanoVNA's default
    )
    vna = NanoVNA("COM_TEST", serial_factory=factory_for(fake))
    vna.connect()
    vna.measure(50e3, 900e6, 11, timeout_s=24.0)
    vna.identify()
    assert fake.reads == [
        (WAKE, 10.0),
        (INFO, 10.0),
        (SCAN_COMMAND, 24.0),
        (b"version\r", 10.0),
    ]


@pytest.mark.parametrize(
    "points, if_bandwidth_hz, wait_s",
    [
        (101, 1000, 11.01),  # 101 points take about 0.5 s at 1000 Hz
        (101, 100, 14.646),
        (101, 30, 24.073),
        (11, 1000, 10.11),
    ],
)
def test_the_sweep_timeout_grows_as_the_if_bandwidth_narrows(
    points, if_bandwidth_hz, wait_s
):
    assert sweep_timeout_s(points, if_bandwidth_hz) == pytest.approx(wait_s, abs=0.001)


# What `bandwidth N` printed on our NanoVNA-H, firmware 1.2.50 (Dec 27), plus
# what plain `bandwidth` printed after choosing 30 Hz on the screen (Dec 28),
# in the same format.
BANDWIDTH_CAPTURE = {
    3: b"bandwidth 3 (1000Hz)",
    30: b"bandwidth 30 (129Hz)",
    39: b"bandwidth 39 (100Hz)",
    67: b"bandwidth 67 (58Hz)",
    131: b"bandwidth 131 (30Hz)",
    132: b"bandwidth 132 (30Hz)",
    133: b"bandwidth 133 (29Hz)",
}


@pytest.mark.parametrize(
    "if_bandwidth_hz, index",
    [(4000, 0), (2000, 1), (1000, 3), (333, 11), (100, 39), (30, 131)],
)
def test_bandwidth_index_is_the_index_the_menu_sets(if_bandwidth_hz, index):
    assert bandwidth_index(if_bandwidth_hz) == index


def test_each_menu_index_shows_its_bandwidth():
    # "bandwidth" shows 4000 / (index + 1) rounded down, as captured above.
    for if_bandwidth_hz, index in MENU_IF_BANDWIDTHS.items():
        assert IF_BANDWIDTH_BASE_HZ // (index + 1) == if_bandwidth_hz


def test_the_menus_30hz_is_one_of_four_indexes_that_show_30hz():
    # Why the index is recorded: 129 to 132 all show "30Hz"; 132 and 133 were
    # captured on Dec 27 showing 30 and 29.
    assert [i for i in range(512) if IF_BANDWIDTH_BASE_HZ // (i + 1) == 30] == [
        129,
        130,
        131,
        132,
    ]


@pytest.mark.parametrize("if_bandwidth_hz", [300, 129, 58, 10, 0])
def test_bandwidth_index_refuses_what_the_menu_doesnt_offer(if_bandwidth_hz):
    with pytest.raises(ValueError) as error:
        bandwidth_index(if_bandwidth_hz)
    assert str(error.value) == (
        f"The NanoVNA's menu doesn't offer {if_bandwidth_hz} Hz; it offers 4000, "
        "2000, 1000, 333, 100 and 30 Hz."
    )


@pytest.mark.parametrize("if_bandwidth_hz, index", [(1000, 3), (100, 39), (30, 131)])
def test_set_if_bandwidth_sends_the_index_and_checks_the_captured_reply(
    if_bandwidth_hz, index
):
    command = f"bandwidth {index}\r".encode()
    reply = command + b"\n" + BANDWIDTH_CAPTURE[index] + b"\r\nch> "
    vna, fake = connected_vna({command: reply})
    vna.set_if_bandwidth(if_bandwidth_hz)
    assert fake.written == [*HANDSHAKE, command]


@pytest.mark.parametrize(
    "reply",
    [
        b"bandwidth 131 (29Hz)",  # as if this firmware rounded differently
        b"bandwidth 3 (1000Hz)",  # as if it ignored the index
        b"bandwidth 132 (30Hz)",  # the same hertz at another index
    ],
)
def test_set_if_bandwidth_refuses_a_reply_that_shows_another_setting(reply):
    command = b"bandwidth 131\r"
    vna, _ = connected_vna({command: command + b"\n" + reply + b"\r\nch> "})
    with pytest.raises(
        RuntimeError, match=re.escape("expected 'bandwidth 131 (30Hz)'")
    ):
        vna.set_if_bandwidth(30)


def test_set_if_bandwidth_sends_nothing_for_a_bandwidth_the_menu_doesnt_offer():
    vna, fake = connected_vna({})
    with pytest.raises(ValueError, match="doesn't offer 300 Hz"):
        vna.set_if_bandwidth(300)
    assert fake.written == HANDSHAKE


# ---------- the battery: "vbat" only reads ----------

VBAT = b"vbat\r"


def vbat_reply(text):
    """The bytes for a "vbat" reply that _query returns as `text`. On Dec 29
    our unit's four reads returned "4157 mV", "4159 mV", "4161 mV" and
    "4159 mV" (USB connected); the echo, line ending and prompt around them are
    the shell's, as in every other capture."""
    return VBAT + b"\n" + text.encode("ascii") + b"\r\nch> "


@pytest.mark.parametrize(
    "text, millivolts", [("4157 mV", 4157), ("4159 mV", 4159), ("4161 mV", 4161)]
)
def test_battery_mv_reads_the_captured_replies(text, millivolts):
    vna, fake = connected_vna({VBAT: vbat_reply(text)})
    assert vna.battery_mv() == millivolts
    assert fake.written == [*HANDSHAKE, VBAT]  # nothing but the read


@pytest.mark.parametrize(
    "text, message",
    [
        # What the firmware prints when it has no reading (hugen79's source).
        ("-1 mV", "'vbat' printed '-1 mV': the NanoVNA couldn't measure the battery"),
        # Made up, each a reply the parser mustn't half-read:
        ("4.159 V", "'vbat' printed '4.159 V'; expected 'N mV'"),
        ("4159mV", "'vbat' printed '4159mV'; expected 'N mV'"),
        ("4159 mV 4160 mV", "'vbat' printed '4159 mV 4160 mV'; expected 'N mV'"),
        ("", "'vbat' printed ''; expected 'N mV'"),
    ],
)
def test_battery_mv_refuses_replies_it_cant_read(text, message):
    with pytest.raises(ValueError) as error:
        parse_battery_mv(text)
    assert str(error.value) == message


def test_battery_mv_on_firmware_without_vbat_raises():
    # Made up: a firmware without "vbat" would answer "vbat?", as ours answers
    # "bogus?" (captured Dec 14).
    vna, _ = connected_vna({VBAT: b"vbat\r\nvbat?\r\nch> "})
    with pytest.raises(UnknownCommandError, match="'vbat'"):
        vna.battery_mv()


def test_battery_mv_requires_a_connection():
    vna = NanoVNA("COM_TEST", serial_factory=lambda *args, **kwargs: FakeSerial({}))
    with pytest.raises(ConnectionError):
        vna.battery_mv()


def late_sweep_vna(finishes=True):
    """A NanoVNA whose scan reply comes late (made-up timing): the echo at once,
    then nothing until the shell has timed out, then the rows and the prompt,
    unless `finishes` is False. The firmware prints a scan's rows only after
    measuring every point."""
    late = SCAN_REPLY[len(b"scan 50000 900000000 11 0b111\r\n") :] if finishes else b""
    fake = LateFakeSerial(
        {
            WAKE: WAKE_REPLY,
            INFO: INFO_REPLY,
            SCAN_COMMAND: b"scan 50000 900000000 11 0b111\r\n",
            b"version\r": b"version\r\n1.2.50\r\nch> ",
        },
        slow_command=SCAN_COMMAND,
        late_part=late,
    )
    vna = NanoVNA("COM_TEST", serial_factory=factory_for(fake))
    vna.connect()
    return vna, fake


def test_a_late_sweep_is_waited_out_so_the_next_command_stays_in_step(monkeypatch):
    ticks = iter([100.0, 103.4])  # the late prompt comes 3.4 s after the timeout
    monkeypatch.setattr("core.nanovna.perf_counter", lambda: next(ticks))
    vna, fake = late_sweep_vna()
    with pytest.raises(TimeoutError) as stop:
        vna.measure(50e3, 900e6, 11)
    assert stop.value.__notes__ == [
        "The sweep finished 3.4 s after the timeout: 11 more lines arrived late."
    ]
    assert vna.identify() == "1.2.50"  # the next reply is its own, not late rows


def test_a_sweep_that_never_finishes_is_still_reported_as_a_timeout():
    vna, _ = late_sweep_vna(finishes=False)
    with pytest.raises(TimeoutError) as stop:
        vna.measure(50e3, 900e6, 11)
    (note,) = stop.value.__notes__
    assert note.startswith(
        "It hadn't finished after another wait either: Still no prompt"
    )


@pytest.mark.parametrize("points, if_bandwidth_hz", [(101, 0), (101, -30), (0, 1000)])
def test_the_sweep_timeout_refuses_impossible_settings(points, if_bandwidth_hz):
    with pytest.raises(ValueError, match="positive IF bandwidth"):
        sweep_timeout_s(points, if_bandwidth_hz)


@pytest.mark.parametrize(
    "start_hz, stop_hz, points",
    [
        (0, 900e6, 11),  # start must be above 0 Hz
        (900e6, 50e3, 11),  # stop must be above start
        (50e3, 900e6, 1),  # a sweep needs at least 2 points
        (50e3, 900e6, 102),  # this NanoVNA-H tops out at 101 points
    ],
)
def test_measure_rejects_bad_arguments_before_sending_anything(
    start_hz, stop_hz, points
):
    vna, fake = connected_vna({})
    with pytest.raises(ValueError):
        vna.measure(start_hz, stop_hz, points)
    assert fake.written == HANDSHAKE  # nothing sent after the connect handshake


def test_measure_requires_connection():
    vna = NanoVNA("COM_TEST", serial_factory=lambda *args, **kwargs: FakeSerial({}))
    with pytest.raises(ConnectionError):
        vna.measure(50e3, 900e6, 11)


# ---------- close and the with-block ----------


def test_close_is_safe_before_connect_and_twice():
    NanoVNA("COM_TEST").close()  # never connected: nothing to do, no error

    vna, fake = connected_vna({})
    vna.close()
    vna.close()
    assert fake.is_open is False


def test_measure_after_close_raises_connection_error():
    vna, _ = connected_vna({SCAN_COMMAND: SCAN_REPLY})
    vna.close()
    with pytest.raises(ConnectionError):
        vna.measure(50e3, 900e6, 11)


def test_with_block_closes_port_even_after_an_error():
    fake = FakeSerial({WAKE: WAKE_REPLY, INFO: INFO_REPLY})
    vna = NanoVNA("COM_TEST", serial_factory=lambda *args, **kwargs: fake)
    with pytest.raises(ValueError), vna:
        vna.measure(900e6, 50e3, 11)  # bad arguments raise inside the block

    assert fake.is_open is False


# ---------- added after the M2 review ----------


def test_measure_rejects_corrupted_bytes():
    # One byte damaged on the wire: a "0" inside the first S11 value became 0xFF.
    # Silently dropping the bad byte would turn 1.001013517 into 1.01013517.
    corrupted = SCAN_REPLY.replace(b"1.001013517", b"1.0\xff1013517", 1)
    vna, fake = connected_vna({SCAN_COMMAND: corrupted})
    # The shared shell reads a reply with non-text bytes as garbled on the
    # link: a SyncError, raised before any number is parsed.
    with pytest.raises(SyncError, match="Non-text bytes"):
        vna.measure(50e3, 900e6, 11)


def test_bugs_are_not_disguised_as_connection_errors():
    # A programming bug must surface as itself. Reported as a ConnectionError,
    # it would send you off checking cables instead of reading the traceback.
    vna, fake = connected_vna({b"version\r": b"version\r\n1.2.50\r\nch> "})

    def broken_read_until(*args, **kwargs):
        raise RuntimeError("stand-in for a bug in the read code")

    fake.read_until = broken_read_until
    with pytest.raises(RuntimeError):
        vna.identify()


# ---------- added after the M3 review ----------


def test_wrong_echo_raises_sync_error():
    vna, fake = connected_vna({b"version\r": b"garbage\r\nch> "})
    with pytest.raises(SyncError):
        vna.identify()
    assert fake.written[-1] == b"version\r"


def test_connect_closes_port_on_wrong_echo():
    fake = FakeSerial({WAKE: b"garbage\r\nch> "})
    vna = NanoVNA("COM_TEST", serial_factory=lambda *args, **kwargs: fake)
    with pytest.raises(ConnectionError):
        vna.connect()
    assert not fake.is_open


def test_missing_cal_flags_returns():
    assert missing_cal_flags("load isoln Es Er Et") == {"cal'ed"}


def test_flags_must_be_whole_words():
    assert missing_cal_flags("loadisoln Es Er Et") == {"load", "isoln", "cal'ed"}


@pytest.mark.parametrize(
    "status, expected",
    [
        ("load isoln Es Er Et cal'ed", frozenset()),  # fully calibrated, correction on
        ("load isoln Es Er Et", frozenset({"cal'ed"})),
        ("cal'ed", frozenset({"load", "isoln", "Es", "Er", "Et"})),
        ("", frozenset({"load", "isoln", "Es", "Er", "Et", "cal'ed"})),
        ("load open short thru isoln", frozenset({"Es", "Er", "Et", "cal'ed"})),
        ("Et cal'ed", frozenset({"load", "isoln", "Es", "Er"})),
    ],
)
def test_missing_cal_flags(status, expected):
    assert missing_cal_flags(status) == expected


@pytest.mark.parametrize(
    "status, advice_starts",
    [
        # Dec 25: a calibration saved without pressing DONE...
        ("load open short thru isoln", "The error terms were never worked out"),
        # ...and the same after turning APPLY on: correction on, still no terms.
        ("load open short thru isoln cal'ed", "The error terms were never worked out"),
        # A thru measured again after DONE clears Et and correction until DONE.
        ("load isoln Es Er thru", "The error terms were never worked out"),
        # DONE without the thru: Et gets a default and its flag stays off.
        ("load isoln Es Er cal'ed", "DONE ran without one of the standards"),
        # DONE with the short but no open: Er is worked out, Es isn't.
        ("load isoln Er Et cal'ed", "DONE ran without one of the standards"),
        ("load isoln Es Er Et", "Correction is switched off"),
        ("Es Er Et cal'ed", "A standard wasn't measured"),
        ("load Es Er Et cal'ed", "A standard wasn't measured"),  # no isolation
    ],
)
def test_calibration_advice_names_the_fix(status, advice_starts):
    assert calibration_advice(status).startswith(advice_starts)


def test_a_complete_calibration_needs_no_advice():
    assert calibration_advice("load isoln Es Er Et cal'ed") == ""


# ---------- calibration(): the loaded calibration and the sweep settings ----------

SLOT2_REPLIES = replies_from_capture(FIXTURES / "nanovna_calibration_slot2.txt")
SLOT0_REPLIES = replies_from_capture(FIXTURES / "nanovna_calibration_slot0.txt")
CALIBRATION_COMMANDS = [
    b"cal\r",
    b"frequencies\r",
    b"data 2\r",
    b"data 3\r",
    b"data 4\r",
    b"data 5\r",
    b"data 6\r",
    b"edelay s11\r",
    b"edelay s21\r",
    b"s21offset\r",
    b"power\r",
    b"bandwidth\r",
    b"threshold\r",
]
# What the bench script should print for slot 2 while it holds the Nov 19
# calibration, and for the factory calibration in slot 0.
SLOT2_FINGERPRINT = "0ae4dddd085c"
SLOT0_FINGERPRINT = "7b0741b17163"


def with_reply(replies, command, old, new):
    """A copy of `replies` with the bytes `old` replaced by `new` in the reply
    to `command` (a str such as "data 2"). `old` must appear exactly once."""
    key = command.encode("ascii") + b"\r"
    assert replies[key].count(old) == 1, f"{old!r} must appear once in {command!r}"
    return {**replies, key: replies[key].replace(old, new)}


def db(value):
    return 20 * np.log10(abs(value))


def test_calibration_reads_the_captured_slot_2():
    vna, fake = connected_vna(SLOT2_REPLIES)
    cal = vna.calibration()

    assert fake.written == [*HANDSHAKE, *CALIBRATION_COMMANDS]  # only reads, in order
    assert cal.status == "load isoln Es Er Et cal'ed"
    assert len(cal.frequency_hz) == 101
    assert cal.frequency_hz[:2].tolist() == [50000.0, 9049500.0]
    assert cal.frequency_hz[-1] == 900000000.0
    assert list(cal.terms) == list(ERROR_TERMS)
    # First line of "data 2", first and last lines of "data 6", exactly as printed
    assert cal.terms["directivity"][0] == 0.003043160 - 0.003728005j
    assert cal.terms["isolation"][0] == -0.000001964 - 0.000014741j
    assert cal.terms["isolation"][-1] == -0.001280316 - 0.000190651j
    # The magnitudes in the prep doc's table (worked example 9)
    assert db(cal.terms["directivity"][0]) == pytest.approx(-46.35, abs=0.01)
    assert db(cal.terms["transmission_tracking"][-1]) == pytest.approx(4.34, abs=0.01)
    assert db(cal.terms["isolation"][-1]) == pytest.approx(-57.76, abs=0.01)
    assert cal.edelay_s11_ps == 0.0
    assert cal.edelay_s21_ps == 0.0
    assert cal.s21offset_db == 0.0
    assert cal.power == 255
    assert cal.if_bandwidth_hz == 1000
    assert cal.if_bandwidth_index == 3
    assert cal.harmonic_threshold_hz == 300000110
    assert cal.setting_problems() == []
    assert cal.fingerprint == SLOT2_FINGERPRINT


def test_the_factory_calibration_has_the_same_flags_but_another_fingerprint():
    # The Nov 19 trap: slot 0 sets all six flags too, but reads the thru
    # up to 0.3 dB off. The flags can't tell the two apart; the fingerprint can.
    slot2 = connected_vna(SLOT2_REPLIES)[0].calibration()
    slot0 = connected_vna(SLOT0_REPLIES)[0].calibration()
    assert slot0.status == slot2.status
    assert np.array_equal(slot0.frequency_hz, slot2.frequency_hz)
    assert slot0.fingerprint == SLOT0_FINGERPRINT != SLOT2_FINGERPRINT


@pytest.mark.parametrize(
    "new_first_line, same_fingerprint",
    [
        (b"3.04316e-3 -0.003728005", True),  # the same numbers, written differently
        (b"0.003043160   -0.003728005", True),  # extra spaces
        (b"0.003043161 -0.003728005", False),  # one digit changed
        (b"0.003043160 0.003728005", False),  # one sign changed
    ],
)
def test_the_fingerprint_follows_the_values_not_the_text(
    new_first_line, same_fingerprint
):
    replies = with_reply(
        SLOT2_REPLIES, "data 2", b"0.003043160 -0.003728005", new_first_line
    )
    fingerprint = connected_vna(replies)[0].calibration().fingerprint
    assert (fingerprint == SLOT2_FINGERPRINT) is same_fingerprint


ZERO = b"0.000000000"


@pytest.mark.parametrize(
    "edelay_s11, edelay_s21, s21offset, expected_problems",
    [
        (ZERO, ZERO, ZERO, []),
        (b"10.000000000", ZERO, ZERO, ["S11 electrical delay is 10 ps"]),
        (ZERO, b"-35.500000000", ZERO, ["S21 electrical delay is -35.5 ps"]),
        (ZERO, ZERO, b"-0.500000000", ["S21 offset is -0.5 dB"]),
        (
            b"-2.500000000",
            b"7.000000000",
            b"1.250000000",
            [
                "S11 electrical delay is -2.5 ps",
                "S21 electrical delay is 7 ps",
                "S21 offset is 1.25 dB",
            ],
        ),
    ],
)
def test_setting_problems_name_each_setting_that_would_shift_the_data(
    edelay_s11, edelay_s21, s21offset, expected_problems
):
    replies = with_reply(SLOT2_REPLIES, "edelay s11", ZERO, edelay_s11)
    replies = with_reply(replies, "edelay s21", ZERO, edelay_s21)
    replies = with_reply(replies, "s21offset", ZERO, s21offset)
    problems = connected_vna(replies)[0].calibration().setting_problems()
    assert len(problems) == len(expected_problems)
    for problem, expected in zip(problems, expected_problems, strict=True):
        assert expected in problem


@pytest.mark.parametrize(
    "power_line, expected",
    [(b"power: 255", "auto"), (b"power: 2", "2"), (b"power: 0", "0")],
)
def test_metadata_records_the_fingerprint_and_settings(power_line, expected):
    replies = with_reply(SLOT2_REPLIES, "power", b"power: 255", power_line)
    replies = with_reply(
        replies, "bandwidth", b"bandwidth 3 (1000Hz)", b"bandwidth 0 (4000Hz)"
    )
    cal = connected_vna(replies)[0].calibration()
    assert cal.metadata() == {
        "cal_fingerprint": SLOT2_FINGERPRINT,  # power and bandwidth aren't in it
        "edelay_s11_ps": "0",
        "edelay_s21_ps": "0",
        "s21offset_db": "0",
        "power": expected,
        "if_bandwidth_hz": "4000",
        "if_bandwidth_index": "0",
        "harmonic_threshold_hz": "300000110",
    }


def test_to_text_keeps_every_value_exactly():
    cal = connected_vna(SLOT2_REPLIES)[0].calibration()
    text = cal.to_text({"slot": "2", "first_seen": "2026-12-15T20:35:00-08:00"})
    lines = text.splitlines()
    assert lines[:3] == [
        "# slot: 2",
        "# first_seen: 2026-12-15T20:35:00-08:00",
        "# status: load isoln Es Er Et cal'ed",
    ]
    assert f"# cal_fingerprint: {SLOT2_FINGERPRINT}" in lines
    header = next(line for line in lines if line.startswith("# frequency_hz"))
    assert header.split(",")[:3] == [
        "# frequency_hz",
        "directivity_re",
        "directivity_im",
    ]
    table = np.loadtxt(text.splitlines(), delimiter=",")  # "#" lines are skipped
    assert table.shape == (101, 11)
    assert np.array_equal(table[:, 0], cal.frequency_hz)
    for column, name in enumerate(ERROR_TERMS):
        assert np.array_equal(table[:, 1 + 2 * column], cal.terms[name].real)
        assert np.array_equal(table[:, 2 + 2 * column], cal.terms[name].imag)


@pytest.mark.parametrize(
    "command, old, new, message",
    [
        ("data 2", b"\r\n0.004409017 0.000846946", b"", "expected 101 lines, got 100"),
        ("data 3", b"\r\nch> ", b"\r\n0.1 0.2\r\nch> ", "expected 101 lines, got 102"),
        ("data 2", b"0.003043160 -0.003728005", b"0.003043160", "isn't two numbers"),
        ("data 2", b"0.003043160 -0.003728005", b"0.1 0.2 0.3", "isn't two numbers"),
        ("data 2", b"0.003043160 -0.003728005", b"0.1 abc", "isn't two numbers"),
        ("data 6", b"-0.000001964 -0.000014741", b"nan 0.0", "NaN or infinite"),
        ("frequencies", b"\r\n9049500\r\n", b"\r\n9049500.5\r\n", "whole number of Hz"),
        ("frequencies", b"\r\n9049500\r\n", b"\r\n18049000\r\n", "strictly ascending"),
        ("edelay s21", b"0.000000000", b"off", "not a number"),
        ("power", b"power: 255", b"auto", "one line starting 'power: '"),
        ("power", b"power: 255", b"power: high", "isn't a whole number"),
        (
            "threshold",
            b"current: 300000110",
            b"300000110",
            "one line starting 'current: '",
        ),
        ("bandwidth", b"bandwidth 3 (1000Hz)", b"bandwidth 3", "expected 'bandwidth N"),
    ],
)
def test_calibration_refuses_replies_it_cant_read(command, old, new, message):
    vna, _ = connected_vna(with_reply(SLOT2_REPLIES, command, old, new))
    with pytest.raises(ValueError, match=re.escape(message)):
        vna.calibration()


def test_the_record_refuses_terms_that_dont_fit_the_frequencies():
    frequency_hz = np.array([50e3, 450e6, 900e6])
    terms = {name: np.zeros(3, dtype=complex) for name in ERROR_TERMS}
    settings = dict(
        status="load isoln Es Er Et cal'ed",
        edelay_s11_ps=0.0,
        edelay_s21_ps=0.0,
        s21offset_db=0.0,
        power=255,
        if_bandwidth_hz=1000,
        harmonic_threshold_hz=300000110,
    )
    NanoVNACalibration(frequency_hz=frequency_hz, terms=terms, **settings)  # fine

    short = {**terms, "isolation": np.zeros(2, dtype=complex)}
    with pytest.raises(ValueError, match="isolation has 2 points but there are 3"):
        NanoVNACalibration(frequency_hz=frequency_hz, terms=short, **settings)
    missing = {name: terms[name] for name in ERROR_TERMS[:4]}
    with pytest.raises(ValueError, match="terms must hold exactly"):
        NanoVNACalibration(frequency_hz=frequency_hz, terms=missing, **settings)


def test_calibration_requires_a_connection():
    vna = NanoVNA("COM_TEST", serial_factory=lambda *args, **kwargs: FakeSerial({}))
    with pytest.raises(ConnectionError):
        vna.calibration()


# ---------- identity: the tinySA answers the same prompt ----------


@pytest.mark.parametrize(
    "info_reply, first_line",
    [
        (TINYSA_INFO_REPLY, "tinySA ULTRA+ ZS406"),  # real, from our tinySA
        (b"info\r\nch> ", "nothing"),  # made up: "info" prints nothing
        (b"info\r\nBoard: NanoVNA-F V2\r\nch> ", "Board: NanoVNA-F V2"),  # made up
    ],
)
def test_connect_refuses_any_device_that_isnt_a_nanovna_h(info_reply, first_line):
    # On a shared COM number the tinySA can sit where the NanoVNA should. It
    # must never get "recall" or "scan": only the wake-up and "info".
    fake = FakeSerial({WAKE: WAKE_REPLY, INFO: info_reply})
    vna = NanoVNA("COM3", serial_factory=lambda *args, **kwargs: fake)
    with pytest.raises(ConnectionError) as error:
        vna.connect()
    assert str(error.value) == (
        f"COM3 isn't a NanoVNA-H: 'info' starts with {first_line!r}"
    )
    assert fake.written == HANDSHAKE
    assert fake.is_open is False
    assert vna.board is None


def test_connect_closes_the_port_when_info_never_finishes():
    # The reply to "info" stops before the prompt: the port mustn't stay locked.
    fake = FakeSerial({WAKE: WAKE_REPLY, INFO: b"info\r\nBoard: NanoVNA-H\r\n"})
    vna = NanoVNA("COM3", serial_factory=lambda *args, **kwargs: fake)
    with pytest.raises(TimeoutError):
        vna.connect()
    assert fake.is_open is False


def test_an_unknown_command_raises_instead_of_returning_its_reply():
    # Real reply: our NanoVNA answers "bogus?". Returned as text, it would
    # pass for a value; the shell turns it into an error.
    vna, fake = connected_vna({b"bogus\r": SHELL[b"bogus\r"]})
    with pytest.raises(UnknownCommandError, match="'bogus'"):
        vna._query("bogus")
