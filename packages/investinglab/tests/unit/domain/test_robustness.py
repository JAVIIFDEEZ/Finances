"""The robustness of backtests on SYNTHETIC series: paths, bootstrap, deflation, PBO and
permutations (ADR-0053)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.search import (
    Block,
    Leg,
    Operator,
    Slope,
    StrategySpec,
    Threshold,
)
from investinglab.analytics.validation import bootstrap_trades
from investinglab.domain import (
    DomainError,
    PermutationTest,
    PriceAdjustment,
    PriceSeries,
    backtest_strategy,
    deflated_sharpe,
    overfitting,
    permutation_test,
)
from investinglab.domain.strategy import _permuted
from support.factories import gbm_prices, make_series

RSI = Leg("RSI", {"window": 14})
MOMENTUM = StrategySpec(
    entry=Block((Slope(Leg("PRICE"), Operator.RISING, 1),)),
    exit=Block((Slope(Leg("PRICE"), Operator.FALLING, 1),)),
)


def _swing(low: float, high: float) -> StrategySpec:
    return StrategySpec(
        entry=Block((Threshold(RSI, Operator.LT, low),)),
        exit=Block((Threshold(RSI, Operator.GT, high),)),
    )


def _autocorrelated(n: int, phi: float, *, seed: int) -> PriceSeries:
    """SYNTHETIC bars whose returns follow an AR(1); each opens at the previous close."""
    rng = np.random.default_rng(seed)
    shocks = rng.normal(0.0, 0.015, n)
    steps = np.zeros(n)
    for t in range(1, n):
        steps[t] = phi * steps[t - 1] + shocks[t]
    return _bars(100.0 * np.exp(np.cumsum(steps)))


def _bars(close: np.ndarray) -> PriceSeries:
    """SYNTHETIC bars on ``close``: each opens at the previous close."""
    opens = np.concatenate(([close[0]], close[:-1]))
    base = make_series(close)
    frame = pd.DataFrame(
        {
            "open": opens,
            "high": np.maximum(opens, close) * 1.002,
            "low": np.minimum(opens, close) * 0.998,
            "close": close,
            "volume": np.linspace(1.0, 2.0, close.size),
        },
        index=base.bars.index,
    )
    return base.with_bars(frame)


SERIES = make_series(gbm_prices(400, sigma=0.35, seed=5), ohlc=True)
SEARCH = [
    backtest_strategy(SERIES, _swing(low, high))
    for low, high in ((30, 50), (35, 55), (40, 60), (45, 55), (25, 65), (30, 70))
]


def test_a_backtests_paths_combine_stretches_of_its_returns() -> None:
    result = SEARCH[2]

    found = result.paths(blocks=6, per_path=2)

    assert found is not None
    assert (found.blocks, found.per_path) == (6, 2)
    assert found.paths + found.undefined == 15
    with pytest.raises(DomainError, match="two blocks"):
        result.paths(blocks=1)


def test_a_backtests_trades_are_resampled_from_their_returns() -> None:
    result = SEARCH[2]

    found = result.bootstrap(simulations=200, seed=4)

    assert len(result.trades) >= 2
    assert found == bootstrap_trades([t.return_ for t in result.trades], simulations=200, seed=4)


def test_a_backtest_with_one_trade_has_nothing_to_resample() -> None:
    never = StrategySpec(
        entry=Block((Threshold(RSI, Operator.LT, 1.0),)),
        exit=Block((Threshold(RSI, Operator.GT, 99.0),)),
    )

    assert backtest_strategy(SERIES, never).bootstrap() is None


def test_the_selected_backtest_is_deflated_by_its_search() -> None:
    best = max(SEARCH, key=lambda r: r.significance().sharpe.point)  # type: ignore[union-attr]

    alone = deflated_sharpe(best, SEARCH)
    wider = deflated_sharpe(best, SEARCH, tried=5_000)

    assert alone is not None
    assert wider is not None
    assert (alone.trials, wider.trials) == (len(SEARCH), 5_000)
    assert wider.dsr < alone.dsr


def test_the_overfitting_of_a_search_compares_its_backtests_bar_by_bar() -> None:
    found = overfitting(SEARCH, partitions=6)

    assert found is not None
    assert (found.configurations, found.partitions, found.combinations) == (6, 6, 20)
    assert 0 <= found.pbo <= 1


def test_overfitting_needs_backtests_with_bars_in_common() -> None:
    later = make_series(gbm_prices(100, seed=2), index=pd.bdate_range("2030-01-01", periods=100))

    with pytest.raises(DomainError, match="at least one"):
        overfitting([])
    with pytest.raises(DomainError, match="share no bar"):
        overfitting([SEARCH[0], backtest_strategy(later, _swing(30, 50))])


def test_a_permutation_shuffles_whole_bars_and_keeps_the_calendar() -> None:
    series = _autocorrelated(200, 0.3, seed=1)
    bars = series.bars

    shuffled = _permuted(series, np.random.default_rng(0)).bars

    assert shuffled.index.equals(bars.index)
    assert list(shuffled.columns) == list(bars.columns)
    assert shuffled["close"].iloc[0] == bars["close"].iloc[0]
    assert shuffled["close"].iloc[-1] == pytest.approx(bars["close"].iloc[-1])
    steps, moved = np.diff(np.log(bars["close"])), np.diff(np.log(shuffled["close"]))
    assert not np.allclose(steps, moved)
    np.testing.assert_allclose(np.sort(moved), np.sort(steps), atol=1e-12)
    for name in ("open", "high", "low"):  # each bar keeps its shape
        np.testing.assert_allclose(
            np.sort(shuffled[name] / shuffled["close"]), np.sort(bars[name] / bars["close"])
        )
    np.testing.assert_allclose(  # it still opens at the previous close
        shuffled["open"].to_numpy()[1:], shuffled["close"].to_numpy()[:-1]
    )
    assert sorted(shuffled["volume"]) == sorted(bars["volume"])


def test_a_permutation_trades_the_adjusted_prices() -> None:
    series = _autocorrelated(60, 0.0, seed=2)
    bars = series.bars.assign(adj_close=series.bars["close"] * 0.5)
    adjusted = series.with_bars(bars, adjustment=PriceAdjustment.RAW)

    shuffled = _permuted(adjusted, np.random.default_rng(0))

    assert "adj_close" not in shuffled.bars.columns
    assert shuffled.adjustment is PriceAdjustment.SPLITS_AND_DIVIDENDS
    assert shuffled.bars["close"].iloc[0] == pytest.approx(bars["close"].iloc[0] * 0.5)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_an_edge_in_the_order_of_the_moves_beats_every_shuffle(seed: int) -> None:
    series = _autocorrelated(300, 0.5, seed=seed)

    found = permutation_test(series, MOMENTUM, permutations=39, seed=1)

    assert found.p_value == pytest.approx(1 / 40)
    assert found.significant()
    assert len(found.permuted) == 39
    assert found.percentile == 1.0  # above its whole null


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_no_order_in_the_moves_is_no_edge(seed: int) -> None:
    series = _autocorrelated(300, 0.0, seed=seed)

    found = permutation_test(series, MOMENTUM, permutations=39, seed=1)

    assert not found.significant()


def test_the_permutation_test_is_reproducible_and_needs_a_permutation() -> None:
    series = _autocorrelated(120, 0.2, seed=4)

    once = permutation_test(series, MOMENTUM, permutations=5, seed=7)
    again = permutation_test(series, MOMENTUM, permutations=5, seed=7)

    assert once == again
    assert once.p_value is not None
    assert 0 < once.p_value <= 1
    with pytest.raises(DomainError, match="at least one permutation"):
        permutation_test(series, MOMENTUM, permutations=0)


def test_a_strategy_that_never_trades_has_nothing_to_test() -> None:
    never = StrategySpec(
        entry=Block((Threshold(RSI, Operator.LT, 1.0),)),
        exit=Block((Threshold(RSI, Operator.GT, 99.0),)),
    )

    found = permutation_test(SERIES, never, permutations=3)

    assert (found.observed, found.p_value, found.permuted, found.untraded) == (None, None, (), 0)
    assert found.percentile is None
    assert not found.significant()


def _late_moves(moves: list[float]) -> PriceSeries:
    """SYNTHETIC flat bars that move only in their last few, after ``trade_from``."""
    steps = np.zeros(40)
    steps[35 : 35 + len(moves)] = moves
    return _bars(100.0 * np.exp(np.cumsum(steps)))


@pytest.mark.parametrize(
    ("moves", "untraded_beat"),
    [([0.01, 0.01, -0.005, 0.01], False), ([0.01, -0.02], True)],
    ids=["winning", "losing"],
)
def test_a_shuffle_where_it_never_trades_ranks_as_earning_nothing(
    moves: list[float], *, untraded_beat: bool
) -> None:
    series = _late_moves(moves)
    start = series.bars.index[30]  # most shuffles move before it trades

    found = permutation_test(series, MOMENTUM, trade_from=start, permutations=20, seed=3)

    assert found.observed is not None
    assert (found.observed < 0) is untraded_beat
    assert found.untraded > 0
    assert found.permutations == 20
    beaten = sum(ratio >= found.observed for ratio in found.permuted)
    beaten += found.untraded if untraded_beat else 0
    assert found.p_value == (beaten + 1) / 21
    assert found.percentile == pytest.approx(1 - beaten / 20)


@pytest.mark.parametrize(
    ("observed", "untraded", "percentile"),
    [(0.5, 0, 0.5), (0.5, 2, 4 / 6), (-0.5, 2, 1 / 6), (2.0, 0, 1.0), (-1.0, 0, 0.0)],
    ids=["middle", "untraded-beaten", "untraded-beat-it", "above-all", "below-all"],
)
def test_the_percentile_is_the_share_of_its_null_it_scores_more_than(
    observed: float, untraded: int, percentile: float
) -> None:
    null = (-0.8, -0.2, 0.6, 1.0)  # SYNTHETIC best Sharpe ratios of four shuffles
    beaten = sum(ratio >= observed for ratio in null) + (untraded if observed <= 0 else 0)
    n = len(null) + untraded
    found = PermutationTest(
        observed=observed, permuted=null, untraded=untraded, p_value=(beaten + 1) / (n + 1)
    )

    assert found.percentile == pytest.approx(percentile)
    assert found.p_value == pytest.approx((n * (1 - percentile) + 1) / (n + 1))


def test_the_best_of_a_search_is_tested_against_the_best_of_each_shuffle() -> None:
    series = _autocorrelated(200, 0.0, seed=2)
    rivals = [
        StrategySpec(
            entry=Block((Threshold(RSI, Operator.LT, low),)),
            exit=Block((Threshold(RSI, Operator.GT, 60.0),)),
        )
        for low in (35.0, 40.0, 45.0)
    ]

    alone = permutation_test(series, MOMENTUM, permutations=19, seed=4)
    chosen = permutation_test(series, MOMENTUM, permutations=19, seed=4, rivals=rivals)

    assert (alone.rivals, chosen.rivals) == (0, 3)
    assert chosen.observed == alone.observed  # the strategy chosen, on its history
    assert alone.p_value is not None
    assert chosen.p_value is not None
    assert chosen.p_value >= alone.p_value  # the best of four beats more often than one
    assert alone.untraded == chosen.untraded == 0  # so the shuffles line up one to one
    for best, own in zip(chosen.permuted, alone.permuted, strict=True):
        assert best >= own
