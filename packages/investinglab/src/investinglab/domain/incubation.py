"""Incubation: the forward record a strategy needs before real money (ADR-0074).

A backtest, however well validated, measures the past. The only evidence that cannot be
overfitted is the one that arrives *after* the strategy was fixed: its record on bars that
did not exist when it was chosen. So a strategy incubates before anything real stands behind
it: a least time running forward, a least number of trades, no decay along the way and,
above all, a probabilistic Sharpe ratio of at least 0.95 on its daily equity, with the
minimum track record turned into "days still missing" (CryptoWorld's gate, 1.346).

The forward record is the strategy traded by the same simulator as the backtest from the
moment it was fixed (``trade_from``), as a paper account would be: the plan asks the paper
and the backtest to share one simulator. Only that moment makes it forward: one chosen after
looking at the bars is a backtest again.

Every rule fails closed. Without a curve, with too short a curve or with degenerate moments,
the statistical check does not pass: the absence of evidence cannot open the gate.

The equity is resampled to days before the test: snapshots more often than that are
autocorrelated while a position is open, and the PSR assumes independent observations
(CryptoWorld measured up to a third of the strategies without an edge passing on the raw
curve, against the nominal 5 % on the daily one). The last equity of each UTC day is kept,
not their mean (a level averaged within the day would understate its variance), and a day
without one is skipped, never filled: a filled day is a return of zero that did not happen.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.backtest import ExitReason
from investinglab.analytics.validation import (
    min_track_record_length,
    probabilistic_sharpe_ratio,
    sharpe_consistency,
)
from investinglab.domain.errors import DomainError
from investinglab.domain.time import Frequency

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from numpy.typing import ArrayLike, NDArray

    from investinglab.analytics.relative import RelativePerformance
    from investinglab.analytics.search import StrategySpec
    from investinglab.analytics.validation import SharpeConsistency
    from investinglab.domain.backtest import BacktestResult, BacktestTrade

__all__ = [
    "MIN_DAILY_OBSERVATIONS",
    "PROMISE_DAYS",
    "RUNWAY_HORIZON_DAYS",
    "DecayRule",
    "ForwardComparison",
    "IncubationCheck",
    "IncubationFacts",
    "IncubationPlan",
    "IncubationPolicy",
    "IncubationVerdict",
    "StatisticalEvidence",
    "closed_trades",
    "daily_returns",
    "decayed_at",
    "degraded",
    "evaluate",
    "family_psr",
    "first_bar_since",
    "forward_comparison",
    "incubation_facts",
    "market_instant",
    "market_utc",
    "statistical_evidence",
]

MIN_DAILY_OBSERVATIONS: Final = 14
"""Fewest daily returns for the PSR to mean something: below it there is no series to test.

It matches the least days running on purpose."""

RUNWAY_HORIZON_DAYS: Final = 365
"""Days still missing beyond which the runway is not given as a number.

The minimum track record diverges as the Sharpe ratio nears its benchmark: "12,643 days
missing" is arithmetically true and useless. Beyond a year, what it means is said instead:
at this pace it does not converge, and a higher Sharpe ratio, not waiting, would change it.
"""

PROMISE_DAYS: Final = 1095
"""Days before it was fixed whose backtest is what a strategy promised (ADR-0095).

Three years: enough daily returns for the backtest's Sharpe ratio to have an error small
beside a forward record's, and recent enough to be the market it was fixed for."""

_DAY: Final = pd.Timedelta(days=1)


def family_psr(min_psr: float, family: int) -> float:
    """The PSR each of ``family`` records must reach so that the family asks ``min_psr``.

    Šidák's correction: if no record has an edge and they are independent, the chance that
    none passes at ``min_psr ** (1 / family)`` is ``min_psr``. Whoever fixes several
    records and trusts the one that passes chose among them; the bar each must clear rises
    with how many there are, so that choosing does not pass for evidence. One record asks
    exactly ``min_psr``.

    Raises:
        DomainError: If ``min_psr`` is not in (0, 1) or ``family`` is below one.
    """
    if not 0 < min_psr < 1:
        raise DomainError(f"min_psr must be a probability in (0, 1), got {min_psr}")
    if family < 1:
        raise DomainError(f"a family holds one record or more, got {family}")
    return float(min_psr ** (1.0 / family))


