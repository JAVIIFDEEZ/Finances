"""Financial statements from Yahoo's fundamentals time series (ADR-0082).

One request, ``/ws/fundamentals-timeseries/v1/finance/timeseries/{symbol}``, returns every
figure asked for, each as a list of ``{asOfDate, periodType, currencyCode, reportedValue}``
by fiscal period end. No key and no session are needed.

What the adapter guarantees, beyond the domain's validation:

* **Only what Yahoo serves without a key.** It no longer gives total revenue, EBITDA or the
  diluted earnings per share that way, so revenue is its operating revenue, EBITDA is built
  from EBIT and depreciation (by the domain) and earnings per share from the net income and
  the shares (by the domain). Nothing is estimated here.
* **No filing date.** Yahoo does not say when a period was published, so every period is
  dated by its legal deadline (:data:`~investinglab.domain.fundamentals.PUBLICATION_DEADLINES`).
* **One currency.** Every amount must be in the same reporting currency, or the statements
  are refused. Share counts carry none that means anything and are not checked.
* **Signs as reported.** Capital expenditure, dividends and buybacks are cash going out:
  negative.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Final

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from investinglab.domain.errors import DomainError
from investinglab.domain.fundamentals import FinancialStatements, LineItem, StatementPeriod
from investinglab.domain.money import Currency
from investinglab.domain.series import DataSource
from investinglab.ports.errors import ProviderDataError, UnsupportedRequestError

if TYPE_CHECKING:
    from investinglab.ports.fundamentals import StatementsRequest

__all__ = ["EARLIEST_STATEMENTS", "STATEMENT_TYPES", "TIMESERIES", "params", "parse_statements"]

TIMESERIES: Final = "ws/fundamentals-timeseries/v1/finance/timeseries"

STATEMENT_TYPES: Final[dict[LineItem, str]] = {
    LineItem.REVENUE: "OperatingRevenue",
    LineItem.GROSS_PROFIT: "GrossProfit",
    LineItem.OPERATING_INCOME: "OperatingIncome",
    LineItem.EBIT: "EBIT",
    LineItem.DEPRECIATION: "ReconciledDepreciation",
    LineItem.INTEREST_EXPENSE: "InterestExpense",
    LineItem.PRETAX_INCOME: "PretaxIncome",
    LineItem.TAX_PROVISION: "TaxProvision",
    LineItem.NET_INCOME: "NetIncomeCommonStockholders",
    LineItem.TOTAL_ASSETS: "TotalAssets",
    LineItem.TOTAL_LIABILITIES: "TotalLiabilitiesNetMinorityInterest",
    LineItem.TOTAL_EQUITY: "StockholdersEquity",
    LineItem.TOTAL_DEBT: "TotalDebt",
    LineItem.CASH: "CashAndCashEquivalents",
    LineItem.CURRENT_ASSETS: "CurrentAssets",
    LineItem.CURRENT_LIABILITIES: "CurrentLiabilities",
    LineItem.SHARES_OUTSTANDING: "OrdinarySharesNumber",
    LineItem.OPERATING_CASH_FLOW: "OperatingCashFlow",
    LineItem.CAPITAL_EXPENDITURE: "CapitalExpenditure",
    LineItem.FREE_CASH_FLOW: "FreeCashFlow",
    LineItem.DIVIDENDS_PAID: "CashDividendsPaid",
    LineItem.BUYBACKS: "RepurchaseOfCapitalStock",
}
"""Yahoo's name of each figure, without the ``annual``/``quarterly`` prefix."""

EARLIEST_STATEMENTS: Final = date(1985, 1, 1)
"""Start of a request for every period Yahoo keeps (a few years, in practice)."""

_PREFIX: Final[dict[StatementPeriod, str]] = {
    StatementPeriod.ANNUAL: "annual",
    StatementPeriod.QUARTERLY: "quarterly",
}
_LENGTH: Final[dict[StatementPeriod, str]] = {
    StatementPeriod.ANNUAL: "12M",
    StatementPeriod.QUARTERLY: "3M",
}
_COUNTS: Final = frozenset({LineItem.SHARES_OUTSTANDING})


