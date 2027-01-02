"""An issuer's financial statements, point in time (ADR-0082)."""

from __future__ import annotations

from datetime import date

from pydantic import Field

from investinglab.domain.fundamentals import LineItem, Publication, StatementPeriod
from investinglab_api.schemas.common import ApiModel
from investinglab_api.schemas.market import SourceOut

__all__ = ["FiscalPeriodOut", "FundamentalsOut", "RatiosOut"]


class RatiosOut(ApiModel):
    """The ratios of one period, as computed by ``FinancialStatements.ratios``.

    ``null`` where a figure is missing or a denominator is not positive. With quarters, flows
    are the trailing twelve months, and a year-on-year change compares the same quarter.
    """

    gross_margin: float | None = Field(description="Gross profit over revenue.")
    operating_margin: float | None = Field(description="Operating income over revenue.")
    net_margin: float | None = Field(description="Net income over revenue.")
    roe: float | None = Field(description="Net income over the average equity of the year.")
    roa: float | None = Field(description="Net income over the average assets of the year.")
    asset_turnover: float | None = Field(description="Revenue over the average assets.")
    equity_multiplier: float | None = Field(description="Average assets over average equity.")
    debt_to_equity: float | None = Field(description="Total debt over equity at the period end.")
    net_debt_to_ebitda: float | None = Field(
        description="Debt less cash over EBIT plus depreciation and amortisation."
    )
    interest_coverage: float | None = Field(description="EBIT over the interest expense.")
    current_ratio: float | None = Field(description="Current assets over current liabilities.")
    effective_tax_rate: float | None = Field(description="Tax provision over pretax income.")
    free_cash_flow_margin: float | None = Field(description="Free cash flow over revenue.")
    cash_conversion: float | None = Field(description="Operating cash flow over net income.")
    payout: float | None = Field(description="Dividends paid over net income.")
    earnings_per_share: float | None = Field(
        description="Net income over the shares at the period end, in the reporting currency; "
        "in today's shares when the response is split-adjusted."
    )
    revenue_growth: float | None = Field(description="Against the same period a year before.")
    net_income_growth: float | None = Field(description="Against the same period a year before.")
    eps_growth: float | None = Field(description="Against the same period a year before.")


class FiscalPeriodOut(ApiModel):
    """One fiscal period: its figures as reported, the day it became public and its ratios."""

    end: date = Field(description="The fiscal period end.")
    published: date = Field(description="The day it became public, at the latest.")
    publication: Publication = Field(
        description="How that day is known: filed (the filing date), retrieved (the day the "
        "source already served it) or deadline (the legal deadline after the period end)."
    )
    figures: dict[LineItem, float | None] = Field(
        description="Every figure as reported, in the reporting currency (shares are a "
        "count); null where the issuer did not report it."
    )
    ratios: RatiosOut


class FundamentalsOut(ApiModel):
    """An issuer's statements by fiscal period, oldest first (ADR-0082)."""

    symbol: str
    currency: str = Field(description="Reporting currency of every amount.")
    period: StatementPeriod
    source: SourceOut
    known_on: date | None = Field(
        description="The day asked for: only the periods public by then; null for every one."
    )
    items: list[LineItem] = Field(description="The figures reported for at least one period.")
    periods: list[FiscalPeriodOut]
    split_adjusted: bool = Field(
        description="Whether the earnings per share count every period's shares as they are "
        "today, through the instrument's splits (ADR-0083); otherwise as reported."
    )