@dataclass(frozen=True, slots=True)
class DecayRule:
    """When a strategy running forward is taken to have decayed (CryptoWorld's paper rule).

    Attributes:
        min_trades: Closed trades before it can be judged.
        max_drawdown: Fall from the highest equity (the initial capital included) that
            counts as decay, as a fraction (``0.20`` is 20 %).
        max_loss: Loss of the whole capital that also counts as decay, as a fraction
            (``0.10``: a total return of -10 % or worse).
    """

    min_trades: int = 5
    max_drawdown: float = 0.20
    max_loss: float = 0.10

    def __post_init__(self) -> None:
        if self.min_trades < 0:
            raise DomainError(f"min_trades cannot be negative, got {self.min_trades}")
        if not 0 < self.max_drawdown <= 1 or not 0 < self.max_loss <= 1:
            raise DomainError(
                f"max_drawdown and max_loss are fractions of the capital in (0, 1], got "
                f"{self.max_drawdown} and {self.max_loss}"
            )


@dataclass(frozen=True, slots=True)
class IncubationPolicy:
    """What a strategy must show forward before real money (CryptoWorld's defaults).

    Attributes:
        min_days: Days running forward.
        min_trades: Closed trades: a floor; the statistical check is the one that decides.
        require_profitable: Whether its realized result must be positive.
        reject_decayed: Whether a strategy that decayed on the way is refused.
        require_statistical: Whether its daily equity must support an edge.
        min_psr: Least probability that the true Sharpe ratio beats ``benchmark_sharpe``:
            0.95, the level that calls any other figure significant.
        benchmark_sharpe: Annualised Sharpe ratio to beat; ``0`` asks "is there an edge?".
        decay: When it has decayed.
    """

    min_days: float = 14.0
    min_trades: int = 5
    require_profitable: bool = False
    reject_decayed: bool = True
    require_statistical: bool = True
    min_psr: float = 0.95
    benchmark_sharpe: float = 0.0
    decay: DecayRule = field(default_factory=DecayRule)

    def __post_init__(self) -> None:
        if not (math.isfinite(self.min_days) and self.min_days >= 0) or self.min_trades < 0:
            raise DomainError(
                f"min_days and min_trades cannot be negative, got {self.min_days} and "
                f"{self.min_trades}"
            )
        if not 0 < self.min_psr < 1:
            raise DomainError(f"min_psr must be a probability in (0, 1), got {self.min_psr}")
        if not math.isfinite(self.benchmark_sharpe):
            raise DomainError(f"benchmark_sharpe must be finite, got {self.benchmark_sharpe}")

    def looser_than(self, floor: IncubationPolicy | None = None) -> tuple[str, ...]:
        """What this policy asks less of than ``floor`` (CryptoWorld's defaults), by name.

        Waiting for more trades before judging decay, or tolerating a deeper fall, asks
        less; so does not rejecting decay or not testing the edge at all.
        """
        base = floor or IncubationPolicy()
        rule, least = self.decay, base.decay
        looser = {
            "min_days": self.min_days < base.min_days,
            "min_trades": self.min_trades < base.min_trades,
            "require_profitable": base.require_profitable and not self.require_profitable,
            "reject_decayed": base.reject_decayed and not self.reject_decayed,
            "require_statistical": base.require_statistical and not self.require_statistical,
            "min_psr": self.min_psr < base.min_psr,
            "benchmark_sharpe": self.benchmark_sharpe < base.benchmark_sharpe,
            "decay.min_trades": rule.min_trades > least.min_trades,
            "decay.max_drawdown": rule.max_drawdown > least.max_drawdown,
            "decay.max_loss": rule.max_loss > least.max_loss,
        }
        return tuple(name for name, less in looser.items() if less)


