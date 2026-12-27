"""Tests for core/serial_shell.py.

The tinySA replies below are real bytes captured from our tinySA Ultra+ ZS406
on Dec 11, 2026; the NanoVNA's come from tests/test_nanovna.py and its Dec 14
capture (tests/fixtures/nanovna_shell.txt). The out-of-step, no-prompt and slow
replies, and the port listings, are made up to exercise the error paths.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest
import serial
from serial_fakes import (
    FakeSerial,
    LateFakeSerial,
    TimeoutRecordingSerial,
    factory_for,
    replies_from_capture,
)

from core.nanovna import NanoVNA
from core.serial_shell import (
    SerialShell,
    SyncError,
    UnknownCommandError,
    find_port,
    shell_ports,
    what_arrived,
)
from core.tinysa import TinySA

TINYSA_WAKE_REPLY = b"\r\n(null)?\r\nch> "  # tinySA, empty command
NANOVNA_WAKE_REPLY = b"\r\nch> "  # NanoVNA, empty command
VERSION_REPLY = b"version\r\ntinySA4_v1.4-217-gc5dd31f\r\nHW Version:V0.4.6 \r\nch> "
BOGUS_REPLY = b"bogus\r\nbogus?\r\nch> "


def open_shell(replies, wake_reply=TINYSA_WAKE_REPLY):
    fake = FakeSerial({b"\r": wake_reply, **replies})
    shell = SerialShell("COM_TEST", timeout_s=1.0, serial_factory=factory_for(fake))
    shell.open()
    return shell, fake


@pytest.mark.parametrize("wake_reply", [TINYSA_WAKE_REPLY, NANOVNA_WAKE_REPLY])
def test_open_accepts_either_instruments_empty_command_reply(wake_reply):
    shell, fake = open_shell({}, wake_reply)
    assert shell.is_open
    assert fake.written == [b"\r"]


def slow_shell(replies):
    """A shell with a 1 s timeout on a fake that records each read's timeout."""
    fake = TimeoutRecordingSerial({b"\r": NANOVNA_WAKE_REPLY, **replies}, timeout=1.0)
    shell = SerialShell("COM_TEST", timeout_s=1.0, serial_factory=factory_for(fake))
    shell.open()
    return shell, fake


def test_a_slow_command_waits_longer_and_then_the_usual_timeout_is_back():
    shell, fake = slow_shell(
        {b"scan\r": b"scan\r\n1 2\r\nch> ", b"version\r": VERSION_REPLY}
    )
    assert shell.query("scan", timeout_s=24.0) == ["1 2"]
    shell.query("version")
    assert fake.reads == [(b"\r", 1.0), (b"scan\r", 24.0), (b"version\r", 1.0)]
    assert fake.timeout == 1.0


def test_a_slow_command_that_never_finishes_says_how_long_it_waited():
    shell, fake = slow_shell({b"scan\r": b"scan\r\n"})  # no prompt ever comes
    with pytest.raises(TimeoutError, match=r"No prompt within 24\.0 s after 'scan'"):
        shell.query("scan", timeout_s=24.0)
    assert fake.timeout == 1.0  # back to the usual one even after a timeout


def test_query_returns_output_lines_without_echo_prompt_or_trailing_spaces():
    shell, _ = open_shell({b"version\r": VERSION_REPLY})
    # The captured reply has "HW Version:V0.4.6 " with a trailing space.
    assert shell.query("version") == ["tinySA4_v1.4-217-gc5dd31f", "HW Version:V0.4.6"]


def test_query_returns_empty_list_for_a_silent_command():
    shell, _ = open_shell({b"resume\r": b"resume\r\nch> "})
    assert shell.query("resume") == []


def test_unknown_command_raises():
    shell, _ = open_shell({b"bogus\r": BOGUS_REPLY})
    with pytest.raises(UnknownCommandError, match="bogus"):
        shell.query("bogus")


def test_reply_that_echoes_a_different_command_raises_sync_error():
    shell, _ = open_shell({b"version\r": b"info\r\ntinySA ULTRA+ ZS406\r\nch> "})
    with pytest.raises(SyncError):
        shell.query("version")


def test_missing_prompt_raises_timeout_saying_what_arrived():
    shell, _ = open_shell({b"version\r": b"version\r\ntinySA4_v1.4-217"})
    with pytest.raises(TimeoutError) as stop:
        shell.query("version")
    assert str(stop.value) == (
        "No prompt within 1.0 s after 'version' on COM_TEST: "
        "the echo and 0 more lines and part of another arrived"
    )


