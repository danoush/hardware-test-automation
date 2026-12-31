"""Tests for analytics/uncertainty.py. The inputs are small made-up arrays, so
every expected value can be worked out by hand."""

import math

import numpy as np
import pytest

from analytics.uncertainty import (
    CONDITIONAL_FAIL,
    CONDITIONAL_PASS,
    FAIL,
    PASS,
    Term,
    combine,
    coverage_factor,
    expanded,
    mismatch_limit_db,
    pair_sd_db,
    repeat_sd_db,
    rms_about_zero_db,
    verdicts,
)

EVERYWHERE = np.array([True, True, True, True])


# ---------- Type A estimates ----------


@pytest.mark.parametrize("difference", [0.01, 0.03])
def test_a_pair_gives_one_readings_spread(difference):
    # Two sweeps that differ by d everywhere: each reading's spread is d / sqrt(2).
    first = np.zeros(4)
    second = np.full(4, difference)
    assert pair_sd_db(first, second, EVERYWHERE) == pytest.approx(
        difference / math.sqrt(2)
    )


def test_a_pair_only_pools_the_band():
    first = np.zeros(4)
    second = np.array(
        [0.02, 0.02, 1.0, 1.0]
    )  # the last two points are outside the band
    band = np.array([True, True, False, False])
    assert pair_sd_db(first, second, band) == pytest.approx(0.02 / math.sqrt(2))


def test_repeated_runs_use_the_sample_standard_deviation():
    # Runs reading 0, 0.02 and 0.04 at every point: the sample variance is 0.0004
    # (n - 1 = 2 in the denominator), so the spread is 0.02, not sqrt(0.0008 / 3).
    runs = np.array([np.zeros(4), np.full(4, 0.02), np.full(4, 0.04)])
    assert repeat_sd_db(runs, EVERYWHERE) == pytest.approx(0.02)


def test_repeated_runs_pool_each_points_variance():
    # Point 1's runs spread by 0.02, point 2's by 0.06: the pooled spread is the
    # root mean square of the two standard deviations, sqrt((0.02^2 + 0.06^2) / 2).
    runs = np.array([[0.0, 0.0], [0.02 * math.sqrt(2), 0.06 * math.sqrt(2)]])
    assert repeat_sd_db(runs, np.array([True, True])) == pytest.approx(
        math.sqrt((0.02**2 + 0.06**2) / 2)
    )


def test_one_run_has_no_spread():
    with pytest.raises(ValueError, match="at least two runs"):
        repeat_sd_db(np.zeros((1, 4)), EVERYWHERE)


@pytest.mark.parametrize(
    "readings, expected",
    [
        ([[0.1], [-0.1]], 0.1),  # about the mean these would spread by 0.141
        ([[0.3], [0.4]], math.sqrt(0.125)),  # a consistent offset still counts
        ([[0.0], [0.0], [0.03]], math.sqrt(0.0003)),
    ],
)
def test_thru_readings_spread_about_zero(readings, expected):
    assert rms_about_zero_db(np.array(readings))[0] == pytest.approx(expected)


# ---------- Type B ----------


@pytest.mark.parametrize(
    "gamma_a, gamma_b, expected",
    [
        (0.25, 0.4, -20 * math.log10(0.9)),  # 0.915 dB
        (0.2, 0.05, -20 * math.log10(0.99)),  # 0.087 dB
        (0.0, 0.5, 0.0),
    ],
)
def test_the_mismatch_limit_is_the_larger_side(gamma_a, gamma_b, expected):
    limit = mismatch_limit_db(np.array([gamma_a]), np.array([gamma_b]))
    assert limit[0] == pytest.approx(expected)
    # It's the 1 - |a||b| side, larger than 20 log10(1 + |a||b|).
    assert limit[0] >= 20 * math.log10(1 + gamma_a * gamma_b)


def test_the_mismatch_limit_uses_magnitudes():
    complex_a = np.array([0.15 + 0.2j])  # |a| = 0.25
    assert mismatch_limit_db(complex_a, np.array([-0.4]))[0] == pytest.approx(
        -20 * math.log10(0.9)
    )


