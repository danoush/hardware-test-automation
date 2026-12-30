"""Driver for a NanoVNA-H over its USB serial shell.

The shell is the "ch> " one the tinySA shares (core/serial_shell.py: echo
check, unknown-command and timeout errors). Protocol facts, verified on our
unit (NanoVNA-H, firmware 1.2.50, Nov 2026):
- Commands end with a carriage return ("\\r"). The shell prompt is "ch> ".
- The shell echoes each command back on its own line before the output.
- Output lines end with "\\r\\n".
- An empty command gets just a fresh prompt; an unknown one gets "bogus?".
- "info" starts with the board, "Board: NanoVNA-H" (captured Dec 14; the
  tinySA's starts "tinySA ULTRA+ ZS406"). The two share a USB vendor and
  product ID and serial number, so Windows can give either one COM3, and
  connect() checks "info" before sending anything else.
- "scan START STOP POINTS 0b111" sweeps immediately and prints one line per
  point: "frequency_hz s11_real s11_imag s21_real s21_imag".
- "version" prints the firmware version, e.g. "1.2.50".
- At most 101 points per sweep ("info" reports "p:101").
- "vbat" prints the battery voltage: four reads on Dec 29, USB connected,
  printed "4157 mV", "4159 mV", "4161 mV" and "4159 mV". Per the NanoVNA-H
  firmware source (hugen79's, adc_v3.c and main.c, read Dec 29; unverified on
  1.2.50), it's measured at most every 5 s, includes a correction from the
  config (set with "vbat_offset", 450 mV by default), and is -1 when there's
  no reading.
- The port is native USB CDC (Windows shows "USB Serial Device"), so the baud
  rate setting is ignored. 115200 is just a conventional value.

Calibration replies, captured Dec 15 with slots 0 and 2 recalled:
- "cal" prints the same status words for both slots, "load isoln Es Er Et
  cal'ed ", so the flags can't tell our calibration from the factory one.
- "frequencies" prints the sweep's points, one whole number of Hz per line.
- "data 2" to "data 6" print the loaded calibration's five error terms (see
  ERROR_TERMS), one "real imaginary" line per point. Load match, port 2's own
  reflection, isn't among them, which is why the NanoVNA can't correct it.
- "edelay s11", "edelay s21" and "s21offset" each print one number,
  "0.000000000". "power" and "threshold" print a usage line, then
  "power: 255" (automatic) and "current: 300000110". "bandwidth" prints
  "bandwidth 3 (1000Hz)".

From the firmware source (DiSlord's NanoVNA-D, main.c, checked Dec 15, 2026):
"edelay" prints picoseconds and "s21offset" prints dB. The source keeps separate
S11 and S21 delays ("edelay" alone prints S11's), and so does 1.2.50: on Dec 15
"edelay s21" printed a value, where a firmware without channels would have set
the delay and printed nothing. Electrical delay only rotates the phase, so it
can't change |S21| in dB; the S21 offset shifts it directly.
"""

import io
import re
from dataclasses import dataclass
from time import perf_counter

import numpy as np
import serial

from core.calibration import fingerprint_of
from core.serial_shell import SerialShell
from core.serial_shell import SyncError as SyncError  # re-exported for callers
from core.vna import VNA, SweepResult

