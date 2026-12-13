"""From a strategy's signal to a conviction and a size, measured out of sample (ADR-0066).

CryptoWorld's ``meta_sizing.conviction_overlay``. The strategy decides **where** to enter.
On those same entries a meta-model is built: each signal is labelled by the triple barrier
(target, stop or time; ADR-0065), a forest learns **when the signal is right**
(:mod:`~investinglab.analytics.metamodel`) and its probability becomes a fraction of the
capital, nothing below a floor of conviction.

* **Every signal is an event**, not just the trades the backtest could take (it was flat):
  keeping only those would shrink the sample towards the stretches with few signals. That
  the labels overlap is what their uniqueness weighs.
* **The size of a signal is read from its bar's close**, like the signal, and sizes the fill
  at the next open: the backtest's convention (ADR-0049).
* **The measure is out of sample.** The same strategy with and without the conviction, from
  the first bar the meta-model did not train on. Measured over the whole history it would
  always improve, and falsely.
* **A meta-model can only shrink a position**: its ceiling is the strategy's own size.
* **If the meta-model adds nothing, it is said and not applied.** Filtering with noise is
  worse than not filtering.

What Finances does differently from CryptoWorld:

* **Both sides.** A short signal is labelled as a short (ADR-0065); CryptoWorld sizes longs.
* **Right means beating the costs.** A trade is right when it gains more than its round trip
  (commission, slippage and tax), not merely more than zero.
* **The test stretch keeps its warm-up.** Both backtests trade from the first test bar with
  the signals of the whole history (``trade_from``); CryptoWorld recompiles the signals on
  the test stretch alone, where the indicators warm up again and the first ones are lost.
* **Usable means beyond luck**, as the meta-model judges it (a binomial test).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from investinglab.analytics.backtest import NO_COSTS, CostModel, SizingMode
from investinglab.analytics.labeling import BET_FLOOR, BarrierLabels, Barriers, triple_barrier
from investinglab.analytics.metamodel import (
    MetaModel,
    MetaModelConfig,
    conviction,
    market_features,
    train_meta_model,
)
from investinglab.domain.costs import MarketCosts
from investinglab.domain.strategy import backtest_strategy, strategy_signals

if TYPE_CHECKING:
    from investinglab.analytics.search import StrategySpec
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.series import PriceSeries

__all__ = ["ConvictionConfig", "ConvictionOverlay", "OverlayRefusal", "conviction_overlay"]


@dataclass(frozen=True, slots=True)
class ConvictionConfig:
    """What the overlay needs and how it sizes (CryptoWorld's defaults).

    Attributes:
        barriers: Where the triple barrier of each signal is.
        meta: What the meta-model needs and how it is judged.
        min_events: Fewest signals to train anything credible on.
        floor: Probability of being right that sizes nothing.
        max_fraction: Largest fraction of the capital a signal takes.
        min_holdout_bars: Fewest bars after the training to measure the overlay on.
    """

    barriers: Barriers = field(default_factory=Barriers)
    meta: MetaModelConfig = field(default_factory=MetaModelConfig)
    min_events: int = 60
    floor: float = BET_FLOOR
    max_fraction: float = 1.0
    min_holdout_bars: int = 30


class OverlayRefusal(StrEnum):
    """Why the conviction was not applied (CryptoWorld's reasons)."""

    INCOMPATIBLE_SIZING = "incompatible_sizing"
    """The strategy sizes by the risk of its stop, which a conviction cannot express: the
    comparison would change two things at once."""
    INSUFFICIENT_EVENTS = "insufficient_events"
    """Fewer signals than a meta-model needs not to overfit."""
    UNLABELABLE = "unlabelable"
    """No signal could be labelled (no volatility yet, or the data ends first)."""
    NO_EDGE = "no_edge"
    """The meta-model was not trained, or adds nothing over taking every signal."""
    SHORT_HOLDOUT = "short_holdout"
    """Too few bars after the training to measure it on."""


@dataclass(frozen=True, slots=True)
class ConvictionOverlay:
    """A strategy sized by its meta-model's conviction, against its own sizing, out of sample.

    Attributes:
        strategy: The strategy.
        refusal: Why it was not applied; ``None`` if it was.
        signals: Entry signals, the events of the meta-model.
        hurdle: Return a trade had to beat to be right: its round trip.
        labels: What came first after each signal.
        model: The meta-model, or why there is none.
        sizes: Fraction of the capital of each signal of the test stretch, by its bar.
        flat: The strategy with its own sizing, from the first test bar.
        sized: The same, sized by conviction.
    """

    strategy: StrategySpec
    refusal: OverlayRefusal | None
    signals: int = 0
    hurdle: float = 0.0
    labels: BarrierLabels | None = None
    model: MetaModel | None = None
    sizes: pd.Series | None = None
    flat: BacktestResult | None = None
    sized: BacktestResult | None = None

    @property
    def applied(self) -> bool:
        """Whether the meta-model was usable and the overlay measured."""
        return self.refusal is None

    @property
    def sharpe_flat(self) -> float | None:
        """Sharpe ratio of the strategy as it is, on the test stretch."""
        return _sharpe(self.flat)

    @property
    def sharpe_sized(self) -> float | None:
        """Sharpe ratio sized by conviction, on the test stretch."""
        return _sharpe(self.sized)

    @property
    def improves(self) -> bool | None:
        """Whether the conviction raised the Sharpe ratio out of sample; ``None`` unmeasured."""
        flat, sized = self.sharpe_flat, self.sharpe_sized
        return None if flat is None or sized is None else sized > flat

    @property
    def taken(self) -> int:
        """Test signals with a size above zero."""
        return 0 if self.sizes is None else int((self.sizes > 0).sum())


def conviction_overlay(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    config: ConvictionConfig | None = None,
) -> ConvictionOverlay:
    """Train the strategy's meta-model and measure, out of sample, what sizing by it adds.

    Args:
        series: The prices.
        strategy: The primary model: where to enter.
        costs: What each order costs (and so what a trade must beat to be right).
        initial_capital: Equity of each backtest.
        funding: Funding rate of each bar, for a perpetual.
        borrow: Borrow fee of each bar, for a short.
        trade_from: First bar whose signals count: the bars before only warm up.
        config: What the overlay needs and how it sizes.

    Returns:
        The overlay, or why it was not applied.

    Raises:
        DomainError: As :func:`backtest_strategy`.
        ImportError: Without scikit-learn (the ``ml`` extra).
    """
    setup = config or ConvictionConfig()
    sizing = strategy.sizing
    if sizing is not None and sizing.mode is SizingMode.RISK:
        return ConvictionOverlay(strategy, OverlayRefusal.INCOMPATIBLE_SIZING)
    orders = costs.costs if isinstance(costs, MarketCosts) else costs
    hurdle = _round_trip(orders)
    bars, sides = _events(series, strategy, trade_from)
    if bars.size < setup.min_events:
        return ConvictionOverlay(
            strategy, OverlayRefusal.INSUFFICIENT_EVENTS, signals=int(bars.size), hurdle=hurdle
        )
    prices = series.bars
    close = prices["close"]
    high = prices["high"] if "high" in prices.columns else None
    low = prices["low"] if "low" in prices.columns else None
    volume = prices["volume"] if "volume" in prices.columns else None
    features = market_features(close, high, low, volume)
    labels = triple_barrier(
        close.to_numpy(),
        None if high is None else high.to_numpy(),
        None if low is None else low.to_numpy(),
        entries=bars,
        sides=sides,
        barriers=setup.barriers,
    )
    found = ConvictionOverlay(strategy, None, signals=int(bars.size), hurdle=hurdle, labels=labels)
    if len(labels) == 0:
        return replace(found, refusal=OverlayRefusal.UNLABELABLE)
    model = train_meta_model(features, labels, hurdle=hurdle, config=setup.meta)
    found = replace(found, model=model)
    if not model.usable or model.test_start is None:
        return replace(found, refusal=OverlayRefusal.NO_EDGE)
    if len(prices) - model.test_start < setup.min_holdout_bars:
        return replace(found, refusal=OverlayRefusal.SHORT_HOLDOUT)
    index = prices.index
    tested = bars[bars >= model.test_start]
    base = sizing.fraction if sizing is not None and sizing.mode is SizingMode.FRACTION else 1.0
    sizes = pd.Series(
        conviction(
            model,
            features,
            tested,
            max_fraction=min(setup.max_fraction, base),
            floor=setup.floor,
        ),
        index=index[tested],
        name="conviction",
    )
    flat, sized = (
        backtest_strategy(
            series,
            strategy,
            costs=costs,
            initial_capital=initial_capital,
            funding=funding,
            borrow=borrow,
            trade_from=index[model.test_start],
            conviction=sized_by,
        )
        for sized_by in (None, sizes)
    )
    return replace(found, sizes=sizes, flat=flat, sized=sized)


def _events(
    series: PriceSeries, strategy: StrategySpec, trade_from: pd.Timestamp | None
) -> tuple[np.ndarray, np.ndarray]:
    """Bars with an entry signal from ``trade_from`` on, and the side of each.

    A bar that would open both sides says nothing a meta-model could label: it is left out.
    """
    signals = strategy_signals(series, strategy)
    longs = signals.long.to_numpy() == 1
    shorts = (
        np.zeros(longs.size, dtype=bool) if signals.short is None else signals.short.to_numpy() == 1
    )
    first = 0 if trade_from is None else int(series.bars.index.searchsorted(trade_from))
    entering = (longs ^ shorts) & (np.arange(longs.size) >= first)
    bars = np.flatnonzero(entering)
    return bars, np.where(longs[bars], 1, -1)


def _round_trip(costs: CostModel) -> float:
    """Return a trade must beat to pay its orders: two commissions and slippages, one tax."""
    return 2.0 * (costs.commission_rate + costs.slippage_rate) + costs.transaction_tax_bps / 1e4


def _sharpe(result: BacktestResult | None) -> float | None:
    if result is None:
        return None
    found = result.significance().sharpe
    return None if found is None else found.point
