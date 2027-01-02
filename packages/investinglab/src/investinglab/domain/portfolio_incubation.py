"""Incubating a portfolio of strategies: the forward record of several held together (ADR-0090).

The champion portfolio (ADR-0089) judges its weights on the sessions after its last search
ended, but whoever opens it has already seen them: like a strategy's dossier, it is not a
forward record. This module is: a :class:`PortfolioIncubationPlan` fixes the strategies, their
markets and costs and the share of the capital each gets, and :func:`portfolio_facts` reads
what they did together from then on, for the same gate that judges a single strategy
(:func:`~investinglab.domain.incubation.evaluate`).

How the record is read:

* each member trades its share alone from the first bar that opens at or after the moment
  it was fixed, as a separate paper account would, with its market's costs; its capital is
  split once and never rebalanced, as in the champion portfolio;
* each member's equity is read once a session, the last value of each session date, and
  only the sessions on which every market traded count: a holiday in one market is a gap,
  and what the other moved falls on the next shared session, never filled and never lost;
* the portfolio's value on a shared session is the sum of its members' equities. Each one is
  in its market's currency, as if the currency were hedged: the portfolio's capital is a
  notional split among them, and its result is the sum of theirs;
* its daily returns start from the capital it was fixed with, so the first shared session
  counts; decay is judged on each shared session with the trades closed by its end, as for
  a strategy; the trades are those every member closed since it was fixed.

What it does not say: that the weights were decided before the bars they are judged on (only
a moment stamped by the server makes the record forward, ADR-0075), nor that holding the
strategies together beats holding them apart.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.relative import relative_performance
from investinglab.analytics.validation import sharpe_consistency
from investinglab.domain.champions import MAX_MEMBERS, MIN_MEMBERS, session_dates
from investinglab.domain.errors import DomainError
from investinglab.domain.incubation import (
    DecayRule,
    ForwardComparison,
    IncubationFacts,
    IncubationPlan,
    IncubationPolicy,
    IncubationVerdict,
    closed_trades,
    decayed_at,
    evaluate,
    incubation_facts,
    market_instant,
    market_utc,
)
from investinglab.domain.time import Frequency

if TYPE_CHECKING:
    from collections.abc import Sequence

    from investinglab.analytics.search import StrategySpec
    from investinglab.domain.backtest import BacktestResult, BacktestTrade

__all__ = [
    "WEIGHT_TOLERANCE",
    "PortfolioIncubationPlan",
    "PortfolioIncubationVerdict",
    "PortfolioMember",
    "judge_portfolio",
    "portfolio_comparison",
    "portfolio_facts",
]

WEIGHT_TOLERANCE: Final = 1e-6
"""How far from one the weights of a plan may add up: rounding, never a looser portfolio."""

_DAY: Final = pd.Timedelta(days=1)
_LAST_INSTANT: Final = pd.Timedelta(days=1) - pd.Timedelta(1, "ns")


@dataclass(frozen=True, slots=True)
class PortfolioMember:
    """One strategy of a portfolio being incubated, with its market's costs and its share.

    Attributes:
        symbol: What it trades.
        strategy: Its definition.
        weight: Its share of the portfolio's capital, above zero.
        frequency: Its bars: a day or less (the gate reads a daily equity).
        profile: The market's cost profile; the symbol's by default.
        taxable: Whether purchases pay the market's tax, if not presumed.
        commission_bps: The broker's commission, over the profile's.
        minimum_commission: Its minimum per order.
        slippage_bps: The slippage, over the profile's.
    """

    symbol: str
    strategy: StrategySpec
    weight: float
    frequency: Frequency = Frequency.DAY_1
    profile: str | None = None
    taxable: bool | None = None
    commission_bps: float | None = None
    minimum_commission: float | None = None
    slippage_bps: float | None = None

    def __post_init__(self) -> None:
        if not (math.isfinite(self.weight) and self.weight > 0):
            raise DomainError(f"a member's weight must be above zero, got {self.weight}")
        self.plan(1.0)  # the same checks as a strategy's incubation

    @property
    def key(self) -> tuple[str, str, str]:
        """What makes it one member: its market, as written and trimmed, and its definition."""
        return (self.symbol.strip(), self.frequency.value, self.strategy.definition_hash)

    def plan(self, capital: float, policy: IncubationPolicy | None = None) -> IncubationPlan:
        """It as a strategy's incubation with ``capital``: its share, traded alone."""
        return IncubationPlan(
            symbol=self.symbol,
            strategy=self.strategy,
            frequency=self.frequency,
            profile=self.profile,
            taxable=self.taxable,
            commission_bps=self.commission_bps,
            minimum_commission=self.minimum_commission,
            slippage_bps=self.slippage_bps,
            initial_capital=capital,
            policy=policy or IncubationPolicy(),
        )


