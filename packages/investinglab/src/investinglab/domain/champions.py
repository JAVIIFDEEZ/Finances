"""Saved strategies of several markets held together, judged where no search looked (ADR-0089).

A strategy the Laboratory kept is a bet on one market. Held beside the strategies of other
markets it can lower the risk of the whole, if their returns do not move together. This
module measures that, with the rules of the book of one search (ADR-0079) carried across
markets:

* **one axis of sessions.** Each strategy's value is read once a session: the last value of
  each session date, the market's date for intraday bars and the bar's own date for daily
  ones (ADR-0039). Only the sessions on which **every** market traded are compared, so a
  holiday is never a flat day: the move across it falls on the next session they share.
* **decided before, measured after.** The portfolio could first be formed when the last of
  its searches ended (:attr:`ChampionPortfolio.formed`). The weights are decided on the
  sessions up to then, which include the bars that chose each strategy: what they did there
  is shown, labelled as flattered. What they did on the sessions after, which no search and
  no weight saw, is the record that counts, judged by its PSR as a dossier is
  (:func:`~investinglab.domain.dossier.forward_evidence`).
* **two ways of holding them**, as the book does: equal weight, the reference, and
  hierarchical risk parity (López de Prado, 2016) on the covariance of their returns up to
  :attr:`~ChampionPortfolio.formed`. The capital is split once when a window starts, and each
  strategy then trades its share alone, as in separate accounts: nothing is rebalanced, so no
  rebalancing cost has to be assumed.
* **one currency per strategy.** Each return is in its own market's currency, as if the
  currency were hedged; the conversion is not modelled, and the currencies are listed.

Two strategies whose returns move together beyond the book's threshold are the same source
of return: they are flagged, never dropped, because choosing between them is the user's
decision.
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
from investinglab.analytics.search import CORRELATION_THRESHOLD, correlations
from investinglab.analytics.validation import (
    min_track_record_length,
    probabilistic_sharpe_ratio,
    sharpe_confidence_interval,
)
from investinglab.domain.backtest import SharpeSignificance
from investinglab.domain.dossier import FORWARD_CONFIDENCE, ForwardEvidence, forward_evidence
from investinglab.domain.errors import DomainError
from investinglab.domain.laboratory import Standing, family_symbol
from investinglab.domain.time import Frequency

if TYPE_CHECKING:
    from collections.abc import Sequence

    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.dossier import StrategyDossier
    from investinglab.domain.laboratory import KeptStrategy, SearchRecord

__all__ = [
    "MAX_MEMBERS",
    "MIN_ESTIMATION",
    "MIN_MEMBERS",
    "ChampionPortfolio",
    "HeldAcross",
    "MemberRecord",
    "SameSource",
    "SessionRecord",
    "champion_portfolio",
    "champions",
    "session_dates",
]

MIN_MEMBERS: Final = 2
"""Strategies a portfolio needs before holding them together diversifies anything."""
MAX_MEMBERS: Final = 8
"""Strategies a portfolio holds at most: each one is a dossier measured afresh."""
MIN_ESTIMATION: Final = 20
"""Returns in common before :attr:`ChampionPortfolio.formed` needed to estimate a covariance."""
_YEAR_DAYS: Final = 365.25


@dataclass(frozen=True, slots=True)
class SessionRecord:
    """What a strategy, or several held together, did over a window of shared sessions.

    Attributes:
        total_return: Final value over the value it started the window with, less one.
        significance: How sure its Sharpe ratio is (ADR-0052): the ratio with its interval at
            :data:`~investinglab.domain.dossier.FORWARD_CONFIDENCE` (``None``: its value never
            moved, or too few returns), the probability that the true one is above zero and
            the sessions it would take to claim an edge.
        max_drawdown: Worst fall from a running peak, counting the value it started with
            (non-positive).
        sessions: The returns it is measured on: one per shared session after the first.
    """

    total_return: float
    significance: SharpeSignificance
    max_drawdown: float
    sessions: int


@dataclass(frozen=True, slots=True)
class MemberRecord:
    """What one strategy of the portfolio did on its own.

    Attributes:
        in_sample: On the shared sessions up to :attr:`ChampionPortfolio.formed`, which
            include the bars that chose it.
        forward: On the shared sessions after it, which no search saw (``None``: none yet).
    """

    in_sample: SessionRecord
    forward: SessionRecord | None


@dataclass(frozen=True, slots=True)
class HeldAcross:
    """One way of holding the portfolio's strategies together.

    Attributes:
        weights: The share of the capital each strategy gets, in the portfolio's order. They
            add up to one.
        in_sample: What they so held did up to :attr:`ChampionPortfolio.formed`.
        forward: What they did on the shared sessions after it (``None``: none yet).
        effective_bets: ``1 / Σw²``: as many strategies as it holds when the weights are
            equal, one when a single strategy takes everything.
        diversification: The weighted volatility of the members over the volatility of the
            whole, up to :attr:`ChampionPortfolio.formed` (``Σ w·vol / vol_p``): one when
            they move as one, higher the more they offset each other (``None`` without a
            covariance to measure it on).
    """

    weights: tuple[float, ...]
    in_sample: SessionRecord
    forward: SessionRecord | None
    effective_bets: float
    diversification: float | None


@dataclass(frozen=True, slots=True)
class SameSource:
    """Two strategies of the portfolio whose returns move together: one source of return.

    Attributes:
        first: The position of the first in the portfolio.
        second: The position of the second.
        correlation: Of their returns up to :attr:`ChampionPortfolio.formed`; its sign says
            whether they move together or against each other, the same source either way.
    """

    first: int
    second: int
    correlation: float


@dataclass(frozen=True, slots=True)
class ChampionPortfolio:
    """Saved strategies of several markets held together.

    Attributes:
        members: The dossier of each strategy, in the order asked.
        values: Each member's value on the shared sessions over its value on the first, one
            column per member in their order, indexed by session date (midnight UTC).
        formed: The last shared session on or before the day the last search ended: when the
            portfolio could first be formed. The weights are decided on the sessions up to it.
        periods_per_year: Shared sessions in a year, counted over the shared span: about 252
            with a stock market among the members, 365 with crypto markets alone.
        threshold: The absolute correlation from which two strategies are the same source.
        correlation: Of the members' returns up to :attr:`formed`, in their order (``None``
            where a pair cannot be measured).
        forward_correlation: The same on the sessions after it.
        same_source: The pairs at or beyond :attr:`threshold` up to :attr:`formed`.
        alone: What each member did on its own, in their order.
        equal: The members at equal weight.
        hrp: The members by hierarchical risk parity (``None`` with fewer than
            :data:`MIN_ESTIMATION` returns up to :attr:`formed`, or when a member's value
            never moved there).
    """

    members: tuple[StrategyDossier, ...]
    values: pd.DataFrame
    formed: pd.Timestamp
    periods_per_year: float
    threshold: float
    correlation: tuple[tuple[float | None, ...], ...]
    forward_correlation: tuple[tuple[float | None, ...], ...]
    same_source: tuple[SameSource, ...]
    alone: tuple[MemberRecord, ...]
    equal: HeldAcross
    hrp: HeldAcross | None

    @property
    def sessions(self) -> int:
        """The sessions on which every market traded."""
        return len(self.values)

    @property
    def forward_sessions(self) -> int:
        """The shared sessions after :attr:`formed`, which no search saw."""
        return int((self.values.index > self.formed).sum())

    @property
    def currencies(self) -> tuple[str, ...]:
        """Each member's currency, in their order: returns are not converted."""
        return tuple(str(m.curve.instrument.currency) for m in self.members)

    @property
    def average_correlation(self) -> float | None:
        """The mean correlation of the pairs measured up to :attr:`formed`."""
        found = [
            value
            for i, row in enumerate(self.correlation)
            for j, value in enumerate(row)
            if j > i and value is not None
        ]
        return float(np.mean(found)) if found else None

    @property
    def held(self) -> HeldAcross:
        """The way of holding it that is judged: risk parity, or equal weight without it."""
        return self.hrp if self.hrp is not None else self.equal

    @property
    def evidence(self) -> ForwardEvidence:
        """What the sessions after :attr:`formed` say of the portfolio :attr:`held`."""
        forward = self.held.forward
        return forward_evidence(None if forward is None else forward.significance.psr)

    def curve(self, held: HeldAcross) -> pd.Series:
        """The value of the members ``held`` together on every shared session, from one.

        The capital is split by its weights on the first session, as in its in-sample
        record, and again on :attr:`formed`, as in its forward record: the curve joins the
        two windows that its figures measure.
        """
        weights = np.asarray(held.weights, dtype=np.float64)
        before, after = _windows(self.values, self.formed)
        first = _split(before, weights)
        if not len(after):
            return first
        second = _split(after, weights) * first.iloc[-1]
        joined: pd.Series = pd.concat([first, second.iloc[1:]])
        return joined


