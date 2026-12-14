"""Peak levels from spectrum scans, and the "is it real?" attenuation check.

Adding input attenuation separates real signals from lines the analyzer makes
itself. The tinySA corrects its displayed levels for the attenuator, so:
- a real input signal keeps its displayed level;
- a product of overload inside the analyzer drops, by about 10 dB per 10 dB
  added for a 2nd-order product and 20 dB for a 3rd-order one, because the
  overload itself shrinks;
- a spur from the analyzer's own oscillators rises by about 10 dB, because
  the correction lifts it while the attenuator never touched it.
Real lines measured on Dec 9 moved at most 2.7 dB relative to the
fundamental (with the RBW also changing), so the default threshold of 5 dB
sits between real scatter and the 10 dB an analyzer-made line moves.
"""

from dataclasses import dataclass

import numpy as np

from core.spectrum_analyzer import SpectrumScan


@dataclass(frozen=True)
class Peak:
    """The strongest point of a scan and the scan's noise floor.

    Attributes:
        frequency_hz: Where the strongest point is.
        level_dbm: Its level.
        floor_dbm: The median level of the scan. In a narrow window around one
            line, most points are noise, so the median is the noise floor.
    """

    frequency_hz: float
    level_dbm: float
    floor_dbm: float

    @property
    def margin_db(self) -> float:
        """How far the peak stands above the floor."""
        return self.level_dbm - self.floor_dbm


def noise_floor_dbm(scan: SpectrumScan) -> float:
    """The median level of `scan`: its noise floor, when most points are noise."""
    return float(np.median(scan.level_dbm))


def find_peak(scan: SpectrumScan) -> Peak:
    """Return the strongest point of `scan` and the scan's median floor."""
    index = int(np.argmax(scan.level_dbm))
    return Peak(
        frequency_hz=float(scan.frequency_hz[index]),
        level_dbm=float(scan.level_dbm[index]),
        floor_dbm=noise_floor_dbm(scan),
    )


def level_at(scan: SpectrumScan, frequency_hz: float) -> float:
    """The level at the scan point nearest `frequency_hz`.

    Used to follow one line from a scan to a repeat of it: the same point,
    not whatever happens to be strongest in the repeat.
    """
    index = int(np.argmin(np.abs(scan.frequency_hz - frequency_hz)))
    return float(scan.level_dbm[index])


def attenuation_verdict(
    shift_db: float,
    fundamental_shift_db: float,
    margin_db: float,
    *,
    max_shift_db: float = 5.0,
    min_margin_db: float = 10.0,
) -> str:
    """Classify one line from how its level changed when attenuation was added.

    Args:
        shift_db: The line's level with more attenuation minus its level with
            less.
        fundamental_shift_db: The same for the fundamental. Subtracting it
            removes any error in the analyzer's attenuator correction, which
            moves every line alike.
        margin_db: The line's height above the floor in the scan with more
            attenuation, where the floor is higher.
        max_shift_db: The largest move, relative to the fundamental, that
            still counts as a real signal.
        min_margin_db: Below this margin, noise alone can move the reading,
            so no verdict is given.

    Returns:
        "near floor" if margin_db is below min_margin_db; otherwise "real" if
        the move relative to the fundamental is within ±max_shift_db, and
        "analyzer-made" if it isn't.
    """
    if margin_db < min_margin_db:
        return "near floor"
    relative_shift_db = shift_db - fundamental_shift_db
    if abs(relative_shift_db) <= max_shift_db:
        return "real"
    return "analyzer-made"