class IncubationCheck(StrEnum):
    """What incubation asks for, in the order it is told."""

    MIN_DAYS = "min_days"
    MIN_TRADES = "min_trades"
    NOT_DECAYED = "not_decayed"
    PROFITABLE = "profitable"
    STATISTICAL_EDGE = "statistical_edge"


@dataclass(frozen=True, slots=True)
class IncubationFacts:
    """What a strategy did forward, as observed.

    Attributes:
        days_running: Days since it was fixed.
        trades: Trades it closed since then (one still open is not counted).
        realized_pnl: Their result, net of costs, in the instrument's currency.
        decayed_at: First bar at which it decayed; ``None`` if it has not.
        daily_returns: Log returns of its daily equity, oldest first.
        last_bar: The last bar seen, as its series labels it: the record is as of that bar,
            however much later it is judged; ``None`` when unknown.
        currency: The instrument's currency, the one ``realized_pnl`` is in; ``None`` when
            unknown.
    """

    days_running: float
    trades: int
    realized_pnl: float
    decayed_at: pd.Timestamp | None = None
    daily_returns: tuple[float, ...] = ()
    last_bar: pd.Timestamp | None = None
    currency: str | None = None

    @property
    def decayed(self) -> bool:
        """Whether it decayed at some point (once decayed, it stays so)."""
        return self.decayed_at is not None


@dataclass(frozen=True, slots=True)
class StatisticalEvidence:
    """Whether the daily equity supports the claim of an edge.

    Attributes:
        passes: Its PSR reaches the policy's; ``False`` without one.
        psr: Probability that the true Sharpe ratio beats the benchmark; ``None`` with too
            few returns or degenerate moments.
        observations: Daily returns measured.
        min_psr: The probability asked for, of the whole family.
        benchmark_sharpe: The annualised Sharpe ratio to beat.
        min_track_record: Daily returns it would take in all, at the Sharpe ratio observed,
            to reach :attr:`required_psr` (CryptoWorld's always reaches 0.95); ``None`` when
            none would (no excess over the benchmark) or it cannot be estimated.
        days_remaining: Of those, the ones still missing; ``None`` when there is no figure
            or it is beyond :data:`RUNWAY_HORIZON_DAYS`.
        beyond_horizon: Whether the days missing are beyond that horizon: at this pace it
            does not converge.
        family: Records it was chosen among, itself included (:func:`family_psr`); one for
            a record judged alone.
    """

    passes: bool
    psr: float | None
    observations: int
    min_psr: float
    benchmark_sharpe: float
    min_track_record: int | None = None
    days_remaining: int | None = None
    beyond_horizon: bool = False
    family: int = 1

    @property
    def required_psr(self) -> float:
        """The PSR this record must reach: ``min_psr``, raised for its family."""
        return family_psr(self.min_psr, self.family)

    @property
    def short(self) -> bool:
        """Whether there are too few daily returns to test at all."""
        return self.observations < MIN_DAILY_OBSERVATIONS


@dataclass(frozen=True, slots=True)
class ForwardComparison:
    """What a strategy has done since it was fixed, against its backtest and holding (ADR-0095).

    Neither enters the gate: a record below its backtest may still have earned, and one that
    earned less than holding may have carried less risk. They say how far to trust the
    backtest that chose it, and what it added to the market it trades.

    Attributes:
        backtest_start: First bar its backtest before it was fixed traded; ``None`` without
            that backtest.
        backtest_end: The last bar of that backtest.
        promise: Its forward daily Sharpe ratio against that backtest's; ``None`` when either
            cannot be measured yet.
        relative: Its forward returns against holding the instrument over the same bars;
            ``None`` with too few of them.
    """

    backtest_start: pd.Timestamp | None = None
    backtest_end: pd.Timestamp | None = None
    promise: SharpeConsistency | None = None
    relative: RelativePerformance | None = None


