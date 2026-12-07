"""The measurement contract that every multimeter driver implements.

Like core/vna.py for analyzers: analysis code (such as the DC check of the
attenuator pads) depends on this interface, never on one meter's commands.
"""

from abc import ABC, abstractmethod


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
