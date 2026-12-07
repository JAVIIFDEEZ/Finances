"""The score a search ranks strategies by: CryptoWorld's ``evaluate_fitness`` (ADR-0060).

A search keeps what scores best, so its score decides what it finds. Return in sample would
reward the strategies that fit their history best, which are the ones least likely to work
after it. This score is out of sample and net of costs, and it charges for what makes a
result hard to believe:

* **Out-of-sample Sharpe ratio:** the mean over the tests of a walk-forward, the strategy
  fixed.
* **Overfitting:** half of what the Sharpe ratio loses from before each cut to after it.
* **Too few trades:** up to one point, by how far it falls short of its target.
* **Turnover:** two hundredths of a point per unit of capital traded beyond thirty.
* **Complexity:** ``parsimony`` per condition beyond three (zero by default).
* **Degenerate strategies:** three points off below the minimum of trades.

The trade targets come from the number of cuts, not from a fixed count
(:func:`trade_targets`): what has to tell strategies apart is each test of the walk-forward.

Numbers in, a number out. Without an out-of-sample Sharpe ratio there is no score: it is
``NaN``, never a zero.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from investinglab.analytics.search.grammar import StrategySpec

__all__ = [
    "DEGENERATE_PENALTY",
    "FREE_CONDITIONS",
    "FREE_TURNOVER",
    "GOOD_TRADES_PER_FOLD",
    "MIN_TRADES_PER_FOLD",
    "OVERFIT_WEIGHT",
    "TURNOVER_WEIGHT",
    "Fitness",
    "complexity",
    "fitness",
    "trade_targets",
]

MIN_TRADES_PER_FOLD: Final = 4
"""Trades per test below which a strategy is degenerate (CryptoWorld's power rule)."""
GOOD_TRADES_PER_FOLD: Final = 10
"""Trades per test from which the score stops charging for too few."""
OVERFIT_WEIGHT: Final = 0.5
"""What each point of Sharpe lost out of sample costs."""
FREE_TURNOVER: Final = 30.0
"""Capital traded, in units of the initial capital, that costs nothing."""
TURNOVER_WEIGHT: Final = 0.02
"""What each unit of capital traded beyond :data:`FREE_TURNOVER` costs."""
FREE_CONDITIONS: Final = 3
"""Conditions that cost nothing under parsimony."""
DEGENERATE_PENALTY: Final = 3.0
"""What a strategy below the minimum of trades loses."""


def complexity(spec: StrategySpec) -> int:
    """The conditions of every block, both sides counted.

    A strategy that trades both sides fits twice as many conditions to the same history; a
    parsimony that only counted the long side would make the family easiest to overfit the
    cheapest.
    """
    blocks = (spec.entry, spec.exit, spec.short_entry, spec.short_exit)
    return sum(len(block.conditions) for block in blocks if block is not None)


def trade_targets(splits: int) -> tuple[int, int]:
    """``(minimum, target)`` trades over the history for a walk-forward of ``splits`` cuts.

    Below the minimum (:data:`MIN_TRADES_PER_FOLD` a test) a strategy is degenerate; below
    the target (:data:`GOOD_TRADES_PER_FOLD` a test) the score charges for what is missing.
    Fixed counts would ask six trades a test of a long intraday history and let the search
    drift towards strategies that trade once a month.
    """
    folds = max(1, int(splits))
    return MIN_TRADES_PER_FOLD * folds, GOOD_TRADES_PER_FOLD * folds


@dataclass(frozen=True, slots=True)
class Fitness:
    """A strategy's score and every term of it.

    Attributes:
        out_of_sample: Mean annualised Sharpe ratio of the walk-forward's tests (``None``:
            it never traded in one).
        in_sample: Mean annualised Sharpe ratio before each cut (``None``: it never traded
            before one).
        overfit_gap: What the Sharpe ratio lost out of sample (never negative; zero without
            an in-sample ratio, since nothing in sample was there to lose).
        trades: Trades over the whole history.
        turnover: Capital traded over the initial capital.
        complexity: Conditions of every block (:func:`complexity`).
        trade_penalty: The charge for trading less than the target.
        turnover_penalty: The charge for turnover.
        complexity_penalty: The charge for complexity.
        degenerate: Whether it traded less than the minimum.
        value: The score (``NaN`` without an out-of-sample ratio).
    """

    out_of_sample: float | None
    in_sample: float | None
    overfit_gap: float
    trades: int
    turnover: float
    complexity: int
    trade_penalty: float
    turnover_penalty: float
    complexity_penalty: float
    degenerate: bool
    value: float


def fitness(
    *,
    out_of_sample: float | None,
    in_sample: float | None,
    trades: int,
    turnover: float,
    complexity: int,
    min_trades: int,
    target_trades: int,
    parsimony: float = 0.0,
) -> Fitness:
    """The score of a strategy from what its walk-forward and its backtest measured.

    ``out_of_sample - 0.5·gap - trade_penalty - turnover_penalty - complexity_penalty``, and
    three points off below ``min_trades`` (CryptoWorld's ``evaluate_fitness``).

    Args:
        out_of_sample: Mean out-of-sample Sharpe ratio (``None``: no score).
        in_sample: Mean in-sample Sharpe ratio.
        trades: Trades over the whole history.
        turnover: Capital traded over the initial capital.
        complexity: Conditions of every block.
        min_trades: Trades below which it is degenerate.
        target_trades: Trades from which nothing is charged for too few.
        parsimony: What each condition beyond three costs.

    Raises:
        ValueError: A negative count, a target below the minimum or a negative parsimony.
    """
    if min(trades, complexity, min_trades) < 0 or target_trades < min_trades:
        raise ValueError(
            f"Counts must be non-negative and the target at least the minimum, got "
            f"trades={trades}, complexity={complexity}, min={min_trades}, target={target_trades}"
        )
    if parsimony < 0:
        raise ValueError(f"The parsimony must be non-negative, got {parsimony}")
    gap = 0.0
    if out_of_sample is not None and in_sample is not None:
        gap = max(0.0, in_sample - out_of_sample)
    trade_penalty = (
        0.0 if trades >= target_trades else (target_trades - trades) / max(target_trades, 1)
    )
    turnover_penalty = max(0.0, turnover - FREE_TURNOVER) * TURNOVER_WEIGHT
    complexity_penalty = parsimony * max(0, complexity - FREE_CONDITIONS)
    degenerate = trades < min_trades
    value = math.nan
    if out_of_sample is not None:
        value = (
            out_of_sample
            - OVERFIT_WEIGHT * gap
            - trade_penalty
            - turnover_penalty
            - complexity_penalty
            - (DEGENERATE_PENALTY if degenerate else 0.0)
        )
    return Fitness(
        out_of_sample=out_of_sample,
        in_sample=in_sample,
        overfit_gap=gap,
        trades=trades,
        turnover=turnover,
        complexity=complexity,
        trade_penalty=trade_penalty,
        turnover_penalty=turnover_penalty,
        complexity_penalty=complexity_penalty,
        degenerate=degenerate,
        value=value,
    )
