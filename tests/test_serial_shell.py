"""Tests for core/serial_shell.py.

The tinySA replies below are real bytes captured from our tinySA Ultra+ ZS406
on Dec 11, 2026; the NanoVNA's empty-command reply comes from
tests/test_nanovna.py. The out-of-step and no-prompt replies are made up to
exercise the error paths.
"""

import pytest
import serial
from serial_fakes import FakeSerial, factory_for

from core.serial_shell import SerialShell, SyncError, UnknownCommandError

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


def test_missing_prompt_raises_timeout():
    shell, _ = open_shell({b"version\r": b"version\r\ntinySA4_v1.4-217"})
    with pytest.raises(TimeoutError):
        shell.query("version")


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