def _readable(result: BacktestResult) -> None:
    """Refuse a curve the portfolio cannot read once a session."""
    frequency = result.frequency
    if not (frequency is Frequency.DAY_1 or frequency.is_intraday):
        raise DomainError(
            f"A portfolio reads each strategy once a session: bars of a day or less, "
            f"not {frequency} ({result.instrument.symbol})"
        )


def session_dates(result: BacktestResult, times: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """The session date of each instant of ``result``'s market, as midnight UTC.

    Intraday bars belong to the market's date; daily bars are labelled with their session
    date already (ADR-0039).
    """
    if times.tz is None:
        times = times.tz_localize("UTC")
    zone = result.instrument.timezone if result.frequency.is_intraday else "UTC"
    local = times.tz_convert(zone).tz_localize(None).normalize()
    return pd.DatetimeIndex(local).tz_localize("UTC")


def _by_session(dossier: StrategyDossier) -> pd.Series:
    """The member's value over its capital, the last of each session date."""
    curve = dossier.curve
    growth = curve.equity.dropna() / curve.config.initial_capital
    dates = session_dates(curve, pd.DatetimeIndex(growth.index))
    return pd.Series(growth.to_numpy(dtype=float), index=dates).groupby(level=0).last()


def _returns(values: pd.DataFrame) -> np.ndarray:
    """Simple returns from one shared session to the next, one column per member."""
    array = values.to_numpy(dtype=np.float64)
    found: np.ndarray = array[1:] / array[:-1] - 1.0
    return found


def _record(growth: pd.Series, periods_per_year: float) -> SessionRecord:
    """The record of a value over a window of two sessions or more, from its first."""
    values = growth.to_numpy(dtype=np.float64)
    returns = values[1:] / values[:-1] - 1.0
    ppy = periods_per_year
    return SessionRecord(
        total_return=float(values[-1] / values[0] - 1.0),
        significance=SharpeSignificance(
            sharpe=sharpe_confidence_interval(
                returns, periods_per_year=ppy, confidence=FORWARD_CONFIDENCE
            ),
            psr=probabilistic_sharpe_ratio(returns, periods_per_year=ppy),
            min_track_record=min_track_record_length(
                returns, periods_per_year=ppy, confidence=FORWARD_CONFIDENCE
            ),
            benchmark=0.0,
        ),
        max_drawdown=max_drawdown(pd.Series(values / values[0])),
        sessions=int(returns.size),
    )


def _split(values: pd.DataFrame, weights: np.ndarray) -> pd.Series:
    """The members' values with the capital split once, by ``weights``, on the first row."""
    shares = values / values.iloc[0]
    return pd.Series(shares.to_numpy(dtype=np.float64) @ weights, index=values.index)


def _windows(values: pd.DataFrame, formed: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The sessions up to ``formed``, and ``formed`` with the sessions after it.

    The forward window starts from the session it is formed on, its base: its first return
    is the move from ``formed`` to the next shared session.
    """
    before = values.loc[values.index <= formed]
    after = values.loc[values.index >= formed]
    return before, after if len(after) > 1 else after.iloc[:0]


def _diversification(weights: np.ndarray, covariance: np.ndarray | None) -> float | None:
    """``Σ w·vol / vol_p`` on ``covariance`` (``None`` without volatility to compare)."""
    if covariance is None or not np.isfinite(covariance).all():
        return None
    whole = float(weights @ covariance @ weights)
    if whole <= 0:
        return None
    each = np.sqrt(np.clip(np.diag(covariance), 0.0, None))
    return float(weights @ each) / math.sqrt(whole)


def _held(
    windows: tuple[pd.DataFrame, pd.DataFrame],
    weights: np.ndarray,
    covariance: np.ndarray | None,
    periods_per_year: float,
) -> HeldAcross:
    before, after = windows
    return HeldAcross(
        weights=tuple(float(w) for w in weights),
        in_sample=_record(_split(before, weights), periods_per_year),
        forward=_record(_split(after, weights), periods_per_year) if len(after) else None,
        effective_bets=1.0 / float(np.sum(weights**2)),
        diversification=_diversification(weights, covariance),
    )


def _hrp(covariance: np.ndarray | None) -> np.ndarray | None:
    """Hierarchical risk parity on the covariance up to the day it is formed."""
    if covariance is None:
        return None
    try:  # a value that never moved has no variance, and no risk to share
        return hierarchical_risk_parity_weights(covariance)
    except OptimizationError:
        return None


def _same_source(
    correlation: tuple[tuple[float | None, ...], ...], threshold: float
) -> tuple[SameSource, ...]:
    return tuple(
        SameSource(i, j, value)
        for i, row in enumerate(correlation)
        for j, value in enumerate(row)
        if j > i and value is not None and abs(value) >= threshold
    )


def _distinct(members: Sequence[StrategyDossier]) -> None:
    if not MIN_MEMBERS <= len(members) <= MAX_MEMBERS:
        raise DomainError(
            f"A portfolio holds {MIN_MEMBERS} to {MAX_MEMBERS} strategies, not {len(members)}"
        )
    seen = [
        (family_symbol(m.curve.instrument.symbol), m.curve.frequency, m.kept.definition_hash)
        for m in members
    ]
    if len(set(seen)) < len(seen):
        raise DomainError("A portfolio holds each strategy of a market once")


def champion_portfolio(
    members: Sequence[StrategyDossier], *, threshold: float = CORRELATION_THRESHOLD
) -> ChampionPortfolio:
    """Hold the strategies of ``members`` together across their markets.

    Args:
        members: The dossier of each strategy (:func:`~investinglab.domain.dossier.
            strategy_dossier`), from :data:`MIN_MEMBERS` to :data:`MAX_MEMBERS`, each one
            strategy of one market at most once, with bars of a day or less.
        threshold: The absolute correlation of returns from which two are the same source.

    Returns:
        Their values on the sessions they share, what each did alone and how they did held
        together, before and after the portfolio could be formed.

    Raises:
        DomainError: Too few or too many members, one repeated, bars coarser than a day, or
            fewer than two sessions shared before the last search ended.
        ValueError: A threshold outside (0, 1].
    """
    if not 0.0 < threshold <= 1.0:
        raise ValueError(f"The threshold is a correlation in (0, 1], not {threshold}")
    members = tuple(members)
    _distinct(members)
    for member in members:
        _readable(member.curve)
    values = pd.concat([_by_session(m) for m in members], axis=1, join="inner")
    values.columns = pd.RangeIndex(len(members))
    ends = [session_dates(m.curve, pd.DatetimeIndex([m.search_end]))[0] for m in members]
    shared_before = values.index[values.index <= max(ends)]
    if len(shared_before) < 2:  # noqa: PLR2004 - a return needs two sessions
        raise DomainError(
            "Its markets share fewer than two sessions before the last search ended: "
            "there is nothing to decide the weights on"
        )
    formed = pd.Timestamp(shared_before[-1])
    values = values / values.iloc[0]
    span = (values.index[-1] - values.index[0]).days
    periods_per_year = (len(values) - 1) / (span / _YEAR_DAYS)
    windows = _windows(values, formed)
    before, after = windows
    estimation = _returns(before)
    covariance = np.cov(estimation, rowvar=False) if len(estimation) >= MIN_ESTIMATION else None
    correlation = correlations(list(estimation.T))
    weights = _hrp(covariance)
    return ChampionPortfolio(
        members=members,
        values=values,
        formed=formed,
        periods_per_year=periods_per_year,
        threshold=threshold,
        correlation=correlation,
        forward_correlation=correlations(list(_returns(after).T)) if len(after) else (),
        same_source=_same_source(correlation, threshold),
        alone=tuple(
            MemberRecord(
                in_sample=_record(before[i], periods_per_year),
                forward=_record(after[i], periods_per_year) if len(after) else None,
            )
            for i in range(len(members))
        ),
        equal=_held(
            windows, np.full(len(members), 1.0 / len(members)), covariance, periods_per_year
        ),
        hrp=None if weights is None else _held(windows, weights, covariance, periods_per_year),
    )


def champions(
    searches: Sequence[SearchRecord], *, limit: int = MAX_MEMBERS
) -> tuple[tuple[SearchRecord, KeptStrategy], ...]:
    """The champion of each market: the best validated strategy of its latest search.

    A market is a symbol (as :func:`~investinglab.domain.laboratory.family_symbol` reads it)
    at one frequency. Its champion comes from the most recent search of it that validated a
    strategy; a candidate is never a champion, and a market without a validated strategy
    has none.

    Args:
        searches: The searches, the most recent first, each with its strategies best first.
        limit: The markets to keep at most, the most recently searched first.
    """
    found: dict[tuple[str, Frequency], tuple[SearchRecord, KeptStrategy]] = {}
    for search in searches:
        market = (family_symbol(search.symbol), search.frequency)
        if market in found:
            continue
        best = next((k for k in search.strategies if k.standing is Standing.VALIDATED), None)
        if best is not None:
            found[market] = (search, best)
    return tuple(found.values())[:limit]
