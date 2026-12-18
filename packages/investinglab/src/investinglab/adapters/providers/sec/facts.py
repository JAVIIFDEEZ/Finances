"""An issuer's statements from its XBRL company facts on EDGAR, as first reported (ADR-0085).

``data.sec.gov/api/xbrl/companyfacts/CIK##########.json`` holds every figure an issuer tagged
in its filings since 2009, each with the filing that reported it: its form, its accession
number and the day it was filed. A figure is reported more than once (each report repeats
the year before as a comparative, sometimes restated), so the same period has several values.

What the adapter guarantees, beyond the domain's validation:

* **As first reported.** Each figure is the value of the first filing that reported it, never
  a later restatement: what an investor could read then.
* **Filed, not assumed.** A period is published on the day of the first filing that reported
  any figure ending on it (:attr:`~investinglab.domain.fundamentals.Publication.FILED`). For
  a period before the issuer filed in XBRL (2009 to 2011), that is the next report, which
  repeats it: later than it was public, never earlier.
* **Only what was known then.** A figure first reported after its period's publication (an
  item an issuer began to tag a year later) is left out, never carried back.
* **Quarters from the reports.** A 10-Q gives the cash flows from the start of the fiscal year
  and the 10-K the whole year, so a quarter is the difference of two such sums with the same
  start, reported by then (Q4 is the year less nine months). A quarter is never estimated.
* **One rule per figure.** Each figure is the first concept of its list the issuer reported
  for that period (``Revenues`` before ``RevenueFromContractWithCustomer…``), in the US GAAP
  taxonomy or, for an issuer that files in IFRS (a 20-F), in the IFRS one. EBIT is pretax
  income plus interest expense and free cash flow is operating cash flow less capital
  expenditure, both from reported figures, as Yahoo defines them. Total debt is borrowings
  (long-term, with their current portion, short-term and commercial paper), with finance
  leases only where the issuer tags them together with its debt.
* **Shares at the period end.** The balance count of common shares; if the issuer does not tag
  it, the count on the cover of the same filing (a few weeks after the period end), when it is
  a single figure.
* **One currency.** The amounts in the issuer's main reporting unit; a convenience translation
  into another currency is left out.
* **Signs as Yahoo's.** Capital expenditure, dividends and buybacks are cash going out:
  negative.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from investinglab.domain.errors import DomainError
from investinglab.domain.fundamentals import FinancialStatements, LineItem, StatementPeriod
from investinglab.domain.money import Currency
from investinglab.domain.series import DataSource
from investinglab.ports.errors import ProviderDataError, UnsupportedRequestError

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from investinglab.ports.fundamentals import StatementsRequest

__all__ = [
    "ANNUAL_FORMS",
    "COVER_SHARES",
    "FACTS",
    "IFRS",
    "QUARTERLY_FORMS",
    "US_GAAP",
    "Rule",
    "facts_path",
    "parse_facts",
]

FACTS: Final = "api/xbrl/companyfacts"
"""Path of the company facts, followed by ``/CIK##########.json``."""

ANNUAL_FORMS: Final = frozenset(
    {"10-K", "10-K/A", "10-KT", "10-KT/A", "20-F", "20-F/A", "40-F", "40-F/A"}
)
"""Annual reports: a US issuer's 10-K and a foreign issuer's 20-F or 40-F."""

QUARTERLY_FORMS: Final = frozenset({"10-Q", "10-Q/A"})
"""Quarterly reports (only US issuers file them)."""

_YEAR: Final = (timedelta(days=350), timedelta(days=380))
"""A fiscal year: 52 or 53 weeks, or twelve months."""
_QUARTER: Final = (timedelta(days=80), timedelta(days=100))
"""A fiscal quarter: 13 or 14 weeks, or three months."""
_YEAR_TO_DATE: Final = timedelta(days=160)
"""Shortest sum from the start of the year that has a quarter before it (six months)."""


@dataclass(frozen=True, slots=True)
class Rule:
    """One way to read a figure: the sum of concepts an issuer reported.

    Attributes:
        terms: Concepts summed; each must have been reported for the period by its
            publication.
        optional: Concepts added when reported by then; one the filing does not tag is not on
            its statement (a company without commercial paper does not tag it).
        sign: Applied to the sum (``-1`` for cash going out, which XBRL reports positive).
    """

    terms: tuple[str, ...]
    optional: tuple[str, ...] = ()
    sign: float = 1.0


def _rules(*concepts: str, sign: float = 1.0) -> tuple[Rule, ...]:
    return tuple(Rule((concept,), sign=sign) for concept in concepts)