BOARD_PREFIX = "Board: NanoVNA-H"  # the first line of "info"
MAX_POINTS = 101
SCAN_OUTMASK = "0b111"  # bit 0: frequency, bit 1: S11, bit 2: S21
# Per point the NanoVNA measures the reflection and the transmission channel,
# each for about 1 / (IF bandwidth), and settles for a few ms. 3 ms of settling
# fits all three bandwidths we've used: 101 points took about 0.5 s at 1000 Hz,
# 2.33-2.34 s at 100 Hz and 7.02-7.03 s at 30 Hz (Dec 26-27), against 0.51,
# 2.32 and 7.04 s from this.
SETTLING_S_PER_POINT = 0.003
# The IF bandwidth is set as an index N: the NanoVNA averages N + 1 blocks of
# samples per point, so the bandwidth is 4000 / (N + 1) Hz (a 192 kHz ADC, 48
# samples per block), and "bandwidth" shows it rounded down, so several indexes
# show the same number: 129 to 132 all show "30Hz". Checked on 1.2.50 (Dec 27:
# N = 3, 30, 39, 67, 132 and 133 showed 1000, 129, 100, 58, 30 and 29 Hz) and in
# DiSlord's source, which keeps only the index's low 9 bits (N from 0 to 511).
IF_BANDWIDTH_BASE_HZ = 4000
# The bandwidths on the analyzer's own menu, and the index the menu sets for
# each (BANDWIDTH_4000 to BANDWIDTH_30 in DiSlord's nanovna.h). Checked on
# 1.2.50 Dec 28: after choosing 30 Hz on the screen, "bandwidth" printed
# "bandwidth 131 (30Hz)", so the menu's 30 Hz is 30.30 Hz. 1000 and 100 Hz
# each have only one index that shows them.
MENU_IF_BANDWIDTHS = {4000: 0, 2000: 1, 1000: 3, 333: 11, 100: 39, 30: 131}


def parse_scan(text: str, expected_points: int) -> SweepResult:
    """Parse the output of "scan ... 0b111" into a SweepResult.

    Args:
        text: Scan output with the echo line and prompt already removed: one
            line per point, five whitespace-separated numbers each. Blank
            lines and trailing spaces are fine.
        expected_points: How many points the scan asked for.

    Returns:
        A SweepResult with float frequencies and complex S11/S21 arrays.

    Raises:
        ValueError: if any non-blank line isn't exactly five numbers, or the
            number of lines doesn't equal expected_points. Never skip a bad
            line: silently dropping a point corrupts the trace.
    """

    if not text.strip():
        raise ValueError("Scan output is empty.")
    data = np.loadtxt(io.StringIO(text), ndmin=2)
    if data.shape[1] != 5:
        raise ValueError("Each line must contain exactly 5 numbers.")
    if len(data) != expected_points:
        raise ValueError(
            f"expected {expected_points} points, got {len(data)} lines of data"
        )
    frequency_hz = data[:, 0]
    s11 = data[:, 1] + 1j * data[:, 2]
    s21 = data[:, 3] + 1j * data[:, 4]

    return SweepResult(frequency_hz=frequency_hz, s11=s11, s21=s21)


REQUIRED_CAL_FLAGS = frozenset({"load", "isoln", "Es", "Er", "Et", "cal'ed"})


def missing_cal_flags(status: str) -> frozenset[str]:
    """Return the flags in REQUIRED_CAL_FLAGS that `status` lacks.

    `status` is the output of the `cal` shell command, e.g.
    "load isoln Es Er Et cal'ed". An empty set means fully calibrated
    with correction switched on.
    """
    missing_cal_set = REQUIRED_CAL_FLAGS - set(status.split())
    return missing_cal_set


