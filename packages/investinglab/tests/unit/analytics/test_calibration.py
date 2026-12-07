"""Choosing the verdict's weights and thresholds on SYNTHETIC diagnostics (ADR-0058)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from investinglab.analytics.validation import Component, Verdict
from investinglab.analytics.validation.calibration import (
    DiagnosticArrays,
    Rate,
    calibrate,
    null_tests_needed,
    weight_grid,
)

RNG = np.random.default_rng(11)
NULL, EDGE = 400, 200


def _diagnostics(dsr: np.ndarray, *, leaky: np.ndarray | None = None) -> DiagnosticArrays:
    """Every control noise but the deflated Sharpe ratio."""
    n = dsr.size
    return DiagnosticArrays(
        pbo=RNG.uniform(0, 0.5, n),
        dsr=dsr,
        walk=RNG.uniform(0, 1, n),
        profit_share=RNG.uniform(0, 1, n),
        p_value=RNG.uniform(0.001, 1, n),
        leaky=np.zeros(n, dtype=np.bool_) if leaky is None else leaky,
        unstable=np.zeros(n, dtype=np.bool_),
    )


SET = _diagnostics(np.concatenate([RNG.uniform(0, 0.5, NULL), RNG.uniform(0.9, 1, EDGE)]))
IS_NULL = np.arange(NULL + EDGE) < NULL
HALVES = [np.arange(NULL + EDGE) % 2 == 0, np.arange(NULL + EDGE) % 2 == 1]


def test_the_grid_holds_every_weighting_that_adds_up_to_one() -> None:
    grid = weight_grid(0.25)

    assert grid.shape == (70, 5)  # C(4 + 4, 4)
    assert np.allclose(grid.sum(axis=1), 1.0)
    assert len(weight_grid()) == 10_626
    with pytest.raises(ValueError, match="divide one"):
        weight_grid(0.3)


def test_the_control_that_tells_edges_apart_gets_the_weight() -> None:
    found = calibrate(SET, null=IS_NULL, edge=~IS_NULL, groups=HALVES)
    policy = found.policy

    assert policy.weights[Component.DSR] == max(policy.weights.values())
    assert policy.weights[Component.DSR] >= 0.5  # noise cannot outweigh it and keep them apart
    assert math.isclose(sum(policy.weights.values()), 1.0)
    assert found.power == Rate(tested=EDGE, approved=EDGE)
    assert all(rate.approved == 0 for rate in found.false_positives)
    assert [rate.tested for rate in found.false_positives] == [200, 200]
    assert 0 < policy.fragile_from < policy.robust_from
    assert (policy.cap_not_robust, policy.cap_overfit) == (
        policy.robust_from - 1,
        policy.fragile_from - 1,
    )
    verdicts = SET.verdicts(policy)
    assert (verdicts[~IS_NULL] == Verdict.ROBUST.value).all()


def test_robust_starts_where_the_null_rate_stays_below_five_percent_beyond_doubt() -> None:
    noise = _diagnostics(RNG.uniform(0, 1, NULL + EDGE))  # nothing tells them apart

    found = calibrate(noise, null=IS_NULL, edge=~IS_NULL, groups=HALVES)

    for rate in found.false_positives:
        interval = rate.interval()
        assert interval is not None
        assert interval.high <= 0.05
    assert found.power.rate < 0.1  # what cannot be told apart is hardly ever approved


def test_a_look_ahead_is_never_robust_whatever_it_scores() -> None:
    leaky = np.zeros(NULL + EDGE, dtype=np.bool_)
    leaky[NULL:] = True
    cheat = _diagnostics(SET.dsr, leaky=leaky)

    found = calibrate(cheat, null=IS_NULL, edge=~IS_NULL, groups=HALVES)
    assert found.power.approved == 0


def test_what_cannot_be_calibrated_is_refused() -> None:
    nobody = np.zeros(NULL + EDGE, dtype=np.bool_)

    with pytest.raises(ValueError, match="null tests and tests with an edge"):
        calibrate(SET, null=nobody, edge=~IS_NULL, groups=HALVES)
    with pytest.raises(ValueError, match="at least one group"):
        calibrate(SET, null=IS_NULL, edge=~IS_NULL, groups=[])
    with pytest.raises(ValueError, match="group 0 has 0"):
        calibrate(SET, null=IS_NULL, edge=~IS_NULL, groups=[~IS_NULL])


def test_a_group_too_small_to_show_five_percent_is_refused_before_searching() -> None:
    few = np.arange(NULL + EDGE) < 72  # even with none approved, its upper end is above 5 %

    with pytest.raises(ValueError, match="73 null tests to show 5% beyond doubt; group 1 has 72"):
        calibrate(SET, null=IS_NULL, edge=~IS_NULL, groups=[IS_NULL, few])


@pytest.mark.parametrize("limit", [0.01, 0.05, 0.1, 0.2])
def test_the_tests_needed_are_the_fewest_whose_upper_end_reaches_the_limit(limit: float) -> None:
    needed = null_tests_needed(limit)

    reached = Rate(needed, 0).interval()
    short = Rate(needed - 1, 0).interval()
    assert reached is not None
    assert short is not None
    assert reached.high <= limit < short.high
    assert null_tests_needed() == 73


def test_a_limit_that_is_not_a_rate_is_refused() -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        null_tests_needed(0.0)


def test_null_tests_that_pass_every_control_cannot_be_kept_below_the_limit() -> None:
    perfect = DiagnosticArrays(
        pbo=np.zeros(NULL + EDGE),
        dsr=np.ones(NULL + EDGE),
        walk=np.ones(NULL + EDGE),
        profit_share=np.ones(NULL + EDGE),
        p_value=np.zeros(NULL + EDGE),
        leaky=np.zeros(NULL + EDGE, dtype=np.bool_),
        unstable=np.zeros(NULL + EDGE, dtype=np.bool_),
    )

    with pytest.raises(ValueError, match="no weighting keeps"):
        calibrate(perfect, null=IS_NULL, edge=~IS_NULL, groups=HALVES, step=0.5)


def test_a_rate_without_tests_has_no_share() -> None:
    assert math.isnan(Rate(0, 0).rate)
    assert Rate(0, 0).interval() is None
    assert Rate(10, 1).rate == pytest.approx(0.1)
