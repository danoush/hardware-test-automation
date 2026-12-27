"""The USB serial shell shared by NanoVNA and tinySA firmware.

The tinySA's firmware grew out of the NanoVNA's, and both talk the same way.
Verified on our units (NanoVNA-H, firmware 1.2.50, Nov 2026; tinySA Ultra+
ZS406, firmware tinySA4_v1.4-217, Dec 11, 2026):
- A command ends with a carriage return ("\\r").
- The device echoes the command on its own line, prints its output lines
  (each ending "\\r\\n"), then prints the prompt "ch> ".
- An unknown command gets its own name back with a question mark: "bogus?".
- An empty command gets just a fresh prompt from the NanoVNA, and "(null)?"
  plus a prompt from the tinySA. Either way, the prompt shows the shell is
  listening.
- The echo comes back one character at a time, as each one arrives, and the
  "\r" ends it with "\r\n" (tinySA firmware source, VNAShell_readLine in
  main.c, checked Dec 17). So when a reply stops early, the echo shows how much
  of the command reached the instrument: the timeout messages say what arrived.

Both instruments print the same prompt, so the prompt alone can't tell them
apart. Each driver checks the instrument's identity after opening the port.

They also report the same USB vendor and product IDs and serial number, so
Windows hands out COM numbers by plug-in order and socket, and either one can
be COM3. find_port() asks each candidate port, through the driver's own
identity check, which instrument is there.
"""

import re
from collections.abc import Callable, Iterable

import serial
from serial.tools import list_ports

PROMPT = b"ch> "
# The USB vendor and product IDs our NanoVNA-H and tinySA both report
# (STMicroelectronics' virtual COM port, 0483:5740; checked Dec 15 with
# `python -m serial.tools.list_ports -v`). They narrow the search to those two.
SHELL_USB_ID = (0x0483, 0x5740)


class SyncError(ConnectionError):
    """Raised when a reply doesn't start with the echo of the command sent."""


class UnknownCommandError(ValueError):
    """Raised when the instrument doesn't recognize a command ("bogus?")."""


