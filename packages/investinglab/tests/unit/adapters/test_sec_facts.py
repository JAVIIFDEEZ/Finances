"""The rules of SEC EDGAR's company facts, on SYNTHETIC payloads written by hand (ADR-0085).

Each payload has the shape EDGAR documents (``facts → taxonomy → concept → units → facts``)
with made-up figures: one rule per test. The recorded answers are tested in
``test_sec.py``.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime
from typing import Any

import pandas as pd
import pytest

from investinglab.adapters.providers.sec import facts
from investinglab.domain import LineItem, Publication, StatementPeriod
from investinglab.domain.money import USD, Currency
from investinglab.ports import ProviderDataError, StatementsRequest, UnsupportedRequestError

NOW = datetime(2026, 12, 18, tzinfo=UTC)
ANNUAL = StatementsRequest("SYN", StatementPeriod.ANNUAL)
QUARTERLY = StatementsRequest("SYN", StatementPeriod.QUARTERLY)

# A SYNTHETIC fiscal year that ends on 30 September, with its filings.
FY22 = (date(2021, 10, 1), date(2022, 9, 30))
FY23 = (date(2022, 10, 1), date(2023, 9, 30))
K22 = ("0000000001-22-000010", "10-K", date(2022, 10, 28))
K23 = ("0000000001-23-000010", "10-K", date(2023, 11, 3))
Q1 = ("0000000001-23-000001", "10-Q", date(2023, 2, 3))
Q2 = ("0000000001-23-000002", "10-Q", date(2023, 5, 5))
Q3 = ("0000000001-23-000003", "10-Q", date(2023, 8, 4))
Q1_END = date(2022, 12, 31)
Q2_END = date(2023, 3, 31)
Q3_END = date(2023, 6, 30)


def fact(
    end: date,
    value: float,
    filing: tuple[str, str, date],
    start: date | None = None,
) -> dict[str, Any]:
    """A fact as EDGAR lists it: an instant (no start) or a span, and its filing."""
    accn, form, filed = filing
    point: dict[str, Any] = {
        "end": end.isoformat(),
        "val": value,
        "accn": accn,
        "fy": filed.year,
        "fp": "FY",
        "form": form,
        "filed": filed.isoformat(),
    }
    if start is not None:
        point["start"] = start.isoformat()
    return point


def span(period: tuple[date, date], value: float, filing: tuple[str, str, date]) -> dict[str, Any]:
    return fact(period[1], value, filing, start=period[0])


def payload(
    concepts: dict[str, list[dict[str, Any]]],
    *,
    taxonomy: str = "us-gaap",
    unit: str = "USD",
    dei: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """The company facts of a SYNTHETIC issuer, every amount in ``unit``."""
    body: dict[str, Any] = {
        taxonomy: {
            name: {"label": name, "units": {"shares" if "Shares" in name else unit: points}}
            for name, points in concepts.items()
        }
    }
    if dei is not None:
        body["dei"] = {name: {"units": {"shares": points}} for name, points in dei.items()}
    return {"cik": 1, "entityName": "SYNTHETIC ISSUER", "facts": body}


def parse(raw: Any, request: StatementsRequest = ANNUAL) -> Any:
    return facts.parse_facts("sec", raw, request, NOW)


def test_a_figure_is_as_first_reported_and_its_period_is_dated_by_its_filing() -> None:
    raw = payload(
        {
            "Revenues": [
                span(FY22, 100.0, K22),
                span(FY22, 105.0, K23),  # restated a year later
                span(FY23, 120.0, K23),
            ],
            "Assets": [fact(FY22[1], 500.0, K22), fact(FY23[1], 550.0, K23)],
        }
    )

    statements = parse(raw)

    assert statements.currency == USD
    assert list(statements.ends) == [pd.Timestamp(FY22[1]), pd.Timestamp(FY23[1])]
    assert statements.item(LineItem.REVENUE).tolist() == [100.0, 120.0]
    assert statements.item(LineItem.TOTAL_ASSETS).tolist() == [500.0, 550.0]
    assert statements.published.tolist() == [pd.Timestamp(K22[2]), pd.Timestamp(K23[2])]
    assert set(statements.publication) == {Publication.FILED.value}
    assert statements.source.provider == "sec"


def test_a_figure_first_reported_after_its_period_was_published_is_left_out() -> None:
    raw = payload(
        {
            "Revenues": [span(FY22, 100.0, K22), span(FY23, 120.0, K23)],
            "GrossProfit": [span(FY22, 40.0, K23), span(FY23, 50.0, K23)],
        }
    )

    statements = parse(raw)

    gross = statements.item(LineItem.GROSS_PROFIT)
    assert math.isnan(gross.iloc[0])  # tagged only in the next year's report
    assert gross.iloc[1] == 50.0


def test_a_period_only_a_later_report_repeats_is_dated_by_that_report() -> None:
    raw = payload({"Revenues": [span(FY22, 100.0, K23), span(FY23, 120.0, K23)]})

    statements = parse(raw)

    assert statements.published.tolist() == [pd.Timestamp(K23[2])] * 2


def test_the_first_concept_reported_in_time_is_the_one_read() -> None:
    raw = payload(
        {
            "Revenues": [span(FY23, 999.0, (*K23[:2], date(2024, 11, 1)))],
            "RevenueFromContractWithCustomerExcludingAssessedTax": [
                span(FY22, 100.0, K22),
                span(FY23, 120.0, K23),
            ],
        }
    )

    # ``Revenues`` comes first in the list, but for FY23 it was only reported a year later.
    assert parse(raw).item(LineItem.REVENUE).tolist() == [100.0, 120.0]


def test_quarters_are_reported_or_the_difference_of_two_year_to_dates() -> None:
    year = FY23[0]
    raw = payload(
        {
            "Revenues": [
                span((year, Q1_END), 30.0, Q1),
                span((date(2023, 1, 1), Q2_END), 31.0, Q2),
                span((date(2023, 4, 1), Q3_END), 32.0, Q3),
                span(FY23, 130.0, K23),
            ],
            "NetCashProvidedByUsedInOperatingActivities": [
                span((year, Q1_END), 10.0, Q1),
                span((year, Q2_END), 25.0, Q2),
                span((year, Q3_END), 45.0, Q3),
                span(FY23, 70.0, K23),
            ],
            "Assets": [fact(end, 500.0, q) for end, q in ((Q1_END, Q1), (Q2_END, Q2))],
        }
    )

    statements = parse(raw, QUARTERLY)

    assert list(statements.ends) == [pd.Timestamp(d) for d in (Q1_END, Q2_END, Q3_END, FY23[1])]
    assert statements.item(LineItem.OPERATING_CASH_FLOW).tolist() == [10.0, 15.0, 20.0, 25.0]
    # Revenue has no nine months with the year's start: its fourth quarter is not known.
    assert statements.item(LineItem.REVENUE).tolist()[:3] == [30.0, 31.0, 32.0]
    assert math.isnan(statements.item(LineItem.REVENUE).iloc[3])
    # The fourth quarter is the year less the nine months, filed with the annual report.
    assert statements.published.iloc[-1] == pd.Timestamp(K23[2])
    assert statements.published.iloc[0] == pd.Timestamp(Q1[2])


def test_a_fourth_quarter_needs_the_nine_months_with_the_same_start() -> None:
    year = FY23[0]
    raw = payload(
        {
            "NetCashProvidedByUsedInOperatingActivities": [
                span((year, Q1_END), 10.0, Q1),
                span(FY23, 70.0, K23),
            ]
        }
    )

    statements = parse(raw, QUARTERLY)

    # Without six or nine months, neither the second, third nor fourth quarter is known.
    assert list(statements.ends) == [pd.Timestamp(Q1_END)]


def test_cash_going_out_is_negative_and_free_cash_flow_and_ebit_are_built() -> None:
    raw = payload(
        {
            "NetCashProvidedByUsedInOperatingActivities": [span(FY23, 70.0, K23)],
            "PaymentsToAcquirePropertyPlantAndEquipment": [span(FY23, 20.0, K23)],
            "PaymentsOfDividends": [span(FY23, 5.0, K23)],
            "PaymentsForRepurchaseOfCommonStock": [span(FY23, 8.0, K23)],
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": [  # noqa: E501
                span(FY23, 40.0, K23)
            ],
            "InterestExpense": [span(FY23, 3.0, K23)],
        }
    )

    row = parse(raw).values.iloc[0]

    assert row[LineItem.CAPITAL_EXPENDITURE.value] == -20.0
    assert row[LineItem.DIVIDENDS_PAID.value] == -5.0
    assert row[LineItem.BUYBACKS.value] == -8.0
    assert row[LineItem.FREE_CASH_FLOW.value] == 50.0
    assert row[LineItem.EBIT.value] == 43.0


def test_debt_adds_the_borrowings_the_filing_tags() -> None:
    end = FY23[1]
    raw = payload(
        {
            "Revenues": [span(FY23, 1.0, K23)],
            "LongTermDebtNoncurrent": [fact(end, 90.0, K23)],
            "LongTermDebtCurrent": [fact(end, 10.0, K23)],
            "CommercialPaper": [fact(end, 5.0, K23)],
        }
    )

    # No short-term borrowings tagged: none on the balance sheet.
    assert parse(raw).item(LineItem.TOTAL_DEBT).tolist() == [105.0]


def test_the_shares_are_the_balance_count_or_the_cover_of_the_same_filing() -> None:
    raw = payload(
        {
            "Revenues": [span(FY22, 100.0, K22), span(FY23, 120.0, K23)],
            "CommonStockSharesOutstanding": [fact(FY22[1], 10.0, K22)],
        },
        dei={
            "EntityCommonStockSharesOutstanding": [
                fact(date(2022, 10, 20), 11.0, K22),
                fact(date(2023, 10, 25), 12.0, K23),
            ]
        },
    )

    assert parse(raw).item(LineItem.SHARES_OUTSTANDING).tolist() == [10.0, 12.0]


def test_a_cover_with_two_counts_gives_no_shares() -> None:
    raw = payload(
        {"Revenues": [span(FY23, 120.0, K23)]},
        dei={
            "EntityCommonStockSharesOutstanding": [
                fact(date(2023, 10, 25), 12.0, K23),
                fact(date(2023, 10, 25), 3.0, K23),  # a second class of shares
            ]
        },
    )

    assert math.isnan(parse(raw).item(LineItem.SHARES_OUTSTANDING).iloc[0])


def test_a_convenience_translation_is_left_out() -> None:
    raw = payload({"Revenues": [span(FY22, 3000.0, K22), span(FY23, 3600.0, K23)]}, unit="TWD")
    raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"] = [span(FY23, 115.0, K23)]

    statements = parse(raw)

    assert statements.currency == Currency("TWD")
    assert statements.item(LineItem.REVENUE).tolist() == [3000.0, 3600.0]


def test_an_issuer_that_files_in_ifrs_is_read_in_ifrs_and_has_no_quarters() -> None:
    f20 = ("0000000002-24-000001", "20-F", date(2024, 2, 14))
    year = (date(2023, 1, 1), date(2023, 12, 31))
    raw = payload(
        {
            "Revenue": [span(year, 27.5, f20)],
            "ProfitLossAttributableToOwnersOfParent": [span(year, 7.8, f20)],
            "Assets": [fact(year[1], 40.0, f20)],
        },
        taxonomy="ifrs-full",
        unit="EUR",
        dei={"EntityCommonStockSharesOutstanding": [fact(year[1], 0.39, f20)]},
    )

    statements = parse(raw)

    assert statements.currency == Currency("EUR")
    assert statements.item(LineItem.NET_INCOME).tolist() == [7.8]
    assert statements.item(LineItem.SHARES_OUTSTANDING).tolist() == [0.39]
    with pytest.raises(UnsupportedRequestError, match="no quarterly statements"):
        parse(raw, QUARTERLY)


def test_periods_before_the_start_are_left_out() -> None:
    raw = payload({"Revenues": [span(FY22, 100.0, K22), span(FY23, 120.0, K23)]})

    statements = parse(raw, StatementsRequest("SYN", StatementPeriod.ANNUAL, date(2023, 1, 1)))

    assert list(statements.ends) == [pd.Timestamp(FY23[1])]


def test_other_forms_and_lengths_are_not_periods() -> None:
    raw = payload(
        {
            "Revenues": [
                span(FY23, 120.0, ("0000000001-23-000099", "8-K", date(2023, 10, 20))),
                span((date(2023, 4, 1), FY23[1]), 60.0, K23),  # six months
            ]
        }
    )

    with pytest.raises(UnsupportedRequestError, match="no annual statements"):
        parse(raw)


def test_an_issuer_without_statements_has_none() -> None:
    with pytest.raises(UnsupportedRequestError, match="no statements"):
        parse({"cik": 1, "entityName": "SYNTHETIC FUND", "facts": {"dei": {}}})


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        ([], "unexpected company facts payload"),
        ({"facts": None}, "unexpected company facts payload"),
        (payload({"Revenues": [{"end": "not a date"}]}), "unexpected facts of Revenues"),
    ],
)
def test_an_unexpected_answer_is_refused(raw: Any, match: str) -> None:
    with pytest.raises(ProviderDataError, match=match):
        parse(raw)


def test_figures_that_break_the_domain_rules_are_refused() -> None:
    early = (*K23[:2], date(2023, 9, 1))  # filed before the year ended
    raw = payload({"Revenues": [span(FY23, 120.0, early)]})

    with pytest.raises(ProviderDataError, match="published before it ended"):
        parse(raw)
