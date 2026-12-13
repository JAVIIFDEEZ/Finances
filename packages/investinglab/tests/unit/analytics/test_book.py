"""The decorrelated book: different sources of return, the duplicates kept as variants."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.search import (
    CORRELATION_THRESHOLD,
    MIN_OVERLAP,
    correlations,
    decorrelated_book,
)


@pytest.fixture
def sources() -> dict[str, np.ndarray]:
    """SYNTHETIC returns: A and B almost the same, C apart."""
    rng = np.random.default_rng(0)
    base = rng.normal(0, 0.01, 200)
    return {
        "A": base,
        "B": base + rng.normal(0, 0.0005, 200),
        "C": rng.normal(0, 0.01, 200),
    }


def test_a_clone_is_set_aside_as_a_variant_of_the_better_one(
    sources: dict[str, np.ndarray],
) -> None:
    book = decorrelated_book([sources["A"], sources["B"], sources["C"]], [3.0, 2.0, 1.0])

    assert book.kept == (0, 2)
    assert len(book.variants) == 1
    variant = book.variants[0]
    assert (variant.position, variant.of) == (1, 0)
    assert variant.correlation >= CORRELATION_THRESHOLD
    assert book.variants_of(0) == (variant,)
    assert book.variants_of(2) == ()


def test_the_best_score_heads_the_book_whatever_the_order(
    sources: dict[str, np.ndarray],
) -> None:
    book = decorrelated_book([sources["B"], sources["C"], sources["A"]], [2.0, 1.0, 3.0])

    assert book.kept == (2, 1)
    assert [(v.position, v.of) for v in book.variants] == [(0, 2)]


def test_a_strategy_moving_against_another_is_the_same_source(
    sources: dict[str, np.ndarray],
) -> None:
    book = decorrelated_book([sources["A"], -sources["B"]], [2.0, 1.0])

    assert book.kept == (0,)
    assert book.variants[0].correlation <= -CORRELATION_THRESHOLD


def test_each_variant_hangs_from_the_one_it_clashes_with() -> None:
    rng = np.random.default_rng(1)
    a, c = rng.normal(0, 0.01, 200), rng.normal(0, 0.01, 200)
    series = [a, c, a + rng.normal(0, 0.0004, 200), c + rng.normal(0, 0.0004, 200)]

    book = decorrelated_book(series, [4.0, 3.0, 2.0, 1.0])

    assert book.kept == (0, 1)
    assert [v.position for v in book.variants_of(0)] == [2]
    assert [v.position for v in book.variants_of(1)] == [3]


def test_a_pair_that_cannot_be_measured_does_not_clash() -> None:
    flat = np.zeros(100)
    short = np.linspace(-0.01, 0.01, MIN_OVERLAP - 1)
    gap = np.r_[np.full(50, np.nan), np.linspace(-0.01, 0.01, 50)]

    book = decorrelated_book([flat, flat, short, gap], [4.0, 3.0, 2.0, 1.0])

    assert book.kept == (0, 1, 2, 3)
    assert book.variants == ()
    assert book.unmeasured == 1 + 2 + 3  # every pair compared


def test_the_threshold_decides_what_is_the_same_source() -> None:
    rng = np.random.default_rng(2)
    base = rng.normal(0, 0.01, 300)
    loose = base + rng.normal(0, 0.01, 300)  # correlation near 0.7

    correlation = float(np.corrcoef(base, loose)[0, 1])
    strict = decorrelated_book([base, loose], [2.0, 1.0], threshold=correlation - 0.01)
    lax = decorrelated_book([base, loose], [2.0, 1.0], threshold=correlation + 0.01)

    assert strict.kept == (0,)
    assert lax.kept == (0, 1)


def test_a_score_that_does_not_exist_goes_last(sources: dict[str, np.ndarray]) -> None:
    book = decorrelated_book([sources["B"], sources["A"]], [math.nan, 1.0])

    assert book.kept == (1,)
    assert book.variants[0].position == 0


def test_series_of_different_lengths_are_compared_on_what_they_share(
    sources: dict[str, np.ndarray],
) -> None:
    book = decorrelated_book([sources["A"], sources["B"][:150]], [2.0, 1.0])

    assert book.kept == (0,)


@settings(max_examples=40, deadline=None)
@given(
    st.integers(min_value=1, max_value=8),
    st.integers(min_value=0, max_value=2**32 - 1),
    st.floats(min_value=0.3, max_value=1.0),
)
def test_every_strategy_is_kept_or_a_variant_of_a_kept_one(
    count: int, seed: int, threshold: float
) -> None:
    rng = np.random.default_rng(seed)
    base = rng.normal(0, 0.01, 60)
    series = [
        base * rng.choice([-1, 1]) + rng.normal(0, rng.uniform(0, 0.02), 60) for _ in range(count)
    ]
    scores = list(rng.normal(size=count))

    book = decorrelated_book(series, scores, threshold)

    assert sorted([*book.kept, *(v.position for v in book.variants)]) == list(range(count))
    assert all(v.of in book.kept for v in book.variants)
    assert all(abs(v.correlation) >= threshold for v in book.variants)
    kept_scores = [scores[i] for i in book.kept]
    assert kept_scores == sorted(kept_scores, reverse=True)
    for i, a in enumerate(book.kept):  # no two kept are the same source
        for b in book.kept[i + 1 :]:
            assert abs(np.corrcoef(series[a], series[b])[0, 1]) < threshold


@pytest.mark.parametrize("threshold", [0.0, -0.5, 1.5])
def test_a_threshold_outside_its_range_is_refused(threshold: float) -> None:
    with pytest.raises(ValueError, match="threshold"):
        decorrelated_book([np.zeros(30)], [1.0], threshold)


def test_as_many_series_as_scores() -> None:
    with pytest.raises(ValueError, match="2 series of returns for 1 scores"):
        decorrelated_book([np.zeros(30), np.zeros(30)], [1.0])


def test_nothing_makes_an_empty_book() -> None:
    book = decorrelated_book([], [])

    assert (book.kept, book.variants, book.unmeasured) == ((), (), 0)


def test_the_correlations_are_the_ones_the_book_measures(sources: dict[str, np.ndarray]) -> None:
    flat = np.zeros(200)
    matrix = correlations([sources["A"], sources["B"], flat, sources["C"][: MIN_OVERLAP - 1]])

    assert [matrix[i][i] for i in range(4)] == [1.0] * 4
    assert (
        matrix[0][1] == matrix[1][0] == pytest.approx(np.corrcoef(sources["A"], sources["B"])[0, 1])
    )
    assert matrix[0][1] is not None
    assert matrix[0][1] >= CORRELATION_THRESHOLD  # the clone of the book above
    assert matrix[0][2] is None  # a flat series
    assert matrix[0][3] is None  # too few bars in common
    assert correlations([]) == ()
