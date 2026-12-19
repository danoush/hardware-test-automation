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

Nothing in that list moves a reading by more than about +10 dB or -20 dB, so a
bigger move means one of the two scans is wrong. On Dec 17 the 10 dB scan of
the 4th harmonic missed the line entirely (-108.8 dBm at 800 MHz, and its floor
read about 4 dB low), while the 20 dB scan three seconds later showed it at
-43.8 dBm, as in the four runs before. Comparing only at the first scan's
strongest point, a noise point, the check had called it "near floor";
scans_disagree() catches it.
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


def scans_disagree(
    base: SpectrumScan,
    repeat: SpectrumScan,
    fundamental_shift_db: float,
    *,
    max_rise_db: float = 15.0,
    max_drop_db: float = 25.0,
    min_margin_db: float = 10.0,
) -> str | None:
    """Say why a scan and its repeat with more attenuation can't both be right.

    Moves are relative to the fundamental's. Two points are checked:
    - the repeat's strongest point, if it clears the repeat's floor by
      min_margin_db: if `base` reads it more than max_rise_db lower, `base`
      missed a line that the repeat shows even with more attenuation;
    - the strongest point of `base`, if it clears the floor of `base` by
      min_margin_db: if the repeat reads it more than max_drop_db lower, the
      line fell further than any analyzer-made product does.
    A reading at the floor can only overstate the level there, so a measured
    move beyond these limits means the true move is beyond them too.

    Args:
        base: The scan with less attenuation.
        repeat: The same window with more attenuation.
        fundamental_shift_db: How far the fundamental moved between the two
            attenuations. Pass 0 to check the fundamental itself.
        max_rise_db: A spur from the analyzer's own oscillators rises about
            10 dB; the default adds 5 dB for scatter.
        max_drop_db: A 3rd-order product drops about 20 dB; the default adds 5.
        min_margin_db: How far a point must stand above its scan's floor to
            count as a line.

    Returns:
        None if both scans could be right; otherwise what doesn't fit.
    """
    peak = find_peak(repeat)
    if peak.margin_db >= min_margin_db:
        move_db = (
            peak.level_dbm - level_at(base, peak.frequency_hz) - fundamental_shift_db
        )
        if move_db > max_rise_db:
            return (
                f"the scan with more attenuation shows a line at "
                f"{peak.frequency_hz / 1e6:.3f} MHz ({peak.level_dbm:.2f} dBm) that "
                f"the other reads {move_db:.1f} dB lower, and more attenuation "
                "can't reveal a line"
            )
    peak = find_peak(base)
    if peak.margin_db >= min_margin_db:
        move_db = (
            level_at(repeat, peak.frequency_hz) - peak.level_dbm - fundamental_shift_db
        )
        if move_db < -max_drop_db:
            return (
                f"the line at {peak.frequency_hz / 1e6:.3f} MHz "
                f"({peak.level_dbm:.2f} dBm) reads {-move_db:.1f} dB lower with "
                "more attenuation, further than any analyzer-made product drops"
            )
    return None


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
