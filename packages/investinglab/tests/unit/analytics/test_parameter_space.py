"""A parameter space on SYNTHETIC numbers: its grid and what its Sharpe ratios say (SPP)."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from investinglab.analytics.validation import (
    GridAxis,
    Subsample,
    parameter_grid,
    parameter_spread,
)

SHARPES = st.one_of(st.none(), st.floats(min_value=-5.0, max_value=5.0, allow_nan=False))

# ── The grid ─────────────────────────────────────────────────────────────


def test_whole_values_are_rounded_and_never_repeated() -> None:
    assert GridAxis("window", 14, 40, integer=True).values(4) == (14, 23, 31, 40)
    assert GridAxis("window", 1, 3, integer=True).values(5) == (1, 2, 3)  # 1.5, 2.5: to even


def test_real_values_are_evenly_spaced() -> None:
    assert GridAxis("dev", 1.5, 3.0).values(4) == (1.5, 2.0, 2.5, 3.0)


def test_a_range_must_be_a_range() -> None:
    with pytest.raises(ValueError, match="not a range"):
        GridAxis("x", 2.0, 1.0)
    with pytest.raises(ValueError, match="not a range"):
        GridAxis("x", 0.0, math.inf)


def test_every_combination_the_last_parameter_fastest() -> None:
    axes = [GridAxis("a", 1, 2, integer=True), GridAxis("b", 0.0, 1.0)]

    grid = parameter_grid(axes, points=2)

    assert grid.combos == ((1.0, 0.0), (1.0, 1.0), (2.0, 0.0), (2.0, 1.0))
    assert grid.size == 4
    assert not grid.truncated


def test_cryptoworlds_subsample_strides_through_the_product() -> None:
    axes = [GridAxis(name, 0.0, 1.0) for name in "abc"]

    grid = parameter_grid(axes, points=5, max_combos=7, subsample=Subsample.REGULAR)
    product = list(itertools.product(*(a.values(5) for a in axes)))

    assert grid.size == 125
    assert grid.truncated
    assert list(grid.combos) == [product[int(i * 125 / 7)] for i in range(7)]


def test_a_huge_space_is_never_built() -> None:
    axes = [GridAxis(f"p{i}", 0.0, 1.0) for i in range(40)]

    regular = parameter_grid(axes, points=4, max_combos=3, subsample="regular")
    drawn = parameter_grid(axes, points=4, max_combos=3)

    assert regular.size == drawn.size == 4**40  # past what a 64-bit position holds
    assert regular.combos[0] == (0.0,) * 40
    assert len(drawn.combos) == 3


def test_a_large_space_is_drawn_at_random_in_the_products_order() -> None:
    axes = [GridAxis(f"p{i}", 0.0, 3.0) for i in range(6)]

    grid = parameter_grid(axes, points=4, max_combos=50, seed=7)

    assert grid.truncated
    assert len(set(grid.combos)) == 50  # distinct
    assert list(grid.combos) == sorted(grid.combos)
    assert grid.combos == parameter_grid(axes, points=4, max_combos=50, seed=7).combos
    assert grid.combos != parameter_grid(axes, points=4, max_combos=50, seed=8).combos
    for combo in grid.combos:
        assert all(v in (0.0, 1.0, 2.0, 3.0) for v in combo)


def test_the_draw_does_not_move_parameters_in_lockstep() -> None:
    axes = [GridAxis(f"p{i}", 0.0, 3.0) for i in range(10)]

    regular = np.array(parameter_grid(axes, max_combos=120, subsample="regular").combos)
    drawn = np.array(parameter_grid(axes, max_combos=120).combos)

    assert (regular[:, 2] == regular[:, 4]).all()  # CryptoWorld's stride: a diagonal
    assert (drawn[:, 2] == drawn[:, 4]).mean() < 0.5


def test_another_way_to_subsample_is_refused() -> None:
    with pytest.raises(ValueError, match="sideways"):
        parameter_grid([GridAxis("a", 0.0, 1.0)], subsample="sideways")


def test_a_grid_needs_parameters_points_and_combinations() -> None:
    axis = GridAxis("a", 0.0, 1.0)
    with pytest.raises(ValueError, match="at least one parameter"):
        parameter_grid([])
    with pytest.raises(ValueError, match="two points"):
        parameter_grid([axis], points=1)
    with pytest.raises(ValueError, match="max_combos"):
        parameter_grid([axis], max_combos=0)


@given(st.integers(min_value=1, max_value=4), st.integers(min_value=2, max_value=5))
def test_the_grid_keeps_to_the_ranges(parameters: int, points: int) -> None:
    axes = [GridAxis(f"p{i}", -1.0 * i, 2.0 + i, integer=i % 2 == 0) for i in range(parameters)]

    grid = parameter_grid(axes, points=points, max_combos=10)

    assert len(grid.combos) == min(10, grid.size)
    for combo in grid.combos:
        assert all(a.low <= v <= a.high for a, v in zip(axes, combo, strict=True))


# ── What the Sharpe ratios say ───────────────────────────────────────────


def test_the_median_is_set_against_the_best() -> None:
    spread = parameter_spread([0.2, 1.5, -0.4, 0.6, 0.1])

    assert spread is not None
    assert spread.median == pytest.approx(0.2)
    assert spread.best == 1.5
    assert spread.best_index == 1
    assert spread.gap == pytest.approx(1.3)
    assert spread.optimism == pytest.approx(1.3 / 1.5)
    assert spread.positive_share == pytest.approx(0.8)
    assert spread.p25 == pytest.approx(0.1)
    assert spread.p5 == pytest.approx(float(np.percentile([0.2, 1.5, -0.4, 0.6, 0.1], 5)))


def test_a_combination_that_never_traded_is_no_zero() -> None:
    spread = parameter_spread([None, 0.5, None, -0.1, 0.3])

    assert spread is not None
    assert spread.combos == 5
    assert spread.untraded == 2
    assert spread.median == pytest.approx(0.3)  # of the three measured, not of five
    assert spread.positive_share == pytest.approx(2 / 5)  # it counts, and is not positive


def test_the_first_best_wins_a_tie() -> None:
    spread = parameter_spread([0.4, 0.9, 0.9])

    assert spread is not None
    assert spread.best_index == 1


def test_the_optimism_of_a_best_of_zero_is_undefined() -> None:
    spread = parameter_spread([0.0, -0.5, -1.0])

    assert spread is not None
    assert spread.gap == pytest.approx(0.5)
    assert spread.optimism is None


def test_fewer_than_two_measured_say_nothing() -> None:
    assert parameter_spread([]) is None
    assert parameter_spread([None, 0.4, None]) is None


def test_a_sharpe_ratio_must_be_finite() -> None:
    with pytest.raises(ValueError, match="finite"):
        parameter_spread([0.1, math.nan])


@given(st.lists(SHARPES, min_size=2, max_size=40))
def test_the_best_is_never_below_the_median(sharpes: list[float | None]) -> None:
    spread = parameter_spread(sharpes)

    if sum(s is not None for s in sharpes) < 2:
        assert spread is None
        return
    assert spread is not None
    assert spread.p5 <= spread.p25 <= spread.median <= spread.best
    assert spread.gap >= 0
    assert 0.0 <= spread.positive_share <= 1.0
    assert spread.sharpes[spread.best_index] == spread.best
