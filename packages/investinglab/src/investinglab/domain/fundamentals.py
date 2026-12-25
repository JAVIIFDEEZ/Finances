"""Financial statements of an issuer and what they say, point in time (ADR-0082).

A :class:`FinancialStatements` holds the figures an issuer reported for each fiscal period
(annual or quarterly), by the period's end, together with the day each period became public.
That day decides what was known when: a backtest, a ratio or a screen read on 15 March only
sees the periods published by then (:meth:`FinancialStatements.known_on`).

Where the source gives the day a filing was made public, it is that day
(:attr:`Publication.FILED`). Where it does not, it is the latest the law allows after the
period ends (:attr:`Publication.DEADLINE`), or the day the source was read if that comes
first (:attr:`Publication.RETRIEVED`): a period the source already served was public by
then. Neither is ever earlier than the figure could have been known; both can be later. The
basis travels with every period.

An unreported figure is ``NaN``: never zero, never carried from another period. Ratios whose
denominator is not positive are undefined.
"""

from __future__ import annotations

from dataclasses import InitVar, dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.fundamentals import (
    QUARTERS_PER_YEAR,
    average_balance,
    dupont,
    growth,
    safe_ratio,
    trailing_sum,
)
from investinglab.domain.errors import DomainError, InvalidSeriesError

if TYPE_CHECKING:
    from datetime import date, datetime

    from investinglab.domain.money import Currency
    from investinglab.domain.series import DataSource

__all__ = [
    "PUBLICATION_DEADLINES",
    "RATIOS",
    "FinancialStatements",
    "LineItem",
    "Publication",
    "ShareSplits",
    "Statement",
    "StatementPeriod",
    "fundamental_ratios",
]


class StatementPeriod(StrEnum):
    """Length of the fiscal periods of a set of statements."""

    ANNUAL = "annual"
    QUARTERLY = "quarterly"


class Statement(StrEnum):
    """The three financial statements."""

    INCOME = "income"
    BALANCE = "balance"
    CASH_FLOW = "cash_flow"


class LineItem(StrEnum):
    """Figures of the statements the platform reads, in the issuer's reporting currency.

    Income and cash-flow items are flows over the period; balance items are stocks at its
    end; shares are a count at the period end.
    """

    REVENUE = "revenue"
    GROSS_PROFIT = "gross_profit"
    OPERATING_INCOME = "operating_income"
    EBIT = "ebit"
    DEPRECIATION = "depreciation"
    INTEREST_EXPENSE = "interest_expense"
    PRETAX_INCOME = "pretax_income"
    TAX_PROVISION = "tax_provision"
    NET_INCOME = "net_income"
    TOTAL_ASSETS = "total_assets"
    TOTAL_LIABILITIES = "total_liabilities"
    TOTAL_EQUITY = "total_equity"
    TOTAL_DEBT = "total_debt"
    CASH = "cash"
    CURRENT_ASSETS = "current_assets"
    CURRENT_LIABILITIES = "current_liabilities"
    SHARES_OUTSTANDING = "shares_outstanding"
    OPERATING_CASH_FLOW = "operating_cash_flow"
    CAPITAL_EXPENDITURE = "capital_expenditure"
    FREE_CASH_FLOW = "free_cash_flow"
    DIVIDENDS_PAID = "dividends_paid"
    BUYBACKS = "buybacks"

    @property
    def statement(self) -> Statement:
        """The statement the figure belongs to."""
        return _STATEMENT_OF[self]

    @property
    def is_flow(self) -> bool:
        """Whether it accumulates over the period (summed into trailing twelve months)."""
        return self.statement is not Statement.BALANCE


_INCOME: Final = (
    LineItem.REVENUE,
    LineItem.GROSS_PROFIT,
    LineItem.OPERATING_INCOME,
    LineItem.EBIT,
    LineItem.DEPRECIATION,
    LineItem.INTEREST_EXPENSE,
    LineItem.PRETAX_INCOME,
    LineItem.TAX_PROVISION,
    LineItem.NET_INCOME,
)
_CASH_FLOW: Final = (
    LineItem.OPERATING_CASH_FLOW,
    LineItem.CAPITAL_EXPENDITURE,
    LineItem.FREE_CASH_FLOW,
    LineItem.DIVIDENDS_PAID,
    LineItem.BUYBACKS,
)
_STATEMENT_OF: Final[dict[LineItem, Statement]] = {
    item: (
        Statement.INCOME
        if item in _INCOME
        else Statement.CASH_FLOW
        if item in _CASH_FLOW
        else Statement.BALANCE
    )
    for item in LineItem
}


class Publication(StrEnum):
    """How the day a period became public is known."""

    FILED = "filed"
    """The day its filing was made public, as the source records it."""
    RETRIEVED = "retrieved"
    """The day the source was read, before the deadline: it already served the period."""
    DEADLINE = "deadline"
    """Assumed: the latest day the law allows after the period ends (never earlier)."""


