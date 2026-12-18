from __future__ import annotations

import math
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from investinglab.domain.errors import DomainError, InvalidSeriesError
from investinglab.domain.fundamentals import (
    PUBLICATION_DEADLINES,
    RATIOS,
    FinancialStatements,
    LineItem,
    Publication,
    Statement,
    StatementPeriod,
    fundamental_ratios,
)
from investinglab.domain.money import EUR
from investinglab.domain.series import DataSource
from support.factories import SYNTHETIC_SOURCE

YEARS = pd.DatetimeIndex(["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31"])
QUARTERS = pd.DatetimeIndex(
    ["2023-12-31", "2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31"]
)


def _annual(**overrides: list[float]) -> FinancialStatements:
    figures = {
        "revenue": [100.0, 110.0, 121.0, 133.1],
        "gross_profit": [40.0, 44.0, 48.4, 53.24],
        "operating_income": [20.0, 22.0, 24.2, 26.62],
        "ebit": [22.0, 24.0, 26.4, 29.0],
        "depreciation": [3.0, 3.0, 3.6, 4.0],
        "interest_expense": [-2.0, -2.0, -2.0, -2.9],
        "pretax_income": [13.0, 14.0, 15.0, 16.64],
        "tax_provision": [3.0, 3.0, 3.0, 3.328],
        "net_income": [10.0, 11.0, 12.1, 13.31],
        "shares_outstanding": [10.0, 10.0, 10.0, 10.0],
        "total_assets": [200.0, 220.0, 240.0, 260.0],
        "total_equity": [50.0, 55.0, 60.0, 65.0],
        "total_debt": [80.0, 85.0, 90.0, 95.0],
        "cash": [20.0, 25.0, 30.0, 35.0],
        "current_assets": [60.0, 66.0, 72.0, 78.0],
        "current_liabilities": [40.0, 44.0, 48.0, 52.0],
        "operating_cash_flow": [15.0, 16.5, 18.15, 19.965],
        "free_cash_flow": [8.0, 8.8, 9.68, 10.648],
        "dividends_paid": [-4.0, -4.4, -4.84, -5.324],
    }
    figures.update(overrides)
    return FinancialStatements(
        "SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, pd.DataFrame(figures, index=YEARS)
    )


def test_each_figure_belongs_to_its_statement() -> None:
    assert LineItem.REVENUE.statement is Statement.INCOME
    assert LineItem.TOTAL_DEBT.statement is Statement.BALANCE
    assert LineItem.FREE_CASH_FLOW.statement is Statement.CASH_FLOW
    assert LineItem.REVENUE.is_flow
    assert LineItem.CAPITAL_EXPENDITURE.is_flow
    assert not LineItem.TOTAL_ASSETS.is_flow
    assert not LineItem.SHARES_OUTSTANDING.is_flow  # a count at the period end


def test_without_a_filing_date_a_period_is_public_at_its_legal_deadline() -> None:
    statements = _annual()

    assert statements.published.iloc[0] == pd.Timestamp("2021-12-31") + pd.Timedelta(
        days=PUBLICATION_DEADLINES[StatementPeriod.ANNUAL]
    )
    assert set(statements.publication) == {Publication.DEADLINE.value}
    assert len(statements) == 4
    assert statements.ends.equals(YEARS)


def test_a_filing_date_is_the_day_it_became_public() -> None:
    filed = pd.Series(pd.to_datetime(["2022-02-25", "2023-02-24"]), index=YEARS[:2])
    statements = FinancialStatements(
        "SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, _annual().values, filed
    )

    assert statements.published.iloc[:2].tolist() == list(filed)
    assert statements.publication.tolist() == ["filed", "filed", "deadline", "deadline"]


def test_a_period_the_source_already_served_was_public_the_day_it_was_read() -> None:
    read = DataSource("synthetic", datetime(2025, 2, 10, 23, 30, tzinfo=UTC), "unit-tests")
    statements = FinancialStatements("SYN.MC", EUR, StatementPeriod.ANNUAL, read, _annual().values)

    # 2024 was due by 30 April 2025, but the source already served it on 10 February.
    assert statements.published.iloc[-1] == pd.Timestamp("2025-02-10")
    assert statements.publication.tolist() == ["deadline", "deadline", "deadline", "retrieved"]
    known = statements.known_on("2025-02-10")
    assert known is not None
    assert known.ends.tolist() == list(YEARS)
    assert known.publication.iloc[-1] == Publication.RETRIEVED.value
    before = statements.known_on("2025-02-09")
    assert before is not None
    assert before.ends.tolist() == list(YEARS[:3])


def test_the_day_a_source_was_read_is_its_day_in_utc() -> None:
    madrid = ZoneInfo("Europe/Madrid")
    read = DataSource("synthetic", datetime(2025, 2, 11, 0, 30, tzinfo=madrid), "unit-tests")
    statements = FinancialStatements("SYN.MC", EUR, StatementPeriod.ANNUAL, read, _annual().values)

    assert statements.published.iloc[-1] == pd.Timestamp("2025-02-10")  # 23:30 UTC


def test_a_period_cannot_end_after_the_source_was_read() -> None:
    read = DataSource("synthetic", datetime(2024, 12, 30, tzinfo=UTC), "unit-tests")

    with pytest.raises(InvalidSeriesError, match="after the source was read"):
        FinancialStatements("SYN.MC", EUR, StatementPeriod.ANNUAL, read, _annual().values)