# Cut-off replies to "correction ultra"; the full lines are from the Dec 15
# capture (tests/fixtures/tinysa_calibration.txt), the cut-offs are made up.
@pytest.mark.parametrize(
    "raw, description",
    [
        (b"", "nothing arrived, not even the echo"),
        (b"corr", "only part of the echo arrived ('corr')"),
        (b"correction ultra", "the echo arrived without its line end"),
        (b"correction ultra\r\n", "the echo and 0 more lines arrived"),
        (
            b"correction ultra\r\nindex frequency value\r\n",
            "the echo and 1 more line arrived",
        ),
        (
            (
                b"correction ultra\r\nindex frequency value\r\n"
                b"correction ultra 0 30000000 0.0\r\ncorrection ultra 1 7"
            ),
            "the echo and 2 more lines and part of another arrived",
        ),
        (b"ch", "2 bytes arrived, but no echo: 'ch'"),
        (b"info\r\n", "6 bytes arrived, starting 'info\\r\\n'"),
    ],
)
def test_what_arrived_describes_a_cut_off_reply(raw, description):
    assert what_arrived(raw, "correction ultra") == description


@pytest.mark.parametrize("command", ["", "version\rinfo", "info\n"])
def test_query_refuses_anything_but_one_command(command):
    shell, fake = open_shell({})
    with pytest.raises(ValueError):
        shell.query(command)
    assert fake.written == [b"\r"]  # nothing sent after the wake-up


def test_open_without_prompt_raises_and_closes_the_port():
    fake = FakeSerial({b"\r": b""})  # nothing comes back
    shell = SerialShell("COM_TEST", timeout_s=1.0, serial_factory=factory_for(fake))
    with pytest.raises(ConnectionError, match="No shell prompt"):
        shell.open()
    assert not fake.is_open
    assert not shell.is_open


def test_open_turns_a_serial_exception_into_connection_error():
    def broken_factory(*args, **kwargs):
        raise serial.SerialException("could not open port 'COM_TEST'")

    shell = SerialShell("COM_TEST", timeout_s=1.0, serial_factory=broken_factory)
    with pytest.raises(ConnectionError, match="COM_TEST"):
        shell.open()


def test_query_before_open_raises_and_close_is_safe_twice():
    shell = SerialShell(
        "COM_TEST", timeout_s=1.0, serial_factory=factory_for(FakeSerial({}))
    )
    with pytest.raises(ConnectionError):
        shell.query("version")
    shell.close()
    shell.close()


def slow_version_shell(late_part):
    """A shell whose "version" reply is slow: its last line and the prompt
    arrive only after the shell has given up waiting (made up)."""
    fake = LateFakeSerial(
        {
            b"\r": TINYSA_WAKE_REPLY,
            b"version\r": b"version\r\ntinySA4_v1.4-217-gc5dd31f\r\n",
            b"info\r": b"info\r\ntinySA ULTRA+ ZS406\r\nch> ",
        },
        slow_command=b"version\r",
        late_part=late_part,
    )
    shell = SerialShell("COM_TEST", timeout_s=1.0, serial_factory=factory_for(fake))
    shell.open()
    with pytest.raises(TimeoutError):
        shell.query("version")
    return shell


def test_wait_for_prompt_reads_a_slow_commands_late_output():
    shell = slow_version_shell(b"HW Version:V0.4.6 \r\nch> ")
    assert shell.wait_for_prompt() == "HW Version:V0.4.6 \r\n"
    assert shell.query("info") == ["tinySA ULTRA+ ZS406"]  # back in step


def test_without_waiting_the_late_output_lands_in_the_next_reply():
    # What happened on Dec 16: the next command read the slow one's leftovers.
    shell = slow_version_shell(b"HW Version:V0.4.6 \r\nch> ")
    with pytest.raises(SyncError, match="Reply to 'info' is out of step"):
        shell.query("info")


@pytest.mark.parametrize(
    "late_part, arrived",
    [
        (b"", "nothing more arrived"),
        (b"HW Version:V0.4.6 \r\n", "1 more line arrived"),  # still no prompt
    ],
)
def test_wait_for_prompt_times_out_saying_what_arrived(late_part, arrived):
    shell = slow_version_shell(late_part)
    with pytest.raises(TimeoutError) as stop:
        shell.wait_for_prompt()
    assert str(stop.value) == (
        f"Still no prompt on COM_TEST after another 1.0 s ({arrived})"
    )


