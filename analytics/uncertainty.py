"""Uncertainty budget arithmetic for attenuation measured in dB (Dec 30).

The vocabulary is the GUM's (JCGM 100:2008). Each term has a standard
uncertainty u, one standard deviation of the error it adds to a reading.
Type A terms come from repeated measurements; Type B terms come from other
knowledge plus an assumed distribution: a rectangular one of half-width a has
u = a / sqrt(3), and a U-shaped one, the usual model for a mismatch whose phase
is unknown, has u = a / sqrt(2). Every term here adds to the reading in dB, so
every sensitivity coefficient is 1 and the combined standard uncertainty u_c is
the root sum of squares. The expanded uncertainty is U = k u_c, with k the
coverage factor for 95.45% at the effective degrees of freedom
(Welch-Satterthwaite, GUM G.4): 2.00 when the evidence is plentiful, more when
it's thin.

Conformity uses a guard band of U (the non-binary statement of ILAC-G8:09/2019,
as calibration labs such as NI's and Rohde & Schwarz's report it): a reading
inside the tolerance by at least U passes, inside by less is a conditional
pass, outside by less than U is a conditional fail, outside by U or more fails.

All arrays hold one value per frequency point.
"""

import math
from dataclasses import dataclass

import numpy as np

# Coverage factor for 95.45% against degrees of freedom: GUM Table G.2.
COVERAGE_95 = (
    (1, 13.97),
    (2, 4.53),
    (3, 3.31),
    (4, 2.87),
    (5, 2.65),
    (6, 2.52),
    (7, 2.43),
    (8, 2.37),
    (9, 2.32),
    (10, 2.28),
    (11, 2.25),
    (12, 2.23),
    (13, 2.21),
    (14, 2.20),
    (15, 2.18),
    (16, 2.17),
    (17, 2.16),
    (18, 2.15),
    (19, 2.14),
    (20, 2.13),
    (25, 2.11),
    (30, 2.09),
    (35, 2.07),
    (40, 2.06),
    (45, 2.06),
    (50, 2.05),
    (100, 2.025),
    (math.inf, 2.000),
)

PASS, CONDITIONAL_PASS, CONDITIONAL_FAIL, FAIL = 0, 1, 2, 3
VERDICTS = ("PASS", "CONDITIONAL PASS", "CONDITIONAL FAIL", "FAIL")


@dataclass(frozen=True)
class Term:
    """One line of a budget.

    Attributes:
        name: what the term is, in words.
        kind: "A" (from repeated measurements) or "B" (from other knowledge).
        distribution: "normal", "rectangular" or "U-shaped".
        u_db: its standard uncertainty at each frequency, in dB.
        dof: its degrees of freedom, one number or one per frequency
            (math.inf for a Type B term).
    """

    name: str
    kind: str
    distribution: str
    u_db: np.ndarray
    dof: float | np.ndarray


def pair_sd_db(first_db: np.ndarray, second_db: np.ndarray, band: np.ndarray) -> float:
    """The standard deviation of one reading, from two back-to-back sweeps.

    Each point's difference d estimates the spread of a difference, which is
    sqrt(2) times one reading's, so pooled over the band's points that's
    sqrt(mean(d^2) / 2), with as many degrees of freedom as points.
    """
    difference = (second_db - first_db)[band]
    return float(np.sqrt(np.mean(difference**2) / 2))


def repeat_sd_db(runs_db: np.ndarray, band: np.ndarray) -> float:
    """The standard deviation of one reading, from repeated runs (rows).

    Each point's sample standard deviation (n - 1 in the denominator), pooled
    over the band's points as the root mean square.
    """
    if runs_db.shape[0] < 2:
        raise ValueError("A spread needs at least two runs")
    variance = np.var(runs_db[:, band], axis=0, ddof=1)
    return float(np.sqrt(np.mean(variance)))


