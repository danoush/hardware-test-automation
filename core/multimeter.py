"""The measurement contract that every multimeter driver implements.

Like core/vna.py for analyzers: analysis code (such as the DC check of the
attenuator pads) depends on this interface, never on one meter's commands.
"""

import time
from abc import ABC, abstractmethod
from collections.abc import Callable


class Multimeter(ABC):
    """Interface for bench multimeters.

    Use a driver as a context manager so the connection is always released,
    even when a reading raises an exception:

        with OwonXDM1041("ASRL4::INSTR") as dmm:
            ohms = dmm.read_resistance_ohm()
    """

    @abstractmethod
    def connect(self) -> None:
        """Open the connection; raise ConnectionError if the meter doesn't answer."""

    @abstractmethod
    def close(self) -> None:
        """Release the connection. Safe to call twice, or without connecting first."""

    @abstractmethod
    def identify(self) -> str:
        """Return the meter's identification string."""

    @abstractmethod
    def read_resistance_ohm(self) -> float:
        """Take one resistance reading now and return it in ohms.

        Raise instead of returning anything that isn't a real measurement:
        an overload, an unreadable reply, or a meter set to another function.
        """

    def __enter__(self) -> "Multimeter":
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        # Returning None (falsy) lets any exception from the with-block propagate.
        self.close()


def steady_resistance_ohm(
    meter: Multimeter,
    readings: int = 3,
    max_spread_ohm: float = 0.05,
    interval_s: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
) -> list[float]:
    """Take several resistance readings and require them to agree.

    One reading can pass every check and still be wrong: right after a
    function change the OWON answered 0.0129 ohms with its leads open before
    settling on overload (Dec 7), and a loose clip jumps. So the readings are
    spaced `interval_s` apart, giving the meter time to update, and must all
    lie within `max_spread_ohm` of each other.

    Args:
        meter: A connected multimeter, set to resistance.
        readings: How many readings to take, at least 2.
        max_spread_ohm: The largest allowed difference between the highest
            and lowest reading.
        interval_s: The wait between readings, in seconds.
        sleep: Waits; tests pass in a stand-in.

    Returns:
        The readings in ohms, in the order taken.

    Raises:
        ValueError: if the readings spread more than max_spread_ohm (the
            message lists them), or a reading is refused by the meter driver.
    """
    if readings < 2:
        raise ValueError(f"Take at least 2 readings to compare, not {readings}")
    values = []
    for index in range(readings):
        if index:
            sleep(interval_s)
        values.append(meter.read_resistance_ohm())
    spread = max(values) - min(values)
    if spread > max_spread_ohm:
        shown = ", ".join(f"{value:.3f}" for value in values)
        raise ValueError(
            f"The resistance readings disagree: {shown} ohms (spread "
            f"{spread:.3f}, allowed {max_spread_ohm:g}). Check the connections "
            "and try again."
        )
    return values