US_GAAP: Final[Mapping[LineItem, tuple[Rule, ...]]] = {
    LineItem.REVENUE: _rules(
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "RevenuesNetOfInterestExpense",
    ),
    LineItem.GROSS_PROFIT: _rules("GrossProfit"),
    LineItem.OPERATING_INCOME: _rules("OperatingIncomeLoss"),
    LineItem.DEPRECIATION: _rules(
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
    ),
    LineItem.INTEREST_EXPENSE: _rules(
        "InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"
    ),
    LineItem.PRETAX_INCOME: _rules(
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ),
    LineItem.TAX_PROVISION: _rules("IncomeTaxExpenseBenefit"),
    LineItem.NET_INCOME: _rules("NetIncomeLossAvailableToCommonStockholdersBasic", "NetIncomeLoss"),
    LineItem.TOTAL_ASSETS: _rules("Assets"),
    LineItem.TOTAL_LIABILITIES: _rules("Liabilities"),
    LineItem.TOTAL_EQUITY: _rules("StockholdersEquity"),
    LineItem.TOTAL_DEBT: (
        Rule(("LongTermDebt",), ("ShortTermBorrowings", "CommercialPaper")),
        Rule(("LongTermDebtNoncurrent", "DebtCurrent")),
        Rule(
            ("LongTermDebtNoncurrent",),
            ("LongTermDebtCurrent", "ShortTermBorrowings", "CommercialPaper"),
        ),
        Rule(("LongTermDebtAndCapitalLeaseObligations", "DebtCurrent")),
        Rule(
            ("LongTermDebtAndCapitalLeaseObligations",),
            (
                "LongTermDebtAndCapitalLeaseObligationsCurrent",
                "ShortTermBorrowings",
                "CommercialPaper",
                "OtherShortTermBorrowings",
            ),
        ),
    ),
    LineItem.CASH: _rules("CashAndCashEquivalentsAtCarryingValue", "Cash"),
    LineItem.CURRENT_ASSETS: _rules("AssetsCurrent"),
    LineItem.CURRENT_LIABILITIES: _rules("LiabilitiesCurrent"),
    LineItem.SHARES_OUTSTANDING: _rules("CommonStockSharesOutstanding"),
    LineItem.OPERATING_CASH_FLOW: _rules(
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ),
    LineItem.CAPITAL_EXPENDITURE: _rules(
        "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets", sign=-1.0
    ),
    LineItem.DIVIDENDS_PAID: _rules(
        "PaymentsOfDividendsCommonStock", "PaymentsOfDividends", sign=-1.0
    ),
    LineItem.BUYBACKS: _rules("PaymentsForRepurchaseOfCommonStock", sign=-1.0),
}
"""How each figure is read from the US GAAP taxonomy (``us-gaap``), in order of preference."""

IFRS: Final[Mapping[LineItem, tuple[Rule, ...]]] = {
    LineItem.REVENUE: _rules("Revenue", "RevenueFromContractsWithCustomers"),
    LineItem.GROSS_PROFIT: _rules("GrossProfit"),
    LineItem.OPERATING_INCOME: _rules("ProfitLossFromOperatingActivities"),
    LineItem.DEPRECIATION: _rules("DepreciationAndAmortisationExpense"),
    LineItem.INTEREST_EXPENSE: _rules("InterestExpense", "FinanceCosts"),
    LineItem.PRETAX_INCOME: _rules("ProfitLossBeforeTax"),
    LineItem.TAX_PROVISION: _rules("IncomeTaxExpenseContinuingOperations"),
    LineItem.NET_INCOME: _rules("ProfitLossAttributableToOwnersOfParent", "ProfitLoss"),
    LineItem.TOTAL_ASSETS: _rules("Assets"),
    LineItem.TOTAL_LIABILITIES: _rules("Liabilities"),
    LineItem.TOTAL_EQUITY: _rules("EquityAttributableToOwnersOfParent", "Equity"),
    LineItem.TOTAL_DEBT: (
        Rule(("Borrowings",)),
        Rule(
            ("LongtermBorrowings",), ("CurrentPortionOfLongtermBorrowings", "ShorttermBorrowings")
        ),
    ),
    LineItem.CASH: _rules("CashAndCashEquivalents"),
    LineItem.CURRENT_ASSETS: _rules("CurrentAssets"),
    LineItem.CURRENT_LIABILITIES: _rules("CurrentLiabilities"),
    LineItem.OPERATING_CASH_FLOW: _rules("CashFlowsFromUsedInOperatingActivities"),
    LineItem.CAPITAL_EXPENDITURE: _rules(
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "PurchaseOfPropertyPlantAndEquipment",
        sign=-1.0,
    ),
    LineItem.DIVIDENDS_PAID: _rules(
        "DividendsPaidClassifiedAsFinancingActivities", "DividendsPaid", sign=-1.0
    ),
    LineItem.BUYBACKS: _rules("PaymentsToAcquireOrRedeemEntitysShares", sign=-1.0),
}
"""How each figure is read from the IFRS taxonomy (``ifrs-full``), in order of preference.

IFRS has no common-share count outside the equity notes: the shares come from the cover. An
issuer that does not tag the profit or equity attributable to its owners reports no
non-controlling interests (IFRS 10 asks for the split when there are), so its total is theirs.
"""