def rms_about_zero_db(readings_db: np.ndarray) -> np.ndarray:
    """Each point's root mean square over the rows: the spread of readings
    whose true value is known to be 0 (thru checks), so nothing is estimated
    and every reading is a degree of freedom."""
    return np.sqrt(np.mean(readings_db**2, axis=0))


def mismatch_limit_db(gamma_a: np.ndarray, gamma_b: np.ndarray) -> np.ndarray:
    """The largest error, in dB, from two reflections of unknown relative phase.

    A signal bounced between reflections a and b changes the reading by a
    factor between 1 - |a||b| and 1 + |a||b|; the larger change in dB is the
    1 - |a||b| side, so that's the half-width of the U-shaped distribution.
    """
    product = np.abs(gamma_a) * np.abs(gamma_b)
    if np.any(product >= 1):
        raise ValueError("A reflection product of 1 or more isn't a small mismatch")
    return -20 * np.log10(1 - product)


def combine(terms: list[Term]) -> tuple[np.ndarray, np.ndarray]:
    """The combined standard uncertainty and its effective degrees of freedom.

    Returns:
        (u_c, nu_eff), each per frequency: u_c is the root sum of squares, and
        nu_eff is Welch-Satterthwaite's u_c^4 / sum(u_i^4 / nu_i), infinite
        when every term with any size is Type B.
    """
    if not terms:
        raise ValueError("A budget needs at least one term")
    variances = np.array([term.u_db**2 for term in terms])
    u_c = np.sqrt(variances.sum(axis=0))
    denominator = np.zeros_like(u_c)
    for term, variance in zip(terms, variances):
        dof = np.broadcast_to(np.asarray(term.dof, dtype=float), u_c.shape)
        if np.any(dof < 1):
            raise ValueError(
                f"{term.name}: every term needs at least 1 degree of freedom"
            )
        finite = np.isfinite(dof)
        denominator = denominator + np.where(
            finite, variance**2 / np.where(finite, dof, 1.0), 0.0
        )
    with np.errstate(divide="ignore", invalid="ignore"):
        nu_eff = np.where(denominator > 0, u_c**4 / denominator, math.inf)
    return u_c, nu_eff


def coverage_factor(nu_eff: float) -> float:
    """k for 95.45% coverage at nu_eff degrees of freedom (GUM Table G.2).

    A fractional nu_eff is truncated to the next lower whole number (GUM G.4.1),
    and a number between the table's rows takes the row below it, whose k is
    larger, so U is never understated.
    """
    if nu_eff < 1:
        raise ValueError(f"{nu_eff} degrees of freedom: at least 1 is needed")
    whole = math.inf if math.isinf(nu_eff) else math.floor(nu_eff)
    k = COVERAGE_95[0][1]
    for dof, factor in COVERAGE_95:
        if dof <= whole:
            k = factor
    return k


def expanded(u_c: np.ndarray, nu_eff: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """U = k u_c at each frequency, with each point's own k.

    Returns:
        (U, k), each per frequency.
    """
    k = np.array([coverage_factor(nu) for nu in nu_eff])
    return k * u_c, k


def verdicts(
    error_db: np.ndarray, tolerance_db: float, expanded_db: np.ndarray
) -> np.ndarray:
    """Each point's conformity, with a guard band of U on both sides.

    Args:
        error_db: reading minus nominal at each point.
        tolerance_db: the specification's half-width (0.1 for ±0.1 dB).
        expanded_db: the expanded uncertainty U at each point.

    Returns:
        PASS, CONDITIONAL_PASS, CONDITIONAL_FAIL or FAIL at each point. Where U
        is the tolerance or more, nothing can PASS: the acceptance zone is gone.
    """
    distance = np.abs(error_db)
    return np.select(
        [
            (expanded_db < tolerance_db) & (distance <= tolerance_db - expanded_db),
            distance <= tolerance_db,
            distance <= tolerance_db + expanded_db,
        ],
        [PASS, CONDITIONAL_PASS, CONDITIONAL_FAIL],
        default=FAIL,
    )