PUBLICATION_DEADLINES: Final[dict[StatementPeriod, int]] = {
    StatementPeriod.ANNUAL: 120,
    StatementPeriod.QUARTERLY: 90,
}
"""Days after the period end by which its statements must be public, the longest that applies.

Annual: four months in the European Union (Directive 2004/109/EC, art. 4), longer than the
60 to 90 days of a US annual report (Form 10-K). Quarterly: three months, the deadline of the
European half-yearly report (art. 5), longer than the 40 to 45 days of a US Form 10-Q.
"""


@dataclass(frozen=True, slots=True)
class FinancialStatements:
    """The figures an issuer reported, by fiscal period end, with the day each became public.

    Attributes:
        symbol: The instrument whose issuer reported them.
        currency: Reporting currency of every amount.
        period: Annual or quarterly periods.
        source: Where they were read.

    Args:
        data: One row per period end (tz-naive dates, increasing, unique) and one column per
            :class:`LineItem`; ``NaN`` where a figure was not reported.
        filed: The day each period's filing was made public, by the same period ends.
            Periods without one are dated by :data:`PUBLICATION_DEADLINES`, or by the day
            ``source`` was read (in UTC) when that comes first.

    Raises:
        InvalidSeriesError: No period, an index that is not increasing dates, unknown
            columns, infinite values, a publication before its period ended or a period
            that ends after the source was read.
    """

    symbol: str
    currency: Currency
    period: StatementPeriod
    source: DataSource
    data: InitVar[pd.DataFrame]
    filed: InitVar[pd.Series | None] = None
    _values: pd.DataFrame = field(init=False, repr=False, compare=False)
    _published: pd.Series = field(init=False, repr=False, compare=False)
    _basis: pd.Series = field(init=False, repr=False, compare=False)

    def __post_init__(self, data: pd.DataFrame, filed: pd.Series | None) -> None:
        problems: list[str] = []
        values = _validated(data, problems)
        if problems:
            raise InvalidSeriesError(self.symbol, problems)
        index = pd.DatetimeIndex(values.index)
        read = pd.Timestamp(self.source.retrieved_at).tz_convert("UTC").tz_localize(None)
        if (index > read.normalize()).any():
            raise InvalidSeriesError(self.symbol, ["a period ends after the source was read"])
        deadline = index + pd.Timedelta(days=PUBLICATION_DEADLINES[self.period])
        seen = deadline > read.normalize()
        assumed = pd.Series(deadline.where(~seen, read.normalize()), index=index)
        filed = (
            pd.Series(pd.NaT, index=index, dtype="datetime64[ns]")
            if filed is None
            else pd.to_datetime(filed.reindex(index))
        )
        if (filed.dropna() < index[filed.notna().to_numpy()]).any():
            raise InvalidSeriesError(self.symbol, ["a period was published before it ended"])
        when = filed.fillna(assumed).astype("datetime64[ns]")
        basis = pd.Series(
            np.select(
                [filed.notna().to_numpy(), seen],
                [Publication.FILED.value, Publication.RETRIEVED.value],
                Publication.DEADLINE.value,
            ),
            index=index,
        )
        object.__setattr__(self, "_values", values)
        object.__setattr__(self, "_published", when.rename("published"))
        object.__setattr__(self, "_basis", basis.rename("publication"))

    # ── What it holds ────────────────────────────────────────────────

    @property
    def values(self) -> pd.DataFrame:
        """The figures by period end (a copy); ``NaN`` where not reported."""
        return self._values.copy()

    @property
    def ends(self) -> pd.DatetimeIndex:
        """The period ends, oldest first."""
        return pd.DatetimeIndex(self._values.index)

    @property
    def items(self) -> tuple[LineItem, ...]:
        """The figures reported for at least one period."""
        return tuple(LineItem(c) for c in self._values.columns if self._values[c].notna().any())

    @property
    def published(self) -> pd.Series:
        """The day each period became public (filed, read, or its deadline)."""
        return self._published.copy()

    @property
    def publication(self) -> pd.Series:
        """How each period's day is known (:class:`Publication` values)."""
        return self._basis.copy()

    def item(self, name: LineItem | str) -> pd.Series:
        """One figure by period end, ``NaN`` where (or if never) reported."""
        key = LineItem(name)
        if key in self._values.columns:
            return self._values[key.value].rename(key.value)
        return pd.Series(np.nan, index=self._values.index, name=key.value, dtype="float64")

    def __len__(self) -> int:
        return len(self._values)

    # ── Point in time ────────────────────────────────────────────────

    def known_on(self, moment: date | datetime | pd.Timestamp | str) -> FinancialStatements | None:
        """The periods already public on ``moment`` (a day), or ``None`` if none was.

        Raises:
            DomainError: A moment with a time zone (statements are published by day).
        """
        day = pd.Timestamp(moment)
        if day.tzinfo is not None:
            raise DomainError("a day to read the statements on has no time zone")
        known = (self._published <= day.normalize()).to_numpy()
        if not known.any():
            return None
        filed = self._published.where(self._basis == Publication.FILED.value)
        return FinancialStatements(
            self.symbol,
            self.currency,
            self.period,
            self.source,
            self._values.loc[known],
            filed.loc[known],
        )

    def ratios(self, splits: ShareSplits | None = None) -> pd.DataFrame:
        """Its ratios by period end (see :func:`fundamental_ratios`)."""
        return fundamental_ratios(self, splits)

    def trailing(self) -> pd.DataFrame:
        """Trailing twelve months at each period end: quarters summed, balances as reported.

        Annual statements are already twelve months and are returned as they are. A flow
        needs four consecutive reported quarters, or it is ``NaN``.
        """
        if self.period is StatementPeriod.ANNUAL:
            return self.values
        columns = {
            column: (
                trailing_sum(self._values[column])
                if LineItem(column).is_flow
                else self._values[column]
            )
            for column in self._values.columns
        }
        return pd.DataFrame(columns, index=self._values.index)