class SerialShell:
    """One serial connection to a "ch> " shell."""

    def __init__(self, port: str, timeout_s: float, serial_factory=serial.Serial):
        """
        Args:
            port: Serial port name, e.g. "COM3".
            timeout_s: Longest wait, in seconds, for one command's whole reply.
            serial_factory: The function that opens the port. Normal code
                leaves the default; tests pass in a fake.
        """
        self.port = port
        self.timeout_s = timeout_s
        self._serial_factory = serial_factory
        self._serial = None  # the open port, set by open()

    @property
    def is_open(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def open(self) -> None:
        """Open the port, send an empty command and wait for the prompt.

        Raises:
            ConnectionError: if the port can't be opened, or no prompt comes
                back. If the port opened but the prompt never came, it's
                closed again before raising, so it isn't left locked.
        """
        try:
            self._serial = self._serial_factory(
                self.port, baudrate=115200, timeout=self.timeout_s
            )
        except serial.SerialException as err:
            raise ConnectionError(f"Can't open {self.port}: {err}") from err
        try:
            self._exchange("")
        except (TimeoutError, ConnectionError) as err:
            self.close()
            raise ConnectionError(f"No shell prompt on {self.port}: {err}") from err

    def close(self) -> None:
        """Close the port. Safe to call twice, or without calling open()."""
        if self.is_open:
            self._serial.close()
        self._serial = None

    def query(self, command: str, timeout_s: float | None = None) -> list[str]:
        """Send one command and return the lines it printed.

        Args:
            command: One shell command, e.g. "info".
            timeout_s: How long to wait for this one reply, for a command that
                takes longer than the usual timeout (a slow sweep). The usual
                timeout is back in force afterwards, even if this one runs out.

        Returns:
            The lines between the echo and the prompt, with trailing spaces
            removed. An empty list means the command printed nothing.

        Raises:
            ValueError: if `command` is empty or contains a line break.
            UnknownCommandError: if the instrument answers "<command>?".
            ConnectionError: if the port isn't open or the serial link fails.
            SyncError: if the reply doesn't start with the echoed command.
            TimeoutError: if the prompt doesn't arrive within the timeout.
        """
        if not command or "\r" in command or "\n" in command:
            raise ValueError(f"Not a single command: {command!r}")
        lines = self._exchange(command, timeout_s)
        name = command.split()[0]
        if lines == [f"{name}?"]:
            raise UnknownCommandError(f"{self.port} doesn't know the command {name!r}")
        return lines

    def wait_for_prompt(self) -> str:
        """Read and discard whatever is still arriving, up to the next prompt.

        For a command that timed out but may still be running: once its own
        prompt has arrived, the next command's reply can't pick up its late
        output, so the shell is in step again.

        Returns:
            The discarded text, without the prompt.

        Raises:
            ConnectionError: if the port isn't open or the serial link fails.
            TimeoutError: if no prompt arrives within the timeout.
        """
        if not self.is_open:
            raise ConnectionError(f"{self.port} isn't open.")
        try:
            raw = self._serial.read_until(PROMPT)
        except serial.SerialException as err:
            raise ConnectionError(f"Serial error on {self.port}: {err}") from err
        if not raw.endswith(PROMPT):
            lines = raw.count(b"\r\n")
            arrived = f"{_more_lines(lines)} arrived" if raw else "nothing more arrived"
            raise TimeoutError(
                f"Still no prompt on {self.port} after another {self.timeout_s} s"
                f" ({arrived})"
            )
        return raw[: -len(PROMPT)].decode("ascii", errors="replace")

    def _exchange(self, command: str, timeout_s: float | None = None) -> list[str]:
        """Send `command` plus "\\r", read through the prompt, and return the
        output lines without the echo and the prompt. A `timeout_s` applies to
        this read only (pyserial lets an open port's timeout change)."""
        if not self.is_open:
            raise ConnectionError(f"{self.port} isn't open.")
        wait_s = self.timeout_s if timeout_s is None else timeout_s
        try:
            self._serial.reset_input_buffer()  # drop anything left over
            self._serial.write(f"{command}\r".encode("ascii"))
            if timeout_s is not None:
                self._serial.timeout = timeout_s
            try:
                raw = self._serial.read_until(PROMPT)
            finally:
                if timeout_s is not None:
                    self._serial.timeout = self.timeout_s
        except serial.SerialException as err:
            raise ConnectionError(f"Serial error on {self.port}: {err}") from err

        if not raw.endswith(PROMPT):
            raise TimeoutError(
                f"No prompt within {wait_s} s after {command!r} on "
                f"{self.port}: {what_arrived(raw, command)}"
            )
        try:
            text = raw[: -len(PROMPT)].decode("ascii")
        except UnicodeDecodeError as err:
            raise SyncError(f"Non-text bytes in the reply to {command!r}") from err

        # "echo\r\nline 1\r\nline 2\r\n" splits into
        # ["echo", "line 1", "line 2", ""]: the last piece must be empty.
        lines = text.split("\r\n")
        if lines[0] != command or lines[-1] != "":
            raise SyncError(f"Reply to {command!r} is out of step: {text[:60]!r}")
        return [line.rstrip() for line in lines[1:-1]]


def what_arrived(raw: bytes, command: str) -> str:
    """Describe a reply to `command` that stopped before its prompt.

    No echo at all means the command never reached the shell, or nothing got
    back; a full echo followed by a stop means the instrument got the command
    and the reply stalled partway.
    """
    if not raw:
        return "nothing arrived, not even the echo"
    text = raw.decode("ascii", errors="replace")
    pieces = text.split("\r\n")
    if len(pieces) == 1:  # not even one complete line
        if text == command:
            return "the echo arrived without its line end"
        if command.startswith(text):
            return f"only part of the echo arrived ({text!r})"
        return f"{len(raw)} bytes arrived, but no echo: {text[:40]!r}"
    if pieces[0] != command:
        return f"{len(raw)} bytes arrived, starting {text[:40]!r}"
    more = len(pieces) - 2  # complete lines after the echo
    unfinished = " and part of another" if pieces[-1] else ""
    return f"the echo and {_more_lines(more)}{unfinished} arrived"


def _more_lines(count: int) -> str:
    """ "1 more line", "2 more lines" and so on."""
    return f"{count} more line" if count == 1 else f"{count} more lines"


def shell_ports(comports: Callable[[], Iterable] = list_ports.comports) -> list[str]:
    """The serial ports whose USB IDs are SHELL_USB_ID, COM3 before COM10.

    Args:
        comports: Lists the serial ports. Normal code leaves the default,
            pyserial's serial.tools.list_ports.comports; tests pass in a fake.
    """
    ports = [port.device for port in comports() if (port.vid, port.pid) == SHELL_USB_ID]
    return sorted(ports, key=_port_order)


def _port_order(name: str) -> tuple[str, int]:
    """Sort by the number at the end, so "COM3" comes before "COM10"."""
    match = re.fullmatch(r"(.*?)(\d+)", name)
    return (match[1], int(match[2])) if match else (name, -1)


def find_port(open_instrument: Callable, ports: Iterable[str], name: str) -> str:
    """Return the one port among `ports` that holds the instrument.

    Each port gets the driver's own connect(), the identity check, and if that
    passes, close(). Both drivers' connect() sends only an empty command and
    "info" before deciding, so an instrument of the other kind on one of the
    ports sees nothing else. Every port is tried, even after a match, so a
    second instrument of the same kind can't go unnoticed.

    Args:
        open_instrument: Makes an unconnected driver for a port, e.g. NanoVNA.
        ports: The ports to try, e.g. shell_ports().
        name: The instrument, for the messages, e.g. "NanoVNA-H".

    Raises:
        ConnectionError: if no port, or more than one, holds the instrument.
            The message lists what each port answered, so a port can still be
            chosen by hand.
    """
    ports = list(ports)
    if not ports:
        raise ConnectionError(
            f"No {name} found: no serial port has the USB ID 0483:5740 that our "
            "NanoVNA and tinySA report. Is it plugged in?"
        )
    found = []
    answers = []
    for port in ports:
        instrument = open_instrument(port)
        try:
            instrument.connect()
        except (ConnectionError, TimeoutError, UnknownCommandError) as err:
            answers.append(f"  {port}: {err}")
            continue
        instrument.close()
        found.append(port)
        answers.append(f"  {port}: the {name}")
    if len(found) == 1:
        return found[0]
    tried = "\n".join(answers)
    if found:
        raise ConnectionError(
            f"More than one {name} ({', '.join(found)}); choose one with its "
            f"port:\n{tried}"
        )
    raise ConnectionError(
        f"No {name} on any of these ports:\n{tried}\n"
        "If it's plugged in, another program may have its port open."
    )
