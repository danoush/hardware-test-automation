"""Tests for core/tinysa.py.

INFO_REPLY, VERSION_REPLY and the rows in the fixture file are real output
from our tinySA Ultra+ ZS406 (firmware tinySA4_v1.4-217-gc5dd31f), captured
Dec 11, 2026 with an antenna on the input. The capture sent
"scan 1150M 1600M 101 3"; the driver sends whole numbers of Hz, so the echo
line here is rebuilt for that command around the captured rows.
The silent replies to "attenuate" and "rbw" come from the documentation;
both printed nothing on the Dec 14 bench run.
When a level rounds to -100.0 dBm, the firmware's mantissa rolls past '9'
to ':' and prints "-:.000000e+01"; parse_scan normalizes "-:" to "-10".
"""

from pathlib import Path

import numpy as np
import pytest
from serial_fakes import FakeSerial, factory_for

from core.tinysa import MAX_POINTS, TinySA, parse_scan

FIXTURES = Path(__file__).parent / "fixtures"
SCAN_ROWS = (FIXTURES / "tinysa_scan_1150_1600_101pt.txt").read_text(encoding="ascii")
SCAN_LINES = SCAN_ROWS.splitlines()

WAKE = b"\r"
WAKE_REPLY = b"\r\n(null)?\r\nch> "
INFO_REPLY = (
    b"info\r\ntinySA ULTRA+ ZS406\r\n2019-2024 Copyright @Erik Kaashoek\r\n"
    b"2016-2020 Copyright @edy555\r\n"
    b"SW licensed under GPL. See: https://github.com/erikkaashoek/tinySA\r\n"
    b"Version: tinySA4_v1.4-217-gc5dd31f\r\nBuild Time: Dec 17 2025 - 10:50:40\r\n"
    b"Kernel: 4.0.0\r\nCompiler: GCC 11.3.1 20220712\r\n"
    b"Architecture: ARMv7E-M Core Variant: Cortex-M4F\r\n"
    b"Port Info: Advanced kernel mode\r\nPlatform: STM32F303xC Analog & DSP\r\nch> "
)
VERSION_REPLY = b"version\r\ntinySA4_v1.4-217-gc5dd31f\r\nHW Version:V0.4.6 \r\nch> "
RESUME = b"resume\r"
RESUME_REPLY = b"resume\r\nch> "
SCAN_COMMAND = b"scan 1150000000 1600000000 101 3\r"


def scan_reply(rows_text):
    """The bytes the tinySA sends back for SCAN_COMMAND, given its rows."""
    return (
        b"scan 1150000000 1600000000 101 3\r\n"
        + rows_text.replace("\n", "\r\n").encode("ascii")
        + b"ch> "
    )


def connected_tinysa(replies):
    """A TinySA wired to a FakeSerial, already connected."""
    fake = FakeSerial({WAKE: WAKE_REPLY, b"info\r": INFO_REPLY, **replies})
    tinysa = TinySA("COM_TEST", serial_factory=factory_for(fake))
    tinysa.connect()
    return tinysa, fake


def test_connect_accepts_our_tinysa_and_identify_names_model_and_firmware():
    tinysa, _ = connected_tinysa({b"version\r": VERSION_REPLY})
    assert tinysa.model == "tinySA ULTRA+ ZS406"
    assert tinysa.identify() == "tinySA ULTRA+ ZS406, tinySA4_v1.4-217-gc5dd31f"


def test_connect_refuses_another_instrument_and_closes_the_port():
    # Made up: some other "ch> " device whose info doesn't name a tinySA Ultra.
    other_info = b"info\r\nBoard: NanoVNA-H\r\nch> "
    fake = FakeSerial({WAKE: b"\r\nch> ", b"info\r": other_info})
    tinysa = TinySA("COM_TEST", serial_factory=factory_for(fake))
    with pytest.raises(ConnectionError, match="isn't a tinySA Ultra"):
        tinysa.connect()
    assert not fake.is_open


def test_scan_parses_the_captured_rows_and_resumes():
    tinysa, fake = connected_tinysa(
        {SCAN_COMMAND: scan_reply(SCAN_ROWS), RESUME: RESUME_REPLY}
    )
    scan = tinysa.scan(1150e6, 1600e6, 101)
    assert len(scan.frequency_hz) == 101
    assert scan.frequency_hz[0] == 1150e6
    assert scan.frequency_hz[1] == 1154.5e6
    assert scan.frequency_hz[-1] == 1600e6
    assert scan.level_dbm[0] == -94.6875  # "-9.468750e+01" in the capture
    assert np.all(
        (scan.level_dbm > -98) & (scan.level_dbm < -92)
    )  # the floor that night
    assert fake.written[-2:] == [SCAN_COMMAND, RESUME]


