"""Properties of the significance tests and the purged splits, on SYNTHETIC inputs."""

from __future__ import annotations

import itertools

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.validation import (
    benjamini_hochberg,
    gap,
    holm,
    probabilistic_sharpe_ratio,
    purged_splits,
    sharpe_difference,
    wilson_interval,
)


@settings(max_examples=200, deadline=None)
@given(
    n=st.integers(20, 3_000),
    k=st.integers(2, 10),
    horizon=st.integers(0, 50),
    embargo=st.floats(0.0, 0.2),
)
def test_no_training_row_reaches_into_its_test(
    n: int, k: int, horizon: int, embargo: float
) -> None:
    if n // (k + 1) < 1:
        return
    splits = purged_splits(n, k, horizon=horizon, embargo=embargo)
    left_out = gap(n, horizon=horizon, embargo=embargo)

    tests = [s.test for s in splits]
    for split in splits:
        assert split.train[0] == 0  # an expanding window
        assert split.train[-1] + left_out < split.test[0]  # the gap, at least
        assert np.all(np.diff(split.test) == 1)  # a contiguous test
    for earlier, later in itertools.pairwise(tests):
        assert earlier[-1] < later[0]  # tests do not overlap


@settings(max_examples=200, deadline=None)
@given(trials=st.integers(1, 5_000), share=st.floats(0.0, 1.0), confidence=st.floats(0.5, 0.999))
def test_a_wilson_interval_holds_its_point_inside_zero_and_one(
    trials: int, share: float, confidence: float
) -> None:
    interval = wilson_interval(round(share * trials), trials, confidence=confidence)

    assert interval is not None
    assert 0.0 <= interval.low <= interval.point <= interval.high <= 1.0


@settings(max_examples=200, deadline=None)
@given(p_values=st.lists(st.floats(0.0, 1.0), max_size=40), fdr=st.floats(0.01, 0.5))
def test_a_smaller_p_value_survives_whenever_a_larger_one_does(
    p_values: list[float], fdr: float
) -> None:
    found = benjamini_hochberg(p_values, fdr=fdr)

    survivors = [p for p, kept in zip(p_values, found.significant, strict=True) if kept]
    fallen = [p for p, kept in zip(p_values, found.significant, strict=True) if not kept]
    if survivors and fallen:
        assert max(survivors) <= min(fallen)
    assert all(p <= found.threshold for p in survivors)


@settings(max_examples=100, deadline=None)
@given(seed=st.integers(0, 2**16), drift=st.floats(-0.003, 0.003))
def test_the_psr_is_a_probability_that_falls_as_the_benchmark_rises(
    seed: int, drift: float
) -> None:
    returns = np.random.default_rng(seed).normal(drift, 0.01, 300)

    low = probabilistic_sharpe_ratio(returns, periods_per_year=252, benchmark=-1.0)
    high = probabilistic_sharpe_ratio(returns, periods_per_year=252, benchmark=1.0)

    assert 0.0 <= high <= low <= 1.0


@settings(max_examples=100, deadline=None)
@given(
    seed=st.integers(0, 2**32 - 1),
    size=st.integers(20, 300),
    drift=st.floats(-0.002, 0.002),
)
def test_a_sharpe_difference_is_antisymmetric_and_its_interval_holds_its_point(
    seed: int, size: int, drift: float
) -> None:
    rng = np.random.default_rng(seed)
    a = rng.normal(drift, 0.01, size)
    b = rng.normal(0.0, 0.02, size)

    ab = sharpe_difference(a, b, periods_per_year=252.0)
    ba = sharpe_difference(b, a, periods_per_year=252.0)

    assert ab is not None
    assert ba is not None
    assert ab.low < ab.point < ab.high
    assert 0.0 <= ab.p_value <= 1.0
    assert np.isclose(ab.point, -ba.point)
    assert np.isclose(ab.standard_error, ba.standard_error)
    if abs(ab.p_value - 0.05) > 1e-9:  # the interval at 95 % is the test at 5 %
        assert ab.excludes_zero == (ab.p_value < 0.05)


@settings(max_examples=200, deadline=None)
@given(st.lists(st.floats(0.0, 1.0), max_size=12))
def test_holm_never_charges_less_than_the_p_value_and_keeps_the_smallest_first(
    p_values: list[float],
) -> None:
    tests = holm(p_values, level=0.05)

    for raw, adjusted in zip(tests.p_values, tests.adjusted, strict=True):
        assert raw <= adjusted <= 1.0
    for i, j in itertools.permutations(range(len(p_values)), 2):
        if tests.p_values[i] < tests.p_values[j] and tests.significant[j]:
            assert tests.significant[i]
