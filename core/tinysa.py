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

Calibration replies, captured Dec 15 after a level calibration from the
screen (CONFIG > LEVEL CAL):
- "leveloffset" prints one "leveloffset <name> <dB>" line per offset (22).
- "correction <table>" prints "index frequency value", then 20 rows of
  "correction <table> <index> <Hz> <dB>". Every table but the two direct ones
  reads 0.0 dB at 30 MHz, the internal reference's frequency; the direct tables
  run from 140 MHz to 1.13 GHz and read about 0 dB from 900 MHz to 1 GHz. With
  no table named, "correction" prints only a usage line listing the tables (and
  "off" and "on").
- "freq_corr" prints the reference oscillator's correction, "0 ppb".
- "ext_gain" with no value prints only "usage: ext_gain -100.0..+100.0", even
  though tinysa.org says it shows the current value. It can't be read back, so
  the bench script sets it on every run. "ext_gain 0" prints nothing.
"""

from dataclasses import dataclass
from time import perf_counter

import numpy as np
import serial

from core.calibration import fingerprint_of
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
# Every input correction table, in the order the usage line lists them (all
# captured Dec 15). The usage line also lists four output tables (out,
# out_direct, out_adf, out_ultra), for the tinySA's signal-generator mode, which
# these scripts don't use, so they aren't read.
CORRECTION_TABLES = (
    "low",
    "lna",
    "ultra",
    "ultra_lna",
    "direct",
    "direct_lna",
    "harm",
    "harm_lna",
)
CORRECTION_POINTS = 20
EXT_GAIN_RANGE_DB = (-100.0, 100.0)  # from "ext_gain"'s usage line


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


def parse_level_offsets(lines: list[str]) -> dict[str, float]:
    """Parse "leveloffset": one "leveloffset <name> <dB>" line per offset."""
    offsets = {}
    for line in lines:
        fields = line.split()
        if len(fields) != 3 or fields[0] != "leveloffset":
            raise ValueError(
                f"'leveloffset' printed {line!r}; expected 'leveloffset <name> <dB>'"
            )
        name, value = fields[1], fields[2]
        if name in offsets:
            raise ValueError(f"'leveloffset' printed {name!r} twice")
        try:
            offsets[name] = float(value)
        except ValueError as err:
            raise ValueError(
                f"'leveloffset' printed {line!r}; {value!r} isn't a number"
            ) from err
    if not offsets:
        raise ValueError("'leveloffset' printed nothing")
    return offsets


def parse_correction(lines: list[str], table: str) -> tuple[np.ndarray, np.ndarray]:
    """Parse "correction <table>": a header line, then CORRECTION_POINTS rows of
    "correction <table> <index> <Hz> <dB>" with indexes 0, 1, 2, ... in order and
    frequencies strictly ascending.

    Returns:
        (frequency_hz, value_db): two float arrays.
    """
    command = f"correction {table}"
    if not lines or lines[0] != "index frequency value":
        raise ValueError(
            f"{command!r} didn't start with 'index frequency value': {lines[:1]!r}"
        )
    rows = lines[1:]
    if len(rows) != CORRECTION_POINTS:
        raise ValueError(
            f"{command!r}: expected {CORRECTION_POINTS} rows, got {len(rows)}"
        )
    frequency_hz = np.empty(CORRECTION_POINTS)
    value_db = np.empty(CORRECTION_POINTS)
    for index, line in enumerate(rows):
        fields = line.split()
        if len(fields) != 5 or fields[:3] != ["correction", table, str(index)]:
            raise ValueError(
                f"{command!r}, row {index}: expected "
                f"'correction {table} {index} <Hz> <dB>', got {line!r}"
            )
        try:
            frequency_hz[index] = int(fields[3])
            value_db[index] = float(fields[4])
        except ValueError as err:
            raise ValueError(
                f"{command!r}, row {index} isn't numbers: {line!r}"
            ) from err
    if not np.all(np.diff(frequency_hz) > 0):
        raise ValueError(f"{command!r}: the frequencies must be strictly ascending")
    return frequency_hz, value_db


def parse_freq_corr(lines: list[str]) -> int:
    """Parse "freq_corr": one line, "<whole number> ppb"."""
    if len(lines) != 1 or not lines[0].endswith(" ppb"):
        raise ValueError(f"'freq_corr' printed {lines!r}; expected one line '<n> ppb'")
    try:
        return int(lines[0].removesuffix(" ppb"))
    except ValueError as err:
        raise ValueError(
            f"'freq_corr' printed {lines[0]!r}; not a whole number of ppb"
        ) from err


# frozen=True and eq=False for the same reasons as SweepResult in core/vna.py.
@dataclass(frozen=True, eq=False)
class TinySACalibration:
    """The tinySA's level calibration and correction tables.

    Attributes:
        level_offsets_db: {name: dB} from "leveloffset", e.g. {"low": 0.5, ...}.
        corrections: {table in CORRECTION_TABLES: (frequency_hz, value_db)}.
        freq_corr_ppb: the reference oscillator's correction ("freq_corr").
    """

    level_offsets_db: dict[str, float]
    corrections: dict[str, tuple[np.ndarray, np.ndarray]]
    freq_corr_ppb: int

    @property
    def fingerprint(self) -> str:
        """12 hex digits that identify these offsets, tables and correction."""
        parts = []
        for name in sorted(self.level_offsets_db):
            parts += [name, np.array([self.level_offsets_db[name]])]
        for table in sorted(self.corrections):
            frequency_hz, value_db = self.corrections[table]
            parts += [table, frequency_hz, value_db]
        parts += ["freq_corr_ppb", np.array([self.freq_corr_ppb])]
        return fingerprint_of(*parts)

    def metadata(self) -> dict[str, str]:
        """Short facts to save with every scan."""
        return {
            "cal_fingerprint": self.fingerprint,
            "freq_corr_ppb": str(self.freq_corr_ppb),
        }

    def to_text(self, extra: dict[str, str]) -> str:
        """The calibration as CSV text: "# key: value" lines (`extra` first, then
        one per level offset), a line naming the columns, then one row per
        correction point."""
        lines = [
            f"# {key}: {value}" for key, value in {**extra, **self.metadata()}.items()
        ]
        lines += [
            f"# leveloffset_{name}: {value:g}"
            for name, value in self.level_offsets_db.items()
        ]
        lines.append("# table,index,frequency_hz,value_db")
        for table, (frequency_hz, value_db) in self.corrections.items():
            for index, (hz, db) in enumerate(zip(frequency_hz, value_db, strict=True)):
                lines.append(f"{table},{index},{hz:.0f},{db:g}")
        return "\n".join(lines) + "\n"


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

    def set_external_gain(self, db: float) -> None:
        """Set the external gain (or loss) that the tinySA compensates for, in dB.

        0 means a direct connection. "ext_gain" can't be read back, so the
        bench script sets it on every run instead of trusting what was left.
        """
        low, high = EXT_GAIN_RANGE_DB
        if not isinstance(db, int | float) or not low <= db <= high:
            raise ValueError(
                f"External gain must be a number from {low:g} to {high:g} dB, "
                f"got {db!r}"
            )
        self._set(f"ext_gain {db:g}")

    def calibration(self) -> TinySACalibration:
        """Read the level calibration and correction tables. Changes nothing.

        Sends "leveloffset", "correction <table>" for each of CORRECTION_TABLES,
        and "freq_corr".

        Raises:
            ValueError: if a reply doesn't have the format captured Dec 15.
        """
        level_offsets_db = parse_level_offsets(self._shell.query("leveloffset"))
        corrections = {
            table: parse_correction(self._shell.query(f"correction {table}"), table)
            for table in CORRECTION_TABLES
        }
        freq_corr_ppb = parse_freq_corr(self._shell.query("freq_corr"))
        return TinySACalibration(level_offsets_db, corrections, freq_corr_ppb)

    def scan(self, start_hz: float, stop_hz: float, points: int) -> SpectrumScan:
        """Scan now with "scan START STOP POINTS 3" and return the result.

        Frequencies are sent as whole numbers of Hz. "resume" is sent
        afterwards, even if the scan fails, so the screen keeps sweeping. If
        the scan fails, its own error is the one raised; a failed "resume" is
        added to it as a note.

        Raises:
            ValueError: if start_hz <= 0, stop_hz <= start_hz, or points isn't
                between 2 and MAX_POINTS (checked before sending anything), or
                if the reply fails parse_scan's checks.
            TimeoutError: if the scan's prompt doesn't arrive in time.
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
        except BaseException as err:
            self._resume_after(err)
            raise
        self._shell.query("resume")
        return parse_scan(lines, start_hz, stop_hz, points)

    def _resume_after(self, err: BaseException) -> None:
        """Send "resume" after a failed scan without hiding why it failed.

        On Dec 16 a scan that normally takes under half a second had sent all
        but its last three rows when the 30 s timeout ran out, and those rows
        arrived as the reply to "resume", so a SyncError replaced the timeout.
        The firmware prints a scan's rows only after measuring every point
        (cmd_scan in main.c), so the measurement had finished: the reply
        itself stalled. After a timeout, then, wait for the scan's own prompt
        before resuming, and note how late it was. Anything that goes wrong
        here becomes a note on `err`, not a new error.
        """
        try:
            if isinstance(err, TimeoutError):
                started = perf_counter()
                late = self._shell.wait_for_prompt()
                err.add_note(
                    f"The scan finished {perf_counter() - started:.1f} s after the "
                    f"timeout: {len(late.splitlines())} more lines arrived late."
                )
            self._shell.query("resume")
        except (OSError, ValueError) as resume_err:
            err.add_note(f"'resume' wasn't sent or failed: {resume_err}")

    def _set(self, command: str) -> None:
        """Send a settings command that should print nothing.

        Raises:
            ValueError: if it prints anything, such as a usage message.
                "attenuate" and "rbw" printed nothing on Dec 14, "ext_gain 0"
                on Dec 15.
        """
        reply = self._shell.query(command)
        if reply:
            raise ValueError(f"{command!r} printed {reply!r}; expected nothing")
