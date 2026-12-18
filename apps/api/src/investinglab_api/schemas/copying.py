"""Copying a leader: their published trades in, what copying them would have earned out."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import AwareDatetime, Field

from investinglab.domain.copying import MAX_DELAY
from investinglab_api.schemas.backtest import CostsOut, MarketOut, TradeOut
from investinglab_api.schemas.common import ApiModel, DateRange, FiniteFloat, Point, RequestModel

__all__ = ["CopyDelayOut", "CopyIn", "CopyOut", "LeaderTradeIn"]

MAX_TRADES = 5_000
"""The most trades a request can copy."""


class LeaderTradeIn(RequestModel):
    """One trade of the leader, and when anyone else could know it."""

    executed_at: AwareDatetime = Field(description="When the leader traded, with its offset.")
    published_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "When it became public (a block, a filing, a report); the same instant if omitted. "
            "Never before `executed_at`."
        ),
    )
    side: Literal["buy", "sell"]
    quantity: FiniteFloat = Field(gt=0, description="Units of the instrument.")
    price: FiniteFloat = Field(gt=0, description="In the instrument's currency.")


class CopyIn(DateRange):
    """A leader's trades in one symbol, and how to copy them."""

    symbol: str = Field(min_length=1, description="`SAN.MC`, `BTC/USDT`...")
    leader: str = Field(
        min_length=1, max_length=200, description="Who: a wallet, a fund, a person."
    )
    source: str = Field(
        min_length=1, max_length=100, description="Where the trades come from (`solana`...)."
    )
    trades: list[LeaderTradeIn] = Field(min_length=1, max_length=MAX_TRADES)
    delays: int = Field(
        default=5, ge=0, le=MAX_DELAY, description="The longest delay to measure, in bars."
    )
    profile: str | None = Field(
        default=None, description="A cost profile (`XMAD`...); where it trades by default."
    )
    taxable: bool | None = Field(
        default=None, description="Whether its purchases pay the market's tax."
    )
    commission_bps: FiniteFloat | None = Field(default=None, ge=0, description="Your broker's.")
    minimum_commission: FiniteFloat | None = Field(default=None, ge=0)
    slippage_bps: FiniteFloat | None = Field(default=None, ge=0)
    initial_capital: FiniteFloat = Field(default=10_000.0, gt=0)


class CopyDelayOut(ApiModel):
    """The copy at one delay, with the market's costs."""

    delay: int = Field(description="Bars after the first one it could have traded at.")
    total_return: float
    sharpe: float | None = Field(description="Annualised, on its returns bar by bar.")
    max_drawdown: float
    trades: int
    costs: float = Field(description="Everything trading cost, in the instrument's currency.")


class CopyOut(ApiModel):
    """What copying a leader would have earned, and where the leader's result went."""

    symbol: str
    name: str
    currency: str
    frequency: str
    leader: str
    source: str
    start: date | datetime = Field(description="First bar.")
    end: date | datetime = Field(description="Last bar.")
    log_trades: int = Field(description="The leader's trades during the bars.")
    median_lag_seconds: float = Field(description="From a trade to its publication, the median.")
    leader_return: float | None = Field(
        description="At the leader's prices, before their costs; `null` without a purchase."
    )
    leader_trips: int = Field(description="Round trips the leader closed in the period.")
    frictionless_return: float = Field(description="The copy without delay or costs.")
    copy_return: float = Field(description="The copy without delay, with the market's costs.")
    bars_cost: float | None = Field(
        description="What filling at an open after publishing takes from the leader's return."
    )
    costs_cost: float = Field(description="What the market's costs take from the copy.")
    buy_and_hold: float
    unmatched_sales: int = Field(description="Sales of more than the log shows the leader held.")
    outside: int = Field(description="Trades executed outside the bars, left out.")
    uncopied: int = Field(description="Trades with no later open to copy them at.")
    off_range: int | None = Field(
        description="Trades at a price outside their bar's range; `null`: no range to check."
    )
    delays: list[CopyDelayOut]
    costs: CostsOut = Field(description="What the copy without delay paid.")
    market: MarketOut | None
    equity: list[Point] = Field(description="The copy without delay, with costs.")
    copied: list[TradeOut] = Field(description="The positions of the copy without delay.")