@dataclass(frozen=True, slots=True)
class PortfolioIncubationPlan:
    """What is fixed when a portfolio starts incubating: it is judged on exactly this.

    Attributes:
        members: Two to eight strategies, each market and definition once, in the order
            they are shown.
        initial_capital: The notional split among them by their weights.
        policy: What the portfolio must show: only ever more than CryptoWorld's gate.
    """

    members: tuple[PortfolioMember, ...]
    initial_capital: float = 10_000.0
    policy: IncubationPolicy = field(default_factory=IncubationPolicy)

    def __post_init__(self) -> None:
        if not MIN_MEMBERS <= len(self.members) <= MAX_MEMBERS:
            raise DomainError(
                f"a portfolio incubates {MIN_MEMBERS} to {MAX_MEMBERS} strategies, "
                f"got {len(self.members)}"
            )
        keys = [member.key for member in self.members]
        if len(set(keys)) != len(keys):
            raise DomainError("each strategy goes into a portfolio once per market")
        total = math.fsum(member.weight for member in self.members)
        if abs(total - 1.0) > WEIGHT_TOLERANCE:
            raise DomainError(f"the weights of a portfolio add up to one, got {total}")
        if not (math.isfinite(self.initial_capital) and self.initial_capital > 0):
            raise DomainError(f"initial_capital must be positive, got {self.initial_capital}")
        looser = self.policy.looser_than()
        if looser:
            raise DomainError(
                "an incubation can only ask more than CryptoWorld's gate; this one asks less "
                f"in {', '.join(looser)}"
            )

    @property
    def weights(self) -> tuple[float, ...]:
        """Each member's share, in order."""
        return tuple(member.weight for member in self.members)

    @property
    def definition_hash(self) -> str:
        """What identifies the portfolio: its members and their weights, in any order.

        The costs, the capital and the policy are not part of it: fixing the same
        portfolio again with others is fixing the same portfolio, and the first stands.
        """
        canonical = sorted([*member.key, repr(round(member.weight, 9))] for member in self.members)
        text = json.dumps(canonical, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]

    def plans(self) -> tuple[IncubationPlan, ...]:
        """Each member as a strategy's incubation, with its share of the capital."""
        return tuple(
            member.plan(self.initial_capital * member.weight, self.policy)
            for member in self.members
        )


@dataclass(frozen=True, slots=True)
class PortfolioIncubationVerdict:
    """Whether a portfolio has incubated, with what each member did forward on its own.

    Attributes:
        verdict: The gate on the portfolio: the same as a strategy's, on its joint value.
        members: Each member's forward record alone, with its share of the capital; not
            gated: only the portfolio is.
        weights: Each member's share, in order.
        value: The portfolio's value over its capital on each shared session since it was
            fixed, labelled with the session date (midnight UTC); empty before the first.
        periods_per_year: Shared sessions in a year: the fewest of its markets'.
    """

    verdict: IncubationVerdict
    members: tuple[IncubationFacts, ...]
    weights: tuple[float, ...]
    value: pd.Series
    periods_per_year: float

    @property
    def incubated(self) -> bool:
        """Whether the portfolio meets every requirement."""
        return self.verdict.incubated

    @property
    def sessions(self) -> int:
        """Shared sessions since it was fixed."""
        return len(self.value)


@dataclass(frozen=True, slots=True)
class _Forward:
    """A member's equity on each of its session dates since the portfolio was fixed."""

    equity: pd.Series
    trades: tuple[BacktestTrade, ...]


