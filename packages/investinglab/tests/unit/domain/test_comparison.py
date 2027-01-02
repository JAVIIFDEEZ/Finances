"""Strategies compared in pairs on SYNTHETIC returns: correlations, differences and the leader."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.search import CLASSICS, correlations
from investinglab.analytics.validation import holm, sharpe_difference
from investinglab.domain import (
    BacktestResult,
    DomainError,
    StrategyComparison,
    StrategyPair,
    compare_strategies,
)
from investinglab.domain.strategy import backtest_strategy
from support.factories import gbm_prices, make_series

BARS = 1000


@pytest.fixture(scope="module")
def templates() -> list[BacktestResult]:
    """Backtests of SYNTHETIC bars: only their shape is borrowed."""
    series = make_series(gbm_prices(BARS, seed=11))
    names = ["sma_crossover", "rsi_reversal", "ema_trend", "macd_crossover"]
    return [backtest_strategy(series, CLASSICS[name]) for name in names]


def _with(template: BacktestResult, returns: np.ndarray) -> BacktestResult:
    """``template`` whose returns bar by bar are ``returns`` (SYNTHETIC)."""
    capital = template.config.initial_capital
    equity = pd.Series(capital * np.cumprod(1.0 + returns), index=template.equity.index)
    return replace(template, equity=equity)


def _draws(seed: int, means: list[float], correlation: float = 0.3) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    size = len(means)
    shocks = rng.multivariate_normal(
        np.zeros(size), np.full((size, size), correlation) + (1 - correlation) * np.eye(size), BARS
    )
    return [m + 0.01 * shocks[:, i] for i, m in enumerate(means)]


def test_each_pair_is_compared_and_corrected_for_the_others(
    templates: list[BacktestResult],
) -> None:
    draws = _draws(1, [0.0015, 0.0002, 0.0001])
    results = [_with(t, r) for t, r in zip(templates, draws, strict=False)]

    comparison = compare_strategies(results)

    assert isinstance(comparison, StrategyComparison)
    assert [(p.first, p.second) for p in comparison.pairs] == [(0, 1), (0, 2), (1, 2)]
    assert comparison.bars == BARS
    assert comparison.level == 0.05
    matrix = correlations(draws)
    differences = [
        sharpe_difference(draws[i], draws[j], periods_per_year=252.0)
        for i, j in [(0, 1), (0, 2), (1, 2)]
    ]
    family = holm([d.p_value for d in differences if d is not None])
    for pair, difference, adjusted in zip(
        comparison.pairs, differences, family.adjusted, strict=True
    ):
        assert pair.correlation == pytest.approx(matrix[pair.first][pair.second])
        assert pair.difference is not None
        assert difference is not None
        found = (pair.difference.point, pair.difference.standard_error, pair.difference.p_value)
        assert found == pytest.approx(
            (difference.point, difference.standard_error, difference.p_value)
        )
        assert pair.adjusted_p is not None
        assert pair.adjusted_p == pytest.approx(adjusted)
        assert pair.adjusted_p >= pair.difference.p_value  # charged for the others
    assert comparison.untested == 0


def test_a_strategy_leads_only_when_it_beats_every_other_beyond_noise(
    templates: list[BacktestResult],
) -> None:
    strong = _draws(2, [0.0025, 0.0, -0.0003])
    leading = compare_strategies([_with(t, r) for t, r in zip(templates, strong, strict=False)])

    assert leading.leader == 0
    assert leading.pairs[0].better == 0
    assert leading.pairs[1].better == 0

    alike = _draws(3, [0.0004, 0.0004, 0.0004])
    tied = compare_strategies([_with(t, r) for t, r in zip(templates, alike, strict=False)])

    assert tied.leader is None  # a ranking would still name a first
    assert all(p.better is None for p in tied.pairs)


def test_the_most_diversifying_pair_moves_together_least(
    templates: list[BacktestResult],
) -> None:
    rng = np.random.default_rng(4)
    base = rng.normal(0.0005, 0.01, BARS)
    twin = base + rng.normal(0, 0.002, BARS)
    apart = rng.normal(0.0005, 0.01, BARS)
    results = [_with(templates[0], base), _with(templates[1], twin), _with(templates[2], apart)]

    comparison = compare_strategies(results)

    pair = comparison.most_diversifying
    assert pair is not None
    assert {pair.first, pair.second} != {0, 1}
    assert pair.correlation is not None
    assert abs(pair.correlation) < 0.2
    assert comparison.pairs[0].correlation is not None
    assert comparison.pairs[0].correlation > 0.9


def test_a_strategy_that_never_moved_is_compared_with_nothing(
    templates: list[BacktestResult],
) -> None:
    moving = _draws(5, [0.0005])[0]
    results = [_with(templates[0], moving), _with(templates[1], np.zeros(BARS))]

    comparison = compare_strategies(results)

    (pair,) = comparison.pairs
    assert pair == StrategyPair(0, 1, None, None, None, significant=False)
    assert pair.better is None
    assert comparison.untested == 1
    assert comparison.leader is None
    assert comparison.most_diversifying is None


def test_only_the_bars_every_strategy_has_count(templates: list[BacktestResult]) -> None:
    a, b = _draws(6, [0.0008, 0.0002])
    late = _with(templates[1], b)
    late = replace(late, equity=late.equity.iloc[100:])

    comparison = compare_strategies([_with(templates[0], a), late])

    assert comparison.bars == BARS - 100
    assert comparison.pairs[0].difference is not None
    assert comparison.pairs[0].difference.observations == BARS - 100


def test_the_real_backtests_of_classics_compare(templates: list[BacktestResult]) -> None:
    comparison = compare_strategies(templates[:3])

    assert len(comparison.pairs) == 3
    for pair in comparison.pairs:
        assert pair.difference is None or math.isfinite(pair.difference.point)


@pytest.mark.parametrize("count", [1, 5])
def test_two_to_four_strategies_are_compared(templates: list[BacktestResult], count: int) -> None:
    results = [*templates, *templates][:count]
    with pytest.raises(DomainError, match="2 to 4"):
        compare_strategies(results)


def test_a_strategy_is_not_compared_with_itself(templates: list[BacktestResult]) -> None:
    with pytest.raises(DomainError, match="itself"):
        compare_strategies([templates[0], templates[0]])


def test_strategies_on_different_markets_are_not_compared(
    templates: list[BacktestResult],
) -> None:
    other = backtest_strategy(
        make_series(gbm_prices(BARS, seed=12), symbol="OTHER.MC"), CLASSICS["rsi_reversal"]
    )
    with pytest.raises(DomainError, match="one instrument"):
        compare_strategies([templates[0], other])


def test_a_level_outside_its_range_is_refused(templates: list[BacktestResult]) -> None:
    with pytest.raises(DomainError, match="level"):
        compare_strategies(templates[:2], level=1.0)
    with pytest.raises(DomainError, match="confidence"):
        compare_strategies(templates[:2], confidence=0.0)
