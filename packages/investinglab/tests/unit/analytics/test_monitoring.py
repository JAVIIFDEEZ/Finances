"""Whether live calls hit as often as they promised: the exact test and the independent spans."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from scipy.stats import binom

from investinglab.analytics.monitoring import (
    independent,
    poisson_binomial_cdf,
    shortfall,
)


def _enumerated(successes: int, chances: list[float]) -> float:
    """The chance of at most ``successes``, adding up every outcome."""
    total = 0.0
    for outcome in itertools.product((0, 1), repeat=len(chances)):
        if sum(outcome) <= successes:
            total += math.prod(
                p if hit else 1.0 - p for hit, p in zip(outcome, chances, strict=True)
            )
    return total


@given(
    chances=st.lists(st.floats(0.0, 1.0), min_size=1, max_size=8),
    successes=st.integers(-1, 9),
)
def test_the_distribution_is_every_outcome_added_up(chances: list[float], successes: int) -> None:
    assert poisson_binomial_cdf(successes, chances) == pytest.approx(
        _enumerated(successes, chances), abs=1e-12
    )


@given(trials=st.integers(1, 300), chance=st.floats(0.0, 1.0), share=st.floats(0.0, 1.0))
def test_with_one_chance_it_is_the_binomial(trials: int, chance: float, share: float) -> None:
    successes = round(share * trials)
    assert poisson_binomial_cdf(successes, [chance] * trials) == pytest.approx(
        float(binom.cdf(successes, trials, chance)), abs=1e-9
    )


def test_the_ends_are_certain() -> None:
    assert poisson_binomial_cdf(-1, [0.5, 0.5]) == 0.0
    assert poisson_binomial_cdf(2, [0.5, 0.5]) == 1.0
    assert poisson_binomial_cdf(0, []) == 1.0


@pytest.mark.parametrize("chances", [[0.5, 1.5], [-0.1], [math.nan], [math.inf]])
def test_a_chance_outside_zero_and_one_is_refused(chances: list[float]) -> None:
    with pytest.raises(ValueError, match="probability"):
        poisson_binomial_cdf(0, chances)


def test_a_shortfall_counts_and_compares_with_each_promise() -> None:
    found = shortfall([True, False, True, False], [0.9, 0.9, 0.5, 0.5])

    assert found is not None
    assert (found.trials, found.successes) == (4, 2)
    assert found.rate == 0.5
    assert found.expected == pytest.approx(0.7)
    assert found.gap == pytest.approx(-0.2)
    assert found.p_value == pytest.approx(_enumerated(2, [0.9, 0.9, 0.5, 0.5]))
    assert found.interval.observations == 4
    assert found.interval.low < 0.5 < found.interval.high


def test_one_promise_serves_every_trial() -> None:
    found = shortfall([True] * 3 + [False] * 7, 0.6)

    assert found is not None
    assert found.expected == pytest.approx(0.6)
    assert found.p_value == pytest.approx(float(binom.cdf(3, 10, 0.6)))


def test_nothing_measured_is_no_shortfall() -> None:
    assert shortfall([], 0.6) is None


def test_promises_of_another_length_are_refused() -> None:
    with pytest.raises(ValueError, match="broadcast"):
        shortfall([True, False], [0.5, 0.5, 0.5])


def test_fifteen_points_below_with_ten_calls_is_luck_a_sixth_of_the_time() -> None:
    """What CryptoWorld's fixed gap calls drift, the test calls chance."""
    found = shortfall([True] * 4 + [False] * 6, 0.6)

    assert found is not None
    assert found.p_value == pytest.approx(0.1662, abs=1e-4)
    assert not found.below(0.05)


def test_six_points_below_with_a_thousand_calls_is_beyond_doubt() -> None:
    """And what it calls stable, the test does not."""
    found = shortfall([True] * 520 + [False] * 480, 0.58)

    assert found is not None
    assert found.gap == pytest.approx(-0.06)
    assert found.p_value < 1e-3
    assert found.below(0.01)


def test_overlapping_spans_are_thinned_and_touching_ones_kept() -> None:
    starts = [0, 1, 2, 5, 6, 10]
    ends = [5, 6, 7, 10, 11, 15]

    assert independent(starts, ends).tolist() == [0, 3, 5]


def test_spans_are_taken_in_time_whatever_their_order() -> None:
    assert independent([10, 0, 5], [15, 5, 10]).tolist() == [1, 2, 0]


def test_nothing_to_thin() -> None:
    assert independent([], []).tolist() == []


def test_spans_of_another_length_or_backwards_are_refused() -> None:
    with pytest.raises(ValueError, match="differ in length"):
        independent([0, 1], [1])
    with pytest.raises(ValueError, match="ends before"):
        independent([5], [4])


@given(spans=st.lists(st.tuples(st.integers(0, 50), st.integers(0, 10)), min_size=0, max_size=30))
def test_the_spans_kept_never_overlap_and_every_other_one_overlaps_them(
    spans: list[tuple[int, int]],
) -> None:
    starts = np.array([start for start, _ in spans], dtype=np.int64)
    ends = starts + np.array([length for _, length in spans], dtype=np.int64)
    kept = independent(starts, ends).tolist()

    for earlier, later in itertools.pairwise(kept):
        assert starts[later] >= ends[earlier]
    for position in set(range(len(spans))) - set(kept):
        assert any(starts[chosen] <= starts[position] < ends[chosen] for chosen in kept), (
            "a span left out overlaps one kept that started no later"
        )