COVER_SHARES: Final = "EntityCommonStockSharesOutstanding"
"""The cover's count of common shares (``dei``), as of a day shortly after the period end."""

_TAXONOMIES: Final = {"us-gaap": US_GAAP, "ifrs-full": IFRS}
_SHARES: Final = "shares"


class _MalformedError(Exception):
    """A part of the payload that is not what EDGAR documents."""


class _Fact(BaseModel):
    model_config = ConfigDict(extra="ignore")
    start: date | None = None
    end: date
    val: float
    accn: str
    form: str
    filed: date


_UNITS: Final = TypeAdapter(dict[str, list[_Fact]])


@dataclass(frozen=True, slots=True)
class _Known:
    """A value and the day the last report it needs was filed."""

    value: float
    filed: date


@dataclass(slots=True)
class _Concept:
    """A concept's first reports: by instant, or by start and end."""

    instants: dict[date, _Fact] = field(default_factory=dict)
    spans: dict[tuple[date, date], _Fact] = field(default_factory=dict)
    by_end: dict[date, list[tuple[date, date]]] = field(default_factory=lambda: defaultdict(list))
    by_start: dict[date, list[tuple[date, date]]] = field(default_factory=lambda: defaultdict(list))

    def add(self, fact: _Fact) -> None:
        if fact.start is None:
            current = self.instants.get(fact.end)
            if current is None or _first(fact, current):
                self.instants[fact.end] = fact
            return
        key = (fact.start, fact.end)
        current = self.spans.get(key)
        if current is None:
            self.by_end[fact.end].append(key)
            self.by_start[fact.start].append(key)
        if current is None or _first(fact, current):
            self.spans[key] = fact

    def instant(self, end: date) -> _Known | None:
        fact = self.instants.get(end)
        return None if fact is None else _Known(fact.val, fact.filed)

    def year(self, end: date) -> _Known | None:
        """The fiscal year ending on ``end``, as first reported."""
        spans = [self.spans[key] for key in self.by_end.get(end, ()) if _within(key, _YEAR)]
        if not spans:
            return None
        fact = min(spans, key=_order)
        return _Known(fact.val, fact.filed)

    def quarter(self, end: date) -> _Known | None:
        """The fiscal quarter ending on ``end``: reported, or the difference of two year-to-dates.

        Of the ways it can be read, the one known first.
        """
        found: list[_Known] = []
        for key in self.by_end.get(end, ()):
            fact = self.spans[key]
            if _within(key, _QUARTER):
                found.append(_Known(fact.val, fact.filed))
            elif key[1] - key[0] >= _YEAR_TO_DATE:
                before = self._earlier(key[0], end)
                if before is not None:
                    found.append(_Known(fact.val - before.val, max(fact.filed, before.filed)))
        return min(found, key=lambda known: known.filed) if found else None

    def _earlier(self, start: date, end: date) -> _Fact | None:
        """The sum from ``start`` to the quarter end before ``end``, as first reported."""
        lowest, highest = _QUARTER
        for key in self.by_start.get(start, ()):
            if lowest <= end - key[1] <= highest:
                return self.spans[key]
        return None


def _within(key: tuple[date, date], bounds: tuple[timedelta, timedelta]) -> bool:
    return bounds[0] <= key[1] - key[0] <= bounds[1]


def _order(fact: _Fact) -> tuple[date, bool, str]:
    """First filed first; on one day, the original before its amendment."""
    return (fact.filed, fact.form.endswith("/A"), fact.accn)


def _first(fact: _Fact, other: _Fact) -> bool:
    return _order(fact) < _order(other)


def facts_path(cik: int) -> str:
    """The path of an issuer's company facts."""
    return f"/{FACTS}/CIK{cik:010d}.json"


