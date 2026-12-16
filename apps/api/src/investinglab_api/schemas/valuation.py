"""What the market paid for an issuer on each session, point in time (ADR-0083)."""

from __future__ import annotations

from datetime import date

from pydantic import Field

from investinglab.domain.fundamentals import Publication, StatementPeriod
from investinglab_api.schemas.common import ApiModel
from investinglab_api.schemas.market import SourceOut

__all__ = [
    "ConversionOut",
    "MultiplesOut",
    "PercentilesOut",
    "SplitOut",
    "ValuationOut",
    "ValuationPointOut",
]


class MultiplesOut(ApiModel):
    """The valuation multiples of one session; ``null`` where a figure is missing.

    A ratio whose denominator is not positive (a loss, a negative book) is ``null``, never
    negative. Flows are the twelve months of the period read: its fiscal year, or its four
    last quarters.
    """

    market_cap: float | None = Field(
        description="Close times the shares of the period read, in the unit of the price."
    )
    enterprise_value: float | None = Field(description="Market cap plus debt less cash.")
    price_to_earnings: float | None = Field(description="Market cap over net income.")
    earnings_yield: float | None = Field(
        description="Net income over market cap (keeps its sign: a loss is negative)."
    )
    price_to_book: float | None = Field(description="Market cap over equity.")
    price_to_sales: float | None = Field(description="Market cap over revenue.")
    ev_to_ebitda: float | None = Field(
        description="Enterprise value over EBIT plus depreciation and amortisation."
    )
    ev_to_sales: float | None = Field(description="Enterprise value over revenue.")
    free_cash_flow_yield: float | None = Field(description="Free cash flow over market cap.")
    dividend_yield: float | None = Field(description="Dividends paid over market cap.")
    shareholder_yield: float | None = Field(
        description="Dividends paid plus buybacks over market cap."
    )


class PercentilesOut(ApiModel):
    """Where the last session's multiples stand among their own values of the window.

    The fraction of the window's sessions with a value at or below the last (``0.1``: lower
    than nine sessions in ten); ``null`` when the last is undefined or the window has fewer
    than two values.
    """

    market_cap: float | None = Field(description="Of the market cap.")
    enterprise_value: float | None = Field(description="Of the enterprise value.")
    price_to_earnings: float | None = Field(description="Of the P/E.")
    earnings_yield: float | None = Field(description="Of the earnings yield.")
    price_to_book: float | None = Field(description="Of the price to book.")
    price_to_sales: float | None = Field(description="Of the price to sales.")
    ev_to_ebitda: float | None = Field(description="Of the EV/EBITDA.")
    ev_to_sales: float | None = Field(description="Of the EV/sales.")
    free_cash_flow_yield: float | None = Field(description="Of the free cash flow yield.")
    dividend_yield: float | None = Field(description="Of the dividend yield.")
    shareholder_yield: float | None = Field(description="Of the shareholder yield.")


class ValuationPointOut(ApiModel):
    """One session: its close, the period it read and its multiples."""

    day: date = Field(description="The session.")
    close: float = Field(description="Its close, as traded (adjusted for splits only).")
    period_end: date | None = Field(
        description="The fiscal period it read: the last one public before the session; "
        "null before any was."
    )
    published: date | None = Field(description="The day that period became public.")
    publication: Publication | None = Field(
        description="How that day is known: filed, retrieved or deadline."
    )
    fx_rate: float | None = Field(
        default=None,
        description="Units of the price's currency per unit of the accounts' currency: the "
        "fixing that converted this session (null when both are one currency).",
    )
    multiples: MultiplesOut


class SplitOut(ApiModel):
    """A share split: how many new shares each old one became."""

    ex_day: date = Field(description="Its ex-day, in the market's zone.")
    ratio: float = Field(description="New shares per old one (below one: a reverse split).")


class ConversionOut(ApiModel):
    """How the accounts were converted into the currency of the price (ADR-0084)."""

    pair: str = Field(description="The pair of the fixings (EURUSD: dollars per euro).")
    source: SourceOut = Field(description="Where the fixings were read.")


class ValuationOut(ApiModel):
    """An issuer's valuation on each session of a window, and where it stands now."""

    symbol: str
    currency: str = Field(
        description="Of the prices, and of the amounts (market cap, enterprise value)."
    )
    reporting_currency: str = Field(
        description="Of the accounts: another than the price's when they were converted."
    )
    conversion: ConversionOut | None = Field(
        description="The fixings the accounts were converted with (null: one currency)."
    )
    shares_per_unit: float = Field(
        description="Shares each unit traded stands for: a depositary receipt's ratio (given)."
    )
    period: StatementPeriod = Field(description="The statements read: fiscal years or quarters.")
    years: float = Field(description="The window, in years, of the history and percentiles.")
    source: SourceOut = Field(description="Where the prices were read.")
    splits: list[SplitOut] = Field(
        description="Every split of the instrument: the reported shares are counted in the "
        "unit of the price with them."
    )
    latest: ValuationPointOut = Field(description="The last session.")
    percentiles: PercentilesOut = Field(
        description="Where the last session's multiples stand in the window."
    )
    history: list[ValuationPointOut] = Field(description="Every session of the window.")
