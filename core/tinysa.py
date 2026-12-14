"""Driver for a tinySA Ultra spectrum analyzer over its USB serial shell.

Captured from our unit (tinySA Ultra+ ZS406, HW V0.4.6, firmware
tinySA4_v1.4-217-gc5dd31f, Dec 11, 2026; raw replies in
tests/fixtures and tests/test_tinysa.py):
- The same "ch> " shell as the NanoVNA (see core/serial_shell.py).
- "info" starts with the model: "tinySA ULTRA+ ZS406".
- "version" prints two lines: the firmware, then "HW Version:V0.4.6".
- "scan START STOP POINTS 3" prints one row per point: the frequency in Hz,
  the level in dBm (in 1/32 dB steps, e.g. -9.468750e+01), and a third column
  that is always 0.000000000. It leaves the screen's sweep paused.
- A level that rounds to -100.0 dBm prints as "-:.000000e+01" (seen Dec 14):
  the formatter rounds the mantissa up to 10 and prints that digit as ':', the
  character after '9' in ASCII. parse_scan reads "-:" as "-10".
- "resume" restarts the screen's sweep and prints nothing.

From tinysa.org's USB interface page (checked Dec 13, 2026): "attenuate 0-31"
sets the input attenuation in dB, and "rbw 3..600" sets the resolution
bandwidth in kHz. Both printed nothing on our unit on Dec 14; the driver still
raises if they print anything. The page also caps "scan" at 450 points on the
tinySA Ultra.

On Dec 9, 10 dB more attenuation left every NanoVNA harmonic in place on the
screen: the tinySA corrects its displayed levels for the attenuator.
"""

import numpy as np
import serial

from core.serial_shell import SerialShell
from core.spectrum_analyzer import SpectrumAnalyzer, SpectrumScan

MODEL_PREFIX = "tinySA ULTRA"
MAX_POINTS = 450
MAX_ATTENUATION_DB = 31
RBW_RANGE_KHZ = (3, 600)
SCAN_OUTMASK = 3  # bit 0: frequency, bit 1: measured level
# Returned frequencies may differ from the requested grid by rounding, never
# by a real fraction of a step. Anything beyond this fraction of a step means
# the tinySA scanned something other than what was asked (a clamped range).
GRID_TOLERANCE = 0.05


def parse_scan(
    lines: list[str], start_hz: int, stop_hz: int, points: int
) -> SpectrumScan:
    """Turn the rows printed by "scan START STOP POINTS 3" into a SpectrumScan.

    Args:
        lines: The rows, one per point, without the echo or the prompt.
        start_hz, stop_hz, points: What the scan asked for.

    Raises:
        ValueError: if the row count isn't `points`, a row isn't exactly three
            numbers, a value is NaN or infinite, the frequencies don't ascend,
            or they're off the requested grid. Never skip a bad row: a
            silently dropped point corrupts the scan.
    """
    if len(lines) != points:
        raise ValueError(f"Expected {points} rows, got {len(lines)}")
    rows = []
    for row_number, line in enumerate(lines, start=1):
        fields = line.split()
        if len(fields) != 3:
            raise ValueError(
                f"Row {row_number} has {len(fields)} fields, not 3: {line!r}"
            )
        try:
            # "-:" is how the firmware prints -100.0 dBm (see the module docstring).
            rows.append([float(field.replace("-:", "-10")) for field in fields])
        except ValueError as err:
            raise ValueError(f"Row {row_number} isn't all numbers: {line!r}") from err

    data = np.array(rows)
    # SpectrumScan rejects NaN, infinities and frequencies that don't ascend.
    scan = SpectrumScan(frequency_hz=data[:, 0], level_dbm=data[:, 1])

    requested = np.linspace(start_hz, stop_hz, points)
    tolerance_hz = GRID_TOLERANCE * (stop_hz - start_hz) / (points - 1)
    worst_offset_hz = np.max(np.abs(scan.frequency_hz - requested))
    if worst_offset_hz > tolerance_hz:
        raise ValueError(
            f"Frequencies are up to {worst_offset_hz:.0f} Hz off the requested grid "
            f"(tolerance {tolerance_hz:.0f} Hz): the tinySA scanned a different range"
        )
    return scan


