"""The book of a Laboratory search, and its strategies held together (ADR-0079).

Five robust strategies may be five ways of writing one edge. The book keeps the ones whose
returns in the search do not move together, best fitness first (CryptoWorld's
``decorrelate_finalists``, :func:`~investinglab.analytics.search.decorrelated_book`). Each one
set aside is a **variant** of the one it duplicates: it passed the same gate, and choosing
between the two is the user's decision.

The strategies kept are then held together in two ways (CryptoWorld's
``strategy_portfolio``), and both weightings are decided on the search's bars alone:

- **equal weight**, the reference;
- **hierarchical risk parity** (López de Prado, 2016) on the covariance of their returns in
  the search. It gives less capital to the strategy that swings more and treats two that
  move together as one bet, and it never inverts the covariance, whose estimation error
  Markowitz amplifies.

Both are measured on the **holdout**, which no strategy and no weight saw. CryptoWorld
estimates and measures on the same recent bars. The capital is split once, on the first bar
of the holdout, and each strategy then trades its share alone, as in two separate accounts.
Nothing is rebalanced, so no rebalancing cost has to be assumed.

No figure goes without its uncertainty: every Sharpe ratio on the holdout carries its
confidence interval, the probability that the true one is above zero (PSR), the bars it
would take to claim an edge and the bars it is measured on, as a backtest's does
(ADR-0052). A short holdout gives a wide interval, and says so. Each way of holding the
book says how concentrated it is (the effective number of bets, ``1 / Σw²``) and how much its
weights diversify on the history searched (the diversification ratio, ``Σ w·vol / vol_p``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.drawdown import max_drawdown
from investinglab.analytics.optimization import (
    OptimizationError,
    hierarchical_risk_parity_weights,
)
from investinglab.analytics.search import CORRELATION_THRESHOLD, correlations, decorrelated_book
from investinglab.analytics.validation import (
    min_track_record_length,
    probabilistic_sharpe_ratio,
    sharpe_confidence_interval,
)
from investinglab.domain.backtest import SharpeSignificance

if TYPE_CHECKING:
    from collections.abc import Sequence

    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.laboratory import Finalist

__all__ = [
    "CONFIDENCE",
    "MIN_MEMBERS",
    "BookVariant",
    "HeldTogether",
    "HoldoutRecord",
    "StrategyBook",
    "strategy_book",
]

MIN_MEMBERS: Final = 2
"""Strategies a book needs before holding them together diversifies anything."""
CONFIDENCE: Final = 0.95
"""Level of the Sharpe ratio's interval on the holdout."""


@dataclass(frozen=True, slots=True)
class BookVariant:
    """A robust strategy set aside from the book because it duplicates one kept.

    Attributes:
        finalist: The strategy set aside.
        of: The kept strategy it duplicates (the first, best fitness first, it clashes with).
        correlation: The correlation of their returns in the search. Its sign says whether
            they move together or against each other; either way it is the same source.
    """

    finalist: Finalist
    of: Finalist
    correlation: float


@dataclass(frozen=True, slots=True)
class HoldoutRecord:
    """What a strategy, or several held together, did on the holdout.

    Attributes:
        total_return: Final value over the capital it started with, less one.
        significance: How sure its Sharpe ratio on the holdout is, as for a backtest
            (ADR-0052): the ratio with its interval at :data:`CONFIDENCE` (``None``: its
            value never moved), the probability that the true one is above zero and the bars
            it would take to claim an edge.
        max_drawdown: Worst fall from a running peak, counting the capital it started with
            (non-positive).
        bars: The bars of the holdout it is measured on.
    """

    total_return: float
    significance: SharpeSignificance
    max_drawdown: float
    bars: int


@dataclass(frozen=True, slots=True)
class HeldTogether:
    """One way of holding the book's strategies together.

    Attributes:
        weights: The share of the capital each strategy kept gets, in the book's order.
            They add up to one.
        holdout: What the strategies so held did on the holdout.
        effective_bets: ``1 / Σw²``: as many strategies as it holds when the weights are
            equal, one when a single strategy takes everything.
        diversification: The weighted volatility of the members over the volatility of the
            whole, on the history searched (``Σ w·vol / vol_p``): one when they move as one,
            higher the more they offset each other (``None`` without volatility).
    """

    weights: tuple[float, ...]
    holdout: HoldoutRecord
    effective_bets: float
    diversification: float | None


@dataclass(frozen=True, slots=True)
class StrategyBook:
    """The robust strategies of a search with different sources of return.

    Attributes:
        members: The strategies kept, best fitness first.
        variants: The robust strategies set aside, each with the one it duplicates.
        threshold: The absolute correlation from which two strategies are the same source.
        unmeasured: Pairs compared whose correlation could not be measured.
        correlation: The correlation of the members' returns in the search, in their order
            (``None`` where a pair cannot be measured).
        alone: What each member did on the holdout on its own, in their order.
        equal: The members at equal weight (``None`` with fewer than :data:`MIN_MEMBERS`).
        hrp: The members by hierarchical risk parity (``None`` with fewer than
            :data:`MIN_MEMBERS`, or when a member's returns in the search never moved).
    """

    members: tuple[Finalist, ...]
    variants: tuple[BookVariant, ...]
    threshold: float
    unmeasured: int
    correlation: tuple[tuple[float | None, ...], ...]
    alone: tuple[HoldoutRecord, ...]
    equal: HeldTogether | None
    hrp: HeldTogether | None