def calibration_advice(status: str) -> str:
    """How to fix a calibration whose `cal` status lacks required flags.

    `status` is the output of the `cal` shell command. Per DiSlord's firmware
    (main.c, cal_collect and cal_done): measuring a standard sets its own flag
    (load, open, short, thru, isoln) and clears the error terms it feeds and the
    correction; DONE works out Es and Er from the open and the short and Et from
    the thru, replacing those three flags with Es, Er and Et, and switches
    correction on; APPLY only switches correction on and off. So "open", "short"
    or "thru" in the status means DONE hasn't run since that standard was
    measured. Until it does, the raw OPEN, SHORT and THRU readings sit in the
    arrays that later hold Es, Er and Et (nanovna.h: CAL_OPEN is ETERM_ES, and so
    on), and APPLY on its own would correct with raw readings as error terms.
    After DONE, a missing Es, Er or Et means its standard was never measured:
    DONE fills in a default and leaves the flag off.

    Returns:
        One sentence of advice, or "" when nothing is missing.
    """
    missing = missing_cal_flags(status)
    if not missing:
        return ""
    if missing & {"load", "isoln"}:
        return (
            "A standard wasn't measured (the load and the isolation are both "
            "needed): calibrate the slot again."
        )
    if set(status.split()) & {"open", "short", "thru"}:
        return (
            "The error terms were never worked out, so the calibration wasn't "
            "finished: after the last standard, press DONE (CAL > CALIBRATE), then "
            "save the slot. APPLY alone would switch correction on with the raw "
            "readings in their place."
        )
    if missing & {"Es", "Er", "Et"}:
        return (
            "DONE ran without one of the standards (Es needs the open and the "
            "short, Et the thru): calibrate the slot again."
        )
    return "Correction is switched off: turn APPLY on (CAL menu), then save the slot again."


# The loaded calibration's error terms, in the order "data 2" to "data 6" print
# them ("data 0" and "data 1" are the last sweep's S11 and S21).
ERROR_TERMS = (
    "directivity",
    "source_match",
    "reflection_tracking",
    "transmission_tracking",
    "isolation",
)
FIRST_ERROR_TERM_ARRAY = 2
AUTO_POWER = 255  # what "power" reports when the output level is automatic


def parse_frequencies(text: str) -> np.ndarray:
    """Parse "frequencies": one whole number of Hz per line, strictly ascending."""
    try:
        frequency_hz = np.array([int(line) for line in text.splitlines()], dtype=float)
    except ValueError as err:
        raise ValueError(
            "'frequencies' printed a line that isn't a whole number of Hz"
        ) from err
    if len(frequency_hz) < 2 or not np.all(np.diff(frequency_hz) > 0):
        raise ValueError(
            "'frequencies' must print at least 2 strictly ascending frequencies"
        )
    return frequency_hz


def parse_error_term(text: str, points: int, command: str) -> np.ndarray:
    """Parse one "data N" reply: `points` lines of "real imaginary".

    Raises:
        ValueError: if the line count isn't `points`, or a line isn't exactly
            two finite numbers. Never skip a line: a missing value would shift
            every later one onto the wrong frequency.
    """
    lines = text.splitlines()
    if len(lines) != points:
        raise ValueError(f"{command!r}: expected {points} lines, got {len(lines)}")
    values = np.empty(points, dtype=complex)
    for index, line in enumerate(lines):
        fields = line.split()
        if len(fields) != 2:
            raise ValueError(
                f"{command!r}, line {index + 1} isn't two numbers: {line!r}"
            )
        try:
            values[index] = complex(float(fields[0]), float(fields[1]))
        except ValueError as err:
            raise ValueError(
                f"{command!r}, line {index + 1} isn't two numbers: {line!r}"
            ) from err
    if not np.all(np.isfinite(values)):
        raise ValueError(f"{command!r} contains NaN or infinite values")
    return values


def _parse_number(text: str, command: str) -> float:
    """Parse a reply that's one number, like "edelay"'s "0.000000000"."""
    try:
        return float(text)
    except ValueError as err:
        raise ValueError(f"{command!r} printed {text!r}, not a number") from err


def _whole_number_after(text: str, prefix: str, command: str) -> int:
    """Return the whole number after `prefix` on the one line that starts with it.

    "power" and "threshold" print a usage line first, then the current value,
    e.g. "power: 255" or "current: 300000110".
    """
    values = [
        line[len(prefix) :] for line in text.splitlines() if line.startswith(prefix)
    ]
    if len(values) != 1:
        raise ValueError(
            f"{command!r} printed {text!r}; expected one line starting {prefix!r}"
        )
    try:
        return int(values[0])
    except ValueError as err:
        raise ValueError(
            f"{command!r} printed {text!r}; {values[0]!r} isn't a whole number"
        ) from err