@dataclass(frozen=True, slots=True)
class IncubationVerdict:
    """Whether a strategy has incubated, with each check and what is missing for it.

    A "no" says how far each requirement is: "six days and two trades missing" turns the
    gate into a date, where a bare "no" invites a way around it.

    Attributes:
        facts: What it did forward.
        policy: What was asked.
        checks: Each requirement, met or not, in :class:`IncubationCheck` order.
        statistical: The evidence of its daily equity.
        comparison: Its record against its backtest and against holding, not gated;
            ``None`` when not measured.
    """

    facts: IncubationFacts
    policy: IncubationPolicy
    checks: Mapping[IncubationCheck, bool]
    statistical: StatisticalEvidence
    comparison: ForwardComparison | None = None

    @property
    def incubated(self) -> bool:
        """Whether every requirement is met."""
        return all(self.checks.values())

    @property
    def missing(self) -> tuple[IncubationCheck, ...]:
        """The requirements not met, in order."""
        return tuple(check for check, met in self.checks.items() if not met)

    @property
    def days_remaining(self) -> float:
        """Days still to run before the least time is met."""
        return max(0.0, self.policy.min_days - self.facts.days_running)

    @property
    def trades_remaining(self) -> int:
        """Trades still to close before the least number is met."""
        return max(0, self.policy.min_trades - self.facts.trades)


@dataclass(frozen=True, slots=True)
class IncubationPlan:
    """What is fixed when a strategy starts incubating: it is judged on exactly this.

    The strategy is kept as its definition, not its name, so that a change in the library
    does not change what is being judged. The policy can only ask more than CryptoWorld's
    gate: one that could be loosened after seeing the record would be no gate.

    Attributes:
        symbol: What it trades.
        strategy: Its definition.
        frequency: Its bars: a day or less (the gate reads a daily equity).
        profile: The market's cost profile; the symbol's by default.
        taxable: Whether purchases pay the market's tax, if not presumed.
        commission_bps: The broker's commission, over the profile's.
        minimum_commission: Its minimum per order.
        slippage_bps: The slippage, over the profile's.
        initial_capital: Equity before the first bar, in the instrument's currency.
        policy: What it must show.
    """

    symbol: str
    strategy: StrategySpec
    frequency: Frequency = Frequency.DAY_1
    profile: str | None = None
    taxable: bool | None = None
    commission_bps: float | None = None
    minimum_commission: float | None = None
    slippage_bps: float | None = None
    initial_capital: float = 10_000.0
    policy: IncubationPolicy = field(default_factory=IncubationPolicy)

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise DomainError("an incubation needs a symbol")
        if not (self.frequency is Frequency.DAY_1 or self.frequency.is_intraday):
            raise DomainError(
                f"incubation reads a daily equity: bars of a day or less, not {self.frequency}"
            )
        if not (math.isfinite(self.initial_capital) and self.initial_capital > 0):
            raise DomainError(f"initial_capital must be positive, got {self.initial_capital}")
        for name in ("commission_bps", "minimum_commission", "slippage_bps"):
            value = getattr(self, name)
            if value is not None and not (math.isfinite(value) and value >= 0):
                raise DomainError(f"{name} cannot be negative, got {value}")
        looser = self.policy.looser_than()
        if looser:
            raise DomainError(
                "an incubation can only ask more than CryptoWorld's gate; this one asks less "
                f"in {', '.join(looser)}"
            )


def degraded(trades: int, drawdown: float, total_return: float, rule: DecayRule) -> bool:
    """Whether a strategy with these figures has decayed (CryptoWorld's ``_check_decay``).

    Args:
        trades: Trades it has closed.
        drawdown: Fall from its highest equity, as a fraction (``0.2`` is 20 %).
        total_return: Its return on the initial capital, as a fraction.
        rule: The thresholds.
    """
    if trades < rule.min_trades:
        return False
    return drawdown >= rule.max_drawdown or total_return <= -rule.max_loss


