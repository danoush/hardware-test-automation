"""An attenuator's loss and impedance at DC, from two resistances.

For a matched, symmetric attenuator (T or pi), the resistance looking into one
end with the far end open, R_open, and with it shorted, R_short, satisfy

    R_short / R_open = tanh²(a)    and    R_open · R_short = Z0²,

where a is the loss in nepers and Z0 the impedance the pad is built for. So

    loss in dB = (20 / ln 10) · atanh(√(R_short / R_open))
    Z0         = √(R_open · R_short)

A meter's gain error scales both readings alike and cancels in the ratio; an
offset, such as the leads' resistance, doesn't, so it has to be subtracted
first. The ratio's sensitivity grows with the loss: 0.01 ohm moves a 3 dB
pad's result by about 0.001 dB but a 20 dB pad's by about 0.02 dB.
"""

import math

DB_PER_NEPER = 20 / math.log(10)


def _check(r_open_ohm: float, r_short_ohm: float) -> None:
    if not 0 < r_short_ohm < r_open_ohm:  # also refuses NaN
        raise ValueError(
            f"An attenuator reads more with its far end open than shorted, and "
            f"more than 0 either way: open {r_open_ohm:.3f} ohms, shorted "
            f"{r_short_ohm:.3f} ohms"
        )


def dc_attenuation_db(r_open_ohm: float, r_short_ohm: float) -> float:
    """The loss in dB from the open- and short-circuit resistances."""
    _check(r_open_ohm, r_short_ohm)
    return DB_PER_NEPER * math.atanh(math.sqrt(r_short_ohm / r_open_ohm))


def dc_impedance_ohm(r_open_ohm: float, r_short_ohm: float) -> float:
    """The impedance the pad matches, √(R_open · R_short)."""
    _check(r_open_ohm, r_short_ohm)
    return math.sqrt(r_open_ohm * r_short_ohm)