def _validated(data: object, problems: list[str]) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        problems.append(f"statements must be a DataFrame, got {type(data).__name__}")
        return pd.DataFrame()
    if data.empty:
        problems.append("no period")
        return data
    if not isinstance(data.index, pd.DatetimeIndex):
        problems.append("the index must be the period ends (dates)")
        return data
    index = data.index
    if index.tz is not None or not (index == index.normalize()).all():
        problems.append("period ends are dates without time zone")
    if not index.is_monotonic_increasing or index.has_duplicates:
        problems.append("period ends must be increasing and unique")
    known = {item.value for item in LineItem}
    unknown = sorted(str(c) for c in data.columns if c not in known)
    if unknown:
        problems.append(f"unknown figures {unknown}")
        return data
    values = data.astype("float64")
    if np.isinf(values.to_numpy()).any():
        problems.append("a figure is infinite")
    order = [item.value for item in LineItem if item.value in values.columns]
    return values[order]


# ── Share splits ─────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, eq=False)
class ShareSplits:
    """The share splits of an instrument: how many new shares each old one became, by day.

    A split changes no value, only the unit a share is counted in: a reported share count
    and a split-adjusted price are in different units until the splits between them are
    applied. A reverse split has a ratio below one. No splits is an empty record, not an
    unknown one.

    Attributes:
        symbol: The instrument.
        source: Where they were read; splits after it was read are unknown.

    Args:
        data: New shares per old one by ex-day (tz-naive dates, increasing, unique).

    Raises:
        InvalidSeriesError: Days that are not increasing dates, or a ratio that is not a
            finite positive number.
    """

    symbol: str
    source: DataSource
    data: InitVar[pd.Series | None] = None
    _ratios: pd.Series = field(init=False, repr=False)

    def __post_init__(self, data: pd.Series | None) -> None:
        found = pd.Series(dtype="float64") if data is None else data
        if len(found):
            problems = _split_problems(found)
            if problems:
                raise InvalidSeriesError(self.symbol, problems)
        clean = pd.Series(
            found.to_numpy(dtype=np.float64),
            index=pd.DatetimeIndex(found.index, name="ex_day"),
            name="ratio",
        )
        object.__setattr__(self, "_ratios", clean)

    @property
    def ratios(self) -> pd.Series:
        """New shares per old one by ex-day (a copy)."""
        return self._ratios.copy()

    def __len__(self) -> int:
        return len(self._ratios)

    def factor(
        self, after: pd.DatetimeIndex | pd.Series, through: pd.DatetimeIndex | pd.Series | None
    ) -> np.ndarray:
        """Shares each one held on ``after`` became by ``through`` (every split, if ``None``).

        A split counts when its ex-day is after the first day and on or before the second;
        ``after`` and ``through`` are paired day by day, each first day no later than its
        second. A missing first day (``NaT``) has no factor.
        """
        starts = pd.DatetimeIndex(after)
        if not len(self._ratios):
            return np.ones(len(starts))
        days = pd.DatetimeIndex(self._ratios.index)
        cumulative = np.concatenate(([1.0], np.cumprod(self._ratios.to_numpy())))

        def upto(moments: pd.DatetimeIndex) -> np.ndarray:
            # NaT sorts first: a missing day applies no split.
            return cumulative[days.searchsorted(moments, side="right")]

        end = cumulative[-1] if through is None else upto(pd.DatetimeIndex(through))
        factors = np.asarray(end / upto(starts), dtype=np.float64)
        return np.where(starts.isna(), np.nan, factors)


