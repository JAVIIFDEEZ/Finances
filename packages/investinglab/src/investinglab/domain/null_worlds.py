"""How often the robustness verdict approves a strategy where there is nothing to find (ADR-0056).

A verdict that says *robust* on worlds without edge is a verdict about luck. This module builds
such worlds from a real series (:mod:`investinglab.analytics.validation.null_worlds`) and
measures, on them, the share of the robustness tests that come out *robust*: the verdict's
false positive rate, with its uncertainty.

Two procedures are measured, because they fail differently:

* **each strategy on its own** (``EACH``): every strategy given is tested as written, its PBO
  and deflated Sharpe over its neighbours;
* **the best of a search** (``BEST``): the strategy with the best Sharpe ratio is chosen and
  tested with every backtest of the search as its trials, as a selection would be.

The worlds are SYNTHETIC by construction: their source says ``synthetic`` and names the
world, and they keep only the calendar and the texture of the real series.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.analytics.validation import (
    DEFAULT_BLOCK,
    DEFAULT_MEAN_BLOCK,
    DEFAULT_MEMORY,
    NullWorld,
    Verdict,
    edge_returns,
    null_returns,
    sharpe_confidence_interval,
    wilson_interval,
)
from investinglab.domain.errors import DomainError
from investinglab.domain.robustness import (
    PRESETS,
    RobustnessBudget,
    StrategyRobustness,
    strategy_robustness,
)
from investinglab.domain.series import DataSource, PriceAdjustment
from investinglab.domain.strategy import backtest_strategy

if TYPE_CHECKING:
    from collections.abc import Mapping

    from numpy.typing import NDArray

    from investinglab.analytics.search import StrategySpec
    from investinglab.analytics.validation import Interval
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.series import PriceSeries

__all__ = [
    "FALSE_POSITIVE_LIMIT",
    "FalsePositives",
    "Procedure",
    "edge_series",
    "edge_sharpes",
    "false_positives",
    "null_series",
    "procedure_robustness",
]

FALSE_POSITIVE_LIMIT: Final = 0.05
"""The most a validation procedure may approve on worlds without edge (the plan's 5 %)."""


def _calendar(series: PriceSeries, length: int) -> pd.DatetimeIndex:
    """``length`` bars from the first of ``series``: its own, then on at its usual step."""
    index = pd.DatetimeIndex(series.bars.index)
    if length <= len(index):
        return index[:length]
    extra = length - len(index)
    with pd.option_context("future.infer_freq_returns_offset", True):  # noqa: FBT003 - its pairs
        # an offset, not a name
        step = index.freq or pd.infer_freq(index)
    if step is not None:
        after = pd.date_range(index[-1], periods=extra + 1, freq=step)[1:]
    else:
        usual = pd.Series(index).diff().median()
        after = pd.DatetimeIndex([index[-1] + usual * k for k in range(1, extra + 1)])
    return pd.DatetimeIndex(index.append(after), name=index.name)


def _world(
    series: PriceSeries, moves: NDArray[np.float64], rng: np.random.Generator, dataset: str
) -> PriceSeries:
    """A SYNTHETIC series of ``moves`` with the texture of ``series``'s bars.

    Each bar opens at the previous close; its wicks above and below are drawn from the real
    bars' (as fractions of the body), and so is its volume.
    """
    prices = series.prices.to_numpy(dtype=np.float64)
    close = prices[0] * np.concatenate(([1.0], np.cumprod(1 + moves)))
    opens = np.concatenate(([close[0]], close[:-1]))
    bars = series.bars
    top, bottom = np.maximum(opens, close), np.minimum(opens, close)
    picks = rng.integers(0, len(bars), size=len(close))
    frame = {"open": opens, "high": top, "low": bottom, "close": close}
    if {"open", "high", "low"} <= set(bars.columns):
        real_open, real_close = bars["open"].to_numpy(), bars["close"].to_numpy()
        upper = bars["high"].to_numpy() / np.maximum(real_open, real_close) - 1
        lower = 1 - bars["low"].to_numpy() / np.minimum(real_open, real_close)
        frame["high"] = top * (1 + np.clip(upper[picks], 0, None))
        frame["low"] = bottom * (1 - np.clip(lower[picks], 0, 0.99))
    if "volume" in bars.columns:
        frame["volume"] = bars["volume"].to_numpy(dtype=np.float64)[picks]
    source = DataSource(
        provider="synthetic",
        retrieved_at=series.source.retrieved_at,
        dataset=f"{dataset}:{series.symbol}",
    )
    return series.with_bars(
        pd.DataFrame(frame, index=_calendar(series, len(close))),
        source=source,
        adjustment=PriceAdjustment.RAW,
    )


def _returns(series: PriceSeries) -> NDArray[np.float64]:
    prices = series.prices.to_numpy(dtype=np.float64)
    found: NDArray[np.float64] = prices[1:] / prices[:-1] - 1
    return found


def null_series(
    series: PriceSeries,
    kind: NullWorld | str,
    *,
    rng: np.random.Generator,
    mean_block: float = DEFAULT_MEAN_BLOCK,
    block: int = DEFAULT_BLOCK,
    length: int | None = None,
) -> PriceSeries:
    """A SYNTHETIC series without edge, on the calendar of ``series``.

    Its returns are a null world of the real ones (:func:`null_returns`), compounded from the
    first price. Each bar opens at the previous close; its wicks above and below are drawn
    from the real bars' (as fractions of the body), and so is its volume: the texture is the
    market's, the order of its moves is not.

    With another ``length``, the world goes on at the series' usual step. A bootstrap is drawn
    as long as asked (:func:`edge_series` without memory), and a random walk takes its
    volatility from such a bootstrap. A block permutation only reorders the series, so it
    keeps its length.

    Raises:
        DomainError: The series is too short, cannot be resampled, or a block permutation is
            asked for another length.
    """
    world = NullWorld(kind)
    if length is not None and length != len(series.bars):
        if world is NullWorld.BLOCK_PERMUTATION:
            raise DomainError("A block permutation reorders the series: it keeps its length")
        drawn = edge_series(series, persistence=0.0, rng=rng, length=length)
        if world is NullWorld.BOOTSTRAP:
            source = replace(drawn.source, dataset=f"null-world:{world}:{series.symbol}")
            return drawn.with_bars(drawn.bars, source=source)
        return null_series(drawn, world, rng=rng, mean_block=mean_block, block=block)
    returns = _returns(series)
    try:
        moves = null_returns(
            world, returns, len(returns), rng=rng, mean_block=mean_block, block=block
        )
    except ValueError as error:
        raise DomainError(f"No null world of {series.symbol}: {error}") from error
    return _world(series, moves, rng, f"null-world:{world}")


def edge_series(
    series: PriceSeries,
    *,
    persistence: float,
    rng: np.random.Generator,
    memory: int = DEFAULT_MEMORY,
    length: int | None = None,
) -> PriceSeries:
    """A SYNTHETIC series with memory: an edge of known sign, with the texture of ``series``.

    Its returns are :func:`edge_returns` of the real ones: momentum with ``persistence > 0``,
    reversion with ``persistence < 0``. The bars are built as :func:`null_series` builds
    them. Longer than ``series``, it goes on at the series' usual step.

    Args:
        series: The real series the world is built from.
        persistence: How much of the recent mean return carries over to the next bar.
        rng: The generator the draws come from.
        memory: Bars whose mean return the drift follows.
        length: Bars of the world (those of ``series`` by default).

    Raises:
        DomainError: A persistence outside the stationary range, or a series too short.
    """
    returns = _returns(series)
    bars = len(series.bars) if length is None else length
    try:
        moves = edge_returns(returns, bars - 1, persistence=persistence, memory=memory, rng=rng)
    except ValueError as error:
        raise DomainError(f"No world with memory of {series.symbol}: {error}") from error
    return _world(series, moves, rng, f"edge-world:{persistence:+g}x{memory}")


def edge_sharpes(
    series: PriceSeries,
    strategies: Mapping[str, StrategySpec],
    *,
    persistence: float,
    memory: int = DEFAULT_MEMORY,
    paths: int = 8,
    length: int = 4_000,
    seed: int = 42,
    costs: CostModel = NO_COSTS,
) -> dict[str, float | None]:
    """Each strategy's true Sharpe ratio in a world with memory: what it earns there for good.

    The edge of a world with memory is a property of the world and the strategy together; it
    is measured on ``paths`` long, independent worlds (``length`` bars each), so that the
    error of the measure is small next to that of any sample. The Sharpe ratio is of every
    bar of all the paths at once, annualised as the series' backtests are.

    Returns:
        The annualised Sharpe ratio of each strategy, ``None`` if it never traded.

    Raises:
        DomainError: As :func:`edge_series`, or fewer than one path.
    """
    if paths < 1:
        raise DomainError(f"Measure on at least one path, got {paths}")
    rng = np.random.default_rng(seed)
    worlds = [
        edge_series(series, persistence=persistence, memory=memory, rng=rng, length=length)
        for _ in range(paths)
    ]
    found: dict[str, float | None] = {}
    for name, spec in strategies.items():
        results = [backtest_strategy(world, spec, costs=costs) for world in worlds]
        pooled = np.concatenate([result.returns.to_numpy(dtype=np.float64) for result in results])
        sharpe = sharpe_confidence_interval(pooled, periods_per_year=results[0].periods_per_year)
        traded = any(result.trades for result in results)
        found[name] = sharpe.point if traded and sharpe is not None else None
    return found


class Procedure(StrEnum):
    """What is tested in each null world."""

    EACH = "each"
    """Every strategy, on its own."""
    BEST = "best"
    """The strategy with the best Sharpe ratio, with the others as its search's trials."""


@dataclass(frozen=True, slots=True)
class FalsePositives:
    """How often the verdict said *robust* on worlds without edge.

    Attributes:
        world: How the worlds were built.
        procedure: What was tested in each.
        worlds: Worlds built.
        tested: Robustness tests run.
        robust: Tests whose verdict was *robust*: false positives, every one.
    """

    world: NullWorld
    procedure: Procedure
    worlds: int
    tested: int
    robust: int

    @property
    def rate(self) -> float:
        """Share of the tests that approved (``NaN`` without tests)."""
        return self.robust / self.tested if self.tested else math.nan

    def interval(self, confidence: float = 0.95) -> Interval | None:
        """The rate with its Wilson interval (``None`` without tests)."""
        return wilson_interval(self.robust, self.tested, confidence=confidence)

    def exceeds(self, limit: float = FALSE_POSITIVE_LIMIT) -> bool:
        """Whether the rate is above ``limit`` beyond doubt: its whole interval is."""
        found = self.interval()
        return found is not None and found.low > limit


def _sharpe(result: BacktestResult) -> float:
    found = result.significance().sharpe
    return -math.inf if found is None else found.point


def procedure_robustness(
    series: PriceSeries,
    strategies: Mapping[str, StrategySpec],
    procedure: Procedure | str,
    *,
    budget: RobustnessBudget | None = None,
    costs: CostModel = NO_COSTS,
) -> list[tuple[str, StrategyRobustness]]:
    """The robustness tests a procedure runs on one series, each with its strategy's name.

    ``EACH`` tests every strategy on its own; ``BEST`` tests only the one with the best
    Sharpe ratio, with every backtest of the search as its trials.

    Args:
        series: The series (a world, null or with memory).
        strategies: The strategies, by name.
        procedure: Every strategy on its own, or the best of them as a search would choose.
        budget: What each robustness test computes (``fast`` by default).
        costs: What each order costs.
    """
    plan = budget or PRESETS["fast"]
    if Procedure(procedure) is Procedure.EACH:
        return [
            (name, strategy_robustness(series, spec, costs=costs, budget=plan))
            for name, spec in strategies.items()
        ]
    names = list(strategies)
    trials = [backtest_strategy(series, strategies[name], costs=costs) for name in names]
    chosen = max(range(len(trials)), key=lambda i: _sharpe(trials[i]))
    name = names[chosen]
    found = strategy_robustness(series, strategies[name], costs=costs, budget=plan, trials=trials)
    return [(name, found)]


def false_positives(
    series: PriceSeries,
    strategies: Mapping[str, StrategySpec],
    *,
    kind: NullWorld | str,
    procedure: Procedure | str = Procedure.EACH,
    worlds: int = 20,
    seed: int = 42,
    budget: RobustnessBudget | None = None,
    costs: CostModel = NO_COSTS,
) -> FalsePositives:
    """Test ``strategies`` on ``worlds`` null worlds of ``series`` and count the *robust*.

    Args:
        series: The real series the worlds are built from.
        strategies: The strategies, by name.
        kind: How the worlds are built.
        procedure: Every strategy on its own, or the best of them as a search would choose.
        worlds: Null worlds to build.
        seed: Seed of the worlds (and of each test's draws, through its budget's).
        budget: What each robustness test computes (``fast`` by default).
        costs: What each order costs: none by default, the kindest world for a strategy.

    Raises:
        DomainError: No strategy, fewer than one world, or a series without null worlds.
    """
    if not strategies:
        raise DomainError("Give at least one strategy to test")
    if worlds < 1:
        raise DomainError(f"Build at least one null world, got {worlds}")
    how = Procedure(procedure)
    rng = np.random.default_rng(seed)
    tested = robust = 0
    for _ in range(worlds):
        world = null_series(series, kind, rng=rng)
        found = procedure_robustness(world, strategies, how, budget=budget, costs=costs)
        tested += len(found)
        robust += sum(test.verdict.verdict is Verdict.ROBUST for _, test in found)
    return FalsePositives(
        world=NullWorld(kind), procedure=how, worlds=worlds, tested=tested, robust=robust
    )
