"""The dossier of a strategy the Laboratory kept: what it was judged on and what came after.

A search judged a strategy on its bars, and the registry keeps what it measured (ADR-0087).
The dossier puts that evidence beside what the strategy does today on the same market:

* **the search's bars**, which chose it (``search``): an in-sample record, the most flattering;
* **its holdout**, which the search never saw while choosing (``holdout``), measured again as
  the Laboratory measured it: on the bars the search had, trading from the first bar of the
  holdout. With the same data and costs it gives the same figures (``reproduced``); when it
  does not, the data were revised or the costs differ;
* **the bars since the search ended** (``since``), which nobody had when it was chosen: the
  only record that no selection could have flattered. Whether it still earns is a test, the
  probability that its true Sharpe ratio is above zero (PSR), not a glance at a number.

Every period is its own backtest, starting flat on its first bar, with the bars of the search
before it to warm its indicators up. None of this changes what the registry kept.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import pandas as pd

from investinglab.domain.costs import MarketCosts
from investinglab.domain.errors import DomainError
from investinglab.domain.strategy import backtest_strategy

if TYPE_CHECKING:
    from investinglab.analytics.backtest import CostModel
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.laboratory import KeptStrategy
    from investinglab.domain.series import PriceSeries

__all__ = [
    "FORWARD_CONFIDENCE",
    "DossierPeriod",
    "ForwardEvidence",
    "StrategyDossier",
    "Stretch",
    "forward_evidence",
    "strategy_dossier",
]

FORWARD_CONFIDENCE: Final = 0.95
"""How sure the bars since the search must be to confirm or contradict an edge (one-sided)."""


class Stretch(StrEnum):
    """A stretch of a kept strategy's history."""

    SEARCH = "search"
    HOLDOUT = "holdout"
    SINCE = "since"


class ForwardEvidence(StrEnum):
    """What the bars since the search say of its edge.

    Confirmed: its PSR against zero reaches :data:`FORWARD_CONFIDENCE`. Contradicted: it is at
    most ``1 - FORWARD_CONFIDENCE`` (as sure that it has no edge). Undecided: in between, too
    few bars to tell. Unmeasured: no bars since, no trades, or a ratio that cannot be
    estimated.
    """

    CONFIRMED = "confirmed"
    UNDECIDED = "undecided"
    CONTRADICTED = "contradicted"
    UNMEASURED = "unmeasured"


@dataclass(frozen=True, slots=True)
class DossierPeriod:
    """One period of the dossier: a backtest that starts flat on its first bar.

    Attributes:
        stretch: Which one.
        result: Its backtest, from its first bar to its last.
    """

    stretch: Stretch
    result: BacktestResult

    @property
    def start(self) -> pd.Timestamp:
        """Its first bar."""
        return pd.Timestamp(self.result.equity.index[0])

    @property
    def end(self) -> pd.Timestamp:
        """Its last bar."""
        return pd.Timestamp(self.result.equity.index[-1])

    @property
    def bars(self) -> int:
        """How many bars it has."""
        return len(self.result.equity)

    @property
    def trades(self) -> int:
        """Positions it opened in the period."""
        return len(self.result.trades)

    @property
    def total_return(self) -> float:
        """Its return, net of costs."""
        return self.result.total_return

    @property
    def buy_and_hold(self) -> float:
        """Holding the instrument over the same bars."""
        return self.result.buy_and_hold

    @property
    def sharpe(self) -> float | None:
        """Annualised Sharpe ratio, as the Laboratory measures it; ``None`` without trades."""
        return None if not self.result.trades else self.result.sharpe()

    @property
    def max_drawdown(self) -> float | None:
        """Worst fall from a peak (non-positive); ``None`` if it cannot be measured."""
        found = self.result.metrics().max_drawdown
        return found if math.isfinite(found) else None

    @property
    def psr(self) -> float | None:
        """Probability that its true Sharpe ratio is above zero.

        ``None`` without trades or where the ratio cannot be estimated.
        """
        if not self.result.trades:
            return None
        found = self.result.significance().psr
        return found if math.isfinite(found) else None

    @property
    def bars_needed(self) -> float | None:
        """Bars it would take for its edge to be claimed at :data:`FORWARD_CONFIDENCE`.

        Fewer than :attr:`bars`: claimed already; ``inf`` if it shows no edge; ``None`` where
        it cannot be estimated.
        """
        if not self.result.trades:
            return None
        found = self.result.significance(confidence=FORWARD_CONFIDENCE).min_track_record
        return None if math.isnan(found) else found