def _forward(result: BacktestResult, since: pd.Timestamp) -> _Forward:
    """The member's equity since ``since``, the last of each session date, and its trades."""
    zone = result.instrument.timezone
    equity = result.equity.dropna()
    labels = pd.DatetimeIndex(equity.index)
    since_mask = market_utc(labels, zone) >= since
    kept = equity[since_mask]
    dates = session_dates(result, pd.DatetimeIndex(kept.index))
    by_session = pd.Series(kept.to_numpy(dtype=float), index=dates).groupby(level=0).last()
    trades = tuple(
        trade
        for trade in closed_trades(result.trades)
        if market_instant(trade.entry_time, zone) >= since
    )
    return _Forward(by_session, trades)


def _readable(result: BacktestResult) -> None:
    frequency = result.frequency
    if not (frequency is Frequency.DAY_1 or frequency.is_intraday):
        raise DomainError(
            f"incubation reads a daily equity: bars of a day or less, not {frequency} "
            f"({result.instrument.symbol})"
        )


def portfolio_facts(
    results: Sequence[BacktestResult],
    *,
    since: pd.Timestamp,
    as_of: pd.Timestamp,
    rule: DecayRule | None = None,
) -> tuple[IncubationFacts, pd.Series]:
    """What the members did together since the portfolio was fixed, and its value.

    Args:
        results: Each member traded alone with its share of the capital, from the first bar
            that opens at or after ``since`` (``trade_from``), by the backtest's simulator.
        since: When the portfolio was fixed.
        as_of: When it is judged (now).
        rule: When it has decayed.

    Returns:
        The portfolio's facts (its daily returns, trades, realised result and decay) and
        its value over its capital on each shared session.

    Raises:
        DomainError: If ``as_of`` is before ``since``, either has no time zone, or a member
            trades bars coarser than a day.
    """
    if since.tzinfo is None or as_of.tzinfo is None:
        raise DomainError("since and as_of need a time zone")
    if as_of < since:
        raise DomainError(f"as_of ({as_of}) is before since ({since})")
    for result in results:
        _readable(result)
    capital = math.fsum(result.config.initial_capital for result in results)
    forwards = [_forward(result, since) for result in results]
    shared = forwards[0].equity.index
    for forward in forwards[1:]:
        shared = shared.intersection(forward.equity.index)
    shared = pd.DatetimeIndex(shared).sort_values()
    joint = pd.Series(0.0, index=shared)
    for forward in forwards:
        joint = joint + forward.equity.reindex(shared).to_numpy(dtype=float)
    trades = [trade for forward in forwards for trade in forward.trades]
    values = np.concatenate([[capital], joint.to_numpy(dtype=float)])
    usable = (values[:-1] > 0) & (values[1:] > 0)
    returns = np.log(values[1:][usable] / values[:-1][usable])
    at_close = pd.Series(joint.to_numpy(dtype=float), index=shared + _LAST_INSTANT)
    currencies = {str(result.instrument.currency) for result in results}
    facts = IncubationFacts(
        days_running=(as_of - since) / _DAY,
        trades=len(trades),
        realized_pnl=math.fsum(trade.pnl for trade in trades),
        decayed_at=decayed_at(at_close, trades, capital, rule or DecayRule()),
        daily_returns=tuple(float(value) for value in returns),
        last_bar=pd.Timestamp(shared[-1]) if len(shared) else None,
        currency=currencies.pop() if len(currencies) == 1 else None,
    )
    return facts, joint / capital


def judge_portfolio(
    results: Sequence[BacktestResult | None],
    plan: PortfolioIncubationPlan,
    *,
    since: pd.Timestamp,
    as_of: pd.Timestamp,
    periods_per_year: Sequence[float],
    currencies: Sequence[str],
    family: int = 1,
) -> PortfolioIncubationVerdict:
    """The gate on a portfolio, from each member's forward backtest.

    Args:
        results: Each member traded alone, in ``plan``'s order; ``None`` for one that has
            no bar since it was fixed yet (then no session is shared).
        plan: What was fixed.
        since: When it was fixed.
        as_of: When it is judged.
        periods_per_year: Each member's sessions in a year; the portfolio's is the fewest.
        currencies: Each member's currency, for those without a record yet.
        family: Portfolios its owner has fixed, itself included (ADR-0092): the PSR it must
            reach is the policy's raised for them (:func:`family_psr`).
    """
    rule = plan.policy.decay
    ppy = min(periods_per_year)
    members: list[IncubationFacts] = []
    for result, currency in zip(results, currencies, strict=True):
        if result is None:
            members.append(
                IncubationFacts(
                    days_running=(as_of - since) / _DAY,
                    trades=0,
                    realized_pnl=0.0,
                    currency=currency,
                )
            )
        else:
            members.append(incubation_facts(result, since=since, as_of=as_of, rule=rule))
    complete = [result for result in results if result is not None]
    if len(complete) == len(results):
        facts, value = portfolio_facts(complete, since=since, as_of=as_of, rule=rule)
    else:
        shared_currencies = set(currencies)
        facts = IncubationFacts(
            days_running=(as_of - since) / _DAY,
            trades=sum(member.trades for member in members),
            realized_pnl=math.fsum(member.realized_pnl for member in members),
            currency=shared_currencies.pop() if len(shared_currencies) == 1 else None,
        )
        value = pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    return PortfolioIncubationVerdict(
        verdict=evaluate(facts, plan.policy, periods_per_year=ppy, family=family),
        members=tuple(members),
        weights=plan.weights,
        value=value,
        periods_per_year=ppy,
    )


