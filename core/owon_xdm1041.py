"""Driver for an OWON XDM1041 bench multimeter over USB, using PyVISA.

Protocol facts, verified on our unit (XDM1041, firmware V4.5.0, Dec 5, 2026),
except where marked:
- The USB port is a CH340 USB-to-serial chip. Windows shows
  "USB-SERIAL CH340 (COM4)", and PyVISA lists it as "ASRL4::INSTR".
- 115200 baud. Commands end with "\\n". Replies end with "\\r\\n", so after
  PyVISA stops reading at the "\\n" a "\\r" is left over; _query strips it.
- "*IDN?" answers "OWON,XDM1041,26362371,V4.5.0,3".
- "FUNC?" answers with the main display's function in double quotes. Checked
  on every function (Dec 6): "VOLT", "VOLT AC", "CURR", "CURR AC", "RES",
  "CAP", "FREQ", "TEMP". OWON's programming manual says "VOLT DC" and
  "CURR DC" for the DC functions; this firmware doesn't.
- "MEAS?" answers the main display's value in scientific notation, e.g.
  "1.548426E+00" (ohms, on the resistance function). With the leads open on
  resistance it answers "1E+9": the meter's overload value, not 1 GOhm.
- With the dual display on, "MEAS?" answers two values separated by a comma
  (per the manual; unverified).
- On our unit (Dec 7): "SYST:ERR?" gets no reply within 3 s, and "MEAS:RES?"
  on the DC-volts function answered the volts reading instead of switching
  to resistance. So read_resistance_ohm checks "FUNC?" rather than trusting
  a function-specific query. (Reportedly, on the sibling XDM1241 such
  queries time out and write commands answer "OK" or "nOK".) This driver
  sends only the three queries above.
- Right after a function change, readings can be unsettled: on resistance
  with the leads open, one reading was 1.289579E-02 before 1E+9.
"""

import re

import pyvisa
from pyvisa.constants import StatusCode

from core.multimeter import Multimeter

BAUD_RATE = 115200
EXPECTED_ID = "OWON,XDM1041,"  # how every *IDN? reply from this model starts
OVERLOAD = 1e9  # MEAS? reports overload as 1E+9; real readings stay far below it
RESISTANCE_FUNCTION = "RES"  # what FUNC? answers on resistance (checked Dec 6)


def visa_resource(port: str) -> str:
    """The PyVISA name for a serial port: "COM4" becomes "ASRL4::INSTR" (what
    PyVISA calls our OWON's COM4); a name with "::" is kept as given.

    Raises:
        ValueError: for anything else.
    """
    match = re.fullmatch(r"COM(\d+)", port, flags=re.IGNORECASE)
    if match:
        return f"ASRL{match[1]}::INSTR"
    if "::" in port:
        return port
    raise ValueError(f"{port!r} isn't a port: give it as COM4 or ASRL4::INSTR")


def open_with_pyvisa(resource_name: str, **settings):
    """Open a resource with PyVISA's pure-Python backend, pyvisa-py ("@py").

    The keyword settings (baud_rate, read_termination, ...) become attributes
    of the opened resource.
    """
    return pyvisa.ResourceManager("@py").open_resource(resource_name, **settings)


class OwonXDM1041(Multimeter):
    """An OWON XDM1041 connected over USB."""

    def __init__(
        self,
        resource_name: str,
        timeout_ms: int = 3000,
        open_resource=open_with_pyvisa,
    ):
        """
        Args:
            resource_name: PyVISA's name for the port the meter is plugged
                into, e.g. "ASRL4::INSTR". connect() checks that the
                instrument answering there is an XDM1041.
            timeout_ms: Longest wait, in milliseconds, for one reply.
            open_resource: The function that opens the port. Normal code
                leaves the default; tests pass in a fake.


        """
        self.resource_name = resource_name
        self.timeout_ms = timeout_ms
        self._open_resource = open_resource
        self._resource = None  # the open port, set by connect()

    def connect(self) -> None:
        """Open the port and confirm that an XDM1041 is on the other end.

        Raises:
            ConnectionError: if the port can't be opened, nothing answers
                "*IDN?", or something other than an XDM1041 answers. The port
                is closed again before raising, so it isn't left locked.
        """
        try:
            self._resource = self._open_resource(
                self.resource_name,
                baud_rate=BAUD_RATE,
                read_termination="\n",
                write_termination="\n",
                timeout=self.timeout_ms,
            )
        except (pyvisa.errors.Error, OSError) as err:
            raise ConnectionError(
                f"Failed to open {self.resource_name}: {err}"
            ) from err

        try:
            reply = self.identify()
        except (TimeoutError, ConnectionError) as err:
            self.close()
            raise ConnectionError(
                f"No meter answered on {self.resource_name}: {err}"
            ) from err

        if not reply.startswith(EXPECTED_ID):
            self.close()
            raise ConnectionError(
                f"{self.resource_name} is not an OWON XDM1041: *IDN? answered {reply!r}"
            )

    def close(self) -> None:
        """Close the port if it's open, and forget it.

        Safe to call twice, or without ever calling connect().
        """
        if self._resource is not None:
            self._resource.close()
        self._resource = None

    def identify(self) -> str:
        """Return the "*IDN?" reply: maker, model, serial number, firmware."""
        return self._query("*IDN?")

    def function(self) -> str:
        """Return the main display's function without its quotes, e.g. "VOLT"."""
        return self._query("FUNC?").strip('"')

    def read(self) -> float:
        """Take one reading of whatever the main display measures.

        Raises:
            ValueError: if the reply is two readings (dual display on), isn't
                a number, or is the overload value.
        """
        reply = self._query("MEAS?")
        if "," in reply:
            raise ValueError(
                f"MEAS? answered two readings ({reply!r}): turn off the dual display."
            )
        try:
            value = float(reply)
        except ValueError as err:
            raise ValueError(f"Unreadable reply to MEAS?: {reply!r}") from err
        if abs(value) >= OVERLOAD:
            raise ValueError(
                f"The meter reads overload ({reply}): the input is open or above the range."
            )
        return value

    def read_resistance_ohm(self) -> float:
        """Check the meter is on resistance, then take one reading in ohms.

        Raises:
            ValueError: if the meter is on another function, or read() refuses
                the reading. The function is checked before anything is read.
        """
        function = self.function()
        if function != RESISTANCE_FUNCTION:
            raise ValueError(
                f"The meter is set to {function!r}, not resistance "
                f"({RESISTANCE_FUNCTION!r}): switch it to resistance first."
            )
        return self.read()

    def _query(self, command: str) -> str:
        """Send one query and return its reply without the trailing whitespace.

        Raises:
            ConnectionError: if not connected, or the port fails.
            TimeoutError: if no reply arrives within timeout_ms.
        """
        if self._resource is None:
            raise ConnectionError(
                f"Not connected to the meter on {self.resource_name}."
            )
        try:
            # query() is a write followed by a read, in one call.
            reply = self._resource.query(command)
        except pyvisa.errors.VisaIOError as err:
            if err.error_code == StatusCode.error_timeout:
                raise TimeoutError(
                    f"No reply to {command!r} within {self.timeout_ms} ms."
                ) from err
            raise ConnectionError(f"Communication error on {command!r}: {err}") from err
        return reply.strip()