def closed_trades(trades: Sequence[BacktestTrade]) -> tuple[BacktestTrade, ...]:
    """The trades that were really closed: one still open when the data ends is not."""
    return tuple(trade for trade in trades if trade.exit_reason is not ExitReason.END_OF_DATA)


def decayed_at(
    equity: pd.Series,
    trades: Sequence[BacktestTrade],
    initial_capital: float,
    rule: DecayRule,
) -> pd.Timestamp | None:
    """First bar at which a strategy running forward decayed; ``None`` if it never did.

    Each bar is judged as CryptoWorld judges each evaluation of a paper account: the trades
    closed by then, the fall from the highest equity so far (never below the initial
    capital) and the return on the initial capital. Once decayed, it stays so.

    Args:
        equity: Equity at each bar's close, oldest first.
        trades: The trades of that record.
        initial_capital: Equity before the first bar.
        rule: The thresholds.
    """
    if equity.empty or initial_capital <= 0:
        return None
    exited = pd.DatetimeIndex([trade.exit_time for trade in closed_trades(trades)])
    exits = np.sort(_nanoseconds(exited))  # one unit for both: pandas keeps several
    values = equity.to_numpy(dtype=float)
    peaks = np.maximum.accumulate(np.maximum(values, initial_capital))
    closed = np.searchsorted(exits, _nanoseconds(equity.index), side="right")
    for position, (value, peak, count) in enumerate(zip(values, peaks, closed, strict=True)):
        drawdown = max(0.0, (peak - value) / peak) if peak > 0 else 0.0
        if degraded(int(count), drawdown, value / initial_capital - 1.0, rule):
            return pd.Timestamp(equity.index[position])
    return None


def daily_returns(equity: pd.Series) -> NDArray[np.float64]:
    """Log returns of the daily equity: the last value of each UTC day, chained.

    A day without a value is skipped, not filled; a pair with a value of zero or below has
    no log return and is left out. A curve coarser than daily (weekly bars) keeps its own
    steps. A naive index is read as UTC.

    Args:
        equity: Equity at each instant, in any order.
    """
    values = equity.dropna()
    times = market_utc(values.index)
    ordered = pd.Series(values.to_numpy(dtype=float), index=times).sort_index(kind="stable")
    days = pd.DatetimeIndex(ordered.index).floor("D")
    closes = ordered.groupby(days).last().to_numpy(dtype=float)
    before, after = closes[:-1], closes[1:]
    usable = (before > 0) & (after > 0)
    found: NDArray[np.float64] = np.log(after[usable] / before[usable])
    return found


def statistical_evidence(
    returns: ArrayLike,
    policy: IncubationPolicy | None = None,
    *,
    periods_per_year: float = 365.0,
    family: int = 1,
) -> StatisticalEvidence:
    """Whether a daily equity supports the claim of an edge (CryptoWorld's, fail-closed).

    Without enough returns, or with moments that admit no Sharpe ratio, the check does not
    pass: a control that fails open looks like protection exactly when it gives none.

    Args:
        returns: Daily log returns (:func:`daily_returns`).
        policy: The probability and benchmark asked for.
        periods_per_year: Returns in a year, to bring an annualised benchmark to a day
            (CryptoWorld's 365; it does not matter against a benchmark of zero).
        family: Records this one was chosen among, itself included: the PSR it must reach
            is :func:`family_psr` of the policy's.

    Raises:
        DomainError: If ``family`` is below one.
    """
    asked = policy or IncubationPolicy()
    required = family_psr(asked.min_psr, family)
    values = np.asarray(returns, dtype=float)
    values = values[np.isfinite(values)]
    observations = int(values.size)
    nothing = StatisticalEvidence(
        passes=False,
        psr=None,
        observations=observations,
        min_psr=asked.min_psr,
        benchmark_sharpe=asked.benchmark_sharpe,
        family=family,
    )
    if observations < MIN_DAILY_OBSERVATIONS:
        return nothing
    psr = probabilistic_sharpe_ratio(
        values, periods_per_year=periods_per_year, benchmark=asked.benchmark_sharpe
    )
    if not math.isfinite(psr):
        return nothing
    needed = min_track_record_length(
        values,
        periods_per_year=periods_per_year,
        benchmark=asked.benchmark_sharpe,
        confidence=required,
    )
    total = int(needed) if math.isfinite(needed) else None
    missing = None if total is None else max(0, total - observations)
    beyond = missing is not None and missing > RUNWAY_HORIZON_DAYS
    return StatisticalEvidence(
        passes=psr >= required,
        psr=psr,
        observations=observations,
        min_psr=asked.min_psr,
        benchmark_sharpe=asked.benchmark_sharpe,
        min_track_record=total,
        days_remaining=None if beyond else missing,
        beyond_horizon=beyond,
        family=family,
    )


