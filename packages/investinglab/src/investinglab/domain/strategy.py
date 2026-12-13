"""A strategy on a series: its signals and its backtest (ADR-0050).

A :class:`~investinglab.analytics.search.StrategySpec` says when to open and close; here it
meets a :class:`~investinglab.domain.series.PriceSeries`. Its indicators and patterns read
the bars as traded, like the asset card (:func:`technical_indicators`,
:func:`price_patterns`): what the strategy sees is what was on the screen at the time, and
the backtest trades adjusted prices on top (its result is a total return). A strategy that
needs a column the series does not have, or a session pattern on daily bars, is refused:
nothing is computed from substitutes.

:func:`backtest_strategy` runs it with its own barriers and sizing; the market (costs,
funding, borrow) and the capital are the caller's.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from investinglab.analytics.backtest import (
    FULL_SIZING,
    NO_COSTS,
    NO_RISK,
    CostModel,
    SizingMode,
    SizingModel,
)
from investinglab.analytics.search import StrategySpec, compile_sides
from investinglab.analytics.technical import compute
from investinglab.analytics.validation import (
    Lookahead,
    RecursiveDrift,
    detect_lookahead,
    recursive_drift,
)
from investinglab.domain.backtest import (
    BacktestConfig,
    BacktestResult,
    _tradeable_bars,
    run_backtest,
)
from investinglab.domain.costs import COST_PROFILES, MarketCosts, Product
from investinglab.domain.errors import DomainError, InvalidSeriesError
from investinglab.domain.patterns import pattern_bars, session_labels
from investinglab.domain.series import PriceAdjustment
from investinglab.domain.technical import indicator_bars

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from investinglab.analytics.search import Leg
    from investinglab.domain.series import PriceSeries

__all__ = [
    "PermutationTest",
    "StrategyBias",
    "StrategySignals",
    "StrategySpec",
    "backtest_strategy",
    "permutation_test",
    "strategy_bias",
    "strategy_config",
    "strategy_from_dict",
    "strategy_signals",
]


def strategy_from_dict(data: Mapping[str, Any]) -> StrategySpec:
    """Read a strategy from its JSON form (CryptoWorld's), its barriers and sizing checked.

    Raises:
        DomainError: Saying where what is wrong (``exit.conditions[1].threshold: ...``).
    """
    try:
        spec = StrategySpec.from_dict(data)
    except ValueError as error:
        raise DomainError(f"Invalid strategy: {error}") from error
    strategy_config(spec)
    return spec


def strategy_config(
    spec: StrategySpec, *, costs: CostModel = NO_COSTS, initial_capital: float = 10_000.0
) -> BacktestConfig:
    """The configuration a backtest of ``spec`` runs with: its barriers and sizing.

    Raises:
        DomainError: A barrier or a sizing out of its range (a sizing by risk needs a stop).
    """
    return BacktestConfig(
        initial_capital=initial_capital,
        costs=costs,
        risk=spec.risk or NO_RISK,
        sizing=spec.sizing or FULL_SIZING,
    )


@dataclass(frozen=True, slots=True)
class StrategySignals:
    """A strategy's signals on the bars of a series.

    Attributes:
        strategy: The strategy.
        long: Signals of the long side: ``1`` opens, ``-1`` closes, ``0`` holds.
        short: Signals of the short side; ``None`` if it only trades long.
        ready_at: The first bar from which every condition is known (``None`` if the series
            is too short for its indicators to warm up).
    """

    strategy: StrategySpec
    long: pd.Series
    short: pd.Series | None
    ready_at: pd.Timestamp | None


def strategy_signals(series: PriceSeries, strategy: StrategySpec) -> StrategySignals:
    """The signals of ``strategy`` on the bars of ``series``.

    Raises:
        DomainError: The series lacks a column the strategy reads, or the strategy has a
            session pattern and the bars are not intraday.
    """
    bars = {**pattern_bars(series), **indicator_bars(series)}
    try:
        sides = compile_sides(strategy, bars, session_labels(series))
    except KeyError as error:
        raise DomainError(
            f"The strategy reads what {series.instrument.symbol} has not: {error.args[0]}"
        ) from error
    except ValueError as error:
        raise DomainError(
            f"The strategy has a session pattern, which needs intraday bars: {error}"
        ) from error
    index = series.bars.index
    return StrategySignals(
        strategy=strategy,
        long=sides.long,
        short=sides.short,
        ready_at=index[sides.ready] if sides.ready < len(index) else None,
    )


def backtest_strategy(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    conviction: pd.Series | None = None,
) -> BacktestResult:
    """Backtest ``strategy`` on ``series``, with its own barriers and sizing.

    Args:
        series: The prices.
        strategy: When to open and close, its barriers and its sizing.
        costs: What each order costs: a market's costs (:func:`market_costs`, with its tax
            day by day and the borrow of a short) or just a commission and a slippage.
        initial_capital: Equity before the first bar, in the instrument's currency.
        funding: Funding rate of each bar for a perpetual (positive: longs pay); a perpetual
            market needs it.
        borrow: Borrow fee of each bar for a short (a decimal of its value), instead of the
            market's.
        trade_from: The first bar it trades (its bar, or the next): the bars before only warm
            its indicators up, so that its first signals are already informed.
        conviction: Fraction of the equity each signal's entry takes, by the signal's bar (a
            meta-model's, ADR-0066), instead of the strategy's sizing; a bar without one
            takes the strategy's fraction (all of it if it has none).

    Raises:
        DomainError: The series lacks what the strategy reads, a value is out of range, the
            market cannot be shorted and the strategy shorts, a perpetual has no funding, or
            a strategy sized by its risk is given a conviction.
    """
    market = costs if isinstance(costs, MarketCosts) else None
    orders = costs.costs if isinstance(costs, MarketCosts) else costs
    if market is not None:
        if strategy.trades_short and not market.profile.shortable:
            raise DomainError(
                f"{market.profile.name} cannot be sold short, and the strategy does: trade its "
                f"perpetual ({_perpetuals()}) or keep to the long side"
            )
        if market.perpetual and funding is None:
            raise DomainError(f"{market.profile.name} is a perpetual: give its funding rates")
        borrow = market.borrow if borrow is None else borrow
    setup = strategy_config(strategy, costs=orders, initial_capital=initial_capital)
    if conviction is not None:
        setup = replace(setup, sizing=_conviction_sizing(strategy))
        conviction = conviction.reindex(series.bars.index)
    signals = strategy_signals(series, strategy)
    longs, shorts = signals.long, signals.short
    if trade_from is not None:
        try:
            traded = series.between(trade_from, None)
        except InvalidSeriesError as error:
            raise DomainError(
                f"{series.instrument.symbol} has no bars from {trade_from} to backtest: {error}"
            ) from error
        index = traded.bars.index
        series, longs = traded, longs.loc[index]
        shorts = None if shorts is None else shorts.loc[index]
        funding = None if funding is None else funding.loc[index]
        borrow = None if borrow is None else borrow.loc[index]
        conviction = None if conviction is None else conviction.loc[index]
        market = None if market is None else market.on(index)
    result = run_backtest(
        series,
        longs,
        short_signals=shorts,
        config=setup,
        funding=funding,
        borrow=borrow if strategy.trades_short else None,
        conviction=conviction,
        tax=None if market is None else market.tax,
    )
    result = result.with_strategy(strategy, signals.ready_at)
    return result if market is None else result.with_market(market)


def _conviction_sizing(strategy: StrategySpec) -> SizingModel:
    """Sizing by conviction, falling back to the strategy's fraction.

    Raises:
        DomainError: The strategy sizes by its risk, which a conviction cannot express.
    """
    sizing = strategy.sizing or FULL_SIZING
    if sizing.mode is SizingMode.RISK:
        raise DomainError(
            "A strategy sized by the risk of its stop cannot be sized by a conviction: the "
            "comparison would change two things at once"
        )
    fraction = sizing.fraction if sizing.mode is SizingMode.FRACTION else 1.0
    return SizingModel(SizingMode.CONVICTION, fraction=fraction)


def _perpetuals() -> str:
    return ", ".join(
        key for key, profile in COST_PROFILES.items() if profile.product is Product.PERPETUAL
    )


@dataclass(frozen=True, slots=True)
class PermutationTest:
    """Whether a strategy's Sharpe ratio beats what it scores on shuffled histories.

    Attributes:
        observed: Its annualised Sharpe ratio on the history as it happened (``None``: it
            never traded, and there is nothing to test).
        permuted: On each shuffle where one traded, the best ratio of it and its rivals.
        untraded: Shuffles where none traded: they earned nothing.
        p_value: ``(k + 1) / (n + 1)``, ``k`` the shuffles of the ``n`` that score at least
            as much (``None`` without an observed ratio).
        rivals: The other strategies of the search it was chosen from, tested on every
            shuffle too (none: it is tested on its own).
    """

    observed: float | None
    permuted: tuple[float, ...] = field(repr=False)
    untraded: int
    p_value: float | None
    rivals: int = 0

    @property
    def permutations(self) -> int:
        """Shuffles traded."""
        return len(self.permuted) + self.untraded

    @property
    def percentile(self) -> float | None:
        """Share of the shuffles it scores more than: where it stands in its null.

        ``0.95`` beats 95 % of them. A shuffle where nothing traded earned nothing, as in the
        p-value, which counts the same shuffles with the history itself added on each side:
        ``p_value = (n * (1 - percentile) + 1) / (n + 1)``. ``None`` without an observed ratio.
        """
        if self.observed is None or self.permutations == 0:
            return None
        beaten = _at_least(self.observed, self.permuted, self.untraded)
        return 1.0 - beaten / self.permutations

    def significant(self, level: float = 0.05) -> bool:
        """Whether the order of the history explains its result at ``level``."""
        return self.p_value is not None and self.p_value < level


def _at_least(observed: float, permuted: Sequence[float], untraded: int) -> int:
    """Shuffles that score at least ``observed``: earning nothing counts when it is not positive."""
    beaten = sum(1 for ratio in permuted if ratio >= observed)
    return beaten + untraded if observed <= 0 else beaten


def _sharpe(result: BacktestResult) -> float | None:
    found = result.significance().sharpe
    return None if found is None else found.point


def _permuted(series: PriceSeries, rng: np.random.Generator) -> PriceSeries:
    """The series with its bars in a random order: each bar keeps its shape and its volume.

    The close-to-close returns of every bar but the first are shuffled and compounded from
    the first close; each bar's open, high and low move with its return, as fractions of
    its own close, and its volume with it. The prices are the adjusted ones the backtest
    trades. The dates stay: the calendar, the costs and the tax of each day are the same.
    """
    prices = _tradeable_bars(series)
    close = prices["close"]
    order = rng.permutation(close.size - 1) + 1
    steps = np.diff(np.log(close))[order - 1]
    rebuilt = close[0] * np.exp(np.concatenate(([0.0], np.cumsum(steps))))
    source = np.concatenate(([0], order))
    bars = series.bars
    columns: dict[str, np.ndarray] = {}
    for name in ("open", "high", "low"):
        if name in bars.columns:
            columns[name] = (prices[name] / close)[source] * rebuilt
    columns["close"] = rebuilt
    if "volume" in bars.columns:
        columns["volume"] = bars["volume"].to_numpy(dtype=np.float64)[source]
    adjustment = (
        PriceAdjustment.SPLITS_AND_DIVIDENDS if "adj_close" in bars.columns else series.adjustment
    )
    return series.with_bars(pd.DataFrame(columns, index=bars.index), adjustment=adjustment)


def permutation_test(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    permutations: int = 200,
    seed: int = 42,
    rivals: Sequence[StrategySpec] = (),
) -> PermutationTest:
    """Whether ``strategy`` needs the order its history happened in (ADR-0053).

    Its bars are shuffled ``permutations`` times (each keeping its own shape) and it trades
    each shuffle with the same market: costs, funding and borrow stay with their dates. An
    edge that comes from the order of the market's moves scores well only on the real
    order; a Sharpe the strategy also finds in most shuffles is not an edge but the drift
    and the volatility of the period. A shuffle where it never trades has no ratio and
    ranks as earning nothing: it beats a losing strategy, not a winning one. A strategy
    that never trades on the real history is not tested. The other arguments are
    :func:`backtest_strategy`'s.

    A strategy chosen as the best of a search is tested with the search: ``rivals`` are the
    others, and each shuffle scores the best of all of them (Masters' permutation of the
    selection, the idea of White's *Reality Check*). Otherwise the luck of having been
    chosen goes unpunished: the best of seven strategies beats its own shuffles more often
    than an edge would explain, and the null worlds measured it (ADR-0056).

    Raises:
        DomainError: As :func:`backtest_strategy`, or fewer than one permutation.
    """
    if permutations < 1:
        raise DomainError(f"Give at least one permutation, got {permutations}")

    def scored(prices: PriceSeries, spec: StrategySpec) -> float | None:
        result = backtest_strategy(
            prices,
            spec,
            costs=costs,
            initial_capital=initial_capital,
            funding=funding,
            borrow=borrow,
            trade_from=trade_from,
        )
        return _sharpe(result)

    def best(prices: PriceSeries) -> float | None:
        found = [s for s in (scored(prices, spec) for spec in candidates) if s is not None]
        return max(found) if found else None

    candidates = [strategy, *rivals]
    observed = scored(series, strategy)
    if observed is None:
        return PermutationTest(
            observed=None, permuted=(), untraded=0, p_value=None, rivals=len(rivals)
        )
    rng = np.random.default_rng(seed)
    scores = [best(_permuted(series, rng)) for _ in range(permutations)]
    ratios = tuple(score for score in scores if score is not None)
    untraded = permutations - len(ratios)
    beaten = _at_least(observed, ratios, untraded)
    return PermutationTest(
        observed=observed,
        permuted=ratios,
        untraded=untraded,
        p_value=(beaten + 1) / (permutations + 1),
        rivals=len(rivals),
    )


@dataclass(frozen=True, slots=True)
class StrategyBias:
    """Whether a strategy's signals read the future and its indicators their start (ADR-0054).

    Attributes:
        lookahead: Its signals, both sides, recomputed on truncated histories.
        drift: Each indicator it reads, started later, by its name (``EMA(window=26)``).
    """

    lookahead: Lookahead
    drift: Mapping[str, RecursiveDrift] = field(repr=False)

    @property
    def leaky(self) -> bool | None:
        """Whether a signal read the future (``None``: nothing could be checked)."""
        return self.lookahead.leaky

    @property
    def unstable(self) -> bool | None:
        """Whether some indicator depends on where its history starts."""
        found = [d.unstable for d in self.drift.values() if d.unstable is not None]
        return any(found) if found else None


def _fused(series: PriceSeries, strategy: StrategySpec) -> np.ndarray:
    """Both sides in one array: a change on either changes it (long ±1, short ±4)."""
    signals = strategy_signals(series, strategy)
    long = signals.long.to_numpy(dtype=np.float64)
    if signals.short is None:
        return long
    return long + 4.0 * signals.short.to_numpy(dtype=np.float64)


def strategy_bias(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    trade_from: pd.Timestamp | None = None,
    sample: int = 40,
    warmup: int = 20,
    seed: int = 42,
) -> StrategyBias:
    """Check that ``strategy`` did not read later bars, nor depend on where they start.

    * **Look-ahead:** its signals (both sides) on the bars up to ``sample`` positions after
      ``warmup``, against those of the whole series.
    * **Recursive drift:** each indicator it reads, started 30, 60 and 90 bars later and
      compared from the first bar it trades (where it is ready, or ``trade_from`` if
      later), against its mean level: a recursive one that has not converged by then would
      make its first trades depend on where the history starts.

    Raises:
        DomainError: As :func:`strategy_signals`.
    """
    bars = series.bars
    lookahead = detect_lookahead(
        lambda end: _fused(series.with_bars(bars.iloc[:end]), strategy),
        _fused(series, strategy),
        sample=sample,
        warmup=warmup,
        seed=seed,
    )
    signals = strategy_signals(series, strategy)
    starts = [bars.index[-1] if signals.ready_at is None else signals.ready_at]
    if trade_from is not None:
        starts.append(trade_from)
    first = int(bars.index.searchsorted(max(starts)))
    columns = indicator_bars(series)
    drift = {}
    for leg in {str(leg): leg for leg in strategy.legs}.values():

        def later(offset: int, leg: Leg = leg) -> np.ndarray:
            moved = {name: column.iloc[offset:] for name, column in columns.items()}
            return compute(leg.indicator, moved, **leg.params).to_numpy(dtype=np.float64)

        drift[str(leg)] = recursive_drift(
            later, later(0), offsets=(30, 60, 90), warmup=max(first, 1), relative_to="level"
        )
    return StrategyBias(lookahead=lookahead, drift=MappingProxyType(drift))
