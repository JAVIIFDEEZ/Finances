"""What the market paid for an issuer, bar by bar, with only what was public (ADR-0083).

Each bar's price is set against the statements published *before* its session: a filing
made that day may have come after the close, so it counts from the next one. The figures
are the last period public by then; flows are its trailing twelve months (a fiscal year,
or four consecutive quarters), balances as at its end.

The shares the issuer reported are counted in the unit of the price with the instrument's
splits (:class:`~investinglab.domain.fundamentals.ShareSplits`): a split-adjusted price is
in today's shares, so every split after the period ends applies; an unadjusted price is in
the shares of its own day, so only those up to it do. A price adjusted for dividends too is
not what the market paid, and is refused.

Nothing is filled in: a missing figure leaves its multiples undefined, and a multiple whose
denominator is not positive (earnings in a loss year, a negative book) is undefined too,
never a negative number that would rank as cheap.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.fundamentals import safe_ratio
from investinglab.domain.errors import DomainError
from investinglab.domain.fundamentals import LineItem
from investinglab.domain.series import PriceAdjustment

if TYPE_CHECKING:
    from investinglab.domain.fundamentals import (
        FinancialStatements,
        ShareSplits,
        StatementPeriod,
    )
    from investinglab.domain.money import Currency
    from investinglab.domain.series import DataSource, PriceSeries

__all__ = ["DAYS_PER_YEAR", "MULTIPLES", "Valuation", "valuation"]

MULTIPLES: Final = (
    "market_cap",
    "enterprise_value",
    "price_to_earnings",
    "earnings_yield",
    "price_to_book",
    "price_to_sales",
    "ev_to_ebitda",
    "ev_to_sales",
    "free_cash_flow_yield",
    "dividend_yield",
    "shareholder_yield",
)
"""The figures :func:`valuation` returns for each bar, in order."""

DAYS_PER_YEAR: Final = 365.25
"""Calendar days in a year, to turn a window in years into days."""


@dataclass(frozen=True, slots=True, eq=False)
class Valuation:
    """An issuer's valuation multiples on each bar of its prices.

    Attributes:
        symbol: The instrument.
        currency: Of the prices and the statements (they must agree).
        period: Of the statements read: fiscal years or quarters.
        source: Where the prices were read.
        splits: The instrument's splits the shares were counted with.
        close: The close of each bar, as traded.
        multiples: One row per bar and one column per name in :data:`MULTIPLES`; ``NaN``
            before any period was public, where a figure is missing or a denominator is
            not positive.
        period_end: The fiscal period each bar reads (``NaT`` before any was public).
        published: The day that period became public.
        publication: How that day is known (filed, read or deadline).
    """

    symbol: str
    currency: Currency
    period: StatementPeriod
    source: DataSource
    splits: ShareSplits = field(repr=False)
    close: pd.Series = field(repr=False)
    multiples: pd.DataFrame = field(repr=False)
    period_end: pd.Series = field(repr=False)
    published: pd.Series = field(repr=False)
    publication: pd.Series = field(repr=False)

    def latest(self) -> pd.Series:
        """The multiples on the last bar."""
        return self.multiples.iloc[-1]

    def percentile(self, name: str, *, years: float = 5.0) -> float:
        """Where the last bar's ``name`` stands among its own values of the last ``years``.

        The fraction of the bars of the window (the last one included) whose value is at or
        below the last: ``0.1`` is cheaper than nine bars in ten for a price multiple.
        ``NaN`` when the last value is undefined or the window has fewer than two values.

        Raises:
            DomainError: An unknown multiple or a window that is not positive.
        """
        if name not in MULTIPLES:
            raise DomainError(f"unknown multiple {name!r}; one of {', '.join(MULTIPLES)}")
        if not years > 0:
            raise DomainError(f"a window of {years} years is not positive")
        values = self.multiples[name]
        last = values.iloc[-1]
        start = values.index[-1] - pd.Timedelta(days=years * DAYS_PER_YEAR)
        window = values.loc[values.index >= start].dropna()
        if not np.isfinite(last) or len(window) < 2:  # noqa: PLR2004
            return float("nan")
        return float((window <= last).mean())


def valuation(
    statements: FinancialStatements, prices: PriceSeries, splits: ShareSplits
) -> Valuation:
    """The valuation multiples of ``prices``' issuer on each of its bars, point in time.

    Args:
        statements: The issuer's statements, annual or quarterly.
        prices: Its prices: the close as traded (raw, or adjusted for splits only).
        splits: Its splits, to count the reported shares in the unit of the price.

    Raises:
        DomainError: The statements are of another instrument or currency, or the prices
            are adjusted for dividends.
    """
    symbol = prices.instrument.symbol
    if statements.symbol != symbol or splits.symbol != symbol:
        raise DomainError(
            f"the statements ({statements.symbol}) and splits ({splits.symbol}) must be of {symbol}"
        )
    if statements.currency != prices.currency:
        raise DomainError(
            f"{symbol} reports in {statements.currency} and trades in {prices.currency}: "
            "a multiple needs both in one currency"
        )
    if prices.adjustment is PriceAdjustment.SPLITS_AND_DIVIDENDS:
        raise DomainError(
            f"the closes of {symbol} are adjusted for dividends: not what the market paid"
        )
    bars = prices.bars.index
    assert isinstance(bars, pd.DatetimeIndex)  # noqa: S101 - validated by PriceSeries
    # Daily and coarser bars are labelled by their session; intraday ones by their moment.
    days = (
        bars.normalize()
        if bars.tz is None
        else pd.DatetimeIndex(bars.tz_convert(prices.timezone).date)
    )
    position = _known_period(statements.published, days)
    known = position >= 0
    safe = np.where(known, position, 0)

    ends = statements.ends
    flows = statements.trailing()

    def figure(item: LineItem) -> pd.Series:
        column = (
            flows[item.value].to_numpy(dtype=np.float64)
            if item.value in flows.columns
            else np.full(len(flows), np.nan)
        )
        return pd.Series(np.where(known, column[safe], np.nan), index=bars)

    period_end = pd.Series(
        np.where(known, ends.to_numpy()[safe], np.datetime64("NaT", "ns")),
        index=bars,
        name="period_end",
        dtype="datetime64[ns]",
    )
    through = None if prices.adjustment is PriceAdjustment.SPLITS else days
    unit = splits.factor(pd.DatetimeIndex(period_end), through)
    shares = figure(LineItem.SHARES_OUTSTANDING) * unit
    close = prices.bars["close"].astype("float64")
    cap = close * shares.where(shares > 0)
    debt, cash = figure(LineItem.TOTAL_DEBT), figure(LineItem.CASH)
    ev = cap + debt - cash
    income, revenue = figure(LineItem.NET_INCOME), figure(LineItem.REVENUE)
    ebitda = figure(LineItem.EBIT) + figure(LineItem.DEPRECIATION)
    returned = -figure(LineItem.DIVIDENDS_PAID)
    multiples = {
        "market_cap": cap,
        "enterprise_value": ev,
        "price_to_earnings": safe_ratio(cap, income),
        "earnings_yield": safe_ratio(income, cap),
        "price_to_book": safe_ratio(cap, figure(LineItem.TOTAL_EQUITY)),
        "price_to_sales": safe_ratio(cap, revenue),
        "ev_to_ebitda": safe_ratio(ev, ebitda),
        "ev_to_sales": safe_ratio(ev, revenue),
        "free_cash_flow_yield": safe_ratio(figure(LineItem.FREE_CASH_FLOW), cap),
        "dividend_yield": safe_ratio(returned, cap),
        "shareholder_yield": safe_ratio(returned - figure(LineItem.BUYBACKS), cap),
    }
    published = statements.published.to_numpy()
    basis = statements.publication.to_numpy()
    return Valuation(
        symbol=symbol,
        currency=prices.currency,
        period=statements.period,
        source=prices.source,
        splits=splits,
        close=close.rename("close"),
        multiples=pd.DataFrame(multiples, index=bars)[list(MULTIPLES)],
        period_end=period_end,
        published=pd.Series(
            np.where(known, published[safe], np.datetime64("NaT", "ns")),
            index=bars,
            name="published",
            dtype="datetime64[ns]",
        ),
        publication=pd.Series(
            [str(basis[i]) if k else None for i, k in zip(safe, known, strict=True)],
            index=bars,
            name="publication",
        ),
    )


def _known_period(published: pd.Series, days: pd.DatetimeIndex) -> np.ndarray:
    """The position of the latest period public before each day (``-1``: none was).

    Periods are not always published in the order they end; on each day, the latest period
    end among those already public is the one that counts.
    """
    order = np.argsort(published.to_numpy(), kind="stable")
    by_day = published.to_numpy()[order]
    latest = np.maximum.accumulate(order)  # positions follow the period ends
    seen = np.searchsorted(by_day, days.to_numpy(dtype="datetime64[ns]"), side="left")
    return np.where(seen > 0, latest[np.maximum(seen - 1, 0)], -1)
