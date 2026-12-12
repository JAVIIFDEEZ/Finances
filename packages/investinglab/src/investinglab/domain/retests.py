"""The retest cascade of a strategy: what its result depends on (ADR-0063).

CryptoWorld's ``retest_cascade``, StrategyQuant's retests, for a strategy of the grammar on
InvestingLab's pieces. Each retest attacks a different way of overfitting:

* **Noise** (:func:`noise_test`): the prices moved by noise in proportion to the range of a
  bar. The past is one realisation of a process; an edge survives bars slightly different,
  a curve fit lived on its exact highs and lows.
* **Starting bar** (:func:`starting_bar_test`): the history started later. A result that
  needs one alignment of the history came from where it was cut.
* **Skipped trades** (:func:`~investinglab.analytics.validation.skipped_trades`): a tenth of
  the trades missed at random, as live trading misses some.
* **Parameter sensitivity** (:func:`parameter_sensitivity`): its neighbours (ADR-0055). An
  edge does about as well next door; an overfit strategy lives on a narrow peak.
* **Temporal stability** (:func:`~investinglab.analytics.validation.temporal_stability`):
  whether its profit is spread over the history or came in one run.

It also splits the result by volatility regime: an edge that lives only in turbulent markets
is still an edge, but it is worth knowing before giving it capital.

The cascade **reports**; it does not rank nor filter. Its checks are ``True``, ``False`` or
``None`` (it could not measure: too few bars, too few trades, or a strategy that never
traded on the real history), and it survives when none failed and all measured. CryptoWorld
passes a retest it could not run; here a check that could not measure does not approve.
A run where the strategy never traded has no Sharpe ratio: it counts among the runs, and it
is not positive, but it enters no mean.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.analytics.search import neighbour
from investinglab.analytics.validation import (
    NOISE_FRACTION,
    PASS_SHARE,
    noise_amplitude,
    noisy_bars,
    regime_performance,
    skipped_trades,
    temporal_stability,
    volatility_regimes,
)
from investinglab.domain.backtest import _tradeable_bars
from investinglab.domain.costs import MarketCosts
from investinglab.domain.errors import DomainError
from investinglab.domain.series import PriceAdjustment
from investinglab.domain.strategy import backtest_strategy

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from investinglab.analytics.search import StrategySpec
    from investinglab.analytics.validation import (
        RegimePerformance,
        SkippedTrades,
        TemporalStability,
        VolatilityRegimes,
    )
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.series import PriceSeries

__all__ = [
    "MIN_NOISE_BARS",
    "MIN_SEGMENT",
    "NEIGHBOURS",
    "NEIGHBOUR_PASS_SHARE",
    "NOISE_RUNS",
    "OFFSETS",
    "NoiseTest",
    "ParameterSensitivity",
    "Retest",
    "RetestCascade",
    "StartingBarTest",
    "noise_test",
    "parameter_sensitivity",
    "retest_cascade",
    "starting_bar_test",
]

NOISE_RUNS: Final = 10
"""Histories with noise."""
MIN_NOISE_BARS: Final = 30
"""Fewest bars to put noise on."""
OFFSETS: Final = (0, 5, 11, 23, 37)
"""Bars the history starts later by (CryptoWorld's, prime so as not to align with a week)."""
MIN_SEGMENT: Final = 60
"""Fewest bars left to trade after a later start."""
NEIGHBOURS: Final = 11
"""Neighbours of the parameter sensitivity (CryptoWorld's ``k`` of 12 is them and the base)."""
NEIGHBOUR_PASS_SHARE: Final = 0.5
"""Share of the neighbours that must keep a positive Sharpe ratio (CryptoWorld's half)."""
_NEAR_ZERO: Final = 1e-9


class Retest(StrEnum):
    """The retests of the cascade, in the order it runs them."""

    NOISE = "noise"
    STARTING_BAR = "starting_bar"
    SKIPPED_TRADES = "skipped_trades"
    PARAMETER_SENSITIVITY = "parameter_sensitivity"
    TEMPORAL_STABILITY = "temporal_stability"


def _measured(sharpes: Sequence[float | None]) -> np.ndarray:
    return np.array([s for s in sharpes if s is not None], dtype=np.float64)


def _positive(sharpes: Sequence[float | None]) -> float:
    return sum(1 for s in sharpes if s is not None and s > 0) / len(sharpes)


def _median(sharpes: Sequence[float | None]) -> float | None:
    measured = _measured(sharpes)
    return float(np.median(measured)) if measured.size else None


def _p5(sharpes: Sequence[float | None]) -> float | None:
    measured = _measured(sharpes)
    return float(np.percentile(measured, 5)) if measured.size else None


def _mean(sharpes: Sequence[float | None]) -> float | None:
    measured = _measured(sharpes)
    return float(measured.mean()) if measured.size else None


def _degradation(observed: float, median: float | None) -> float | None:
    if median is None or abs(observed) <= _NEAR_ZERO:
        return None
    return (observed - median) / abs(observed)


@dataclass(frozen=True, slots=True)
class NoiseTest:
    """A strategy's Sharpe ratio on its history with noise on the prices.

    Attributes:
        observed: Its annualised Sharpe ratio on the history as it happened.
        sharpes: On each history with noise (``None``: it never traded there).
        amplitude: Standard deviation of the noise of a price, in the series' currency.
        fraction: The noise as a share of the mean range of a bar.
    """

    observed: float
    sharpes: tuple[float | None, ...]
    amplitude: float
    fraction: float = NOISE_FRACTION

    @property
    def positive(self) -> float:
        """Share of the histories with noise where its Sharpe ratio is positive."""
        return _positive(self.sharpes)

    @property
    def mean(self) -> float | None:
        """Mean Sharpe ratio of the histories where it traded."""
        return _mean(self.sharpes)

    @property
    def median(self) -> float | None:
        """Median Sharpe ratio of the histories where it traded."""
        return _median(self.sharpes)

    @property
    def p5(self) -> float | None:
        """Fifth percentile of the Sharpe ratio of the histories where it traded."""
        return _p5(self.sharpes)

    @property
    def degradation(self) -> float | None:
        """How much of the Sharpe ratio the noise takes: ``(observed - median) / |observed|``.

        High, the strategy lived on exact prices. ``None`` with an observed ratio of zero or
        no history with noise where it traded.
        """
        return _degradation(self.observed, self.median)

    def passed(self, threshold: float = PASS_SHARE) -> bool:
        """Whether its ratio stays positive in at least ``threshold`` of the histories."""
        return self.positive >= threshold


@dataclass(frozen=True, slots=True)
class StartingBarTest:
    """A strategy's Sharpe ratio with its history started later.

    Attributes:
        offsets: Bars each history starts later by (0: as it is).
        sharpes: Its annualised Sharpe ratio on each (``None``: it never traded there).
    """

    offsets: tuple[int, ...]
    sharpes: tuple[float | None, ...]

    @property
    def positive(self) -> float:
        """Share of the starts where its Sharpe ratio is positive."""
        return _positive(self.sharpes)

    @property
    def mean(self) -> float | None:
        """Mean Sharpe ratio of the starts where it traded."""
        return _mean(self.sharpes)

    @property
    def deviation(self) -> float | None:
        """Standard deviation of the Sharpe ratio of the starts where it traded."""
        measured = _measured(self.sharpes)
        return float(measured.std(ddof=1)) if measured.size > 1 else None

    @property
    def worst(self) -> float | None:
        """Lowest Sharpe ratio of the starts where it traded."""
        measured = _measured(self.sharpes)
        return float(measured.min()) if measured.size else None

    def passed(self, threshold: float = PASS_SHARE) -> bool:
        """Whether its ratio is positive in at least ``threshold`` of the starts."""
        return self.positive >= threshold


@dataclass(frozen=True, slots=True)
class ParameterSensitivity:
    """A strategy's Sharpe ratio against its neighbours' (ADR-0055).

    Attributes:
        observed: Its annualised Sharpe ratio.
        sharpes: Each neighbour's (``None``: it never traded).
        rejected: Neighbours the backtest refused: they are not tested.
    """

    observed: float
    sharpes: tuple[float | None, ...]
    rejected: int = 0

    @property
    def positive(self) -> float:
        """Share of the neighbours with a positive Sharpe ratio."""
        return _positive(self.sharpes)

    @property
    def mean(self) -> float | None:
        """Mean Sharpe ratio of the neighbours that traded."""
        return _mean(self.sharpes)

    @property
    def deviation(self) -> float | None:
        """Standard deviation of the Sharpe ratio of the neighbours that traded."""
        measured = _measured(self.sharpes)
        return float(measured.std(ddof=1)) if measured.size > 1 else None

    @property
    def p5(self) -> float | None:
        """Fifth percentile of the Sharpe ratio of the neighbours that traded."""
        return _p5(self.sharpes)

    @property
    def degradation(self) -> float | None:
        """Drop of the median neighbour against the strategy: ``(observed - median) / |observed|``.

        Large, the result depended on having hit the exact parameter.
        """
        return _degradation(self.observed, _median(self.sharpes))

    def passed(self, threshold: float = NEIGHBOUR_PASS_SHARE) -> bool:
        """Whether at least ``threshold`` of the neighbours keep a positive Sharpe ratio."""
        return self.positive >= threshold


@dataclass(frozen=True, slots=True)
class _Market:
    """What every backtest of a retest shares besides the prices and the strategy."""

    costs: CostModel | MarketCosts
    initial_capital: float
    funding: pd.Series | None
    borrow: pd.Series | None
    trade_from: pd.Timestamp | None

    def run(self, series: PriceSeries, strategy: StrategySpec) -> BacktestResult:
        return backtest_strategy(
            series,
            strategy,
            costs=self.costs,
            initial_capital=self.initial_capital,
            funding=self.funding,
            borrow=self.borrow,
            trade_from=self.trade_from,
        )

    def sharpe(self, series: PriceSeries, strategy: StrategySpec) -> float | None:
        return _sharpe(self.run(series, strategy))

    def from_(self, series: PriceSeries, offset: int) -> tuple[PriceSeries, _Market] | None:
        """The series and the market ``offset`` bars later, or ``None`` if too few are left."""
        index = series.bars.index
        first = 0 if self.trade_from is None else int(index.searchsorted(self.trade_from))
        if index.size - first - offset < MIN_SEGMENT:
            return None
        prices = series.with_bars(series.bars.iloc[offset:])
        kept = prices.bars.index
        later = _Market(
            costs=self.costs.on(kept) if isinstance(self.costs, MarketCosts) else self.costs,
            initial_capital=self.initial_capital,
            funding=None if self.funding is None else self.funding.loc[kept],
            borrow=None if self.borrow is None else self.borrow.loc[kept],
            trade_from=None if self.trade_from is None else index[first + offset],
        )
        return prices, later


def _sharpe(result: BacktestResult) -> float | None:
    found = result.significance().sharpe
    return None if found is None else found.point


def _with_noise(series: PriceSeries, prices: Mapping[str, np.ndarray]) -> PriceSeries:
    """The series with other prices: the dates and the volume stay."""
    bars = series.bars
    columns = dict(prices)
    if "volume" in bars.columns:
        columns["volume"] = bars["volume"].to_numpy(dtype=np.float64)
    adjustment = (
        PriceAdjustment.SPLITS_AND_DIVIDENDS if "adj_close" in bars.columns else series.adjustment
    )
    return series.with_bars(pd.DataFrame(columns, index=bars.index), adjustment=adjustment)


def noise_test(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    runs: int = NOISE_RUNS,
    fraction: float = NOISE_FRACTION,
    seed: int = 42,
) -> NoiseTest | None:
    """Backtest ``strategy`` on ``runs`` histories with noise on its prices (ADR-0063).

    Each price moves by a normal shock of ``fraction`` of the mean range of a bar
    (:func:`~investinglab.analytics.validation.noisy_bars`), on the prices the backtest
    trades; the dates, the volume and the market (costs, funding, borrow) stay. The other
    arguments are :func:`backtest_strategy`'s.

    Returns:
        The test, or ``None``: fewer than thirty bars, prices that do not move, or a strategy
        that never traded on the real history.

    Raises:
        DomainError: As :func:`backtest_strategy`, or fewer than one run.
    """
    market = _Market(costs, initial_capital, funding, borrow, trade_from)
    return _noise(series, strategy, market, None, runs=runs, fraction=fraction, seed=seed)


def _noise(
    series: PriceSeries,
    strategy: StrategySpec,
    market: _Market,
    observed: float | None,
    *,
    runs: int,
    fraction: float,
    seed: int,
) -> NoiseTest | None:
    """:func:`noise_test`, given the observed ratio when it is known."""
    if runs < 1:
        raise DomainError(f"Give at least one run, got {runs}")
    prices = _tradeable_bars(series)
    try:
        amplitude = noise_amplitude(prices["high"], prices["low"], prices["close"], fraction)
    except ValueError as error:
        raise DomainError(str(error)) from error
    if series.bars.index.size < MIN_NOISE_BARS or amplitude is None:
        return None
    if observed is None:
        observed = market.sharpe(series, strategy)
    if observed is None:
        return None
    rng = np.random.default_rng(seed)
    sharpes = tuple(
        market.sharpe(_with_noise(series, noisy_bars(prices, amplitude, rng)), strategy)
        for _ in range(runs)
    )
    return NoiseTest(observed=observed, sharpes=sharpes, amplitude=amplitude, fraction=fraction)


def starting_bar_test(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    offsets: Sequence[int] = OFFSETS,
) -> StartingBarTest | None:
    """Backtest ``strategy`` with its history started ``offsets`` bars later (ADR-0063).

    The history is cut: the indicators warm up again from the new start, as they would for
    someone who started looking then. With ``trade_from``, the first bar traded moves by the
    same offset, so that the warm-up keeps its length. Starts that leave fewer than sixty
    bars to trade are skipped. The other arguments are :func:`backtest_strategy`'s.

    Returns:
        The test, or ``None``: no start leaves sixty bars, or the strategy never traded on the
        real history.

    Raises:
        DomainError: As :func:`backtest_strategy`, or a negative offset.
    """
    if any(offset < 0 for offset in offsets):
        raise DomainError(f"Offsets must not be negative, got {tuple(offsets)}")
    market = _Market(costs, initial_capital, funding, borrow, trade_from)
    if market.sharpe(series, strategy) is None:
        return None
    return _starting(series, strategy, market, offsets)


def _starting(
    series: PriceSeries, strategy: StrategySpec, market: _Market, offsets: Sequence[int]
) -> StartingBarTest | None:
    """:func:`starting_bar_test` of a strategy that traded on the real history."""
    done: list[int] = []
    sharpes: list[float | None] = []
    for offset in offsets:
        later = market.from_(series, offset)
        if later is None:
            continue
        prices, moved = later
        done.append(offset)
        sharpes.append(moved.sharpe(prices, strategy))
    if not done:
        return None
    return StartingBarTest(offsets=tuple(done), sharpes=tuple(sharpes))


def parameter_sensitivity(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    neighbours: int = NEIGHBOURS,
    seed: int = 42,
) -> ParameterSensitivity | None:
    """Backtest ``neighbours`` neighbours of ``strategy``: its parameters nudged (ADR-0055).

    They are CryptoWorld's with the same seed. A neighbour the backtest refuses is not tested
    (its draw is made all the same, so the next ones do not move). The other arguments are
    :func:`backtest_strategy`'s.

    Returns:
        The test, or ``None``: the strategy never traded, or the backtest refused every
        neighbour.

    Raises:
        DomainError: As :func:`backtest_strategy`, or fewer than one neighbour.
    """
    if neighbours < 1:
        raise DomainError(f"Give at least one neighbour, got {neighbours}")
    market = _Market(costs, initial_capital, funding, borrow, trade_from)
    observed = market.sharpe(series, strategy)
    if observed is None:
        return None
    return _sensitivity(series, strategy, market, observed, neighbours=neighbours, seed=seed)


def _sensitivity(
    series: PriceSeries,
    strategy: StrategySpec,
    market: _Market,
    observed: float,
    *,
    neighbours: int,
    seed: int,
) -> ParameterSensitivity | None:
    """:func:`parameter_sensitivity` of a strategy with its observed ratio."""
    rng = np.random.default_rng(seed)
    sharpes: list[float | None] = []
    rejected = 0
    for _ in range(neighbours):
        nearby = neighbour(strategy, rng)
        try:
            sharpes.append(market.sharpe(series, nearby))
        except DomainError:
            rejected += 1
    if not sharpes:
        return None
    return ParameterSensitivity(observed=observed, sharpes=tuple(sharpes), rejected=rejected)


@dataclass(frozen=True, slots=True)
class RetestCascade:
    """Every retest of a strategy, and whether it survives them.

    Attributes:
        backtest: The strategy's backtest on the real history.
        noise: On histories with noise (``None``: not measured).
        starting_bar: With the history started later (``None``: not measured).
        skipped: With a tenth of its trades missed (``None``: fewer than five trades).
        sensitivity: Against its neighbours (``None``: not measured).
        stability: Its profit in ten equal periods (``None``: too few bars, or no result).
        regimes: The volatility regime of each bar of the series (``None``: too few bars).
        by_regime: Its result in each regime, over the bars it traded (``None``: no regimes,
            or no result).
    """

    backtest: BacktestResult = field(repr=False)
    noise: NoiseTest | None
    starting_bar: StartingBarTest | None
    skipped: SkippedTrades | None
    sensitivity: ParameterSensitivity | None
    stability: TemporalStability | None
    regimes: VolatilityRegimes | None = field(repr=False)
    by_regime: tuple[RegimePerformance, ...] | None

    @property
    def checks(self) -> Mapping[Retest, bool | None]:
        """Each retest: passed, failed, or ``None`` when it could not measure."""
        found: dict[Retest, bool | None] = {
            Retest.NOISE: None if self.noise is None else self.noise.passed(),
            Retest.STARTING_BAR: None if self.starting_bar is None else self.starting_bar.passed(),
            Retest.SKIPPED_TRADES: None if self.skipped is None else self.skipped.passed(),
            Retest.PARAMETER_SENSITIVITY: (
                None if self.sensitivity is None else self.sensitivity.passed()
            ),
            Retest.TEMPORAL_STABILITY: None if self.stability is None else self.stability.stable,
        }
        return MappingProxyType(found)

    @property
    def failed(self) -> tuple[Retest, ...]:
        """The retests it failed."""
        return tuple(retest for retest, passed in self.checks.items() if passed is False)

    @property
    def unmeasured(self) -> tuple[Retest, ...]:
        """The retests that could not measure."""
        return tuple(retest for retest, passed in self.checks.items() if passed is None)

    @property
    def survived(self) -> bool | None:
        """``False`` if it failed one; ``None`` if none failed but one could not measure."""
        if self.failed:
            return False
        return None if self.unmeasured else True


def retest_cascade(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    noise_runs: int = NOISE_RUNS,
    seed: int = 42,
    on_retest: Callable[[Retest], None] | None = None,
) -> RetestCascade:
    """Run every retest of ``strategy`` (ADR-0063): about thirty backtests.

    Its trades are those of its backtest on the real history, and its stability and regimes
    are over the returns of that backtest; the volatility of each bar is measured on the
    whole series, warm-up included. The other arguments are :func:`backtest_strategy`'s.

    Args:
        series: The prices, with the warm-up before ``trade_from``.
        strategy: The strategy.
        costs: As :func:`backtest_strategy`.
        initial_capital: As :func:`backtest_strategy`.
        funding: As :func:`backtest_strategy`.
        borrow: As :func:`backtest_strategy`.
        trade_from: As :func:`backtest_strategy`.
        noise_runs: Histories with noise.
        seed: Seed of the noise, of the trades missed and of the neighbours.
        on_retest: Called before each retest that backtests, with its name.

    Raises:
        DomainError: As :func:`backtest_strategy`.
    """
    if noise_runs < 1:
        raise DomainError(f"Give at least one run, got {noise_runs}")
    market = _Market(costs, initial_capital, funding, borrow, trade_from)
    result = market.run(series, strategy)
    observed = _sharpe(result)

    def announce(retest: Retest) -> None:
        if on_retest is not None:
            on_retest(retest)

    noise = starting = sensitivity = None
    if observed is not None:  # a strategy that never traded has nothing to retest
        announce(Retest.NOISE)
        noise = _noise(
            series, strategy, market, observed, runs=noise_runs, fraction=NOISE_FRACTION, seed=seed
        )
        announce(Retest.STARTING_BAR)
        starting = _starting(series, strategy, market, OFFSETS)
        announce(Retest.PARAMETER_SENSITIVITY)
        sensitivity = _sensitivity(
            series, strategy, market, observed, neighbours=NEIGHBOURS, seed=seed
        )
    skipped = skipped_trades([trade.return_ for trade in result.trades], seed=seed)
    returns = result.returns.to_numpy(dtype=np.float64)
    regimes = volatility_regimes(_tradeable_bars(series)["close"])
    stability = by_regime = None
    if observed is not None:  # without a result, nothing is spread in time or by regime
        stability = temporal_stability(returns)
        if regimes is not None:
            position = series.bars.index.get_indexer(result.returns.index)
            by_regime = regime_performance(returns, [regimes.labels[i] for i in position])
    return RetestCascade(
        backtest=result,
        noise=noise,
        starting_bar=starting,
        skipped=skipped,
        sensitivity=sensitivity,
        stability=stability,
        regimes=regimes,
        by_regime=by_regime,
    )