class TinySA(SpectrumAnalyzer):
    """A tinySA Ultra connected over USB serial."""

    def __init__(
        self, port: str, timeout_s: float = 30.0, serial_factory=serial.Serial
    ):
        """
        Args:
            port: Serial port name, e.g. "COM3".
            timeout_s: Longest wait, in seconds, for one command's whole reply.
                A scan with a narrow RBW can take several seconds.
            serial_factory: The function that opens the port. Normal code
                leaves the default; tests pass in a fake.
        """
        self._shell = SerialShell(port, timeout_s, serial_factory)
        self.model = None  # the first line of "info", set by connect()

    def connect(self) -> None:
        """Open the port and refuse anything that isn't a tinySA Ultra.

        Raises:
            ConnectionError: if no shell answers, or "info" doesn't start with
                "tinySA ULTRA". A NanoVNA answers the same prompt, so this
                check is what keeps the two apart. The port is closed again
                before raising.
        """
        self._shell.open()
        try:
            info = self._shell.query("info")
        except Exception:
            self._shell.close()
            raise
        if not info or not info[0].startswith(MODEL_PREFIX):
            self._shell.close()
            first_line = info[0] if info else "nothing"
            raise ConnectionError(
                f"{self._shell.port} isn't a tinySA Ultra: "
                f"'info' starts with {first_line!r}"
            )
        self.model = info[0]

    def close(self) -> None:
        """Close the port. Safe to call twice, or without connecting first."""
        self._shell.close()

    def identify(self) -> str:
        """Return the model and firmware, e.g.
        "tinySA ULTRA+ ZS406, tinySA4_v1.4-217-gc5dd31f"."""
        version = self._shell.query("version")
        if not version:
            raise ValueError("'version' printed nothing")
        return f"{self.model}, {version[0]}"

    def set_attenuation(self, db: int) -> None:
        """Set the input attenuation to `db` (a whole number from 0 to 31)."""
        if not isinstance(db, int) or not 0 <= db <= MAX_ATTENUATION_DB:
            raise ValueError(
                f"Attenuation must be a whole number of dB "
                f"from 0 to {MAX_ATTENUATION_DB}, got {db!r}"
            )
        self._set(f"attenuate {db}")

    def set_rbw(self, khz: int) -> None:
        """Set the resolution bandwidth to `khz` (a whole number from 3 to 600)."""
        low, high = RBW_RANGE_KHZ
        if not isinstance(khz, int) or not low <= khz <= high:
            raise ValueError(
                f"RBW must be a whole number of kHz from {low} to {high}, got {khz!r}"
            )
        self._set(f"rbw {khz}")

    def scan(self, start_hz: float, stop_hz: float, points: int) -> SpectrumScan:
        """Scan now with "scan START STOP POINTS 3" and return the result.

        Frequencies are sent as whole numbers of Hz. "resume" is always sent
        afterwards, even if the scan fails, so the screen keeps sweeping.

        Raises:
            ValueError: if start_hz <= 0, stop_hz <= start_hz, or points isn't
                between 2 and MAX_POINTS (checked before sending anything), or
                if the reply fails parse_scan's checks.
        """
        start_hz = int(start_hz)
        stop_hz = int(stop_hz)
        if start_hz <= 0:
            raise ValueError("Start frequency must be greater than 0 Hz.")
        if stop_hz <= start_hz:
            raise ValueError("Stop frequency must be greater than the start frequency.")
        if not 2 <= points <= MAX_POINTS:
            raise ValueError(f"Points must be between 2 and {MAX_POINTS}, got {points}")

        try:
            lines = self._shell.query(
                f"scan {start_hz} {stop_hz} {points} {SCAN_OUTMASK}"
            )
        finally:
            self._shell.query("resume")
        return parse_scan(lines, start_hz, stop_hz, points)

    def _set(self, command: str) -> None:
        """Send a settings command that should print nothing.

        Raises:
            ValueError: if it prints anything, such as a usage message. These
                commands come from the documentation, not a capture, so the
                first bench run is what confirms them.
        """
        reply = self._shell.query(command)
        if reply:
            raise ValueError(f"{command!r} printed {reply!r}; expected nothing")
