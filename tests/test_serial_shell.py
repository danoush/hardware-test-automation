"""Tests for core/serial_shell.py.

The tinySA replies below are real bytes captured from our tinySA Ultra+ ZS406
on Dec 11, 2026; the NanoVNA's empty-command reply comes from
tests/test_nanovna.py. The out-of-step, no-prompt and slow replies are made up
to exercise the error paths.
"""

import pytest
import serial
from serial_fakes import FakeSerial, LateFakeSerial, factory_for

from core.serial_shell import (
    SerialShell,
    SyncError,
    UnknownCommandError,
    what_arrived,
)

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