def test_only_what_was_public_on_a_day_is_known_on_it() -> None:
    filed = pd.Series(pd.to_datetime(["2022-02-25"]), index=YEARS[:1])
    statements = FinancialStatements(
        "SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, _annual().values, filed
    )

    assert statements.known_on("2022-02-24") is None
    first = statements.known_on("2022-02-25")
    assert first is not None
    assert first.ends.tolist() == [YEARS[0]]
    assert first.publication.tolist() == ["filed"]  # the basis travels with the period
    later = statements.known_on(pd.Timestamp("2023-05-01 18:30"))
    assert later is not None
    assert later.ends.tolist() == list(YEARS[:2])  # 2022 was due by 30 April 2023
    with pytest.raises(DomainError, match="time zone"):
        statements.known_on(pd.Timestamp("2023-05-01", tz="UTC"))


def test_an_unreported_figure_stays_missing() -> None:
    statements = _annual(net_income=[10.0, np.nan, 12.1, 13.31])

    assert math.isnan(statements.item(LineItem.NET_INCOME).iloc[1])
    assert statements.item(LineItem.BUYBACKS).isna().all()  # never reported at all
    assert LineItem.BUYBACKS not in statements.items
    assert LineItem.NET_INCOME in statements.items


@pytest.mark.parametrize(
    ("data", "match"),
    [
        (pd.DataFrame(), "no period"),
        (pd.DataFrame({"revenue": [1.0]}, index=[0]), "period ends"),
        (pd.DataFrame({"revenue": [1.0, 2.0]}, index=YEARS[[1, 0]]), "increasing"),
        (pd.DataFrame({"sales": [1.0]}, index=YEARS[:1]), "unknown figures"),
        (pd.DataFrame({"revenue": [np.inf]}, index=YEARS[:1]), "infinite"),
        (
            pd.DataFrame({"revenue": [1.0]}, index=pd.DatetimeIndex(["2024-12-31"], tz="UTC")),
            "without time zone",
        ),
    ],
)
def test_statements_are_validated(data: pd.DataFrame, match: str) -> None:
    with pytest.raises(InvalidSeriesError, match=match):
        FinancialStatements("SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, data)


def test_a_period_cannot_be_published_before_it_ended() -> None:
    filed = pd.Series(pd.to_datetime(["2021-12-30"]), index=YEARS[:1])

    with pytest.raises(InvalidSeriesError, match="before it ended"):
        FinancialStatements(
            "SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, _annual().values, filed
        )


def test_annual_ratios_use_each_fiscal_year_and_average_balances() -> None:
    ratios = fundamental_ratios(_annual())

    assert list(ratios.columns) == list(RATIOS)
    last = ratios.iloc[-1]
    assert last["gross_margin"] == pytest.approx(0.4)
    assert last["operating_margin"] == pytest.approx(0.2)
    assert last["net_margin"] == pytest.approx(0.1)
    assert last["roe"] == pytest.approx(13.31 / 62.5)  # over the year's average equity
    assert last["roa"] == pytest.approx(13.31 / 250.0)
    assert last["net_margin"] * last["asset_turnover"] * last["equity_multiplier"] == (
        pytest.approx(last["roe"])
    )
    assert last["debt_to_equity"] == pytest.approx(95.0 / 65.0)
    assert last["net_debt_to_ebitda"] == pytest.approx(60.0 / 33.0)  # EBIT + depreciation
    assert last["interest_coverage"] == pytest.approx(10.0)
    assert last["effective_tax_rate"] == pytest.approx(0.2)
    assert last["earnings_per_share"] == pytest.approx(1.331)
    assert last["current_ratio"] == pytest.approx(1.5)
    assert last["cash_conversion"] == pytest.approx(1.5)
    assert last["payout"] == pytest.approx(0.4)
    assert last["revenue_growth"] == pytest.approx(0.1)
    assert last["eps_growth"] == pytest.approx(0.1)
    assert math.isnan(ratios.iloc[0]["roe"])  # no balance a year before
    assert math.isnan(ratios.iloc[0]["revenue_growth"])


def test_a_ratio_over_a_loss_or_negative_equity_is_undefined() -> None:
    ratios = fundamental_ratios(
        _annual(total_equity=[50.0, -10.0, -20.0, 65.0], net_income=[10.0, -1.0, 12.1, 13.31])
    )

    assert math.isnan(ratios.iloc[2]["roe"])  # average equity is negative
    assert math.isnan(ratios.iloc[2]["net_income_growth"])  # from a loss
    assert math.isnan(ratios.iloc[1]["cash_conversion"])  # over a loss


def test_quarterly_ratios_are_over_the_trailing_twelve_months() -> None:
    figures = pd.DataFrame(
        {
            "revenue": [24.0, 25.0, 25.0, 26.0, 27.0, 28.0],
            "net_income": [2.0, 2.5, 2.5, 3.0, 3.0, 3.5],
            "shares_outstanding": [10.0] * 6,
            "total_equity": [50.0, 52.0, 54.0, 56.0, 58.0, 60.0],
            "total_assets": [200.0, 205.0, 210.0, 215.0, 220.0, 225.0],
        },
        index=QUARTERS,
    )
    statements = FinancialStatements(
        "SYN.MC", EUR, StatementPeriod.QUARTERLY, SYNTHETIC_SOURCE, figures
    )

    trailing = statements.trailing()
    ratios = fundamental_ratios(statements)

    assert trailing["revenue"].iloc[4] == pytest.approx(25.0 + 25.0 + 26.0 + 27.0)
    assert trailing["total_equity"].iloc[4] == 58.0  # a balance is not summed
    assert ratios["roe"].iloc[4] == pytest.approx(11.0 / ((58.0 + 50.0) / 2))
    # Growth compares a trailing year with the one before: eight quarters, not six.
    assert ratios["revenue_growth"].isna().all()
    assert ratios["eps_growth"].isna().all()
    assert statements.published.iloc[0] == pd.Timestamp("2023-12-31") + pd.Timedelta(days=90)
