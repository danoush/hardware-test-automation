"""A stand-in for a serial port, shared by the serial-shell and tinySA tests.

The same fake as tests/test_nanovna.py's, in its own module so more than one
test file can import it (pytest puts tests/ on the import path).
"""

import ast
from pathlib import Path

import serial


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

    def close(self):
        self.is_open = False


class TimeoutRecordingSerial(FakeSerial):
    """A FakeSerial that notes, at every read, the command last written and the
    port's timeout then, as (command bytes, seconds) in `reads`. `timeout`
    starts at the value serial.Serial(..., timeout=...) would have set."""

    def __init__(self, replies, timeout):
        super().__init__(replies)
        self.timeout = timeout
        self.reads = []

    def read_until(self, expected=b"\n", size=None):
        self.reads.append((self.written[-1] if self.written else None, self.timeout))
        return super().read_until(expected, size)


class LateFakeSerial(FakeSerial):
    """A FakeSerial with one slow command, like the tinySA's stalled scan on
    Dec 16. Its reply comes in two parts: the first right away, without the
    prompt, so the shell times out; the rest (normally ending in the prompt)
    on the next read or write, as if the command finished late. On a write,
    the late part comes before the new command's reply, because the
    instrument finishes the slow command first.
    """

    def __init__(self, replies, slow_command, late_part):
        super().__init__(replies)
        self.slow_command = slow_command  # the bytes written, e.g. b"scan ...\r"
        self.late_part = late_part  # what arrives late; b"" if it never finishes
        self._reads_since_slow = None  # None until the slow command is sent

    def _deliver_late_part_if_due(self):
        if self._reads_since_slow:  # at least one read has come back short
            self._unread += self.late_part
            self._reads_since_slow = None

    def write(self, data):
        self._deliver_late_part_if_due()
        written = super().write(data)
        if data == self.slow_command:
            self._reads_since_slow = 0
        return written

    def read_until(self, expected=b"\n", size=None):
        self._deliver_late_part_if_due()
        data = super().read_until(expected, size)
        if self._reads_since_slow is not None:
            self._reads_since_slow += 1
        return data


def factory_for(fake):
    """A serial_factory that hands back `fake`, whatever arguments it gets."""
    return lambda *args, **kwargs: fake


def replies_from_capture(path):
    """Load a capture fixture into FakeSerial replies: {command + b"\\r": reply bytes}.

    The file holds "'command' -> b'reply'" blocks (the reprs that
    Claude outputs/capture_shell.py writes), with "#" comment lines on top.
    """
    text = Path(path).read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
    replies = {}
    for block in body.strip().split("\n\n"):
        command, _, reply = block.partition(" -> ")
        replies[ast.literal_eval(command).encode("ascii") + b"\r"] = ast.literal_eval(
            reply
        )
    return replies
