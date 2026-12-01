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
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.analytics.validation import (
    DEFAULT_BLOCK,
    DEFAULT_MEAN_BLOCK,
    NullWorld,
    Verdict,
    null_returns,
    wilson_interval,
)
from investinglab.domain.errors import DomainError
from investinglab.domain.robustness import PRESETS, RobustnessBudget, strategy_robustness
from investinglab.domain.series import DataSource, PriceAdjustment
from investinglab.domain.strategy import backtest_strategy

if TYPE_CHECKING:
    from collections.abc import Mapping

    from investinglab.analytics.search import StrategySpec
    from investinglab.analytics.validation import Interval
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.series import PriceSeries

__all__ = [
    "FALSE_POSITIVE_LIMIT",
    "FalsePositives",
    "Procedure",
    "false_positives",
    "null_series",
]

FALSE_POSITIVE_LIMIT: Final = 0.05
"""The most a validation procedure may approve on worlds without edge (the plan's 5 %)."""


def null_series(
    series: PriceSeries,
    kind: NullWorld | str,
    *,
    rng: np.random.Generator,
    mean_block: float = DEFAULT_MEAN_BLOCK,
    block: int = DEFAULT_BLOCK,
) -> PriceSeries:
    """A SYNTHETIC series without edge, on the calendar of ``series``.

    Its returns are a null world of the real ones (:func:`null_returns`), compounded from the
    first price. Each bar opens at the previous close; its wicks above and below are drawn
    from the real bars' (as fractions of the body), and so is its volume: the texture is the
    market's, the order of its moves is not.

    Raises:
        DomainError: The series is too short, or cannot be resampled.
    """
    world = NullWorld(kind)
    prices = series.prices.to_numpy(dtype=np.float64)
    returns = prices[1:] / prices[:-1] - 1
    try:
        moves = null_returns(
            world, returns, len(prices) - 1, rng=rng, mean_block=mean_block, block=block
        )
    except ValueError as error:
        raise DomainError(f"No null world of {series.symbol}: {error}") from error
    close = prices[0] * np.concatenate(([1.0], np.cumprod(1 + moves)))
    opens = np.concatenate(([close[0]], close[:-1]))
    bars = series.bars
    top, bottom = np.maximum(opens, close), np.minimum(opens, close)
    picks = rng.integers(0, len(bars), size=len(bars))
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
        dataset=f"null-world:{world}:{series.symbol}",
    )
    return series.with_bars(
        pd.DataFrame(frame, index=bars.index), source=source, adjustment=PriceAdjustment.RAW
    )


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
    plan = budget or PRESETS["fast"]
    how = Procedure(procedure)
    rng = np.random.default_rng(seed)
    tested = robust = 0
    for _ in range(worlds):
        world = null_series(series, kind, rng=rng)
        if how is Procedure.EACH:
            verdicts = [
                strategy_robustness(world, spec, costs=costs, budget=plan).verdict.verdict
                for spec in strategies.values()
            ]
        else:
            trials = [backtest_strategy(world, spec, costs=costs) for spec in strategies.values()]
            chosen = max(range(len(trials)), key=lambda i: _sharpe(trials[i]))
            spec = list(strategies.values())[chosen]
            found = strategy_robustness(world, spec, costs=costs, budget=plan, trials=trials)
            verdicts = [found.verdict.verdict]
        tested += len(verdicts)
        robust += sum(verdict is Verdict.ROBUST for verdict in verdicts)
    return FalsePositives(
        world=NullWorld(kind), procedure=how, worlds=worlds, tested=tested, robust=robust
    )
