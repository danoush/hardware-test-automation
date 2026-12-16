"""The measurement contract that every spectrum analyzer driver implements.

Like core/vna.py for network analyzers. A spectrum analyzer reports power in
dBm at each frequency, so dBm is its raw data. Peaks, dBc and verdicts happen
in analysis code (analytics/harmonics.py), never inside a driver.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from core.calibration import Calibration


# frozen=True and eq=False for the same reasons as SweepResult in core/vna.py.
@dataclass(frozen=True, eq=False)
class SpectrumScan:
    """One scan: the power at each frequency point.

    Attributes:
        frequency_hz: Scan frequencies in Hz, shape (N,), at least two points,
            strictly ascending.
        level_dbm: Power at each frequency in dBm, shape (N,).
    """

    frequency_hz: np.ndarray
    level_dbm: np.ndarray

    def __post_init__(self) -> None:
        point_count = len(self.frequency_hz)
        if len(self.level_dbm) != point_count:
            raise ValueError(
                f"Length mismatch: {point_count} frequencies, "
                f"{len(self.level_dbm)} levels"
            )
        if point_count < 2:
            raise ValueError("A scan must contain at least two points.")
        if not (
            np.all(np.isfinite(self.frequency_hz))
            and np.all(np.isfinite(self.level_dbm))
        ):
            raise ValueError("A scan can't contain NaN or infinite values.")
        if not np.all(np.diff(self.frequency_hz) > 0):
            raise ValueError("Scan frequencies must be in strictly ascending order.")


class SpectrumAnalyzer(ABC):
    """Interface for spectrum analyzers.

    Use a driver as a context manager so the connection is always released,
    even when a scan raises an exception:

        with TinySA("COM3") as analyzer:
            scan = analyzer.scan(199e6, 201e6, 201)
    """

    @abstractmethod
    def connect(self) -> None:
        """Open the connection; raise ConnectionError if the instrument doesn't
        answer or isn't the expected model."""

    @abstractmethod
    def close(self) -> None:
        """Release the connection. Safe to call twice, or without connecting first."""

    @abstractmethod
    def identify(self) -> str:
        """Return an identification string: model and firmware."""

    @abstractmethod
    def set_attenuation(self, db: int) -> None:
        """Set the input attenuation in dB."""

    @abstractmethod
    def set_rbw(self, khz: int) -> None:
        """Set the resolution bandwidth in kHz."""

    @abstractmethod
    def set_external_gain(self, db: float) -> None:
        """Set the external gain (or loss) the analyzer compensates for, in dB."""

    @abstractmethod
    def calibration(self) -> Calibration:
        """Read the analyzer's calibration: a record with a fingerprint that
        identifies it (see core/calibration.py). Changes nothing."""

    @abstractmethod
    def scan(self, start_hz: float, stop_hz: float, points: int) -> SpectrumScan:
        """Run one scan now and return its data.

        Every call triggers a new measurement. It must never return data that
        was captured before the call.
        """

    def __enter__(self) -> "SpectrumAnalyzer":
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        # Returning None (falsy) lets any exception from the with-block propagate.
        self.close()
