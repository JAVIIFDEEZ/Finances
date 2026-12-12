"""What a model's accuracy owes each group of its features, out of sample."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from hypothesis.extra.numpy import arrays

from investinglab.analytics.importance import (
    absolute_correlations,
    cluster_columns,
    cluster_importance,
    permutation_drops,
)


class FirstColumn:
    """A model that predicts up when the first feature is positive."""

    def predict(self, rows: np.ndarray, /) -> np.ndarray:
        found: np.ndarray = (rows[:, 0] > 0).astype(int)
        return found


def _rows(n: int = 300, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """SYNTHETIC features: a signal, a copy of it, and noise; the target is the signal's sign."""
    rng = np.random.default_rng(seed)
    signal = rng.normal(size=n)
    rows = np.column_stack([signal, signal + rng.normal(0, 0.1, n), rng.normal(size=n)])
    return rows, (signal > 0).astype(int)


def test_correlations_use_the_rows_each_pair_knows() -> None:
    rows, _ = _rows()
    rows[:10, 2] = np.nan

    found = absolute_correlations(rows)

    assert np.isfinite(found).all()
    assert found[0, 1] > 0.99
    assert found[0, 2] < 0.2
    assert np.allclose(found, found.T)
    assert np.allclose(np.diag(found), 1.0)


def test_a_constant_or_a_pair_without_rows_correlates_with_nothing() -> None:
    rows = np.array([[1.0, 5.0, np.nan], [2.0, 5.0, np.nan], [3.0, 5.0, 1.0], [4.0, 5.0, 2.0]])

    found = absolute_correlations(rows)

    assert found[0, 1] == 0.0  # a constant
    assert found[0, 2] == 0.0  # two rows in common


def test_correlated_columns_are_grouped_and_the_rest_alone() -> None:
    rows, _ = _rows()

    assert cluster_columns(rows) == ((0, 1), (2,))
    assert cluster_columns(rows, threshold=1.0) == ((0,), (1,), (2,))
    assert cluster_columns(np.empty((5, 0))) == ()


def test_shuffling_what_the_model_reads_costs_accuracy_and_the_rest_nothing() -> None:
    rows, targets = _rows()
    clusters = cluster_columns(rows)

    drops = permutation_drops(FirstColumn(), rows, targets, clusters, rng=np.random.default_rng(1))

    assert drops[0] > 0.3
    assert drops[1] == 0.0
    assert permutation_drops(
        FirstColumn(), rows[:0], targets[:0], clusters, rng=np.random.default_rng(1)
    ).tolist() == [0.0, 0.0]


def test_a_group_is_shuffled_with_one_permutation() -> None:
    rows, _ = _rows()
    copy = np.column_stack([rows[:, 0], rows[:, 0]])

    class Agree:
        def predict(self, x: np.ndarray, /) -> np.ndarray:
            found: np.ndarray = (x[:, 0] == x[:, 1]).astype(int)
            return found

    drops = permutation_drops(
        Agree(), copy, np.ones(len(copy)), ((0, 1),), rng=np.random.default_rng(2)
    )

    assert drops.tolist() == [0.0]  # shuffled together, the two columns still agree


def test_the_importance_has_an_error_between_stretches_and_survives_the_correction() -> None:
    drops = np.array([[0.20, 0.01, -0.02], [0.22, -0.01, 0.0], [0.18, 0.02, -0.01]])

    found = cluster_importance(["a", "b", "c", "d"], ((0, 1), (2,), (3,)), drops)

    assert [row.name for row in found] == ["a", "c", "d"]
    best = found[0]
    assert best.columns == ("a", "b")
    assert best.importance == pytest.approx(0.2)
    assert best.std_error == pytest.approx(0.02 / np.sqrt(3))
    assert best.p_value is not None
    assert best.p_value < 0.01
    assert best.significant
    assert not found[2].significant


def test_what_cannot_be_tested_has_no_p_value_and_is_never_significant() -> None:
    one = cluster_importance(["a"], ((0,),), [[0.3]])
    agreeing = cluster_importance(["a"], ((0,),), [[0.3], [0.3]])

    assert one[0].std_error is None
    assert one[0].p_value is None
    assert agreeing[0].std_error == 0.0
    assert agreeing[0].p_value is None
    assert not one[0].significant
    assert not agreeing[0].significant
    assert cluster_importance(["a"], ((0,),), np.empty((0, 1))) == ()


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: absolute_correlations([1.0, 2.0]), "rows by columns"),
        (lambda: cluster_columns(np.ones((3, 2)), threshold=0.0), r"in \(0, 1\]"),
        (
            lambda: permutation_drops(
                FirstColumn(), np.ones((3, 2)), [1, 0], ((0,),), rng=np.random.default_rng(0)
            ),
            "one target per row",
        ),
        (
            lambda: permutation_drops(
                FirstColumn(), np.ones((3, 2)), [1, 0, 1], ((5,),), rng=np.random.default_rng(0)
            ),
            "outside the 2",
        ),
        (
            lambda: permutation_drops(
                FirstColumn(),
                np.ones((3, 2)),
                [1, 0, 1],
                ((0,),),
                rng=np.random.default_rng(0),
                permutations=0,
            ),
            "at least one shuffle",
        ),
        (lambda: cluster_importance(["a"], ((0,),), [[0.1, 0.2]]), "one column per group"),
        (lambda: cluster_importance(["a"], ((1,),), [[0.1]]), "outside the 1 named"),
    ],
)
def test_what_is_not_an_input_is_refused(call: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        call()  # type: ignore[operator]


@given(
    rows=arrays(np.float64, (12, 4), elements=st.floats(-10, 10)),
    threshold=st.floats(0.05, 1.0),
)
def test_every_column_is_in_exactly_one_group(rows: np.ndarray, threshold: float) -> None:
    groups = cluster_columns(rows, threshold=threshold)

    assert sorted(column for group in groups for column in group) == [0, 1, 2, 3]
    correlations = absolute_correlations(rows)
    for first in groups:
        for second in groups:
            if first is not second:
                assert all(correlations[i, j] < threshold for i in first for j in second)
    shuffled = cluster_columns(rows[:, ::-1], threshold=threshold)
    assert {frozenset(3 - column for column in group) for group in shuffled} == set(
        map(frozenset, groups)
    )


def test_a_column_that_links_two_groups_joins_them() -> None:
    first = np.tile([1.0, -1.0], 10)
    second = np.tile([1.0, 1.0, -1.0, -1.0], 5)

    assert cluster_columns(np.column_stack([first, second, first + second])) == ((0, 1, 2),)
