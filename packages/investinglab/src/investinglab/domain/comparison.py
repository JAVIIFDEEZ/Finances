"""Strategies side by side on the same bars, and which one is better, if any (ADR-0080).

The decision a desk faces is not "is this strategy good?" but "which one gets the capital?".
CryptoWorld's comparator answers it by ranking: the best fitness, the best holdout, the best
return. A ranking always has a first, even when the gap is noise. Here two to four strategies
are backtested on the same bars with the same costs and compared in pairs:

* the **correlation** of their returns bar by bar: two profitable strategies that move
  together are one edge, and the least correlated pair diversifies most;
* the **difference of their Sharpe ratios** with its interval and p-value, Ledoit and Wolf's
  paired test (:func:`~investinglab.analytics.validation.sharpe_difference`), which uses
  what the two share instead of comparing two intervals;
* the p-values corrected by **Holm** for the pairs tested together, so that "A beats B" is
  wrong at most 5 % of the time across the whole comparison, not per pair.

A strategy **leads** only when it beats every other one, each by a difference that survives
the correction. Otherwise there is no leader, and saying so is the answer: the bars do not
tell the strategies apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import pandas as pd

from investinglab.analytics.search import correlations
from investinglab.analytics.validation import SharpeDifference, holm, sharpe_difference
from investinglab.domain.errors import DomainError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from investinglab.domain.backtest import BacktestResult

__all__ = [
    "COMPARISON_CONFIDENCE",
    "COMPARISON_LEVEL",
    "MAX_COMPARED",
    "MIN_COMPARED",
    "StrategyComparison",
    "StrategyPair",
    "compare_strategies",
]

MIN_COMPARED: Final = 2
"""Strategies a comparison needs."""
MAX_COMPARED: Final = 4
"""Strategies a comparison takes at most: six pairs, each charged for the others."""
COMPARISON_LEVEL: Final = 0.05
"""The probability of any false "A beats B" across a comparison."""
COMPARISON_CONFIDENCE: Final = 0.95
"""Level of each difference's interval."""


@dataclass(frozen=True, slots=True)
class StrategyPair:
    """Two of the strategies compared.

    Attributes:
        first: Position of the first, in the comparison's order.
        second: Position of the second (after the first).
        correlation: Of their returns bar by bar (``None``: it cannot be measured).
        difference: The first's Sharpe ratio less the second's, with its interval and
            unadjusted p-value (``None``: it cannot be measured).
        adjusted_p: The p-value corrected by Holm for every pair tested together.
        significant: Whether the difference survives the correction.
    """

    first: int
    second: int
    correlation: float | None
    difference: SharpeDifference | None
    adjusted_p: float | None
    significant: bool

    @property
    def better(self) -> int | None:
        """The position of the one with the higher Sharpe ratio, if the gap is not noise."""
        if not self.significant or self.difference is None:
            return None
        return self.first if self.difference.point > 0 else self.second


@dataclass(frozen=True, slots=True)
class StrategyComparison:
    """Two to four strategies backtested on the same bars, compared in pairs.

    Attributes:
        results: The backtests, in the order given.
        pairs: Every pair, first with second, first with third... in that order.
        level: The probability of any false claim allowed across the pairs.
        bars: The bars every strategy has a return on: what each pair is measured on.
    """

    results: tuple[BacktestResult, ...]
    pairs: tuple[StrategyPair, ...]
    level: float
    bars: int

    @property
    def leader(self) -> int | None:
        """The strategy that beats every other one beyond noise, if there is one."""
        for candidate in range(len(self.results)):
            involved = [p for p in self.pairs if candidate in (p.first, p.second)]
            if involved and all(p.better == candidate for p in involved):
                return candidate
        return None

    @property
    def most_diversifying(self) -> StrategyPair | None:
        """The pair whose returns move together least, by absolute correlation."""
        measured = [p for p in self.pairs if p.correlation is not None]
        return min(measured, key=lambda p: abs(p.correlation or 0.0)) if measured else None

    @property
    def untested(self) -> int:
        """Pairs whose difference could not be measured (a strategy that never moved)."""
        return sum(p.difference is None for p in self.pairs)


def compare_strategies(
    results: Sequence[BacktestResult],
    *,
    level: float = COMPARISON_LEVEL,
    confidence: float = COMPARISON_CONFIDENCE,
) -> StrategyComparison:
    """Compare backtests of different strategies on the same instrument and bars, in pairs.

    Args:
        results: Between :data:`MIN_COMPARED` and :data:`MAX_COMPARED` backtests of one
            instrument at one frequency, each of a different strategy.
        level: The probability of any false "A beats B" allowed across the pairs.
        confidence: Level of each difference's interval.

    Raises:
        DomainError: Too few or too many backtests, different instruments or frequencies,
            the same strategy twice, or a level or confidence outside (0, 1).
    """
    if not MIN_COMPARED <= len(results) <= MAX_COMPARED:
        raise DomainError(
            f"A comparison takes {MIN_COMPARED} to {MAX_COMPARED} strategies, got {len(results)}"
        )
    markets = {(r.instrument.symbol, r.frequency) for r in results}
    if len(markets) > 1:
        raise DomainError("The strategies compared must trade one instrument at one frequency")
    hashes = [r.strategy.definition_hash for r in results if r.strategy is not None]
    if len(set(hashes)) < len(hashes):
        raise DomainError("The same strategy cannot be compared with itself")
    if not 0 < level < 1:
        raise DomainError(f"level must be between 0 and 1, got {level}")
    if not 0 < confidence < 1:
        raise DomainError(f"confidence must be between 0 and 1, got {confidence}")
    returns = pd.concat([r.returns for r in results], axis=1, join="inner")
    columns = [returns.iloc[:, i].to_numpy(dtype=float) for i in range(len(results))]
    matrix = correlations(columns)
    year = results[0].periods_per_year
    positions = [(i, j) for i in range(len(results)) for j in range(i + 1, len(results))]
    differences = [
        sharpe_difference(columns[i], columns[j], periods_per_year=year, confidence=confidence)
        for i, j in positions
    ]
    tests = holm([d.p_value for d in differences if d is not None], level=level)
    family = iter(zip(tests.adjusted, tests.significant, strict=True))
    pairs = []
    for (i, j), difference in zip(positions, differences, strict=True):
        adjusted, kept = next(family) if difference is not None else (None, False)
        pairs.append(StrategyPair(i, j, matrix[i][j], difference, adjusted, kept))
    return StrategyComparison(
        results=tuple(results), pairs=tuple(pairs), level=level, bars=len(returns)
    )
