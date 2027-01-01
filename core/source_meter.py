"""What the bench scripts need from a source-measure unit (SMU)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class SourceReading:
    """One step of a voltage sweep.

    Attributes:
        set_volts: the voltage asked for.
        volts: the voltage the SMU measured at its output.
        amps: the current it measured; positive flows out of its HI terminal.
    """

    set_volts: float
    volts: float
    amps: float


class SourceMeter(ABC):
    """An SMU that sources a voltage and measures voltage and current."""

    @abstractmethod
    def connect(self) -> None:
        """Open the port and check the instrument's identity."""

    @abstractmethod
    def set_current_limit_ma(self, milliamps: float) -> None:
        """Set the hardware current limit."""

    @abstractmethod
    def enable(self) -> None:
        """Switch the output on."""

    @abstractmethod
    def measure_at(self, volts: float) -> SourceReading:
        """Set the output to `volts` and measure."""

    @abstractmethod
    def close(self) -> None:
        """Set the output to 0 V, switch it off and close the port."""

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc_info):
        self.close()
