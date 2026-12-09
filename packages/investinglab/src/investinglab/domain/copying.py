"""Copying a leader: what following someone else's trades would have earned (ADR-0062).

A leader is anyone whose trades become known: a wallet on a blockchain (seconds after its
block), a company insider (a filing days later), a fund (a quarterly report weeks later). A
copier cannot trade on a trade before it is published, so a copy is a backtest whose signals
are the leader's trades **as and when they were published** (point-in-time): each is copied
at the open of the first bar that starts after its publication, or ``delay`` bars later, with
the costs of the market, by the same engine as any backtest (ADR-0049).

What the leader earned and what the copy earns are not the same, and the gap has three
causes, measured one by one: the bars (a copy fills at an open, not at the leader's price),
the costs (the copier pays its market's; the leader's are not known) and the delay (each bar
the copier waits). A leader chosen for how well they did over these very bars is not
evidence that copying them works: that is a selection, and only a later period says.

**What is copied.** The direction, not the size: the copier is long while the leader's
published position is open. It enters at a published purchase and leaves when the leader's
published position is closed; a partial sale is not copied. A sale of more than the log
shows the leader holding (a position from before the log) closes what there is and the rest
is counted, never made up. Leaders who sell short are not modelled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.domain.backtest import BacktestConfig, BacktestResult, run_backtest
from investinglab.domain.costs import MarketCosts
from investinglab.domain.errors import DomainError
from investinglab.domain.time import Frequency

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from investinglab.domain.series import PriceSeries

__all__ = [
    "MAX_DELAY",
    "CopyDelay",
    "CopyResult",
    "LeaderLog",
    "LeaderSide",
    "LeaderTrade",
    "copy_leader",
    "copy_signals",
]

MAX_DELAY: Final = 60
"""The most bars a copy can be delayed: past that, it is a different strategy."""

_TOLERANCE: Final = 1e-9
"""A position below this share of the largest quantity traded is closed (float sums)."""


class LeaderSide(StrEnum):
    """Whether the leader bought or sold."""

    BUY = "buy"
    SELL = "sell"


def _aware(value: pd.Timestamp, what: str) -> pd.Timestamp:
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        raise DomainError(f"The {what} needs a time zone: {stamp} has none")
    return stamp.tz_convert("UTC")


@dataclass(frozen=True, slots=True)
class LeaderTrade:
    """One trade of the leader, and when it became known.

    Attributes:
        executed_at: When the leader traded (with its time zone).
        published_at: When anyone else could know it: the block, the filing, the report.
            Never before the trade.
        side: Bought or sold.
        quantity: How much, in units of the instrument (> 0).
        price: At what price, in the instrument's currency (> 0).
    """

    executed_at: pd.Timestamp
    published_at: pd.Timestamp
    side: LeaderSide
    quantity: float
    price: float

    def __post_init__(self) -> None:
        executed = _aware(self.executed_at, "time of a trade")
        published = _aware(self.published_at, "publication of a trade")
        if published < executed:
            raise DomainError(
                f"A trade cannot be published ({published}) before it happened ({executed})"
            )
        object.__setattr__(self, "executed_at", executed)
        object.__setattr__(self, "published_at", published)
        object.__setattr__(self, "side", LeaderSide(self.side))
        for value, what in ((self.quantity, "quantity"), (self.price, "price")):
            if not math.isfinite(value) or value <= 0:
                raise DomainError(f"A trade's {what} must be finite and positive, got {value}")

    @property
    def signed(self) -> float:
        """The quantity, negative for a sale."""
        return self.quantity if self.side is LeaderSide.BUY else -self.quantity

    @property
    def lag(self) -> pd.Timedelta:
        """How long it took to become known."""
        return self.published_at - self.executed_at


@dataclass(frozen=True, slots=True)
class LeaderLog:
    """A leader's trades in one instrument, with where they come from.

    Attributes:
        leader: Who: a wallet's address, a fund, a person.
        source: Where the trades come from (``solana``, ``sec-form4``, ``synthetic``...).
        trades: The trades, in the order they happened (ties: in the order published).
    """

    leader: str
    source: str
    trades: tuple[LeaderTrade, ...]

    def __post_init__(self) -> None:
        if not self.leader.strip():
            raise DomainError("A leader needs a name or an address")
        if not self.source.strip():
            raise DomainError("A leader's trades need their source")
        if not self.trades:
            raise DomainError("A leader's log needs at least one trade")
        ordered = tuple(sorted(self.trades, key=lambda t: (t.executed_at, t.published_at)))
        object.__setattr__(self, "trades", ordered)

    @property
    def published(self) -> tuple[LeaderTrade, ...]:
        """The trades in the order a copier learnt them."""
        return tuple(sorted(self.trades, key=lambda t: (t.published_at, t.executed_at)))

    @property
    def median_lag(self) -> pd.Timedelta:
        """The median time from a trade to its publication."""
        return pd.Timedelta(np.median([t.lag.value for t in self.trades]))

    def between(self, start: pd.Timestamp, end: pd.Timestamp) -> LeaderLog | None:
        """The trades executed in ``[start, end]`` (``None`` if there are none)."""
        kept = tuple(t for t in self.trades if start <= t.executed_at <= end)
        return LeaderLog(self.leader, self.source, kept) if kept else None


@dataclass(frozen=True, slots=True)
class _Trips:
    """The leader's round trips at their own prices."""

    returns: tuple[float, ...]
    open_return: float | None  # the trip still open at the end, at the last close
    unmatched: int  # sales of more than the log shows the leader holding

    @property
    def total(self) -> float | None:
        every = (*self.returns, *(() if self.open_return is None else (self.open_return,)))
        return float(np.prod([1.0 + r for r in every]) - 1.0) if every else None


