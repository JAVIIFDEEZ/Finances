"""A strategy's bias checks on SYNTHETIC series: look-ahead and recursive drift (ADR-0054)."""

from __future__ import annotations

import pytest

from investinglab.analytics.search import (
    CLASSICS,
    Block,
    Leg,
    Operator,
    StrategyDirection,
    StrategySpec,
    Threshold,
)
from investinglab.domain import strategy_bias
from support.factories import gbm_prices, make_series

SERIES = make_series(gbm_prices(700, sigma=0.3, seed=5), ohlc=True, volume=[1.0] * 700)
RSI = Leg("RSI", {"window": 14})


@pytest.mark.parametrize("name", sorted(CLASSICS))
def test_no_classic_strategy_reads_later_bars(name: str) -> None:
    found = strategy_bias(SERIES, CLASSICS[name])

    assert found.lookahead.checked == 40
    assert found.leaky is False
    assert set(found.drift) == {str(leg) for leg in CLASSICS[name].legs}


def test_a_recursive_indicator_without_warm_up_depends_on_where_history_starts() -> None:
    cold = strategy_bias(SERIES, CLASSICS["rsi_reversal"])
    warm = strategy_bias(SERIES, CLASSICS["rsi_reversal"], trade_from=SERIES.bars.index[300])

    assert cold.unstable
    assert cold.drift["RSI(14)"].max_drift is not None
    assert cold.drift["RSI(14)"].max_drift > 0.05
    assert warm.unstable is False  # 300 bars of history: Wilder's average has converged


def test_a_window_indicator_never_drifts() -> None:
    found = strategy_bias(SERIES, CLASSICS["sma_crossover"])

    assert found.unstable is False
    assert all(d.max_drift == pytest.approx(0.0, abs=1e-12) for d in found.drift.values())


def test_both_sides_of_a_strategy_are_checked() -> None:
    both = StrategySpec(
        entry=Block((Threshold(RSI, Operator.LT, 35.0),)),
        exit=Block((Threshold(RSI, Operator.GT, 50.0),)),
        direction=StrategyDirection.BOTH,
        short_entry=Block((Threshold(RSI, Operator.GT, 65.0),)),
        short_exit=Block((Threshold(RSI, Operator.LT, 50.0),)),
    )

    found = strategy_bias(SERIES, both, sample=10, seed=1)

    assert (found.lookahead.checked, found.leaky) == (10, False)


def test_a_series_too_short_to_restart_says_nothing_of_drift() -> None:
    short = make_series(gbm_prices(60, seed=2), ohlc=True)

    found = strategy_bias(short, CLASSICS["rsi_reversal"])

    assert found.unstable is None  # no later start leaves bars to compare
    assert found.drift["RSI(14)"].by_offset == ()
