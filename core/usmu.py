"""Driver for the Undalogic µSMU over its USB serial port.

Protocol, from the published firmware (github.com/joeltroughton/uSMU, "For HW
version 10", commit 3fdb824) and checked against the Dec 31 capture on our
unit (COM9, project doc microSMU_terminal.txt):

- USB VID:PID 0483:5740, the same as the NanoVNA and tinySA, but with its own
  USB serial number (207134734E46 on ours), so Windows should keep it on one
  COM number in any socket (unchecked).
- Commands end in "\\n". Each USB packet is one command, and a packet that
  arrives before the last one is handled overwrites it, so the driver waits
  GAP_S after every command (Undalogic's own library waits 50 ms).
- Replies are fixed-size buffers padded with NUL bytes: `*IDN?` answers
  "uSMU version 1.0 ID:1857522565\\n" in 64 bytes; `CH1:MEA:VOL <V>` sets the
  voltage, waits 1 ms and answers "<volts>,<amps>\\n" in 32 bytes;
  `CH1:CUR <mA>`, `CH1:ENA`, `CH1:VOL <V>` and `CH1:DIS` answer nothing.
- No command reports whether the output is on. So connect() switches it off
  (0 V, then `CH1:DIS`) right after the identity check, in case a session died
  with it on, and enable() sets 0 V before `CH1:ENA`.

Measured on Dec 31 with the clips shorted and `CH1:CUR 1`: the current clamped
at 1.371 mA going positive and at -1.26 to -1.29 mA going negative, not 1 mA.
So the hardware limit is a backstop, not a setpoint to trust: every reading is
checked against the driver's own cap, and over it the output goes to 0 V and
off before the error is raised. The firmware's own 40 mA clamp does nothing (a
shadowed variable in set_current_limit), so the driver refuses limits above
its cap. With the clips apart, the output read -9 mV at 0 V set, 0.493 V at
0.5 V and 0.991 V at 1.0 V, with the current within 34 nA of zero.

Never sent: WRITE and CAL:... (write calibration to EEPROM), DAC and ILIM (raw
DAC levels), *RST (reboots), and CH1:VOL or CH1:CUR without a number (the
firmware hands NULL to atof). The driver has no way to send any of them.
"""

import math
import time
from collections.abc import Callable

import serial

from core.source_meter import SourceMeter, SourceReading

IDENTITY = "uSMU version "
IDN_BYTES = 64
MEASURE_BYTES = 32
GAP_S = 0.05
HARDWARE_MAX_MA = 50.0  # the µSMU's current limit range is ±50 mA
HARDWARE_MAX_VOLTS = 5.0  # its output range is ±5 V


class OverCurrentError(RuntimeError):
    """A reading was over the driver's current cap; the output is already off."""