def _parse_bandwidth(text: str) -> tuple[int, int]:
    """Return (index, Hz) from "bandwidth"'s reply, e.g. "bandwidth 3 (1000Hz)"."""
    match = re.fullmatch(r"bandwidth (\d+) \((\d+)Hz\)", text)
    if match is None:
        raise ValueError(f"'bandwidth' printed {text!r}; expected 'bandwidth N (NHz)'")
    return int(match.group(1)), int(match.group(2))


def parse_battery_mv(text: str) -> int:
    """Return the millivolts in "vbat"'s reply: 4159 for "4159 mV".

    Raises:
        ValueError: for any other reply, "-1 mV" included: the firmware prints
            -1 when it has no reading, and that isn't a voltage.
    """
    if text == "-1 mV":
        raise ValueError(
            "'vbat' printed '-1 mV': the NanoVNA couldn't measure the battery"
        )
    match = re.fullmatch(r"(\d+) mV", text)
    if match is None:
        raise ValueError(f"'vbat' printed {text!r}; expected 'N mV'")
    return int(match.group(1))


def bandwidth_index(if_bandwidth_hz: int) -> int:
    """The "bandwidth" index the analyzer's menu sets for this bandwidth.

    The menu's index, so a run set from Python matches one set on the screen:
    "30 Hz" could be any of four indexes, and the menu's is 131.

    Raises:
        ValueError: for a bandwidth the menu doesn't offer, listing the ones it
            does.
    """
    if if_bandwidth_hz not in MENU_IF_BANDWIDTHS:
        offered = [str(hz) for hz in MENU_IF_BANDWIDTHS]
        raise ValueError(
            f"The NanoVNA's menu doesn't offer {if_bandwidth_hz} Hz; it offers "
            f"{', '.join(offered[:-1])} and {offered[-1]} Hz."
        )
    return MENU_IF_BANDWIDTHS[if_bandwidth_hz]


