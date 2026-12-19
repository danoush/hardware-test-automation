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
The calibration fixture holds real replies captured Dec 15, after a level
calibration from the screen. "ext_gain 0" printed only its echo; other
values are assumed to answer the same way.
"""

import re
from pathlib import Path

import numpy as np
import pytest
from serial_fakes import (
    FakeSerial,
    LateFakeSerial,
    factory_for,
    replies_from_capture,
)

from core.serial_shell import SyncError
from core.tinysa import (
    CORRECTION_TABLES,
    MAX_POINTS,
    TinySA,
    parse_correction,
    parse_freq_corr,
    parse_level_offsets,
    parse_scan,
)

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


def stalled_tinysa(early_rows, finishes=True):
    """A TinySA whose scan stalls (made-up timing): the echo and the first
    `early_rows` rows come at once, then nothing until the shell has timed
    out; then the rest and the prompt, unless `finishes` is False. On Dec 16
    all but the last three rows came early; a slow measurement would send no
    rows early, since the firmware prints them only after measuring."""
    early = scan_reply("".join(line + "\n" for line in SCAN_LINES[:early_rows]))
    rest = "".join(line + "\r\n" for line in SCAN_LINES[early_rows:])
    late = rest.encode("ascii") + b"ch> " if finishes else b""
    fake = LateFakeSerial(
        {
            WAKE: WAKE_REPLY,
            b"info\r": INFO_REPLY,
            SCAN_COMMAND: early[: -len(b"ch> ")],
            RESUME: RESUME_REPLY,
        },
        slow_command=SCAN_COMMAND,
        late_part=late,
    )
    tinysa = TinySA("COM_TEST", serial_factory=factory_for(fake))
    tinysa.connect()
    return tinysa, fake


@pytest.mark.parametrize("early_rows", [0, 95])
def test_a_late_scan_is_waited_out_before_resume_and_the_timeout_is_reported(
    early_rows, monkeypatch
):
    ticks = iter([100.0, 112.3])  # the late prompt comes 12.3 s after the timeout
    monkeypatch.setattr("core.tinysa.perf_counter", lambda: next(ticks))
    tinysa, fake = stalled_tinysa(early_rows)
    with pytest.raises(TimeoutError) as stop:
        tinysa.scan(1150e6, 1600e6, 101)
    assert stop.value.__notes__ == [
        (
            "The scan finished 12.3 s after the timeout: "
            f"{101 - early_rows} more lines arrived late."
        )
    ]
    assert fake.written[-2:] == [SCAN_COMMAND, RESUME]  # resumed once in step


def test_a_scan_that_never_finishes_is_reported_without_resume():
    tinysa, fake = stalled_tinysa(95, finishes=False)
    with pytest.raises(TimeoutError) as stop:
        tinysa.scan(1150e6, 1600e6, 101)
    assert str(stop.value).endswith(": the echo and 95 more lines arrived")
    (note,) = stop.value.__notes__
    assert note == (
        "'resume' wasn't sent or failed: Still no prompt on COM_TEST after "
        "another 30.0 s (nothing more arrived)"
    )
    assert fake.written[-1] == SCAN_COMMAND


def test_a_failed_resume_is_noted_on_the_scans_own_error():
    # Made up: the scan's reply is out of step, and so is resume's
    tinysa, fake = connected_tinysa(
        {SCAN_COMMAND: b"info\r\nch> ", RESUME: b"bogus\r\nch> "}
    )
    with pytest.raises(SyncError, match="Reply to 'scan") as stop:
        tinysa.scan(1150e6, 1600e6, 101)
    (note,) = stop.value.__notes__
    assert note.startswith("'resume' wasn't sent or failed: Reply to 'resume'")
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


# ---------- calibration(): level offsets, correction tables, reference ----------

CAL_REPLIES = replies_from_capture(FIXTURES / "tinysa_calibration.txt")
CAL_COMMANDS = [
    b"leveloffset\r",
    *[f"correction {table}\r".encode("ascii") for table in CORRECTION_TABLES],
    b"freq_corr\r",
]
# The fingerprint of the Dec 15 capture: what the bench script should print
# until the tinySA is calibrated again.
CAL_FINGERPRINT = "bbe0eba5e603"


def cal_lines(command):
    """The lines one captured command printed, as SerialShell.query returns them."""
    reply = CAL_REPLIES[command.encode("ascii") + b"\r"].decode("ascii")
    return [line.rstrip() for line in reply.split("\r\n")[1:-1]]


def with_cal_reply(command, old, new):
    """A copy of CAL_REPLIES with the bytes `old` replaced by `new` in the reply
    to `command` (a str such as "correction low"). `old` must appear once."""
    key = command.encode("ascii") + b"\r"
    assert CAL_REPLIES[key].count(old) == 1, f"{old!r} must appear once"
    return {**CAL_REPLIES, key: CAL_REPLIES[key].replace(old, new)}


def test_calibration_reads_the_captured_tables():
    tinysa, fake = connected_tinysa(CAL_REPLIES)
    cal = tinysa.calibration()

    assert fake.written == [WAKE, b"info\r", *CAL_COMMANDS]  # only reads
    assert len(cal.level_offsets_db) == 22
    assert cal.level_offsets_db["low"] == 0.5
    assert cal.level_offsets_db["receive_switch"] == -1.1
    assert cal.level_offsets_db["harmonic_lna"] == 4.4
    assert cal.level_offsets_db["direct"] == 6.1
    assert list(cal.corrections) == list(CORRECTION_TABLES)
    for table, (frequency_hz, value_db) in cal.corrections.items():
        assert len(frequency_hz) == len(value_db) == 20, table
        if table.startswith("direct"):
            # The direct tables start above 30 MHz, at 140 MHz
            assert (frequency_hz[0], frequency_hz[-1]) == (140e6, 1130e6), table
        else:
            # Referenced to the 30 MHz internal calibration signal
            assert value_db[frequency_hz == 30e6].tolist() == [0.0], table
    direct_hz, direct_db = cal.corrections["direct"]
    assert direct_db[direct_hz == 1e9].tolist() == [0.0]
    assert cal.corrections["direct_lna"][1][13] == 0.0  # printed as "-0.0"
    low_hz, low_db = cal.corrections["low"]
    assert (low_hz[0], low_db[0]) == (10000.0, 14.1)
    assert cal.corrections["harm"][0][-1] == 11e9  # beyond 32 bits: parsed exactly
    assert cal.freq_corr_ppb == 0
    assert cal.metadata() == {"cal_fingerprint": CAL_FINGERPRINT, "freq_corr_ppb": "0"}


@pytest.mark.parametrize(
    "command, old, new, same_fingerprint",
    [
        ("correction low", b"10000 14.1", b"10000 14.10", True),  # same value
        ("correction low", b"10000 14.1", b"10000 14.2", False),
        ("correction harm_lna", b"11000000000", b"10900000000", False),
        ("leveloffset", b"leveloffset lna 2.0", b"leveloffset lna 2.1", False),
        ("freq_corr", b"0 ppb", b"-150 ppb", False),
    ],
)
def test_the_fingerprint_follows_every_value(command, old, new, same_fingerprint):
    tinysa, _ = connected_tinysa(with_cal_reply(command, old, new))
    fingerprint = tinysa.calibration().fingerprint
    assert (fingerprint == CAL_FINGERPRINT) is same_fingerprint


def test_to_text_lists_offsets_and_every_table_row():
    cal = connected_tinysa(CAL_REPLIES)[0].calibration()
    lines = cal.to_text({"first_seen": "2026-12-15T21:00:00-08:00"}).splitlines()
    assert lines[0] == "# first_seen: 2026-12-15T21:00:00-08:00"
    assert f"# cal_fingerprint: {CAL_FINGERPRINT}" in lines
    assert "# leveloffset_receive_switch: -1.1" in lines
    rows = [line for line in lines if not line.startswith("#")]
    assert len(rows) == 8 * 20
    assert rows[0] == "low,0,10000,14.1"
    assert rows[-1].startswith("harm_lna,19,11000000000,")


def test_parse_level_offsets_reads_names_and_values():
    offsets = parse_level_offsets(cal_lines("leveloffset"))
    assert list(offsets)[:3] == ["low", "low_output", "switch"]
    assert offsets["drive2"] == -2.1


@pytest.mark.parametrize(
    "lines, message",
    [
        (["leveloffset low"], "expected 'leveloffset <name> <dB>'"),
        (["level low 0.5"], "expected 'leveloffset <name> <dB>'"),
        (["leveloffset low 0.5", "leveloffset low 0.6"], "'low' twice"),
        (["leveloffset low high"], "isn't a number"),
        ([], "printed nothing"),
    ],
)
def test_parse_level_offsets_rejects_bad_lines(lines, message):
    with pytest.raises(ValueError, match=re.escape(message)):
        parse_level_offsets(lines)


def bad_table(row_index, new_row):
    """The captured "correction low" lines with one data row replaced."""
    lines = cal_lines("correction low")
    lines[1 + row_index] = new_row
    return lines


@pytest.mark.parametrize(
    "lines, message",
    [
        (cal_lines("correction low")[1:], "didn't start with 'index frequency value'"),
        (cal_lines("correction low")[:-1], "expected 20 rows, got 19"),
        (bad_table(3, "correction low 4 200000 6.0"), "row 3: expected"),  # index
        (bad_table(3, "correction lna 3 200000 6.0"), "row 3: expected"),  # table
        (bad_table(3, "correction low 3 200000"), "row 3: expected"),  # missing value
        (bad_table(3, "correction low 3 200000 six"), "row 3 isn't numbers"),
        (bad_table(3, "correction low 3 15000 6.0"), "strictly ascending"),
    ],
)
def test_parse_correction_rejects_bad_tables(lines, message):
    with pytest.raises(ValueError, match=re.escape(message)):
        parse_correction(lines, "low")


@pytest.mark.parametrize(
    "lines, expected",
    [(["0 ppb"], 0), (["-150 ppb"], -150), (["2500 ppb"], 2500)],
)
def test_parse_freq_corr(lines, expected):
    assert parse_freq_corr(lines) == expected


@pytest.mark.parametrize("lines", [["0"], ["0 ppm"], ["zero ppb"], ["0 ppb", "1 ppb"]])
def test_parse_freq_corr_rejects_other_replies(lines):
    with pytest.raises(ValueError, match="freq_corr"):
        parse_freq_corr(lines)


@pytest.mark.parametrize(
    "db, command",
    [(0.0, b"ext_gain 0\r"), (-12.5, b"ext_gain -12.5\r"), (20, b"ext_gain 20\r")],
)
def test_set_external_gain_sends_ext_gain(db, command):
    echo_only = command + b"\nch> "  # assumed silent, like attenuate and rbw
    tinysa, fake = connected_tinysa({command: echo_only})
    tinysa.set_external_gain(db)
    assert fake.written[-1] == command


def test_ext_gain_0_matches_the_captured_reply():
    tinysa, fake = connected_tinysa(CAL_REPLIES)
    tinysa.set_external_gain(0)
    assert fake.written[-1] == b"ext_gain 0\r"


@pytest.mark.parametrize("db", [100.5, -101, float("nan"), "0"])
def test_set_external_gain_refuses_bad_values_before_sending(db):
    tinysa, fake = connected_tinysa({})
    with pytest.raises(ValueError):
        tinysa.set_external_gain(db)
    assert fake.written == [WAKE, b"info\r"]
