"""Tests for analytics/signatures.py. The fits run on SIMULATED changes made from
made-up signatures, so the right amplitudes are known exactly; the real sweeps
are in tests/test_thru_diagnose.py."""

import numpy as np
import pytest

from analytics.signatures import SignatureFit, Thresholds, diagnose, fit_signatures

POINTS = 41
X = np.linspace(0.0, 1.0, POINTS)
# SIMULATED signatures, in dB: a climb like the warm-up's and two bumps.
CLIMB = -0.25 * X**3
BUMP_A = np.where((X > 0.5) & (X < 0.65), -0.03, 0.0)
BUMP_B = np.where(X < 0.3, 0.012, 0.0)
SIGNATURES = {"warm-up": CLIMB, "A": BUMP_A, "B": BUMP_B}
ALL = np.ones(POINTS, dtype=bool)
THRESHOLDS = Thresholds(cold=0.3, mode=0.5, max_standard_error=0.1, left_over_db=0.025)


@pytest.mark.parametrize(
    "warm, a, b, offset",
    [(0.7, -0.2, 0.0, 0.003), (0.0, 1.0, 0.0, -0.001), (1.25, 0.3, 0.9, 0.0)],
)
def test_the_fit_finds_the_amplitudes_a_change_was_made_from(warm, a, b, offset):
    change = warm * CLIMB + a * BUMP_A + b * BUMP_B + offset
    fit = fit_signatures(change, SIGNATURES, ALL)
    assert fit.amplitudes == pytest.approx({"warm-up": warm, "A": a, "B": b}, abs=1e-9)
    assert fit.offset_db == pytest.approx(offset, abs=1e-12)
    assert fit.left_over_db == pytest.approx(0.0, abs=1e-12)
    assert fit.change_db == pytest.approx(np.sqrt(np.mean(change**2)))
    assert fit.points == POINTS
    assert list(fit.amplitudes) == ["warm-up", "A", "B"]


def test_a_left_out_point_doesnt_count():
    change = 0.4 * CLIMB + 0.002
    change[20] += 0.5  # a rogue point, like 819 MHz
    fitted = ALL.copy()
    fitted[20] = False
    fit = fit_signatures(change, SIGNATURES, fitted)
    assert fit.amplitudes["warm-up"] == pytest.approx(0.4, abs=1e-9)
    assert fit.points == POINTS - 1
    with_it = fit_signatures(change, SIGNATURES, ALL)
    assert with_it.left_over_db > 0.05


def test_a_left_out_point_may_be_nan():
    change = 0.4 * CLIMB
    change[3] = np.nan
    fitted = ALL.copy()
    fitted[3] = False
    assert fit_signatures(change, SIGNATURES, fitted).amplitudes[
        "warm-up"
    ] == pytest.approx(0.4)


@pytest.mark.parametrize("size", [0.002, 0.005])
def test_the_standard_errors_grow_with_the_scatter(size):
    # SIMULATED scatter: alternating +size and -size, the same every run.
    scatter = size * np.where(np.arange(POINTS) % 2 == 0, 1.0, -1.0)
    fit = fit_signatures(0.5 * CLIMB + scatter, SIGNATURES, ALL)
    base = fit_signatures(0.5 * CLIMB + 0.001 * scatter / size, SIGNATURES, ALL)
    for name in SIGNATURES:
        assert fit.standard_errors[name] == pytest.approx(
            base.standard_errors[name] * size / 0.001, rel=1e-9
        )
    assert fit.left_over_db == pytest.approx(size, rel=0.05)


def test_no_signatures_are_refused():
    with pytest.raises(ValueError, match="No signatures"):
        fit_signatures(CLIMB, {}, ALL)


def test_a_signature_of_another_length_is_refused():
    with pytest.raises(ValueError, match="Signature 'A' has 40 points, the change 41"):
        fit_signatures(CLIMB, {"warm-up": CLIMB, "A": BUMP_A[:-1]}, ALL)


def test_a_mask_of_another_length_is_refused():
    with pytest.raises(ValueError, match="41 points but 40"):
        fit_signatures(CLIMB, SIGNATURES, ALL[:-1])


def test_a_fitted_nan_is_refused():
    change = 0.4 * CLIMB
    change[3] = np.nan
    with pytest.raises(ValueError, match="isn't a finite number"):
        fit_signatures(change, SIGNATURES, ALL)


def test_too_few_points_are_refused():
    fitted = np.zeros(POINTS, dtype=bool)
    fitted[[10, 30, 35, 40]] = True  # 4 points, 4 unknowns
    with pytest.raises(ValueError, match="4 fitted points can't give 4 unknowns"):
        fit_signatures(CLIMB, SIGNATURES, fitted)


@pytest.mark.parametrize(
    "signatures",
    [
        {"warm-up": CLIMB, "twice": 2 * CLIMB},  # one is the other, scaled
        {"warm-up": CLIMB, "flat": np.full(POINTS, 0.01)},  # a flat one is the offset
    ],
)
def test_signatures_that_cant_be_told_apart_are_refused(signatures):
    with pytest.raises(ValueError, match="aren't independent"):
        fit_signatures(CLIMB, signatures, ALL)


def made_fit(
    warm=0.0, a=0.0, b=0.0, error_a=0.02, error_b=0.05, left=0.004, offset=0.0012
):
    """A hand-made fit, to test diagnose() alone."""
    return SignatureFit(
        amplitudes={"warm-up": warm, "A": a, "B": b},
        standard_errors={"warm-up": 0.01, "A": error_a, "B": error_b},
        offset_db=offset,
        left_over_db=left,
        change_db=0.1,
        points=100,
    )