# frozen=True and eq=False for the same reasons as SweepResult in core/vna.py.
@dataclass(frozen=True, eq=False)
class NanoVNACalibration:
    """The loaded calibration, and the settings that shape every sweep.

    Attributes:
        status: the "cal" status words, e.g. "load isoln Es Er Et cal'ed".
        frequency_hz: the sweep's points ("frequencies"). Right after "recall"
            they're the ones saved with the slot, where it was calibrated.
        terms: {name in ERROR_TERMS: complex array, one value per frequency}.
        edelay_s11_ps: S11's electrical delay ("edelay s11"), in picoseconds.
        edelay_s21_ps: S21's electrical delay ("edelay s21"), in picoseconds.
        s21offset_db: an offset added to S21 ("s21offset"), in dB.
        power: output drive level, 0 to 3, or AUTO_POWER ("power").
        if_bandwidth_hz: IF bandwidth ("bandwidth"): narrower is quieter but slower.
            The analyzer shows it rounded down: the menu's 30 is 30.30 Hz.
        harmonic_threshold_hz: above this frequency the NanoVNA measures on its
            source's harmonics ("threshold").
        if_bandwidth_index: the index the bandwidth is set by, which pins it
            exactly (several indexes can show the same rounded-down hertz).
    """

    status: str
    frequency_hz: np.ndarray
    terms: dict[str, np.ndarray]
    edelay_s11_ps: float
    edelay_s21_ps: float
    s21offset_db: float
    power: int
    if_bandwidth_hz: int
    harmonic_threshold_hz: int
    if_bandwidth_index: int | None = None

    def __post_init__(self) -> None:
        if set(self.terms) != set(ERROR_TERMS):
            raise ValueError(f"terms must hold exactly {ERROR_TERMS}")
        for name in ERROR_TERMS:
            if len(self.terms[name]) != len(self.frequency_hz):
                raise ValueError(
                    f"{name} has {len(self.terms[name])} points but there are "
                    f"{len(self.frequency_hz)} frequencies"
                )

    @property
    def fingerprint(self) -> str:
        """12 hex digits that identify these error terms at these frequencies."""
        parts = [self.frequency_hz]
        for name in ERROR_TERMS:
            parts += [name, self.terms[name].real, self.terms[name].imag]
        return fingerprint_of(*parts)

    def setting_problems(self) -> list[str]:
        """Settings that would shift the sweep data without any warning.

        Returns:
            One sentence per problem; an empty list means none.
        """
        problems = []
        delays_ps = (("S11", self.edelay_s11_ps), ("S21", self.edelay_s21_ps))
        for channel, delay_ps in delays_ps:
            if delay_ps != 0:
                problems.append(
                    f"the {channel} electrical delay is {delay_ps:g} ps, not 0"
                )
        if self.s21offset_db != 0:
            problems.append(f"the S21 offset is {self.s21offset_db:g} dB, not 0")
        return problems

    def metadata(self) -> dict[str, str]:
        """Short facts to save with every sweep."""
        return {
            "cal_fingerprint": self.fingerprint,
            "edelay_s11_ps": f"{self.edelay_s11_ps:g}",
            "edelay_s21_ps": f"{self.edelay_s21_ps:g}",
            "s21offset_db": f"{self.s21offset_db:g}",
            "power": "auto" if self.power == AUTO_POWER else str(self.power),
            "if_bandwidth_hz": str(self.if_bandwidth_hz),
            **(
                {}
                if self.if_bandwidth_index is None
                else {"if_bandwidth_index": str(self.if_bandwidth_index)}
            ),
            "harmonic_threshold_hz": str(self.harmonic_threshold_hz),
        }

    def to_text(self, extra: dict[str, str]) -> str:
        """The calibration as CSV text laid out like a sweep file: "# key: value"
        lines (`extra` first), a line naming the columns, then one row per point
        with each term's real and imaginary parts at full precision."""
        columns = ["frequency_hz"]
        data = [self.frequency_hz]
        for name in ERROR_TERMS:
            columns += [f"{name}_re", f"{name}_im"]
            data += [self.terms[name].real, self.terms[name].imag]
        buffer = io.StringIO()
        for key, value in {**extra, "status": self.status, **self.metadata()}.items():
            buffer.write(f"# {key}: {value}\n")
        np.savetxt(
            buffer,
            np.column_stack(data),
            delimiter=",",
            header=",".join(columns),
            fmt="%.17g",
        )
        return buffer.getvalue()


def sweep_timeout_s(points: int, if_bandwidth_hz: float) -> float:
    """How long to wait for a sweep: twice its expected time, plus 10 s.

    A sweep at a narrow IF bandwidth takes longer than the usual command
    timeout allows, while every other command should still fail fast on a
    dead link. For 101 points: 11 s at 1000 Hz, 14.6 s at 100 Hz, 24.1 s at
    30 Hz, 51 s at 10 Hz.

    Raises:
        ValueError: if points is below 1 or the bandwidth isn't positive.
    """
    if points < 1 or if_bandwidth_hz <= 0:
        raise ValueError(
            f"Need at least 1 point and a positive IF bandwidth, got {points} "
            f"points at {if_bandwidth_hz} Hz"
        )
    expected_s = points * (2 / if_bandwidth_hz + SETTLING_S_PER_POINT)
    return 10.0 + 2 * expected_s