def parse_facts(
    provider: str, raw: object, request: StatementsRequest, now: datetime
) -> FinancialStatements:
    """The statements in an issuer's company facts, for ``request``.

    Raises:
        UnsupportedRequestError: The issuer tagged no statements of that period (a fund, a
            foreign issuer's quarters, a company that has not filed in XBRL).
        ProviderDataError: An unexpected payload or figures that break the domain rules.
    """
    symbol = request.symbol
    try:
        frame, published, currency = _statements(provider, raw, request)
    except _MalformedError as error:
        raise ProviderDataError(provider, f"{symbol}: {error}") from error
    try:
        return FinancialStatements(
            symbol,
            currency,
            request.period,
            DataSource(provider, now, FACTS),
            frame,
            published,
        )
    except DomainError as error:
        raise ProviderDataError(provider, f"{symbol}: {error}") from error


def _statements(
    provider: str, raw: object, request: StatementsRequest
) -> tuple[pd.DataFrame, pd.Series, Currency]:
    """The figures by period end, the day each period was filed and their currency."""
    symbol = request.symbol
    facts = _facts(raw)
    taxonomy = _taxonomy(facts)
    if taxonomy is None:
        raise UnsupportedRequestError(provider, f"{symbol}: EDGAR has no statements of it")
    rules = _TAXONOMIES[taxonomy]
    currency = _currency(facts[taxonomy], rules)
    concepts = _concepts(facts[taxonomy], rules, currency)
    first = _first_reports(concepts.values())
    ends = _ends(concepts, rules, request.period, first)
    if request.start is not None:
        ends = [end for end in ends if end >= request.start]
    cover = _cover(facts.get("dei", {}).get(COVER_SHARES))
    rows: dict[pd.Timestamp, dict[str, float]] = {}
    for end in ends:
        published = first[end].filed
        row = {
            item.value: value
            for item, item_rules in rules.items()
            if (
                value := _read(
                    concepts, item, item_rules, end, period=request.period, published=published
                )
            )
            is not None
        }
        shares = LineItem.SHARES_OUTSTANDING.value
        if shares not in row and (count := cover.get(first[end].accn)) is not None:
            row[shares] = count
        if set(row) - {shares}:
            rows[pd.Timestamp(end)] = row
    if not rows:
        raise UnsupportedRequestError(
            provider, f"{symbol}: EDGAR has no {request.period.value} statements of it"
        )
    frame = _derive(pd.DataFrame.from_dict(rows, orient="index").sort_index())
    filed = pd.Series(
        [pd.Timestamp(first[end.date()].filed) for end in frame.index], index=frame.index
    )
    return frame, filed, currency


def _facts(raw: object) -> dict[str, dict[str, object]]:
    if not isinstance(raw, dict) or not isinstance(raw.get("facts"), dict):
        raise _MalformedError("unexpected company facts payload")
    return {
        name: concepts
        for name, concepts in raw["facts"].items()
        if isinstance(name, str) and isinstance(concepts, dict)
    }


def _taxonomy(facts: Mapping[str, Mapping[str, object]]) -> str | None:
    """The taxonomy with the most of the concepts read (US GAAP on a tie)."""
    tagged = {
        name: sum(
            concept in facts.get(name, {})
            for item_rules in rules.values()
            for rule in item_rules
            for concept in rule.terms
        )
        for name, rules in _TAXONOMIES.items()
    }
    best = max(tagged, key=lambda name: tagged[name])
    return best if tagged[best] else None


def _units(raw: object, concept: str) -> dict[str, list[_Fact]]:
    if not isinstance(raw, dict):
        return {}
    try:
        return _UNITS.validate_python(raw.get("units") or {})
    except ValidationError as error:
        message = f"unexpected facts of {concept} ({error.error_count()} problems)"
        raise _MalformedError(message) from error


def _names(rules: Mapping[LineItem, tuple[Rule, ...]]) -> set[str]:
    return {
        concept
        for item_rules in rules.values()
        for rule in item_rules
        for concept in (*rule.terms, *rule.optional)
    }


def _currency(facts: Mapping[str, object], rules: Mapping[LineItem, tuple[Rule, ...]]) -> Currency:
    """The unit most of the amounts are in: the issuer's reporting currency."""
    counts: Counter[str] = Counter()
    for concept in _names(rules) - set(_share_concepts(rules)):
        for unit, reported in _units(facts.get(concept), concept).items():
            counts[unit] += len(reported)
    for unit, _ in counts.most_common():
        try:
            return Currency(unit)
        except DomainError:
            continue
    raise _MalformedError("no amount in a currency")


