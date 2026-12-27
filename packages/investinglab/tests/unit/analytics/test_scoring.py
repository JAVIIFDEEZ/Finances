"""What probabilistic calls are worth: skill, reliability and the value of following them."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.stats import ttest_1samp

from investinglab.analytics.scoring import (
    MIN_SCORED,
    base_rates,
    brier_skill,
    follow,
    reliability,
)


def test_the_base_rate_knows_only_what_came_before() -> None:
    found = base_rates([1, 1, 0, 1])

    # Laplace: one half before anything, then (events + 1) / (seen + 2)
    assert found.tolist() == pytest.approx([1 / 2, 2 / 3, 3 / 4, 3 / 5])
    assert base_rates([]).size == 0
    assert base_rates([True, False]).tolist() == pytest.approx([1 / 2, 2 / 3])


def test_the_base_rate_never_reaches_certainty() -> None:
    found = base_rates(np.ones(50, dtype=bool))

    assert np.all((found > 0) & (found < 1))


def test_brier_scores_the_model_against_its_reference() -> None:
    probabilities = [0.9, 0.2, 0.8, 0.3]
    outcomes = [1, 0, 1, 0]
    reference = [0.5, 0.5, 0.5, 0.5]

    found = brier_skill(probabilities, outcomes, reference)

    assert found is not None
    assert found.calls == 4
    assert found.brier == pytest.approx((0.01 + 0.04 + 0.04 + 0.09) / 4)
    assert found.reference == pytest.approx(0.25)
    assert found.skill == pytest.approx(1 - found.brier / 0.25)
    differences = np.array([0.25 - 0.01, 0.25 - 0.04, 0.25 - 0.04, 0.25 - 0.09])
    expected = ttest_1samp(differences, 0.0, alternative="greater")
    assert found.test.mean == pytest.approx(differences.mean())
    assert found.test.statistic == pytest.approx(expected.statistic)
    assert found.test.p_value == pytest.approx(expected.pvalue)


def test_a_model_worse_than_its_reference_has_negative_skill() -> None:
    found = brier_skill([0.1, 0.8], [1, 0], [0.5, 0.5])

    assert found is not None
    assert found.skill is not None
    assert found.skill < 0
    assert found.test.mean < 0
    assert found.test.p_value is not None
    assert found.test.p_value > 0.5


def test_too_few_or_identical_differences_have_no_test() -> None:
    one = brier_skill([0.7], [1], [0.5])
    same = brier_skill([0.7, 0.7], [1, 1], [0.5, 0.5])  # the same difference twice

    assert one is not None
    assert one.calls < MIN_SCORED
    assert (one.test.statistic, one.test.p_value) == (None, None)
    assert same is not None
    assert (same.test.statistic, same.test.p_value) == (None, None)
    assert brier_skill([], [], []) is None


def test_a_reference_without_error_leaves_no_skill_to_measure() -> None:
    found = brier_skill([0.5, 0.5], [1, 0], [1.0, 0.0])

    assert found is not None
    assert found.reference == 0.0
    assert found.skill is None


@pytest.mark.parametrize(
    ("probabilities", "outcomes", "reference"),
    [
        ([0.5], [1], [0.5, 0.5]),
        ([1.2], [1], [0.5]),
        ([math.nan], [1], [0.5]),
        ([0.5], [2], [0.5]),
    ],
)
def test_scores_need_aligned_probabilities_and_binary_outcomes(
    probabilities: list[float], outcomes: list[int], reference: list[float]
) -> None:
    with pytest.raises(ValueError, match=r"length|probability|outcome"):
        brier_skill(probabilities, outcomes, reference)


def test_each_band_says_how_often_the_event_happened_in_it() -> None:
    probabilities = [0.05, 0.15, 0.55, 0.65, 0.7, 1.0]
    outcomes = [0, 0, 1, 0, 1, 1]

    found = reliability(probabilities, outcomes)

    edges = [edge for band in found for edge in (band.low, band.high)]
    assert edges == pytest.approx([0.0, 0.2, 0.4, 0.6, 0.6, 0.8, 0.8, 1.0])
    assert [b.calls for b in found] == [2, 1, 2, 1]  # the empty band is left out; 1.0 is the last
    first = found[0]
    assert first.mean_probability == pytest.approx(0.1)
    assert first.frequency.point == 0.0
    assert first.frequency.low == 0.0
    assert first.frequency.high > 0  # Wilson: two calls cannot rule out a rate above zero
    assert found[2].frequency.point == pytest.approx(0.5)


def test_reliability_needs_a_band_and_aligned_arrays() -> None:
    with pytest.raises(ValueError, match="bins"):
        reliability([0.5], [1], bins=0)
    with pytest.raises(ValueError, match="length"):
        reliability([0.5, 0.6], [1])
    assert reliability([], []) == ()


def test_following_calls_goes_long_on_up_and_short_on_down() -> None:
    directions = [1, -1, 1, -1]
    changes = [0.02, -0.01, -0.005, 0.01]

    found = follow(directions, changes)

    assert found is not None
    gained = np.array([0.02, 0.01, -0.005, -0.01])
    assert found.calls == 4
    assert found.followed.mean == pytest.approx(gained.mean())
    assert found.held == pytest.approx(np.mean(changes))
    assert found.excess.mean == pytest.approx(gained.mean() - np.mean(changes))
    expected = ttest_1samp(gained - np.array(changes), 0.0, alternative="greater")
    assert found.excess.statistic == pytest.approx(expected.statistic)
    assert found.excess.p_value == pytest.approx(expected.pvalue)
    assert found.break_even == pytest.approx(gained.mean())


def test_following_calls_that_lose_breaks_even_at_no_cost() -> None:
    found = follow([1, 1], [-0.01, -0.02])

    assert found is not None
    assert found.followed.mean < 0
    assert found.break_even is None
    assert follow([], []) is None


@pytest.mark.parametrize(
    ("directions", "changes"), [([1], [0.01, 0.02]), ([0], [0.01]), ([1], [math.inf])]
)
def test_following_needs_sides_and_finite_returns(
    directions: list[int], changes: list[float]
) -> None:
    with pytest.raises(ValueError, match=r"length|direction|finite"):
        follow(directions, changes)


def test_without_edge_the_skill_test_rarely_rejects() -> None:
    # SYNTHETIC: coin-flip outcomes and probabilities that know nothing about them
    rng = np.random.default_rng(7)
    rejected = 0
    trials = 400
    for _ in range(trials):
        outcomes = rng.random(60) < 0.5
        probabilities = np.clip(rng.normal(0.5, 0.1, 60), 0.0, 1.0)
        found = brier_skill(probabilities, outcomes, base_rates(outcomes))
        assert found is not None
        rejected += found.test.p_value is not None and found.test.p_value < 0.05
    assert rejected / trials <= 0.08  # about 5 %, with room for 400 draws