def test_a_reflection_product_of_one_isnt_a_mismatch():
    with pytest.raises(ValueError, match="1 or more"):
        mismatch_limit_db(np.array([1.0]), np.array([1.0]))


# ---------- combining ----------


def term(u, dof, kind="A"):
    return Term("a term", kind, "normal", np.array([u]), dof)


def test_terms_add_as_the_root_sum_of_squares():
    u_c, _ = combine([term(0.03, math.inf, "B"), term(0.04, math.inf, "B")])
    assert u_c[0] == pytest.approx(0.05)


def test_welch_satterthwaite():
    # u_c^4 / (u_A^4 / nu_A) = 0.05^4 / (0.03^4 / 3) = 23.15; the Type B term
    # adds nothing to the denominator.
    _, nu = combine([term(0.03, 3), term(0.04, math.inf, "B")])
    assert nu[0] == pytest.approx(0.05**4 / (0.03**4 / 3))


def test_only_type_b_terms_have_infinite_degrees_of_freedom():
    _, nu = combine([term(0.03, math.inf, "B"), term(0.04, math.inf, "B")])
    assert math.isinf(nu[0])


def test_degrees_of_freedom_can_differ_by_frequency():
    terms = [
        Term("noise", "A", "normal", np.array([0.02, 0.02]), np.array([4.0, 40.0]))
    ]
    _, nu = combine(terms)
    assert nu == pytest.approx([4.0, 40.0])


def test_a_budget_needs_a_term_with_a_degree_of_freedom():
    with pytest.raises(ValueError, match="at least one term"):
        combine([])
    with pytest.raises(ValueError, match="at least 1 degree of freedom"):
        combine([term(0.02, 0.5)])


# ---------- coverage ----------


def test_coverage_factors_match_the_t_distribution():
    # 95.45% coverage leaves 2.275% in each tail. For 1 and 2 degrees of
    # freedom the t quantile has a closed form.
    q = 0.5 + 0.9545 / 2
    one = math.tan(math.pi * (q - 0.5))
    two = (2 * q - 1) * math.sqrt(2 / (1 - (2 * q - 1) ** 2))
    assert coverage_factor(1) == pytest.approx(one, abs=0.005)
    assert coverage_factor(2) == pytest.approx(two, abs=0.005)
    assert coverage_factor(math.inf) == 2.0


@pytest.mark.parametrize(
    "nu, k",
    [
        (3.9, 3.31),  # truncated to 3
        (23.0, 2.13),  # between rows 20 and 25: row 20, the larger k
        (60.0, 2.05),
        (1000.0, 2.025),
    ],
)
def test_coverage_factors_never_understate(nu, k):
    assert coverage_factor(nu) == k


def test_fewer_than_one_degree_of_freedom_is_refused():
    with pytest.raises(ValueError, match="at least 1 is needed"):
        coverage_factor(0.5)


def test_each_point_gets_its_own_coverage_factor():
    u, k = expanded(np.array([0.02, 0.02]), np.array([3.0, math.inf]))
    assert k == pytest.approx([3.31, 2.0])
    assert u == pytest.approx([0.0662, 0.04])


# ---------- verdicts ----------


@pytest.mark.parametrize(
    "tolerance, u, error, verdict",
    [
        (0.1, 0.03, 0.05, PASS),
        (0.1, 0.03, -0.07, PASS),  # exactly at the acceptance limit
        (0.1, 0.03, 0.08, CONDITIONAL_PASS),
        (0.1, 0.03, -0.12, CONDITIONAL_FAIL),
        (0.1, 0.03, 0.14, FAIL),
        (0.15, 0.03, 0.11, PASS),  # another tolerance, so nothing is hardcoded
        (0.15, 0.03, 0.16, CONDITIONAL_FAIL),
        (0.1, 0.1, 0.0, CONDITIONAL_PASS),  # U = tolerance: nothing can pass
        (0.1, 0.15, 0.05, CONDITIONAL_PASS),
        (0.1, 0.15, 0.24, CONDITIONAL_FAIL),
    ],
)
def test_verdicts_use_a_guard_band_of_u(tolerance, u, error, verdict):
    assert verdicts(np.array([error]), tolerance, np.array([u]))[0] == verdict