def _searched(finalist: Finalist) -> np.ndarray:
    """Its returns bar by bar on the history searched."""
    backtest = finalist.fitness.backtest
    if backtest is None:  # pragma: no cover - a gated strategy was backtested
        raise ValueError(f"{finalist.strategy.definition_hash} has no backtest in the search")
    return backtest.returns.to_numpy(dtype=np.float64)


def _record(growth: pd.Series, periods_per_year: float) -> HoldoutRecord:
    """The record of a value that starts at one on the bar before the holdout."""
    previous = growth.shift(1)
    previous.iloc[0] = 1.0
    returns = (growth / previous - 1.0).to_numpy(dtype=np.float64)
    ppy = periods_per_year
    return HoldoutRecord(
        total_return=float(growth.iloc[-1] - 1.0),
        significance=SharpeSignificance(
            sharpe=sharpe_confidence_interval(returns, periods_per_year=ppy, confidence=CONFIDENCE),
            psr=probabilistic_sharpe_ratio(returns, periods_per_year=ppy),
            min_track_record=min_track_record_length(
                returns, periods_per_year=ppy, confidence=CONFIDENCE
            ),
            benchmark=0.0,
        ),
        max_drawdown=max_drawdown(pd.Series(np.concatenate(([1.0], growth.to_numpy())))),
        bars=int(returns.size),
    )


def _growth(holdout: BacktestResult) -> pd.Series:
    """Its equity on the holdout over the capital it started with."""
    return holdout.equity / holdout.config.initial_capital


def _diversification(weights: np.ndarray, covariance: np.ndarray) -> float | None:
    """``Σ w·vol / vol_p`` on ``covariance`` (``None`` without volatility to compare)."""
    if not np.isfinite(covariance).all():
        return None
    whole = float(weights @ covariance @ weights)
    if whole <= 0:
        return None
    each = np.sqrt(np.clip(np.diag(covariance), 0.0, None))
    return float(weights @ each) / math.sqrt(whole)


def _held(members: Sequence[Finalist], weights: np.ndarray, covariance: np.ndarray) -> HeldTogether:
    """The members with the capital split once by ``weights``, each trading its share."""
    growth = sum(
        (w * _growth(m.holdout) for w, m in zip(weights, members, strict=True)),
        start=pd.Series(0.0, index=members[0].holdout.equity.index),
    )
    return HeldTogether(
        weights=tuple(float(w) for w in weights),
        holdout=_record(growth, members[0].holdout.periods_per_year),
        effective_bets=1.0 / float(np.sum(weights**2)),
        diversification=_diversification(weights, covariance),
    )


def _hrp(covariance: np.ndarray) -> np.ndarray | None:
    """Hierarchical risk parity on the covariance of their returns in the search."""
    if not np.isfinite(covariance).all():
        return None
    try:
        return hierarchical_risk_parity_weights(covariance)
    except OptimizationError:
        return None


def strategy_book(
    finalists: Sequence[Finalist], *, threshold: float = CORRELATION_THRESHOLD
) -> StrategyBook:
    """The book of ``finalists``, and its strategies held together on the holdout.

    Args:
        finalists: The robust strategies of one search, over the same bars, best fitness
            first.
        threshold: The absolute correlation of returns from which two are the same source.

    Returns:
        The members and the variants; with two members or more, how they did held
        together, equally and by hierarchical risk parity.

    Raises:
        ValueError: A threshold outside (0, 1].
    """
    found = decorrelated_book(
        [_searched(f) for f in finalists],
        [f.fitness.value for f in finalists],
        threshold=threshold,
    )
    members = tuple(finalists[i] for i in found.kept)
    variants = tuple(
        BookVariant(finalists[v.position], finalists[v.of], v.correlation) for v in found.variants
    )
    alone = tuple(_record(_growth(m.holdout), m.holdout.periods_per_year) for m in members)
    equal = hrp = None
    if len(members) >= MIN_MEMBERS:
        covariance = np.cov(np.column_stack([_searched(m) for m in members]), rowvar=False)
        equal = _held(members, np.full(len(members), 1.0 / len(members)), covariance)
        weights = _hrp(covariance)
        hrp = None if weights is None else _held(members, weights, covariance)
    return StrategyBook(
        members=members,
        variants=variants,
        threshold=found.threshold,
        unmeasured=found.unmeasured,
        correlation=correlations([_searched(m) for m in members]),
        alone=alone,
        equal=equal,
        hrp=hrp,
    )