class NanoVNA(VNA):
    """A NanoVNA-H connected over USB serial."""

    def __init__(
        self, port: str, timeout_s: float = 10.0, serial_factory=serial.Serial
    ):
        """
        Args:
            port: Serial port name, e.g. "COM3".
            timeout_s: Longest wait, in seconds, for one command's reply. A
                sweep can be given longer: see measure().
            serial_factory: The function that opens the port. Normal code
                leaves the default; tests pass in a fake.
        """
        self.port = port
        self.timeout_s = timeout_s
        self._shell = SerialShell(port, timeout_s, serial_factory)
        self.board = None  # the first line of "info", set by connect()

    def connect(self) -> None:
        """Open the port and refuse anything that isn't a NanoVNA-H.

        Sends an empty command (the shell must answer with its prompt), then
        "info", which must start with "Board: NanoVNA-H". Nothing else is sent
        before that check, so a tinySA on this port only ever sees "info".

        Raises:
            ConnectionError: if the port can't be opened, no prompt comes back,
                or "info" names another device.
            TimeoutError: if the reply to "info" never finishes.
            Either way the port is closed again before raising, so it isn't
            left locked.
        """
        self._shell.open()
        try:
            info = self._shell.query("info")
        except Exception:
            self._shell.close()
            raise
        if not info or not info[0].startswith(BOARD_PREFIX):
            self._shell.close()
            first_line = info[0] if info else "nothing"
            raise ConnectionError(
                f"{self.port} isn't a NanoVNA-H: 'info' starts with {first_line!r}"
            )
        self.board = info[0]

    def close(self) -> None:
        """Close the port if it's open, and forget it.

        Safe to call twice, or without ever calling connect(). Prints nothing:
        the port search closes every port it tries, so the scripts say when
        their own run's port is closed.
        """
        self._shell.close()

    def identify(self) -> str:
        """Return the firmware version reported by the "version" command."""
        return self._query("version")

    def calibration(self) -> NanoVNACalibration:
        """Read the loaded calibration and the settings that shape every sweep.

        Sends "cal", "frequencies", "data 2" to "data 6", "edelay s11",
        "edelay s21", "s21offset", "power", "bandwidth" and "threshold". None of
        them changes anything.

        Raises:
            ValueError: if a reply doesn't have the format captured from our
                unit on Dec 15. Nothing is guessed or skipped.
            ConnectionError: if called before connect().
        """
        status = self._query("cal")
        frequency_hz = parse_frequencies(self._query("frequencies"))
        terms = {}
        for offset, name in enumerate(ERROR_TERMS):
            command = f"data {FIRST_ERROR_TERM_ARRAY + offset}"
            terms[name] = parse_error_term(
                self._query(command), len(frequency_hz), command
            )
        # Read in this order: the tests pin it (each command only reads).
        edelay_s11_ps = _parse_number(self._query("edelay s11"), "edelay s11")
        edelay_s21_ps = _parse_number(self._query("edelay s21"), "edelay s21")
        s21offset_db = _parse_number(self._query("s21offset"), "s21offset")
        power = _whole_number_after(self._query("power"), "power: ", "power")
        bandwidth_now, if_bandwidth_hz = _parse_bandwidth(self._query("bandwidth"))
        harmonic_threshold_hz = _whole_number_after(
            self._query("threshold"), "current: ", "threshold"
        )
        return NanoVNACalibration(
            status=status,
            frequency_hz=frequency_hz,
            terms=terms,
            edelay_s11_ps=edelay_s11_ps,
            edelay_s21_ps=edelay_s21_ps,
            s21offset_db=s21offset_db,
            power=power,
            if_bandwidth_hz=if_bandwidth_hz,
            harmonic_threshold_hz=harmonic_threshold_hz,
            if_bandwidth_index=bandwidth_now,
        )

    def set_if_bandwidth(self, if_bandwidth_hz: int) -> None:
        """Set the IF bandwidth ("bandwidth N") and check the reply shows it.

        It's an analyzer-wide setting: it stays set after the run, and "recall"
        doesn't change it.

        Raises:
            ValueError: for a bandwidth the menu doesn't offer (nothing is sent).
            RuntimeError: if the reply doesn't show the index and bandwidth asked
                for, e.g. on firmware that sets it another way.
        """
        index = bandwidth_index(if_bandwidth_hz)
        reply = self._query(f"bandwidth {index}")
        if _parse_bandwidth(reply) != (index, if_bandwidth_hz):
            raise RuntimeError(
                f"'bandwidth {index}' printed {reply!r}; expected "
                f"'bandwidth {index} ({if_bandwidth_hz}Hz)'"
            )

    def battery_mv(self) -> int:
        """Return the battery voltage in millivolts ("vbat", which only reads).

        Raises:
            ValueError: if the reply isn't "N mV" (see parse_battery_mv()).
            UnknownCommandError: on firmware without "vbat" (a ValueError too).
            ConnectionError: if called before connect().
        """
        return parse_battery_mv(self._query("vbat"))

    def measure(
        self,
        start_hz: float,
        stop_hz: float,
        points: int,
        timeout_s: float | None = None,
    ) -> SweepResult:
        """Sweep now with the "scan" command and return the parsed result.

        The command must use plain integers, e.g. "scan 50000 900000000 11 0b111",
        even when the caller passes floats like 50e3.

        Args:
            timeout_s: How long to wait for the sweep, if longer than the usual
                timeout: sweep_timeout_s() of the IF bandwidth "bandwidth"
                reports. Other commands keep the usual timeout.

        Raises:
            ValueError: if start_hz <= 0, stop_hz <= start_hz, or points isn't
                between 2 and MAX_POINTS. Check before sending anything.
            ConnectionError: if called before connect().
        """
        start_hz = int(start_hz)
        stop_hz = int(stop_hz)
        if start_hz <= 0:
            raise ValueError("Starting frequency must be greater than 0 Hz.")
        if stop_hz <= start_hz:
            raise ValueError("Stop frequency must be greater than start frequency.")
        if points < 2 or points > MAX_POINTS:
            raise ValueError(
                f"Number of points must be between 2 and {MAX_POINTS}, got {points}"
            )

        try:
            response_text = self._query(
                f"scan {start_hz} {stop_hz} {points} {SCAN_OUTMASK}", timeout_s
            )
        except TimeoutError as err:
            self._wait_out_late_sweep(err)
            raise
        # The reply is the echoed command, then one line per point, then the prompt.
        # Remove the echo and prompt, then parse the remaining lines.
        return parse_scan(response_text, expected_points=points)

    def _wait_out_late_sweep(self, err: TimeoutError) -> None:
        """After a sweep times out, wait for its own prompt before going on.

        The firmware prints a scan's rows only after measuring every point, so a
        slow sweep's rows can still be coming, and they'd arrive as the reply to
        the next command (the bench script's "resume"), turning the timeout into
        a confusing sync error: the tinySA's Dec 16 stall. Waiting for the
        prompt keeps the shell in step. Anything that goes wrong here becomes a
        note on `err`, not a new error.
        """
        try:
            started = perf_counter()
            late = self._shell.wait_for_prompt()
            err.add_note(
                f"The sweep finished {perf_counter() - started:.1f} s after the "
                f"timeout: {len(late.splitlines())} more lines arrived late."
            )
        except (OSError, ValueError) as wait_err:
            err.add_note(f"It hadn't finished after another wait either: {wait_err}")

    def _query(self, command: str, timeout_s: float | None = None) -> str:
        """Send one shell command and return its output, waiting up to
        `timeout_s` for it if given, else the usual timeout.

        Returns:
            The lines between the echoed command and the prompt, joined with
            "\\n" (no echo line, no prompt, no trailing newline). For
            "version" that's "1.2.50".

        Raises:
            ConnectionError: if not connected, or the serial link fails.
            SyncError: if the reply doesn't start with the echoed command, or
                holds bytes that aren't text (a garbled reply is never read).
            UnknownCommandError: if the NanoVNA answers "<command>?".
            TimeoutError: if the prompt doesn't arrive before the timeout.
        """
        return "\n".join(self._shell.query(command, timeout_s)).strip()