def _split_problems(ratios: pd.Series) -> list[str]:
    index = ratios.index
    if (
        not isinstance(index, pd.DatetimeIndex)
        or index.tz is not None
        or not (index == index.normalize()).all()
    ):
        return ["split days are dates without time zone"]
    problems = []
    if not index.is_monotonic_increasing or index.has_duplicates:
        problems.append("split days must be increasing and unique")
    values = ratios.to_numpy(dtype=np.float64)
    if not (np.isfinite(values).all() and (values > 0).all()):
        problems.append("a split ratio must be a finite positive number")
    return problems


# ── Ratios ───────────────────────────────────────────────────────────

RATIOS: Final = (
    "gross_margin",
    "operating_margin",
    "net_margin",
    "roe",
    "roa",
    "asset_turnover",
    "equity_multiplier",
    "debt_to_equity",
    "net_debt_to_ebitda",
    "interest_coverage",
    "current_ratio",
    "effective_tax_rate",
    "free_cash_flow_margin",
    "cash_conversion",
    "payout",
    "earnings_per_share",
    "revenue_growth",
    "net_income_growth",
    "eps_growth",
)
"""The ratios :func:`fundamental_ratios` returns, in order."""


def fundamental_ratios(
    statements: FinancialStatements, splits: ShareSplits | None = None
) -> pd.DataFrame:
    """Margins, returns on capital, DuPont, leverage, liquidity, cash and growth by period.

    Annual statements use each fiscal year; quarterly ones, the trailing twelve months at each
    quarter end, so a return is always over a year and a growth always against a year
    before. Returns on capital divide by the average of the balance at the period end and a
    year before. EBITDA is EBIT plus depreciation and amortisation, both as reported;
    earnings per share are the net income attributable to shareholders over the shares at
    the period end (not the diluted figure, which the source does not give).

    With the instrument's ``splits``, the shares of every period are counted as they are
    today, so that earnings per share and their growth compare across a split; without
    them, each period's shares are as reported and a split shows as a fall.

    Returns:
        One row per period end and one column per name in :data:`RATIOS`; ``NaN`` where a
        figure is missing or a denominator is not positive.
    """
    flows = statements.trailing()
    lag = 1 if statements.period is StatementPeriod.ANNUAL else QUARTERS_PER_YEAR

    def item(name: LineItem) -> pd.Series:
        if name.value in flows.columns:
            return flows[name.value].astype("float64")
        return pd.Series(np.nan, index=flows.index, dtype="float64")

    revenue, income = item(LineItem.REVENUE), item(LineItem.NET_INCOME)
    assets = average_balance(item(LineItem.TOTAL_ASSETS), lag=lag)
    equity = average_balance(item(LineItem.TOTAL_EQUITY), lag=lag)
    parts = dupont(income, revenue, assets, equity)
    debt, cash, ebit = item(LineItem.TOTAL_DEBT), item(LineItem.CASH), item(LineItem.EBIT)
    shares = item(LineItem.SHARES_OUTSTANDING)
    if splits is not None:
        shares = shares * splits.factor(pd.DatetimeIndex(flows.index), None)
    eps = safe_ratio(income, shares)
    ratios = {
        "gross_margin": safe_ratio(item(LineItem.GROSS_PROFIT), revenue),
        "operating_margin": safe_ratio(item(LineItem.OPERATING_INCOME), revenue),
        "net_margin": parts["margin"],
        "roe": parts["roe"],
        "roa": safe_ratio(income, assets),
        "asset_turnover": parts["turnover"],
        "equity_multiplier": parts["leverage"],
        "debt_to_equity": safe_ratio(debt, item(LineItem.TOTAL_EQUITY)),
        "net_debt_to_ebitda": safe_ratio(debt - cash, ebit + item(LineItem.DEPRECIATION)),
        "interest_coverage": safe_ratio(ebit, item(LineItem.INTEREST_EXPENSE).abs()),
        "current_ratio": safe_ratio(
            item(LineItem.CURRENT_ASSETS), item(LineItem.CURRENT_LIABILITIES)
        ),
        "effective_tax_rate": safe_ratio(
            item(LineItem.TAX_PROVISION), item(LineItem.PRETAX_INCOME)
        ),
        "free_cash_flow_margin": safe_ratio(item(LineItem.FREE_CASH_FLOW), revenue),
        "cash_conversion": safe_ratio(item(LineItem.OPERATING_CASH_FLOW), income),
        "payout": safe_ratio(-item(LineItem.DIVIDENDS_PAID), income),
        "earnings_per_share": eps,
        "revenue_growth": growth(revenue, lag=lag),
        "net_income_growth": growth(income, lag=lag),
        "eps_growth": growth(eps, lag=lag),
    }
    return pd.DataFrame(ratios, index=flows.index)[list(RATIOS)]