def _closed(position: float, scale: float) -> bool:
    return position <= _TOLERANCE * scale


def _trips(trades: Sequence[LeaderTrade], last_close: float) -> _Trips:
    """Round trips from flat to flat, in the order the leader traded, at their prices."""
    scale = max(t.quantity for t in trades)
    position = cost = proceeds = 0.0
    returns: list[float] = []
    unmatched = 0
    for trade in trades:
        if trade.side is LeaderSide.BUY:
            position += trade.quantity
            cost += trade.quantity * trade.price
            continue
        if _closed(position, scale):
            unmatched += 1
            continue
        sold = min(trade.quantity, position)
        if trade.quantity - sold > _TOLERANCE * scale:
            unmatched += 1
        position -= sold
        proceeds += sold * trade.price
        if _closed(position, scale):
            returns.append(proceeds / cost - 1.0)
            position = cost = proceeds = 0.0
    open_return = None
    if not _closed(position, scale):
        open_return = (proceeds + position * last_close) / cost - 1.0
    return _Trips(tuple(returns), open_return, unmatched)


def _bar_starts(series: PriceSeries) -> pd.DatetimeIndex:
    """When each bar opens, in UTC, or the earliest it can.

    An intraday bar is labelled by its open time. A daily bar by its session's date: its
    session opens no earlier than that date's midnight in the market's time zone.
    """
    index = pd.DatetimeIndex(series.bars.index)
    if series.frequency.is_intraday:
        return index if index.tz is not None else index.tz_localize("UTC")
    if series.frequency is not Frequency.DAY_1:
        raise DomainError(
            "A copy needs daily or intraday bars: a coarser bar is dated by its last session, "
            "and it opened before a trade published in its period"
        )
    if index.tz is not None:
        return index.tz_convert("UTC")
    local = index.tz_localize(
        series.instrument.timezone, nonexistent="shift_forward", ambiguous=True
    )
    return local.tz_convert("UTC")


@dataclass(frozen=True, slots=True)
class _Signals:
    longs: pd.Series
    uncopied: int  # trades with no bar left to copy them at