class USMU(SourceMeter):
    """A µSMU on one serial port, with the caps this driver enforces.

    Args:
        port: e.g. "COM9".
        max_current_ma: the largest current limit the driver will set, and the
            largest current it accepts in a reading (above it: output off,
            then OverCurrentError).
        min_volts, max_volts: the voltages it will set. The default minimum, 0,
            refuses negative voltage: a diode's reverse limit is about 2 V.
        timeout_s: how long to wait for a reply.
        serial_factory, sleep: for tests.
    """

    def __init__(
        self,
        port: str,
        max_current_ma: float,
        min_volts: float = 0.0,
        max_volts: float = 2.5,
        timeout_s: float = 2.0,
        serial_factory: Callable = serial.Serial,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not 0 < max_current_ma <= HARDWARE_MAX_MA:
            raise ValueError(
                f"max_current_ma must be above 0 and at most {HARDWARE_MAX_MA:g}, "
                f"not {max_current_ma}"
            )
        if not -HARDWARE_MAX_VOLTS <= min_volts < max_volts <= HARDWARE_MAX_VOLTS:
            raise ValueError(
                f"Need -{HARDWARE_MAX_VOLTS:g} <= min_volts < max_volts <= "
                f"{HARDWARE_MAX_VOLTS:g}, not {min_volts} and {max_volts}"
            )
        self.port = port
        self.max_current_ma = max_current_ma
        self.min_volts = min_volts
        self.max_volts = max_volts
        self.timeout_s = timeout_s
        self._serial_factory = serial_factory
        self._sleep = sleep
        self._serial = None
        self.identity: str | None = None
        self.enabled = False

    @property
    def is_open(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def connect(self) -> None:
        """Open the port and check that `*IDN?` names a µSMU.

        Raises:
            ConnectionError: if the port can't be opened or the reply isn't a
                µSMU's (the port is closed again).
            TimeoutError: if fewer than 64 bytes come back.
        """
        try:
            self._serial = self._serial_factory(
                self.port, 115200, timeout=self.timeout_s
            )
        except serial.SerialException as err:
            raise ConnectionError(f"Can't open {self.port}: {err}") from err
        try:
            reply = self._query("*IDN?", IDN_BYTES)
            if not reply.startswith(IDENTITY):
                raise ConnectionError(
                    f"{self.port} isn't a µSMU: *IDN? answered {reply!r}"
                )
        except BaseException:
            self._serial.close()
            raise
        self.identity = reply
        # The µSMU can't report whether its output is on, and a session that
        # died with it on (a killed script, a pulled cable) leaves it on at
        # its last voltage. So every session starts by switching it off.
        self._output_off()

    def set_current_limit_ma(self, milliamps: float) -> None:
        """Set the hardware current limit (it clamped 37% high at 1 mA).

        Raises:
            ValueError: if it isn't above 0 and at most the driver's cap.
        """
        if not 0 < milliamps <= self.max_current_ma:
            raise ValueError(
                f"Current limit must be above 0 and at most the {self.max_current_ma:g} "
                f"mA cap, not {milliamps}"
            )
        self._send(f"CH1:CUR {milliamps:g}")

    def enable(self) -> None:
        """Switch the output on at 0 V: the voltage is set to 0 first, so the
        output never comes on at a voltage left from before."""
        self._send("CH1:VOL 0")
        self._send("CH1:ENA")
        self.enabled = True

    def measure_at(self, volts: float) -> SourceReading:
        """Set the output to `volts` and read back voltage and current.

        Raises:
            RuntimeError: if the output isn't on.
            ValueError: if `volts` is outside min_volts to max_volts (nothing
                is sent).
            OverCurrentError: if the current read is over the cap; the output
                has been set to 0 V and switched off first.
        """
        if not self.enabled:
            raise RuntimeError("The output is off: call enable() first")
        if not self.min_volts <= volts <= self.max_volts:
            raise ValueError(
                f"{volts} V is outside the {self.min_volts:g} to {self.max_volts:g} V "
                "this driver will set"
            )
        reply = self._query(f"CH1:MEA:VOL {volts:.3f}", MEASURE_BYTES)
        reading = SourceReading(volts, *_parse_measurement(reply))
        if abs(reading.amps) * 1000 > self.max_current_ma:
            self._output_off()
            raise OverCurrentError(
                f"{reading.amps * 1000:.3f} mA at {volts:g} V is over the "
                f"{self.max_current_ma:g} mA cap; the output is now at 0 V and off"
            )
        return reading

    def close(self) -> None:
        """Set the output to 0 V, switch it off and close the port."""
        if not self.is_open:
            return
        try:
            self._output_off()
        finally:
            self._serial.close()

    def _output_off(self) -> None:
        self._send("CH1:VOL 0")
        self._send("CH1:DIS")
        self.enabled = False

    def _send(self, command: str) -> None:
        """Send a command that answers nothing, then wait GAP_S."""
        if not self.is_open:
            raise ConnectionError(f"{self.port} isn't open")
        self._serial.write(f"{command}\n".encode("ascii"))
        self._sleep(GAP_S)

    def _query(self, command: str, size: int) -> str:
        """Send a command and read its fixed-size, NUL-padded reply.

        Raises:
            TimeoutError: if fewer than `size` bytes arrive.
            ConnectionError: if the reply has no newline, anything but NULs
                after it, or non-text bytes.
        """
        if not self.is_open:
            raise ConnectionError(f"{self.port} isn't open")
        self._serial.reset_input_buffer()
        self._serial.write(f"{command}\n".encode("ascii"))
        raw = self._serial.read(size)
        self._sleep(GAP_S)
        if len(raw) < size:
            raise TimeoutError(
                f"{len(raw)} of {size} bytes arrived within {self.timeout_s} s "
                f"after {command!r} on {self.port}: {raw!r}"
            )
        text, newline, padding = raw.partition(b"\n")
        if not newline or padding.strip(b"\x00"):
            raise ConnectionError(f"Garbled reply to {command!r}: {raw!r}")
        try:
            return text.decode("ascii")
        except UnicodeDecodeError as err:
            raise ConnectionError(
                f"Non-text bytes in the reply to {command!r}"
            ) from err


def _parse_measurement(reply: str) -> tuple[float, float]:
    """Read "<volts>,<amps>", e.g. "0.493,-3.374633e-08".

    Raises:
        ConnectionError: if it isn't two finite numbers.
    """
    parts = reply.split(",")
    try:
        volts, amps = (float(part) for part in parts)
    except ValueError:
        raise ConnectionError(f"Can't read a measurement from {reply!r}") from None
    if not (math.isfinite(volts) and math.isfinite(amps)):
        raise ConnectionError(f"Can't read a measurement from {reply!r}")
    return volts, amps