def _held_by_session(result: BacktestResult, since: pd.Timestamp) -> pd.Series | None:
    """What holding the member's instrument was worth on each session date since ``since``."""
    if result.held is None:
        return None
    held = result.held.dropna()
    kept = held[market_utc(pd.DatetimeIndex(held.index), result.instrument.timezone) >= since]
    dates = session_dates(result, pd.DatetimeIndex(kept.index))
    return pd.Series(kept.to_numpy(dtype=float), index=dates).groupby(level=0).last()


def _basket(
    results: Sequence[BacktestResult],
    weights: Sequence[float],
    sessions: pd.DatetimeIndex,
    since: pd.Timestamp,
) -> pd.Series | None:
    """Holding each member's instrument with its weight, over the sessions they share."""
    basket = pd.Series(0.0, index=sessions)
    for result, weight in zip(results, weights, strict=True):
        held = _held_by_session(result, since)
        if held is None:
            return None
        on = held.reindex(sessions)
        if on.isna().any() or not on.iloc[0] > 0:
            return None
        basket = basket + weight * on.to_numpy(dtype=float) / float(on.iloc[0])
    return basket


def portfolio_comparison(
    verdict: PortfolioIncubationVerdict,
    *,
    forward: Sequence[BacktestResult | None],
    promised: Sequence[BacktestResult] | None,
    since: pd.Timestamp,
) -> PortfolioIncubationVerdict:
    """A portfolio's record against its backtest before it was fixed and against holding.

    The same comparison as a strategy's (ADR-0095), on the portfolio's joint value: its
    members backtested on the bars before it was fixed, each with its share of the capital
    and joined on the sessions they share as the forward record is, and holding each
    member's instrument with its weight over the shared sessions since it was fixed. Neither
    enters the gate.

    Args:
        verdict: The portfolio's verdict (:func:`judge_portfolio`).
        forward: Each member traded forward, in the plan's order; ``None`` for one without a
            bar since it was fixed yet.
        promised: Each member backtested on the bars before it was fixed, in the plan's
            order; ``None`` when a member's market has no such history.
        since: When it was fixed.

    Returns:
        The verdict with :attr:`IncubationVerdict.comparison` set.
    """
    ppy = verdict.periods_per_year
    promise = None
    start = end = None
    if promised and all(len(result.equity) for result in promised):
        first = min(
            market_utc(pd.DatetimeIndex(result.equity.index[:1]), result.instrument.timezone)[0]
            for result in promised
        )
        before, value = portfolio_facts(promised, since=first, as_of=since)
        if len(value):
            start, end = pd.Timestamp(value.index[0]), pd.Timestamp(value.index[-1])
            promise = sharpe_consistency(
                before.daily_returns, verdict.verdict.facts.daily_returns, periods_per_year=ppy
            )
    relative = None
    complete = [result for result in forward if result is not None]
    sessions = pd.DatetimeIndex(verdict.value.index)
    if len(complete) == len(forward) and len(sessions):
        basket = _basket(complete, verdict.weights, sessions, since)
        if basket is not None:
            relative = relative_performance(
                verdict.value.pct_change().iloc[1:],
                basket.pct_change().iloc[1:],
                periods_per_year=ppy,
            )
    comparison = ForwardComparison(
        backtest_start=start, backtest_end=end, promise=promise, relative=relative
    )
    return replace(verdict, verdict=replace(verdict.verdict, comparison=comparison))