class _Reported(BaseModel):
    model_config = ConfigDict(extra="ignore")
    raw: float


class _Point(BaseModel):
    model_config = ConfigDict(extra="ignore")
    as_of: date = Field(alias="asOfDate")
    period_type: str = Field(alias="periodType")
    currency: str | None = Field(default=None, alias="currencyCode")
    reported: _Reported = Field(alias="reportedValue")


_POINTS: Final = TypeAdapter(list[_Point | None])


def params(request: StatementsRequest, now: datetime) -> dict[str, str | int]:
    """The query for ``request``: every figure of its period, up to ``now``."""
    prefix = _PREFIX[request.period]
    start = request.start or EARLIEST_STATEMENTS
    return {
        "symbol": request.symbol,
        "type": ",".join(prefix + name for name in STATEMENT_TYPES.values()),
        "period1": int(datetime(start.year, start.month, start.day, tzinfo=UTC).timestamp()),
        "period2": int(now.timestamp()),
    }


def parse_statements(
    provider: str, raw: object, request: StatementsRequest, now: datetime
) -> FinancialStatements:
    """The statements in Yahoo's answer to ``request``.

    Raises:
        UnsupportedRequestError: Yahoo reports no statements of that period for the symbol
            (a fund, an index, a crypto-asset, a symbol it does not know).
        ProviderDataError: An unexpected payload, amounts in more than one currency, or
            figures that break the domain rules.
    """
    results = _results(provider, raw, request.symbol)
    prefix = _PREFIX[request.period]
    names = {prefix + name: item for item, name in STATEMENT_TYPES.items()}
    columns: dict[str, dict[pd.Timestamp, float]] = {}
    currencies: set[str] = set()
    for result in results:
        kind = _kind(result)
        item = names.get(kind) if kind is not None else None
        if kind is None or item is None:
            continue
        try:
            points = _POINTS.validate_python(result.get(kind) or [])
        except ValidationError as error:
            raise ProviderDataError(
                provider, f"{request.symbol}: unexpected {kind} ({error.error_count()} problems)"
            ) from error
        for point in points:
            if point is None or point.period_type != _LENGTH[request.period]:
                continue
            columns.setdefault(item.value, {})[pd.Timestamp(point.as_of)] = point.reported.raw
            if item not in _COUNTS and point.currency:
                currencies.add(point.currency)
    if not columns:
        raise UnsupportedRequestError(
            provider, f"{request.symbol}: Yahoo reports no {request.period.value} statements"
        )
    if len(currencies) != 1:
        found = sorted(currencies) or ["none"]
        raise ProviderDataError(
            provider, f"{request.symbol}: amounts in {', '.join(found)}, not one currency"
        )
    frame = pd.DataFrame(columns).sort_index()
    try:
        return FinancialStatements(
            request.symbol,
            Currency(currencies.pop()),
            request.period,
            DataSource(provider, now, TIMESERIES),
            frame,
        )
    except DomainError as error:
        raise ProviderDataError(provider, f"{request.symbol}: {error}") from error


def _results(provider: str, raw: object, symbol: str) -> list[dict[str, object]]:
    if not isinstance(raw, dict) or not isinstance(raw.get("timeseries"), dict):
        raise ProviderDataError(provider, f"{symbol}: unexpected fundamentals payload")
    series = raw["timeseries"]
    if series.get("error"):
        raise ProviderDataError(provider, f"{symbol}: {series['error']}")
    results = series.get("result")
    if not isinstance(results, list):
        raise ProviderDataError(provider, f"{symbol}: unexpected fundamentals payload")
    return [r for r in results if isinstance(r, dict)]


def _kind(result: dict[str, object]) -> str | None:
    meta = result.get("meta")
    if not isinstance(meta, dict):
        return None
    kinds = meta.get("type")
    if isinstance(kinds, list) and kinds and isinstance(kinds[0], str):
        return kinds[0]
    return None