def evaluate(
    facts: IncubationFacts,
    policy: IncubationPolicy | None = None,
    *,
    periods_per_year: float = 365.0,
    family: int = 1,
) -> IncubationVerdict:
    """Whether a strategy has incubated (CryptoWorld's ``incubation.evaluate``).

    Args:
        facts: What it did forward.
        policy: What is asked of it.
        periods_per_year: Daily returns in a year (see :func:`statistical_evidence`).
        family: Records it was chosen among, itself included (see
            :func:`statistical_evidence`).
    """
    asked = policy or IncubationPolicy()
    evidence = statistical_evidence(
        facts.daily_returns, asked, periods_per_year=periods_per_year, family=family
    )
    checks = {
        IncubationCheck.MIN_DAYS: facts.days_running >= asked.min_days,
        IncubationCheck.MIN_TRADES: facts.trades >= asked.min_trades,
        IncubationCheck.NOT_DECAYED: not (asked.reject_decayed and facts.decayed),
        IncubationCheck.PROFITABLE: (not asked.require_profitable) or facts.realized_pnl > 0,
        IncubationCheck.STATISTICAL_EDGE: (not asked.require_statistical) or evidence.passes,
    }
    return IncubationVerdict(facts=facts, policy=asked, checks=checks, statistical=evidence)


def incubation_facts(
    result: BacktestResult,
    *,
    since: pd.Timestamp,
    as_of: pd.Timestamp,
    rule: DecayRule | None = None,
) -> IncubationFacts:
    """What a strategy did forward, from its backtest traded since it was fixed.

    Its daily returns start from the capital it had as the UTC day of its first bar began,
    so that the first day counts, whatever the hour of that bar. A bar without a time zone
    (a daily session) is read as opening at midnight in its market's zone, as
    :func:`first_bar_since` reads it.

    Args:
        result: The strategy traded from the first bar that opens at or after ``since``
            (``trade_from``), by the backtest's simulator. Bars and trades before ``since``
            are not looked at.
        since: When the strategy was fixed. Only a moment recorded before the bars after
            it existed makes the record forward.
        as_of: When it is judged (now).
        rule: When it has decayed.

    Raises:
        DomainError: If ``as_of`` is before ``since`` or either has no time zone.
    """
    if since.tzinfo is None or as_of.tzinfo is None:
        raise DomainError("since and as_of need a time zone")
    if as_of < since:
        raise DomainError(f"as_of ({as_of}) is before since ({since})")
    zone = result.instrument.timezone
    times = market_utc(result.equity.index, zone)
    equity = pd.Series(result.equity.to_numpy(dtype=float), index=times)
    forward = equity[equity.index >= since]
    trades = [
        trade
        for trade in closed_trades(result.trades)
        if market_instant(trade.entry_time, zone) >= since
    ]
    capital = result.config.initial_capital
    anchored = forward
    if not forward.empty:  # the capital as its first day began: that day counts
        start = pd.Timestamp(forward.index[0]).floor("D") - pd.Timedelta(1, "ns")
        before = pd.Series([capital], index=[start])
        anchored = pd.concat([before, forward])
    return IncubationFacts(
        days_running=(as_of - since) / _DAY,
        trades=len(trades),
        realized_pnl=float(sum(trade.pnl for trade in trades)),
        decayed_at=decayed_at(forward, trades, capital, rule or DecayRule()),
        daily_returns=tuple(float(value) for value in daily_returns(anchored)),
        last_bar=None if result.equity.empty else pd.Timestamp(result.equity.index[-1]),
        currency=str(result.instrument.currency),
    )