def test_scan_resumes_even_when_the_reply_is_bad():
    short_rows = "\n".join(SCAN_LINES[:100]) + "\n"  # one row missing
    tinysa, fake = connected_tinysa(
        {SCAN_COMMAND: scan_reply(short_rows), RESUME: RESUME_REPLY}
    )
    with pytest.raises(ValueError, match="Expected 101 rows, got 100"):
        tinysa.scan(1150e6, 1600e6, 101)
    assert fake.written[-1] == RESUME


@pytest.mark.parametrize(
    "start_hz, stop_hz, points",
    [
        (0, 1e6, 101),  # start must be above 0 Hz
        (2e6, 1e6, 101),  # stop below start
        (1e6, 1e6, 101),  # stop equal to start
        (1e6, 2e6, 1),  # too few points
        (1e6, 2e6, MAX_POINTS + 1),  # too many points
    ],
)
def test_scan_checks_its_arguments_before_sending_anything(start_hz, stop_hz, points):
    tinysa, fake = connected_tinysa({})
    with pytest.raises(ValueError):
        tinysa.scan(start_hz, stop_hz, points)
    assert fake.written == [WAKE, b"info\r"]


def bad_rows(row_index, new_row):
    """The captured rows with one replaced."""
    lines = list(SCAN_LINES)
    lines[row_index] = new_row
    return lines


@pytest.mark.parametrize(
    "lines, message",
    [
        (bad_rows(5, "1172500000 -9.390625e+01"), "fields, not 3"),
        (bad_rows(5, "1172500000 overload 0.000000000"), "isn't all numbers"),
        (bad_rows(5, "1172500000 nan 0.000000000"), "NaN or infinite"),
        (bad_rows(5, "1172500000 inf 0.000000000"), "NaN or infinite"),
        (bad_rows(5, "1150000000 -9.390625e+01 0.000000000"), "ascending"),
    ],
)
def test_parse_scan_rejects_bad_rows(lines, message):
    with pytest.raises(ValueError, match=message):
        parse_scan(lines, 1150_000_000, 1600_000_000, 101)


@pytest.mark.parametrize(
    "start_hz, stop_hz",
    [
        (1150_000_000, 1700_000_000),  # as if the stop had been clamped to 1600 MHz
        (1100_000_000, 1600_000_000),  # as if the start had been clamped to 1150 MHz
    ],
)
def test_parse_scan_rejects_rows_off_the_requested_grid(start_hz, stop_hz):
    with pytest.raises(ValueError, match="off the requested grid"):
        parse_scan(SCAN_LINES, start_hz, stop_hz, 101)


def test_settings_send_the_documented_commands():
    tinysa, fake = connected_tinysa(
        {b"attenuate 10\r": b"attenuate 10\r\nch> ", b"rbw 30\r": b"rbw 30\r\nch> "}
    )
    tinysa.set_attenuation(10)
    tinysa.set_rbw(30)
    assert fake.written[-2:] == [b"attenuate 10\r", b"rbw 30\r"]


def test_a_settings_command_that_prints_something_raises():
    usage = b"attenuate 10\r\nusage: attenuate [auto|0-31]\r\nch> "  # made up
    tinysa, _ = connected_tinysa({b"attenuate 10\r": usage})
    with pytest.raises(ValueError, match="usage"):
        tinysa.set_attenuation(10)


@pytest.mark.parametrize("db", [-1, 32, 10.0, "10"])
def test_set_attenuation_refuses_bad_values_before_sending(db):
    tinysa, fake = connected_tinysa({})
    with pytest.raises(ValueError):
        tinysa.set_attenuation(db)
    assert fake.written == [WAKE, b"info\r"]


@pytest.mark.parametrize("khz", [2, 601, 30.0])
def test_set_rbw_refuses_bad_values_before_sending(khz):
    tinysa, fake = connected_tinysa({})
    with pytest.raises(ValueError):
        tinysa.set_rbw(khz)
    assert fake.written == [WAKE, b"info\r"]


def test_parse_scan_normalizes_firmware_minus_100_dbm_overflow():
    # Firmware prints "-:.000000e+01" when -99.9... rounds to -100.0 dBm.
    lines = bad_rows(5, "1172500000 -:.000000e+01 0.000000000")
    scan = parse_scan(lines, 1150_000_000, 1600_000_000, 101)
    assert scan.level_dbm[5] == -100.0
