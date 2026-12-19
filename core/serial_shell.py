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
"""

import serial

PROMPT = b"ch> "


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

    def query(self, command: str) -> list[str]:
        """Send one command and return the lines it printed.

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
        lines = self._exchange(command)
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

    def _exchange(self, command: str) -> list[str]:
        """Send `command` plus "\\r", read through the prompt, and return the
        output lines without the echo and the prompt."""
        if not self.is_open:
            raise ConnectionError(f"{self.port} isn't open.")
        try:
            self._serial.reset_input_buffer()  # drop anything left over
            self._serial.write(f"{command}\r".encode("ascii"))
            raw = self._serial.read_until(PROMPT)
        except serial.SerialException as err:
            raise ConnectionError(f"Serial error on {self.port}: {err}") from err

        if not raw.endswith(PROMPT):
            raise TimeoutError(
                f"No prompt within {self.timeout_s} s after {command!r} on "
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
