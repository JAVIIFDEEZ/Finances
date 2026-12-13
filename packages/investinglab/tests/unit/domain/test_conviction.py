"""Sizing a strategy by its meta-model's conviction, on SYNTHETIC worlds (ADR-0066)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import CostModel, RiskModel, SizingMode, SizingModel
from investinglab.analytics.labeling import Barriers
from investinglab.analytics.search import (
    Block,
    Compare,
    Leg,
    Operator,
    StrategyDirection,
    StrategySpec,
)
from investinglab.domain import Frequency, PriceSeries
from investinglab.domain.conviction import (
    ConvictionConfig,
    OverlayRefusal,
    conviction_overlay,
)
from investinglab.domain.errors import DomainError
from investinglab.domain.strategy import backtest_strategy
from support.factories import SYNTHETIC_SOURCE, business_days, gbm_prices, make_instrument

SMA = Leg("SMA", {"window": 10})
PRICE = Leg("PRICE")
TREND = StrategySpec(
    entry=Block((Compare(PRICE, SMA, Operator.ABOVE),)),
    exit=Block((Compare(PRICE, SMA, Operator.BELOW),)),
)
"""In the market while the price is above its 10-bar average: a signal on most bars."""
NEAR = ConvictionConfig(barriers=Barriers(0.5, 0.5, 10, 20))
"""Barriers half a volatility away: the bar after the entry decides it."""


def _series(close: np.ndarray, half_range: np.ndarray | float = 0.005) -> PriceSeries:
    n = close.size
    frame = pd.DataFrame(
        {
            "open": np.concatenate([[close[0]], close[:-1]]),
            "high": close * (1 + half_range),
            "low": close * (1 - half_range),
            "close": close,
            "volume": np.ones(n),
        },
        index=business_days(n),
    )
    frame["high"] = frame[["open", "high", "close"]].max(axis=1)
    frame["low"] = frame[["open", "low", "close"]].min(axis=1)
    return PriceSeries(
        instrument=make_instrument("SYN"),
        frequency=Frequency.DAY_1,
        source=SYNTHETIC_SOURCE,
        data=frame,
    )


def _telling(n: int = 900, seed: int = 5, move: float = 0.03) -> PriceSeries:
    """SYNTHETIC: a wide bar is followed by a rise, a narrow one by a fall."""
    rng = np.random.default_rng(seed)
    wide = rng.random(n) < 0.5
    steps = np.where(np.roll(wide, 1), move, -move) + rng.normal(0, 0.002, n)
    steps[0] = 0.0
    return _series(100 * np.exp(np.cumsum(steps)), np.where(wide, 0.01, 0.001))


def test_a_signal_that_a_feature_tells_is_sized_by_it_and_improves() -> None:
    series = _telling()
    found = conviction_overlay(series, TREND, config=NEAR)
    assert found.applied
    assert found.model is not None
    assert found.model.usable
    assert found.labels is not None
    assert found.signals >= len(found.labels)
    assert found.sizes is not None
    assert ((found.sizes >= 0) & (found.sizes <= 1)).all()
    assert 0 < found.taken < found.sizes.size  # it skips the signals it expects to fail
    assert found.flat is not None
    assert found.sized is not None
    assert found.model.test_start is not None
    start = series.bars.index[found.model.test_start]
    assert found.flat.equity.index[0] >= start  # both measured where it did not train
    assert found.sized.equity.index.equals(found.flat.equity.index)
    assert found.improves is True
    assert found.sharpe_sized is not None
    assert found.sharpe_flat is not None
    assert found.sharpe_sized > found.sharpe_flat


def test_a_strategy_sized_by_a_fraction_is_never_sized_above_it() -> None:
    sized = StrategySpec(
        entry=TREND.entry, exit=TREND.exit, sizing=SizingModel(SizingMode.FRACTION, 0.4)
    )
    found = conviction_overlay(_telling(), sized, config=NEAR)
    assert found.sizes is not None
    assert found.sizes.max() <= 0.4


def test_a_trade_must_beat_its_round_trip_to_be_right() -> None:
    found = conviction_overlay(
        _telling(), TREND, costs=CostModel(commission_bps=10, slippage_bps=5), config=NEAR
    )
    assert found.hurdle == pytest.approx(0.003)


def test_a_random_walk_has_nothing_to_learn() -> None:
    found = conviction_overlay(_series(gbm_prices(900, seed=11)), TREND)
    assert found.refusal is OverlayRefusal.NO_EDGE
    assert found.model is not None
    assert not found.applied
    assert found.improves is None
    assert found.taken == 0


def test_a_strategy_sized_by_its_risk_is_not_comparable() -> None:
    risky = StrategySpec(
        entry=TREND.entry,
        exit=TREND.exit,
        risk=RiskModel(stop_loss_pct=0.05),
        sizing=SizingModel(SizingMode.RISK, risk_pct=0.01),
    )
    found = conviction_overlay(_telling(), risky)
    assert found.refusal is OverlayRefusal.INCOMPATIBLE_SIZING


def test_too_few_signals_train_nothing() -> None:
    found = conviction_overlay(_telling(120), TREND)
    assert found.refusal is OverlayRefusal.INSUFFICIENT_EVENTS
    assert found.model is None


def test_signals_before_the_first_bar_to_trade_do_not_count() -> None:
    series = _telling()
    every = conviction_overlay(series, TREND, config=NEAR)
    later = conviction_overlay(series, TREND, trade_from=series.bars.index[850], config=NEAR)
    assert later.signals < every.signals
    assert later.refusal is OverlayRefusal.INSUFFICIENT_EVENTS


def test_signals_without_a_volatility_cannot_be_labelled() -> None:
    config = ConvictionConfig(barriers=Barriers(vol_window=2_000))
    found = conviction_overlay(_telling(), TREND, config=config)
    assert found.refusal is OverlayRefusal.UNLABELABLE


def test_a_holdout_too_short_measures_nothing() -> None:
    config = ConvictionConfig(barriers=NEAR.barriers, min_holdout_bars=10_000)
    found = conviction_overlay(_telling(), TREND, config=config)
    assert found.refusal is OverlayRefusal.SHORT_HOLDOUT
    assert found.model is not None
    assert found.model.usable


def test_a_short_signal_is_labelled_as_a_short() -> None:
    both = StrategySpec(
        direction=StrategyDirection.BOTH,
        entry=TREND.entry,
        exit=TREND.exit,
        short_entry=Block((Compare(PRICE, SMA, Operator.BELOW),)),
        short_exit=Block((Compare(PRICE, SMA, Operator.ABOVE),)),
    )
    found = conviction_overlay(_telling(), both, config=NEAR)
    assert found.labels is not None
    assert set(found.labels.sides.tolist()) == {1, -1}


# ── The backtest of a conviction ─────────────────────────────────────────


def test_a_conviction_of_zero_skips_the_trade_and_one_takes_it_whole() -> None:
    series = _telling(300)
    index = series.bars.index
    nothing = pd.Series(0.0, index=index)
    skipped = backtest_strategy(series, TREND, conviction=nothing)
    assert not skipped.trades
    whole = backtest_strategy(series, TREND, conviction=pd.Series(1.0, index=index[:1]))
    plain = backtest_strategy(series, TREND)
    assert len(whole.trades) == len(plain.trades)  # a bar without one: the strategy's size


def test_a_conviction_cannot_size_a_strategy_sized_by_its_risk() -> None:
    risky = StrategySpec(
        entry=TREND.entry,
        exit=TREND.exit,
        risk=RiskModel(stop_loss_pct=0.05),
        sizing=SizingModel(SizingMode.RISK, risk_pct=0.01),
    )
    series = _telling(300)
    with pytest.raises(DomainError, match="risk"):
        backtest_strategy(series, risky, conviction=pd.Series(0.5, index=series.bars.index))