def copy_signals(series: PriceSeries, log: LeaderLog, delay: int = 0) -> pd.Series:
    """The long signals of copying ``log`` on ``series``'s bars, ``delay`` bars late.

    A trade is copied at the open of the first bar that starts at or after its publication,
    plus ``delay`` bars, so its signal is on the bar before (the engine fills a signal at the
    next open). On that bar the copier buys if the leader bought and still holds, and sells
    if the leader's published position is closed; a partial sale changes nothing.

    Raises:
        DomainError: If the bars are coarser than daily or ``delay`` is out of range.
    """
    return _copy(series, log, delay).longs


def _copy(series: PriceSeries, log: LeaderLog, delay: int) -> _Signals:
    if not 0 <= delay <= MAX_DELAY:
        raise DomainError(f"A copy's delay must be from 0 to {MAX_DELAY} bars, got {delay}")
    starts = _bar_starts(series)
    n = len(starts)
    scale = max(t.quantity for t in log.trades)
    by_bar: dict[int, list[LeaderTrade]] = {}
    uncopied = 0
    for trade in log.published:
        fill = int(starts.searchsorted(trade.published_at, side="left")) + delay
        if fill < 1 or fill >= n:  # no bar before it to signal on, or none left to fill at
            uncopied += 1
            continue
        by_bar.setdefault(fill - 1, []).append(trade)
    signals = np.zeros(n, dtype=np.int8)
    position = 0.0
    for bar in sorted(by_bar):
        bought = False
        for trade in by_bar[bar]:
            position = max(position + trade.signed, 0.0)
            bought |= trade.side is LeaderSide.BUY
        if _closed(position, scale):
            position = 0.0
            signals[bar] = -1
        elif bought:
            signals[bar] = 1
    return _Signals(pd.Series(signals, index=series.bars.index), uncopied)


@dataclass(frozen=True, slots=True)
class CopyDelay:
    """The copy at one delay.

    Attributes:
        delay: Bars after the first one the copier could have traded at.
        result: Its backtest, with the market's costs.
    """

    delay: int
    result: BacktestResult


@dataclass(frozen=True, slots=True)
class CopyResult:
    """What copying a leader would have earned, and where the leader's result went.

    Attributes:
        log: The leader's trades in the period of the bars.
        leader_return: What the leader earned at their own prices, trip after trip, with the
            one still open at the last close (``None``: not one purchase in the period). Before
            their costs, which are not known.
        leader_trips: The leader's round trips closed in the period.
        unmatched_sales: Sales of more than the log shows the leader holding: of a position
            from before the log, closed as far as it goes.
        outside: Trades executed outside the bars, left out.
        uncopied: Trades with no bar to copy them at, without delay: published before the
            second bar or after the last one starts.
        off_range: Trades at a price outside their bar's range: a different venue, a
            different unit, or a mistake. Reported, not removed (``None``: the bars have no
            range to check against).
        frictionless: The copy without delay and without costs: what the bars alone take.
        delays: The copy with the market's costs, from no delay to the longest asked.
    """

    log: LeaderLog
    leader_return: float | None
    leader_trips: int
    unmatched_sales: int
    outside: int
    uncopied: int
    off_range: int | None
    frictionless: BacktestResult
    delays: tuple[CopyDelay, ...]

    @property
    def copy_return(self) -> float:
        """The copy's return with costs and without delay."""
        return self.delays[0].result.total_return

    @property
    def bars_cost(self) -> float | None:
        """What the bars take from the leader's return: filling at an open, after publishing."""
        if self.leader_return is None:
            return None
        return self.leader_return - self.frictionless.total_return

    @property
    def costs_cost(self) -> float:
        """What the market's costs take from the copy without delay."""
        return self.frictionless.total_return - self.copy_return

    def delay_cost(self, delay: int) -> float:
        """What waiting ``delay`` bars takes from the copy without delay."""
        found = next((d for d in self.delays if d.delay == delay), None)
        if found is None:
            raise DomainError(f"The copy was not run with a delay of {delay} bars")
        return self.copy_return - found.result.total_return


