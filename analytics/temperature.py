"""Temperature from a PT100 probe's resistance, by IEC 60751.

A PT100 is a platinum resistor of 100 ohms at 0 °C. IEC 60751 gives its
resistance from 0 to 850 °C as R = R0 (1 + A·T + B·T²), with
A = 3.9083e-3 per °C and B = -5.775e-7 per °C², and pt100_celsius solves that
for T. (Below 0 °C the standard adds a term this module doesn't have.)

The bench reads the probe as a plain two-wire resistance on the OWON, so a
reading includes the leads' resistance: each 0.1 ohm of lead reads about
0.26 °C high. For the NanoVNA's warm-up what matters is the change, and the
leads' resistance barely changes with the room, so it cancels there.
"""

import math

R0_OHM = 100.0  # a PT100's resistance at 0 °C
A = 3.9083e-3  # per °C, IEC 60751
B = -5.775e-7  # per °C², IEC 60751
MAX_CELSIUS = 850.0  # the top of the formula's range


def pt100_resistance_ohm(celsius: float, r0_ohm: float = R0_OHM) -> float:
    """A PT100's resistance at `celsius`, from 0 to 850 °C."""
    if not 0.0 <= celsius <= MAX_CELSIUS:
        raise ValueError(f"{celsius} °C is outside 0 to {MAX_CELSIUS:g} °C")
    return r0_ohm * (1 + A * celsius + B * celsius**2)


def pt100_celsius(resistance_ohm: float, r0_ohm: float = R0_OHM) -> float:
    """The temperature, in °C, at which a PT100 reads `resistance_ohm`.

    Solves B·T² + A·T − x = 0 with x = R/R0 − 1, written as
    T = 2x / (A + √(A² + 4Bx)), which is the usual root without the
    subtraction that loses digits near 0 °C.

    Raises:
        ValueError: for a reading below 0 °C or above 850 °C, or one that
            isn't a number. A reading far outside room temperature usually
            means the meter is on something other than the probe.
    """
    top_ohm = pt100_resistance_ohm(MAX_CELSIUS, r0_ohm)
    if not r0_ohm <= resistance_ohm <= top_ohm:  # also refuses NaN
        raise ValueError(
            f"{resistance_ohm:.3f} ohms isn't a PT100 reading from 0 to "
            f"{MAX_CELSIUS:g} °C ({r0_ohm:g} to {top_ohm:.2f} ohms)"
        )
    x = resistance_ohm / r0_ohm - 1
    return 2 * x / (A + math.sqrt(A * A + 4 * B * x))