def forward_comparison(
    facts: IncubationFacts,
    *,
    backtest: BacktestResult | None,
    forward: BacktestResult | None,
    trade_from: pd.Timestamp | None,
    periods_per_year: float,
) -> ForwardComparison:
    """A forward record against its backtest before it was fixed and against holding.

    Args:
        facts: What it did forward; its daily returns are the ones compared.
        backtest: The same strategy, with the same costs, backtested on the bars before it
            was fixed (:data:`PROMISE_DAYS`); ``None`` without them.
        forward: The backtest it is traded forward by (:func:`incubation_facts`).
        trade_from: The first bar traded forward, labelled as ``forward``'s equity is.
        periods_per_year: Daily returns in a year, as the gate annualises them.
    """
    promise = None
    start = end = None
    if backtest is not None and not backtest.equity.empty:
        zone = backtest.instrument.timezone
        equity = pd.Series(
            backtest.equity.to_numpy(dtype=float),
            index=market_utc(backtest.equity.index, zone),
        )
        start, end = pd.Timestamp(backtest.equity.index[0]), pd.Timestamp(backtest.equity.index[-1])
        promise = sharpe_consistency(
            daily_returns(equity), facts.daily_returns, periods_per_year=periods_per_year
        )
    relative = None
    if forward is not None and trade_from is not None:
        relative = forward.relative(since=trade_from)
    return ForwardComparison(
        backtest_start=start, backtest_end=end, promise=promise, relative=relative
    )


def first_bar_since(
    index: pd.Index, since: pd.Timestamp, timezone: str = "UTC"
) -> pd.Timestamp | None:
    """The first bar that opens at or after ``since``: where a strategy fixed then trades.

    A bar opened before the strategy was fixed is not its own, even if it closed after. A
    bar without a time zone (a daily session) is read as opening at midnight in its market's
    zone: no session opens earlier, so the record can start a session late, never early (on
    a market that trades around the clock, such as crypto, midnight is when it opens).

    Args:
        index: The bars' opening times.
        since: When the strategy was fixed, with its time zone.
        timezone: The market's zone (IANA), in which a label without one is read.

    Returns:
        That bar's own label, or ``None`` if no bar opens since.

    Raises:
        DomainError: If ``since`` has no time zone.
    """
    if since.tzinfo is None:
        raise DomainError("since needs a time zone")
    times = market_utc(index, timezone)
    position = int(times.searchsorted(since, side="left"))
    if position >= len(times):
        return None
    return pd.Timestamp(index[position])


def market_utc(index: pd.Index, timezone: str = "UTC") -> pd.DatetimeIndex:
    """``index`` in UTC, a label without a time zone read in its market's ``timezone``.

    A local time that happens twice is read as its earlier instant and one that does not
    exist as the first that does after it: never later than a session really opens, so that
    no bar opened before a moment passes for one opened after it.
    """
    times = pd.DatetimeIndex(index)
    if times.tz is None:
        times = times.tz_localize(
            timezone, ambiguous=np.ones(len(times), dtype=bool), nonexistent="shift_forward"
        )
    return times.tz_convert("UTC")


def _nanoseconds(index: pd.Index) -> NDArray[np.int64]:
    found: NDArray[np.int64] = market_utc(index).as_unit("ns").asi8
    return found


def market_instant(moment: pd.Timestamp, timezone: str) -> pd.Timestamp:
    """``moment`` in UTC, read in its market's ``timezone`` if it has none."""
    return market_utc(pd.DatetimeIndex([moment]), timezone)[0]
