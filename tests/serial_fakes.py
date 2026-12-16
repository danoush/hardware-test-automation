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