@dataclass(frozen=True, slots=True)
class StrategyDossier:
    """A kept strategy's evidence beside what it does today on its market.

    Attributes:
        kept: What the registry kept when its search judged it.
        search_start: The first bar its search had.
        holdout_start: The first bar of its holdout.
        search_end: The last bar its search had.
        periods: The search's bars, its holdout and, if there are any, the bars since.
        curve: One backtest over every bar, from the first of the search to the last
            available: the curve to draw, with the periods marked on it.
    """

    kept: KeptStrategy
    search_start: pd.Timestamp
    holdout_start: pd.Timestamp
    search_end: pd.Timestamp
    periods: tuple[DossierPeriod, ...]
    curve: BacktestResult

    def __post_init__(self) -> None:
        order = tuple(p.stretch for p in self.periods)
        if order not in {(Stretch.SEARCH, Stretch.HOLDOUT), tuple(Stretch)}:
            raise DomainError(f"A dossier has its search, its holdout and the bars since: {order}")

    def period(self, which: Stretch) -> DossierPeriod | None:
        """One of its periods (``None``: no bars since the search)."""
        return next((p for p in self.periods if p.stretch is which), None)

    @property
    def holdout(self) -> DossierPeriod:
        """Its holdout, measured again."""
        found = self.period(Stretch.HOLDOUT)
        assert found is not None  # noqa: S101 - __post_init__ keeps it
        return found

    @property
    def since(self) -> DossierPeriod | None:
        """The bars since its search ended; ``None`` if there are none yet."""
        return self.period(Stretch.SINCE)

    @property
    def reproduced(self) -> bool:
        """Whether its holdout, measured again, gives what the registry kept.

        The same trades, Sharpe ratio and return: the same data and the same costs.
        """
        kept, measured = self.kept, self.holdout
        if measured.trades != kept.holdout_trades:
            return False
        if not math.isclose(measured.total_return, kept.holdout_return, abs_tol=1e-9):
            return False
        if kept.holdout_sharpe is None or measured.sharpe is None:
            return kept.holdout_sharpe is None and measured.sharpe is None
        return math.isclose(measured.sharpe, kept.holdout_sharpe, rel_tol=1e-9, abs_tol=1e-12)

    @property
    def evidence(self) -> ForwardEvidence:
        """What the bars since the search say of its edge."""
        since = self.since
        return forward_evidence(None if since is None else since.psr)


def forward_evidence(psr: float | None) -> ForwardEvidence:
    """What a record that no selection saw says of an edge, by its PSR against zero.

    Args:
        psr: The probability that its true Sharpe ratio is above zero; ``None`` (or ``NaN``)
            where it cannot be estimated.
    """
    if psr is None or math.isnan(psr):
        return ForwardEvidence.UNMEASURED
    if psr >= FORWARD_CONFIDENCE:
        return ForwardEvidence.CONFIRMED
    if psr <= 1.0 - FORWARD_CONFIDENCE:
        return ForwardEvidence.CONTRADICTED
    return ForwardEvidence.UNDECIDED


def strategy_dossier(
    series: PriceSeries,
    kept: KeptStrategy,
    *,
    holdout_start: pd.Timestamp,
    search_end: pd.Timestamp,
    costs: CostModel | MarketCosts,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
) -> StrategyDossier:
    """The dossier of a kept strategy on ``series``: the bars from its search's first on.

    Args:
        series: Its market's bars from the first its search had to the last available.
        kept: What the registry kept.
        holdout_start: The first bar of its search's holdout.
        search_end: The last bar its search had.
        costs: What trading costs on its market, over every bar of ``series``.
        initial_capital: Equity before each period's first bar.
        funding: A perpetual's funding, bar by bar, over every bar of ``series``.

    Raises:
        DomainError: The bars do not cover the search, or the strategy cannot be traded on
            them.
    """
    index = series.bars.index
    if not index[0] < holdout_start <= search_end <= index[-1]:
        raise DomainError(
            f"{series.symbol} has bars from {index[0]} to {index[-1]}: they do not cover a "
            f"search with its holdout from {holdout_start} to {search_end}"
        )

    def run(part: PriceSeries, trade_from: pd.Timestamp | None = None) -> BacktestResult:
        bars = part.bars.index
        return backtest_strategy(
            part,
            kept.strategy,
            costs=costs.on(bars) if isinstance(costs, MarketCosts) else costs,
            initial_capital=initial_capital,
            funding=None if funding is None else funding.loc[bars],
            trade_from=trade_from,
        )

    before = index[index < holdout_start][-1]
    searched = series.between(None, search_end)
    periods = [
        DossierPeriod(Stretch.SEARCH, run(series.between(None, before))),
        DossierPeriod(Stretch.HOLDOUT, run(searched, holdout_start)),
    ]
    after = index[index > search_end]
    if len(after):
        periods.append(DossierPeriod(Stretch.SINCE, run(series, after[0])))
    return StrategyDossier(
        kept=kept,
        search_start=index[0],
        holdout_start=holdout_start,
        search_end=search_end,
        periods=tuple(periods),
        curve=run(series),
    )
