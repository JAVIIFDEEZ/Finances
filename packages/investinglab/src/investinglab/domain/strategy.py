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
from investinglab.analytics.search import Computed, StrategySpec
from investinglab.analytics.technical import compute
from investinglab.analytics.validation import (
    Lookahead,
    RecursiveDrift,
    detect_lookahead,
    recursive_drift,
    sharpe_confidence_interval,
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
    "Readings",
    "Shuffles",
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


class Readings:
    """What strategies read from one series: its indicators and patterns, computed once.

    Strategies backtested on the same series read many of the same indicators and patterns.
    Give each of their backtests the same ``Readings`` (:func:`backtest_strategy`,
    :func:`strategy_signals`) and each is computed once, not once per strategy: the results
    are the same to the last bit. A backtest of another series refuses it.

    Attributes:
        series: The series it reads.
    """

    __slots__ = ("_computed", "series")

    def __init__(self, series: PriceSeries) -> None:
        """Nothing is computed until a strategy reads it."""
        self.series = series
        self._computed = Computed(
            {**pattern_bars(series), **indicator_bars(series)}, session_labels(series)
        )


def strategy_signals(
    series: PriceSeries, strategy: StrategySpec, *, readings: Readings | None = None
) -> StrategySignals:
    """The signals of ``strategy`` on the bars of ``series``.

    Args:
        series: The prices.
        strategy: The strategy.
        readings: What the strategies of a search read from ``series``, shared by them.

    Raises:
        DomainError: The series lacks a column the strategy reads, the strategy has a
            session pattern and the bars are not intraday, or ``readings`` of another
            series.
    """
    if readings is None:
        readings = Readings(series)
    elif readings.series is not series:
        raise DomainError("These readings are of another series")
    try:
        sides = readings._computed.sides(strategy)  # noqa: SLF001 - this module's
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
    readings: Readings | None = None,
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
        readings: What the strategies backtested on ``series`` read, shared by them
            (:class:`Readings`).

    Raises:
        DomainError: The series lacks what the strategy reads, a value is out of range, the
            market cannot be shorted and the strategy shorts, a perpetual has no funding, or
            a strategy sized by its risk is given a conviction, or ``readings`` of another
            series.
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
    signals = strategy_signals(series, strategy, readings=readings)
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

    def significant(self, level: float = 0.05) -> bool:
        """Whether the order of the history explains its result at ``level``."""
        return self.p_value is not None and self.p_value < level


def _sharpe(result: BacktestResult) -> float | None:
    """Its annualised Sharpe ratio, as :meth:`BacktestResult.significance` gives it."""
    returns = result.returns.to_numpy(dtype=np.float64)
    found = sharpe_confidence_interval(returns, periods_per_year=result.periods_per_year)
    return None if found is None else found.point


def _permuted(series: PriceSeries, rng: np.random.Generator, start: int = 1) -> PriceSeries:
    """The series with its bars from ``start`` on in a random order, each with its shape.

    The close-to-close returns of those bars are shuffled and compounded from the close
    before them; each bar's open, high and low move with its return, as fractions of its
    own close, and its volume with it. The bars before ``start`` (the first, at least) keep
    their place. The prices are the adjusted ones the backtest trades. The dates stay: the
    calendar, the costs and the tax of each day are the same.
    """
    prices = _tradeable_bars(series)
    close = prices["close"]
    order = rng.permutation(close.size - start) + start
    steps = np.diff(np.log(close))[order - 1]
    moved = close[start - 1] * np.exp(np.concatenate(([0.0], np.cumsum(steps))))
    rebuilt = np.concatenate((close[: start - 1], moved))
    source = np.concatenate((np.arange(start), order))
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


class Shuffles:
    """The shuffled histories of a permutation test, and each strategy's ratio on them.

    Every strategy tested on the same history, with the same market, seed and number of
    shuffles, trades the same shuffles: the ``k``-th is always the ``k``-th draw of the
    seed. A search puts many candidates through its gate against the same rivals, so give
    each of its tests the same ``Shuffles`` (:func:`permutation_test`,
    :func:`~investinglab.domain.robustness.strategy_robustness`): each strategy's Sharpe
    ratio on each shuffle is then computed once, not once per candidate. The results are
    the same to the last bit. A test of another history, market, seed or number of shuffles
    refuses it.

    Attributes:
        series: The history it shuffles.
        permutations: Shuffles.
        seed: Seed of the shuffles.
        costs: As :func:`backtest_strategy`.
        initial_capital: As :func:`backtest_strategy`.
        funding: As :func:`backtest_strategy`.
        borrow: As :func:`backtest_strategy`.
        trade_from: As :func:`backtest_strategy`.
        since: The first bar whose move is shuffled (``None``: every bar's but the first).
            The bars before it keep the order they happened in.
    """

    __slots__ = (
        "_histories",
        "_ratios",
        "_readings",
        "_rng",
        "_start",
        "borrow",
        "costs",
        "funding",
        "initial_capital",
        "permutations",
        "seed",
        "series",
        "since",
        "trade_from",
    )

    def __init__(
        self,
        series: PriceSeries,
        *,
        permutations: int = 200,
        seed: int = 42,
        costs: CostModel | MarketCosts = NO_COSTS,
        initial_capital: float = 10_000.0,
        funding: pd.Series | None = None,
        borrow: pd.Series | None = None,
        trade_from: pd.Timestamp | None = None,
        since: pd.Timestamp | None = None,
    ) -> None:
        """Prepare the shuffles; each is drawn when first traded.

        Raises:
            DomainError: Fewer than one permutation, or ``since`` at the first bar of the
                history or after its last.
        """
        if permutations < 1:
            raise DomainError(f"Give at least one permutation, got {permutations}")
        start = 1 if since is None else int(series.bars.index.searchsorted(since))
        if not 1 <= start < len(series.bars):
            raise DomainError(
                f"The shuffled bars start after the first bar and by the last, not at {since}"
            )
        self._start = start
        self.since = since
        self.series = series
        self.permutations = permutations
        self.seed = seed
        self.costs = costs
        self.initial_capital = initial_capital
        self.funding = funding
        self.borrow = borrow
        self.trade_from = trade_from
        self._rng = np.random.default_rng(seed)
        self._histories: list[PriceSeries] = []
        self._ratios: dict[tuple[str, int], float | None] = {}
        self._readings: dict[int, Readings] = {}

    def __len__(self) -> int:
        """Shuffles."""
        return self.permutations

    def history(self, index: int) -> PriceSeries:
        """The ``index``-th shuffle, drawn in order the first time it is asked for."""
        if not 0 <= index < self.permutations:
            raise IndexError(f"Shuffle {index} of {self.permutations}")
        while len(self._histories) <= index:
            self._histories.append(_permuted(self.series, self._rng, self._start))
        return self._histories[index]

    def sharpe(self, strategy: StrategySpec, index: int | None = None) -> float | None:
        """The strategy's annualised Sharpe ratio on a shuffle (``None``: it never traded).

        Without ``index``, on the history as it happened.
        """
        key = (strategy.definition_hash, -1 if index is None else index)
        if key not in self._ratios:
            result = backtest_strategy(
                self.series if index is None else self.history(index),
                strategy,
                costs=self.costs,
                initial_capital=self.initial_capital,
                funding=self.funding,
                borrow=self.borrow,
                trade_from=self.trade_from,
                readings=self._read(key[1]),
            )
            self._ratios[key] = _sharpe(result)
        return self._ratios[key]

    def _read(self, index: int) -> Readings:
        """What the strategies read from the history (``-1``) or the shuffle being traded.

        The rivals are traded shuffle by shuffle, so the readings of one shuffle are kept
        only while it is traded: a shuffle's are as large as its history's.
        """
        if index not in self._readings:
            for done in [k for k in self._readings if k >= 0]:
                del self._readings[done]
            self._readings[index] = Readings(self.series if index < 0 else self.history(index))
        return self._readings[index]

    def best(self, strategies: Sequence[StrategySpec], index: int) -> float | None:
        """The best ratio of ``strategies`` on a shuffle (``None``: none traded)."""
        found = [s for s in (self.sharpe(spec, index) for spec in strategies) if s is not None]
        return max(found) if found else None

    def fits(self, other: Shuffles) -> bool:
        """Whether ``other`` shuffles the same history the same way, with the same market."""
        return (
            other.series is self.series
            and other.permutations == self.permutations
            and other.seed == self.seed
            and other.costs is self.costs
            and other.initial_capital == self.initial_capital
            and other.funding is self.funding
            and other.borrow is self.borrow
            and other.trade_from == self.trade_from
            and other.since == self.since
        )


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
    shuffles: Shuffles | None = None,
    since: pd.Timestamp | None = None,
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

    The candidates of a search share their shuffles and rivals: give each of their tests the
    same ``shuffles``, and what one test computed the next one reads.

    A strategy chosen on the bars before ``since`` is tested on the bars from it on (a
    holdout): only those are shuffled, and the ones it was chosen on keep their order, so
    that what decided the choice is the same in every shuffle.

    Raises:
        DomainError: As :func:`backtest_strategy`, fewer than one permutation, ``since``
            at the first bar or after the last, or ``shuffles`` of another history,
            market, seed, number of permutations or first shuffled bar.
    """
    shared = shuffles
    shuffles = Shuffles(
        series,
        permutations=permutations,
        seed=seed,
        costs=costs,
        initial_capital=initial_capital,
        funding=funding,
        borrow=borrow,
        trade_from=trade_from,
        since=since,
    )
    if shared is not None:
        if not shared.fits(shuffles):
            raise DomainError(
                "These shuffles are of another history, market, seed, number of permutations "
                "or first shuffled bar"
            )
        shuffles = shared
    observed = shuffles.sharpe(strategy)
    if observed is None:
        return PermutationTest(
            observed=None, permuted=(), untraded=0, p_value=None, rivals=len(rivals)
        )
    candidates = [strategy, *rivals]
    scores = [shuffles.best(candidates, index) for index in range(permutations)]
    ratios = tuple(score for score in scores if score is not None)
    untraded = permutations - len(ratios)
    beaten = sum(1 for ratio in ratios if ratio >= observed)
    if observed <= 0:
        beaten += untraded  # earning nothing is at least as much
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
        lambda end: _fused(series.head(end), strategy),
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