def test_a_cold_check_is_named_and_no_mode_is_judged_while_it_is():
    findings = diagnose(
        made_fit(warm=0.95, a=0.9, b=0.8), "warm-up", ["A", "B"], "ZEETK", THRESHOLDS
    )
    assert findings == [
        "Looks like a cold analyzer: 95% of a full cold start. Wait until it has "
        "been on 30 minutes, then check again."
    ]


def test_a_cold_reference_is_named():
    findings = diagnose(
        made_fit(warm=-0.62, a=0.9), "warm-up", ["A", "B"], "ZEETK", THRESHOLDS
    )
    assert findings == [
        "The reference reads colder than this check, by 62% of a full cold start: "
        "it was probably taken before the analyzer had warmed up. Compare with a "
        "warm check instead."
    ]


def test_a_mode_above_the_threshold_is_named():
    findings = diagnose(
        made_fit(a=0.97, b=0.3), "warm-up", ["A", "B"], "ZEETK", THRESHOLDS
    )
    assert findings == [
        "Looks like synthesizer MODE A: amplitude 0.97, where 1 is that MODE and 0 "
        "is ZEETK. Set CONFIG > EXPERT SETTINGS > MORE > MODE back to ZEETK, then "
        "check again."
    ]


def test_the_reference_mode_is_the_one_given():
    findings = diagnose(made_fit(b=0.88), "warm-up", ["A", "B"], "Si5351", THRESHOLDS)
    assert findings[0].startswith(
        "Looks like synthesizer MODE B: amplitude 0.88, where 1"
    )
    assert findings[0].endswith("MODE back to Si5351, then check again.")


@pytest.mark.parametrize("amplitude", [0.5, -0.97, 0.49])
def test_no_mode_is_named_at_or_below_the_threshold_or_negative(amplitude):
    findings = diagnose(
        made_fit(a=amplitude), "warm-up", ["A", "B"], "ZEETK", THRESHOLDS
    )
    assert findings == [
        "No known cause: after a flat offset of +0.0012 dB, 0.0040 dB rms is left."
    ]


@pytest.mark.parametrize("error, judged", [(0.104, True), (0.106, False)])
def test_the_standard_error_is_judged_as_printed(error, judged):
    # 0.104 prints as 0.10, which isn't above 0.1; 0.106 prints as 0.11.
    findings = diagnose(
        made_fit(a=0.9, error_a=error), "warm-up", ["A"], "ZEETK", THRESHOLDS
    )
    assert findings[0].startswith("Looks like synthesizer MODE A") is judged


@pytest.mark.parametrize("amplitude, named", [(0.504, False), (0.506, True)])
def test_the_amplitude_is_judged_as_printed(amplitude, named):
    findings = diagnose(made_fit(a=amplitude), "warm-up", ["A"], "ZEETK", THRESHOLDS)
    assert (
        findings[0].startswith("Looks like synthesizer MODE A: amplitude 0.51") is named
    )


@pytest.mark.parametrize("warm, cold", [(0.304, False), (0.306, True)])
def test_the_warm_up_is_judged_as_printed(warm, cold):
    findings = diagnose(made_fit(warm=warm), "warm-up", ["A"], "ZEETK", THRESHOLDS)
    assert findings[0].startswith("Looks like a cold analyzer: 31%") is cold


def test_a_noisy_mode_isnt_judged_even_with_a_large_amplitude():
    findings = diagnose(
        made_fit(a=0.9, error_a=0.16), "warm-up", ["A", "B"], "ZEETK", THRESHOLDS
    )
    assert findings == [
        "Too noisy to judge MODE A: its amplitude's standard error is 0.16, above 0.1."
    ]


def test_the_thresholds_are_the_ones_given():
    stricter = Thresholds(
        cold=0.1, mode=0.99, max_standard_error=0.01, left_over_db=0.003
    )
    fit = made_fit(warm=0.2, a=0.97)
    assert diagnose(fit, "warm-up", ["A"], "ZEETK", THRESHOLDS)[0].startswith(
        "Looks like synthesizer MODE A"
    )
    assert diagnose(fit, "warm-up", ["A"], "ZEETK", stricter) == [
        "Looks like a cold analyzer: 20% of a full cold start. Wait until it has "
        "been on 30 minutes, then check again.",
        "Something else changed too: 0.0040 dB rms is left over after the known "
        "causes, more than 0.003 dB.",
    ]
    looser_cold = Thresholds(
        cold=0.5, mode=0.99, max_standard_error=0.01, left_over_db=0.025
    )
    assert diagnose(fit, "warm-up", ["A"], "ZEETK", looser_cold) == [
        "Too noisy to judge MODE A: its amplitude's standard error is 0.02, above 0.01."
    ]


def test_a_large_left_over_is_named_after_the_rest():
    findings = diagnose(
        made_fit(a=0.95, left=0.031), "warm-up", ["A", "B"], "ZEETK", THRESHOLDS
    )
    assert findings[1:] == [
        "Something else changed too: 0.0310 dB rms is left over after the known "
        "causes, more than 0.025 dB."
    ]
    assert diagnose(
        made_fit(left=0.031), "warm-up", ["A", "B"], "ZEETK", THRESHOLDS
    ) == [
        "Something else changed too: 0.0310 dB rms is left over after the known "
        "causes, more than 0.025 dB."
    ]
