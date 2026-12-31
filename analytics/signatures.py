"""Name known causes of a change between two thru checks.

A thru check reads 0 dB everywhere when the station is as it was at
calibration. When a check moves away from an earlier warm check on the same
calibration, its change in |S21| (dB, point by point) can be compared with
changes whose cause is known, each measured on the bench as one thru check
minus another: a cold start (just switched on, minus warm) and each of the other
synthesizer MODEs minus ZEETK (Dec 29 and Dec 30). These are the signatures.

fit_signatures() writes a change as a sum of the signatures, each times an
amplitude, plus a flat offset (a reconnected thru moves every point a little),
by least squares. Amplitude 1 is exactly the measured change (a full cold start,
or that MODE) and 0 is none of it. Both checks of a change are corrected by one
calibration, whose terms cancel in their ratio, so a signature measured on one
calibration applies to checks on another: the Dec 29 cold start, measured on
slot 1 at 30 Hz, fits the Dec 28 cold starts on slot 4 at 100 Hz at 0.95 and
1.00 (docs/thru_diagnosis.md).

diagnose() turns a fit into sentences, using the thresholds in
config/signatures.toml.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SignatureFit:
    """A change fitted as amplitudes times signatures plus a flat offset.

    Attributes:
        amplitudes: {signature name: amplitude}, in the order the signatures
            were given.
        standard_errors: {signature name: standard error of its amplitude},
            from the scatter the fit leaves (ordinary least squares).
        offset_db: the flat offset, in dB.
        left_over_db: rms of what the fit leaves at the fitted points, in dB.
        change_db: rms of the change itself at the fitted points, in dB.
        points: how many points were fitted.
    """

    amplitudes: dict[str, float]
    standard_errors: dict[str, float]
    offset_db: float
    left_over_db: float
    change_db: float
    points: int


def fit_signatures(
    change_db: np.ndarray, signatures: Mapping[str, np.ndarray], fitted: np.ndarray
) -> SignatureFit:
    """Fit a change as a sum of signatures times amplitudes plus a flat offset.

    Args:
        change_db: |S21| of a check minus its reference, in dB, one per point.
        signatures: {name: a known change in dB at the same points}.
        fitted: True at each point to fit; False leaves a point out.

    Raises:
        ValueError: if there are no signatures, the arrays differ in length, a
            fitted value isn't finite, there aren't more fitted points than
            unknowns (the amplitudes and the offset), or the signatures and a
            flat offset aren't independent at the fitted points.
    """
    if not signatures:
        raise ValueError("No signatures to fit")
    change_db = np.asarray(change_db, dtype=float)
    fitted = np.asarray(fitted, dtype=bool)
    if change_db.ndim != 1 or fitted.shape != change_db.shape:
        raise ValueError(
            f"The change has {change_db.size} points but {fitted.size} are "
            "marked fitted or not"
        )
    columns = []
    for name, signature in signatures.items():
        signature = np.asarray(signature, dtype=float)
        if signature.shape != change_db.shape:
            raise ValueError(
                f"Signature {name!r} has {signature.size} points, the change "
                f"{change_db.size}"
            )
        columns.append(signature)
    columns.append(np.ones_like(change_db))
    design = np.column_stack(columns)[fitted]
    change = change_db[fitted]
    if not (np.isfinite(design).all() and np.isfinite(change).all()):
        raise ValueError("A fitted point isn't a finite number")
    unknowns = design.shape[1]
    if change.size <= unknowns:
        raise ValueError(
            f"{change.size} fitted points can't give {unknowns} unknowns "
            f"({unknowns - 1} amplitudes and the offset) and their errors"
        )
    if np.linalg.matrix_rank(design) < unknowns:
        raise ValueError(
            "The signatures and a flat offset aren't independent at the fitted "
            "points, so their amplitudes can't be told apart"
        )
    solution, *_ = np.linalg.lstsq(design, change, rcond=None)
    left = change - design @ solution
    variance = float(left @ left) / (change.size - unknowns)
    errors = np.sqrt(np.diag(variance * np.linalg.inv(design.T @ design)))
    names = list(signatures)
    return SignatureFit(
        amplitudes={name: float(value) for name, value in zip(names, solution)},
        standard_errors={name: float(value) for name, value in zip(names, errors)},
        offset_db=float(solution[-1]),
        left_over_db=float(np.sqrt(np.mean(left**2))),
        change_db=float(np.sqrt(np.mean(change**2))),
        points=int(change.size),
    )


@dataclass(frozen=True)
class Thresholds:
    """When diagnose() names a cause (config/signatures.toml, [thresholds]).

    Attributes:
        cold: a warm-up amplitude above this calls the check cold, and one
            below minus this calls the reference cold.
        mode: a MODE amplitude above this names that MODE.
        max_standard_error: a MODE whose amplitude has a larger standard error
            than this isn't judged.
        left_over_db: more than this left over (rms, dB) means something else
            changed too.
    """

    cold: float
    mode: float
    max_standard_error: float
    left_over_db: float


def diagnose(
    fit: SignatureFit,
    warm_up: str,
    modes: Sequence[str],
    reference_mode: str,
    thresholds: Thresholds,
) -> list[str]:
    """Say which known causes a fit points to, one sentence each.

    The warm-up is judged first. While either check reads cold, no MODE is
    judged: a cold start's shape shifts a little as it warms (it has a fast and
    a slow part), and in the Dec 28 cold starts that moved the MS5351 amplitude
    by up to 0.54, past the MODE threshold. Amplitudes and standard errors are
    compared with the thresholds as thru_diagnose.py prints them, to two
    decimals, so a printed 0.10 is never "above 0.1".

    Args:
        fit: from fit_signatures().
        warm_up: the name of the cold-start signature in fit.
        modes: the names of the MODE signatures in fit, in the order to report.
        reference_mode: the MODE the reference was taken in, e.g. "ZEETK".
        thresholds: when to name a cause.
    """
    findings = []
    warm = round(fit.amplitudes[warm_up], 2)
    if warm > thresholds.cold:
        findings.append(
            f"Looks like a cold analyzer: {warm:.0%} of a full cold start. Wait "
            "until it has been on 30 minutes, then check again."
        )
    elif warm < -thresholds.cold:
        findings.append(
            f"The reference reads colder than this check, by {-warm:.0%} of a "
            "full cold start: it was probably taken before the analyzer had "
            "warmed up. Compare with a warm check instead."
        )
    else:
        for mode in modes:
            amplitude = round(fit.amplitudes[mode], 2)
            error = round(fit.standard_errors[mode], 2)
            if error > thresholds.max_standard_error:
                findings.append(
                    f"Too noisy to judge MODE {mode}: its amplitude's standard "
                    f"error is {error:.2f}, above {thresholds.max_standard_error:g}."
                )
            elif amplitude > thresholds.mode:
                findings.append(
                    f"Looks like synthesizer MODE {mode}: amplitude "
                    f"{amplitude:.2f}, where 1 is that MODE and 0 is "
                    f"{reference_mode}. Set CONFIG > EXPERT SETTINGS > MORE > "
                    f"MODE back to {reference_mode}, then check again."
                )
    if fit.left_over_db > thresholds.left_over_db:
        findings.append(
            f"Something else changed too: {fit.left_over_db:.4f} dB rms is left "
            f"over after the known causes, more than {thresholds.left_over_db:g} "
            "dB."
        )
    if not findings:
        findings.append(
            "No known cause: after a flat offset of "
            f"{fit.offset_db:+.4f} dB, {fit.left_over_db:.4f} dB rms is left."
        )
    return findings