def test_wait_for_prompt_before_open_raises():
    shell = SerialShell(
        "COM_TEST", timeout_s=1.0, serial_factory=factory_for(FakeSerial({}))
    )
    with pytest.raises(ConnectionError):
        shell.wait_for_prompt()


# ---------- finding an instrument's port ----------

NANOVNA_SHELL = replies_from_capture(
    Path(__file__).parent / "fixtures" / "nanovna_shell.txt"
)
NANOVNA = {b"\r": NANOVNA_SHELL[b"\r"], b"info\r": NANOVNA_SHELL[b"info\r"]}
TINYSA = {
    b"\r": TINYSA_WAKE_REPLY,
    b"info\r": b"info\r\ntinySA ULTRA+ ZS406\r\n2019-2024 Copyright @Erik Kaashoek\r\n"
    b"ch> ",
}


def listed(*ports):
    """A fake comports(): (device, USB vendor ID, product ID) for each port."""
    return lambda: [SimpleNamespace(device=d, vid=v, pid=p) for d, v, p in ports]


def test_shell_ports_keeps_the_nanovna_and_tinysa_id_in_port_number_order():
    comports = listed(
        ("COM10", 0x0483, 0x5740),
        ("COM4", 0x1A86, 0x7523),  # the OWON's CH340 serial chip
        ("COM1", None, None),  # a port with no USB IDs
        ("COM3", 0x0483, 0x5740),
    )
    assert shell_ports(comports) == ["COM3", "COM10"]


def opener(driver, replies_by_port):
    """open_instrument for find_port: the driver on a fresh fake per port.
    Returns it and {port: its fake}, to check what each port was sent."""
    fakes = {}

    def open_instrument(port):
        fakes[port] = FakeSerial(replies_by_port[port])
        return driver(port, timeout_s=1.0, serial_factory=factory_for(fakes[port]))

    return open_instrument, fakes


@pytest.mark.parametrize(
    "driver, name, instrument_port",
    [(NanoVNA, "NanoVNA-H", "COM6"), (TinySA, "tinySA Ultra", "COM3")],
)
def test_each_driver_finds_its_own_instrument_and_the_other_sees_only_info(
    driver, name, instrument_port
):
    # Dec 22's setup: the tinySA went in first and got COM3, the NanoVNA COM6.
    open_instrument, fakes = opener(driver, {"COM3": TINYSA, "COM6": NANOVNA})
    assert find_port(open_instrument, ["COM3", "COM6"], name) == instrument_port
    for fake in fakes.values():
        assert fake.written == [b"\r", b"info\r"]  # an empty command and info
        assert not fake.is_open  # nothing left locked


def test_two_of_the_same_instrument_are_refused():
    open_instrument, _ = opener(NanoVNA, {"COM3": NANOVNA, "COM6": NANOVNA})
    with pytest.raises(ConnectionError) as stop:
        find_port(open_instrument, ["COM3", "COM6"], "NanoVNA-H")
    assert str(stop.value).startswith("More than one NanoVNA-H (COM3, COM6)")


def test_when_nothing_matches_it_says_what_each_port_answered():
    def refuse_to_open(*args, **kwargs):  # like a port another program holds
        raise serial.SerialException("could not open port 'COM7'")

    factories = {
        "COM3": factory_for(FakeSerial(TINYSA)),
        "COM7": refuse_to_open,
        "COM8": factory_for(FakeSerial({b"\r": b""})),  # no shell answers
    }

    def open_instrument(port):
        return NanoVNA(port, timeout_s=1.0, serial_factory=factories[port])

    with pytest.raises(ConnectionError) as stop:
        find_port(open_instrument, ["COM3", "COM7", "COM8"], "NanoVNA-H")
    assert str(stop.value) == (
        "No NanoVNA-H on any of these ports:\n"
        "  COM3: COM3 isn't a NanoVNA-H: 'info' starts with 'tinySA ULTRA+ ZS406'\n"
        "  COM7: Can't open COM7: could not open port 'COM7'\n"
        "  COM8: No shell prompt on COM8: No prompt within 1.0 s after '' on COM8: "
        "nothing arrived, not even the echo\n"
        "If it's plugged in, another program may have its port open."
    )


def test_with_no_ports_it_asks_whether_the_instrument_is_plugged_in():
    def must_not_open(port):
        raise AssertionError("a port was opened")

    with pytest.raises(ConnectionError, match="USB ID 0483:5740 .* plugged in"):
        find_port(must_not_open, [], "NanoVNA-H")