def _share_concepts(rules: Mapping[LineItem, tuple[Rule, ...]]) -> tuple[str, ...]:
    return tuple(
        concept for rule in rules.get(LineItem.SHARES_OUTSTANDING, ()) for concept in rule.terms
    )


def _concepts(
    facts: Mapping[str, object], rules: Mapping[LineItem, tuple[Rule, ...]], currency: Currency
) -> dict[str, _Concept]:
    """Each concept read, with its first reports in filings, in its unit."""
    shares = set(_share_concepts(rules))
    concepts: dict[str, _Concept] = {}
    for concept in _names(rules):
        unit = _SHARES if concept in shares else str(currency)
        reported = _units(facts.get(concept), concept).get(unit, [])
        kept = _Concept()
        for fact in reported:
            if fact.form in ANNUAL_FORMS or fact.form in QUARTERLY_FORMS:
                kept.add(fact)
        concepts[concept] = kept
    return concepts


def _first_reports(concepts: Iterable[_Concept]) -> dict[date, _Fact]:
    """The first report of a figure ending on each day: when and in which filing."""
    first: dict[date, _Fact] = {}
    for concept in concepts:
        for fact in (*concept.instants.values(), *concept.spans.values()):
            current = first.get(fact.end)
            if current is None or _first(fact, current):
                first[fact.end] = fact
    return first


def _ends(
    concepts: Mapping[str, _Concept],
    rules: Mapping[LineItem, tuple[Rule, ...]],
    period: StatementPeriod,
    first: Mapping[date, _Fact],
) -> list[date]:
    """The ends of the periods of ``period`` with a flow known when they were published.

    A year is first reported in an annual report; a quarter in a quarterly one, or, the
    fourth, in the annual report.
    """
    forms = ANNUAL_FORMS if period is StatementPeriod.ANNUAL else ANNUAL_FORMS | QUARTERLY_FORMS
    flows = {
        concept
        for item, item_rules in rules.items()
        if item.is_flow
        for rule in item_rules
        for concept in rule.terms
    }
    found: set[date] = set()
    for name in flows:
        concept = concepts.get(name)
        if concept is None:
            continue
        for end in concept.by_end:
            if end in found or first[end].form not in forms:
                continue
            known = concept.year(end) if period is StatementPeriod.ANNUAL else concept.quarter(end)
            if known is not None and known.filed <= first[end].filed:
                found.add(end)
    return sorted(found)


def _read(
    concepts: Mapping[str, _Concept],
    item: LineItem,
    rules: tuple[Rule, ...],
    end: date,
    *,
    period: StatementPeriod,
    published: date,
) -> float | None:
    """``item`` at ``end`` by the first rule whose terms were all reported by ``published``."""
    for rule in rules:
        terms = [_value(concepts.get(name), item, end, period) for name in rule.terms]
        if any(term is None or term.filed > published for term in terms):
            continue
        extra = [_value(concepts.get(name), item, end, period) for name in rule.optional]
        total = sum(term.value for term in terms if term is not None) + sum(
            term.value for term in extra if term is not None and term.filed <= published
        )
        return rule.sign * total
    return None


def _value(
    concept: _Concept | None, item: LineItem, end: date, period: StatementPeriod
) -> _Known | None:
    if concept is None:
        return None
    if not item.is_flow:
        return concept.instant(end)
    return concept.year(end) if period is StatementPeriod.ANNUAL else concept.quarter(end)


def _cover(raw: object) -> dict[str, float]:
    """The cover's share count of each filing that tags a single one."""
    counts: dict[str, set[float]] = defaultdict(set)
    for fact in _units(raw, COVER_SHARES).get(_SHARES, []):
        counts[fact.accn].add(fact.val)
    return {accn: values.pop() for accn, values in counts.items() if len(values) == 1}


def _derive(frame: pd.DataFrame) -> pd.DataFrame:
    """EBIT and free cash flow from the reported figures they are made of."""

    def column(item: LineItem) -> pd.Series:
        if item.value in frame.columns:
            return frame[item.value].astype("float64")
        return pd.Series(np.nan, index=frame.index, dtype="float64")

    derived = frame.copy()
    derived[LineItem.EBIT.value] = column(LineItem.PRETAX_INCOME) + column(
        LineItem.INTEREST_EXPENSE
    )
    derived[LineItem.FREE_CASH_FLOW.value] = column(LineItem.OPERATING_CASH_FLOW) + column(
        LineItem.CAPITAL_EXPENDITURE
    )
    return derived.dropna(axis="columns", how="all")