def _off_range(series: PriceSeries, trades: Iterable[LeaderTrade]) -> int | None:
    """Trades whose price is outside the raw range of the bar they were executed in."""
    bars = series.bars
    if "high" not in bars or "low" not in bars:
        return None
    starts = _bar_starts(series)
    high, low = bars["high"], bars["low"]
    count = 0
    for trade in trades:
        at = int(starts.searchsorted(trade.executed_at, side="right")) - 1
        if at < 0:
            continue
        if not float(low.iloc[at]) <= trade.price <= float(high.iloc[at]):
            count += 1
    return count


def copy_leader(
    series: PriceSeries,
    log: LeaderLog,
    *,
    delays: int = 5,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
) -> CopyResult:
    """Copy ``log`` on ``series``, without delay and up to ``delays`` bars late.

    Args:
        series: The instrument's bars, daily or intraday: the copy trades them, at the open
            after each publication, and the leader's open trip is valued at their last close.
        log: The leader's trades in that instrument.
        delays: The longest delay to measure, in bars (``0``: only without delay).
        costs: What each order costs: a market's costs (:func:`market_costs`, with its tax
            day by day) or just a commission and a slippage.
        initial_capital: Equity before the first bar, in the instrument's currency.
        funding: Funding rate of each bar for a perpetual (positive: longs pay); a perpetual
            market needs it.

    Raises:
        DomainError: If the bars are coarser than daily, ``delays`` is out of range, no
            trade of the log was executed during the bars, or a perpetual has no funding.
    """
    market = costs if isinstance(costs, MarketCosts) else None
    orders = costs.costs if isinstance(costs, MarketCosts) else costs
    if market is not None and market.perpetual and funding is None:
        raise DomainError(f"{market.profile.name} is a perpetual: give its funding rates")
    if not 0 <= delays <= MAX_DELAY:
        raise DomainError(f"A copy's delays must be from 0 to {MAX_DELAY} bars, got {delays}")
    starts = _bar_starts(series)
    period = log.between(starts[0], _last_moment(series, starts))
    if period is None:
        raise DomainError(
            f"None of {log.leader}'s {len(log.trades)} trades happened during the bars "
            f"({starts[0]} to {series.bars.index[-1]})"
        )
    trips = _trips(period.trades, float(series.bars["close"].iloc[-1]))
    first = _copy(series, period, 0)
    frictionless = run_backtest(
        series, first.longs, config=BacktestConfig(initial_capital=initial_capital)
    )
    costly = BacktestConfig(initial_capital=initial_capital, costs=orders)

    def copied(delay: int) -> BacktestResult:
        longs = first.longs if delay == 0 else _copy(series, period, delay).longs
        tax = None if market is None else market.tax
        result = run_backtest(series, longs, config=costly, funding=funding, tax=tax)
        return result if market is None else result.with_market(market)

    runs = tuple(CopyDelay(delay, copied(delay)) for delay in range(delays + 1))
    return CopyResult(
        log=period,
        leader_return=trips.total,
        leader_trips=len(trips.returns),
        unmatched_sales=trips.unmatched,
        outside=len(log.trades) - len(period.trades),
        uncopied=first.uncopied,
        off_range=_off_range(series, period.trades),
        frictionless=frictionless,
        delays=runs,
    )


def _last_moment(series: PriceSeries, starts: pd.DatetimeIndex) -> pd.Timestamp:
    """The end of the last bar: its start plus a bar (a day for a daily one)."""
    minutes = series.frequency.minutes
    length = pd.Timedelta(minutes=minutes) if minutes is not None else pd.Timedelta(days=1)
    return starts[-1] + length - pd.Timedelta(1, unit="ns")
