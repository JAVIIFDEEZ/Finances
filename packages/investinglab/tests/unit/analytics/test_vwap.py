"""Anchored VWAP and its volume-weighted dispersion (ADR-0073)."""

from __future__ import annotations

import numpy as np
import pytest

from investinglab.analytics.vwap import anchored_vwap


def test_the_vwap_is_the_running_average_price_weighted_by_size() -> None:
    running = anchored_vwap([10.0, 20.0, 30.0], [1.0, 3.0, 0.0])

    assert running.vwap == pytest.approx([10.0, 17.5, 17.5])
    assert running.volume == pytest.approx([1.0, 4.0, 4.0])
    # Dispersion of 10 (weight 1) and 20 (weight 3) around 17.5.
    assert running.sigma == pytest.approx([0.0, np.sqrt(0.25 * 7.5**2 + 0.75 * 2.5**2), 4.330127])


def test_the_sums_restart_where_the_group_changes() -> None:
    running = anchored_vwap([10.0, 20.0, 30.0, 50.0], [1.0, 1.0, 1.0, 1.0], ["a", "a", "b", "b"])

    assert running.vwap == pytest.approx([10.0, 15.0, 30.0, 40.0])
    assert running.volume == pytest.approx([1.0, 2.0, 1.0, 2.0])
    assert running.sigma == pytest.approx([0.0, 5.0, 0.0, 10.0])


def test_nothing_is_paid_before_the_first_size() -> None:
    running = anchored_vwap([10.0, 12.0, 14.0], [0.0, 2.0, 2.0])

    assert np.isnan(running.vwap[0])
    assert np.isnan(running.sigma[0])
    assert running.vwap[1:] == pytest.approx([12.0, 13.0])


def test_the_dispersion_is_the_weighted_standard_deviation() -> None:
    rng = np.random.default_rng(3)
    prices = 100 + rng.normal(0, 2, 500)
    sizes = rng.exponential(1, 500)

    running = anchored_vwap(prices, sizes)

    mean = np.average(prices, weights=sizes)
    assert running.vwap[-1] == pytest.approx(mean)
    assert running.sigma[-1] == pytest.approx(
        np.sqrt(np.average((prices - mean) ** 2, weights=sizes))
    )


def test_large_prices_with_small_moves_keep_their_dispersion() -> None:
    # Squaring 100,000 would leave nothing of a cent's move without centring the prices.
    prices = 100_000 + np.array([0.0, 0.01, 0.02, 0.01])
    running = anchored_vwap(prices, np.ones(4))

    assert running.vwap[-1] == pytest.approx(100_000.01)
    assert running.sigma[-1] == pytest.approx(np.std(prices), rel=1e-6)


def test_an_empty_input_gives_empty_arrays() -> None:
    running = anchored_vwap([], [], [])

    assert running.vwap.size == running.sigma.size == running.volume.size == 0


@pytest.mark.parametrize(
    ("prices", "sizes", "groups", "message"),
    [
        ([1.0, 2.0], [1.0], None, "equally long"),
        ([[1.0]], [[1.0]], None, "one-dimensional"),
        ([1.0, -2.0], [1.0, 1.0], None, "finite and positive"),
        ([1.0, np.nan], [1.0, 1.0], None, "finite and positive"),
        ([1.0, 2.0], [1.0, -1.0], None, "non-negative"),
        ([1.0, 2.0], [1.0, np.inf], None, "non-negative"),
        ([1.0, 2.0], [1.0, 1.0], [1], "as long as prices"),
    ],
)
def test_invalid_inputs_are_refused(
    prices: list[float], sizes: list[float], groups: list[int] | None, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        anchored_vwap(prices, sizes, groups)
