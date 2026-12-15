"""Yahoo's financial statements, replayed from real recorded responses (``support.cassettes``).

The robustness tests alter a *copy* of a recorded payload (a second currency, a broken
point...) to prove each rule; the altered values are never used as figures of an issuer.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

import pandas as pd
import pytest
import respx

from investinglab.adapters.providers.yahoo import YahooFinanceProvider, statements
from investinglab.domain import (
    LineItem,
    Publication,
    StatementPeriod,
    fundamental_ratios,
)
from investinglab.domain.money import EUR, USD
from investinglab.ports import (
    Dataset,
    FundamentalsProvider,
    ProviderDataError,
    StatementsRequest,
    UnsupportedRequestError,
)
from support.cassettes import Cassette, load_cassette

if TYPE_CHECKING:
    from collections.abc import Iterator

    from investinglab.domain import FinancialStatements


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock


async def _fetch(
    cassette: Cassette, router: respx.MockRouter, *, payload: Any = None
) -> FinancialStatements:
    cassette.play(router, exact=payload is None, payload=payload)
    async with YahooFinanceProvider(clock=cassette.clock) as yahoo:
        return await yahoo.fetch_statements(cassette.statements_request)


def _points(payload: Any, kind: str) -> list[dict[str, Any]]:
    for result in payload["timeseries"]["result"]:
        if result["meta"]["type"][0] == kind:
            return list(result.get(kind) or [])
    raise AssertionError(f"{kind} not in the payload")


def test_yahoo_declares_and_implements_the_statements() -> None:
    yahoo = YahooFinanceProvider()

    assert isinstance(yahoo, FundamentalsProvider)
    assert Dataset.FUNDAMENTALS in yahoo.capabilities.datasets


async def test_a_banks_annual_statements_keep_what_a_bank_does_not_report_missing(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")

    statements_ = await _fetch(cassette, router)

    assert statements_.symbol == "SAN.MC"
    assert statements_.currency == EUR
    assert statements_.period is StatementPeriod.ANNUAL
    assert statements_.source.provider == "yahoo"
    assert statements_.source.dataset == statements.TIMESERIES
    assert statements_.ends.tolist() == list(
        pd.to_datetime(["2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"])
    )
    recorded = _points(cassette.payload(), "annualNetIncomeCommonStockholders")
    assert statements_.item(LineItem.NET_INCOME).tolist() == [
        p["reportedValue"]["raw"] for p in recorded
    ]
    # A bank reports no gross profit, no EBIT and no current assets: missing, never zero.
    for item in (LineItem.GROSS_PROFIT, LineItem.EBIT, LineItem.CURRENT_ASSETS):
        assert item not in statements_.items
        assert statements_.item(item).isna().all()
    ratios = fundamental_ratios(statements_)
    assert ratios["gross_margin"].isna().all()
    assert ratios["current_ratio"].isna().all()
    assert ratios["roe"].iloc[1:].notna().all()  # needs the equity a year before


async def test_every_annual_period_already_due_is_dated_by_its_deadline(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")

    statements_ = await _fetch(cassette, router)

    assert set(statements_.publication) == {Publication.DEADLINE.value}
    assert statements_.published.iloc[-1] == pd.Timestamp("2026-04-30")  # 120 days later


async def test_a_fiscal_year_that_ends_in_january_keeps_its_own_period_ends(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("yahoo/itx_mc_statements_annual")

    statements_ = await _fetch(cassette, router)
    ratios = fundamental_ratios(statements_)

    assert all(end.month == 1 and end.day == 31 for end in statements_.ends)
    # The oldest period only reports buybacks: a row of gaps, not a row of zeros.
    oldest = statements_.values.iloc[0]
    assert oldest.notna().sum() == 1
    assert not math.isnan(oldest[LineItem.BUYBACKS.value])
    revenue = statements_.item(LineItem.REVENUE)
    income = statements_.item(LineItem.NET_INCOME)
    assert ratios["net_margin"].iloc[-1] == pytest.approx(income.iloc[-1] / revenue.iloc[-1])
    assert ratios["revenue_growth"].iloc[-1] == pytest.approx(
        revenue.iloc[-1] / revenue.iloc[-2] - 1
    )
    assert math.isnan(ratios["revenue_growth"].iloc[1])  # no revenue the year before


async def test_quarters_sum_into_trailing_twelve_months(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/aapl_statements_quarterly")

    statements_ = await _fetch(cassette, router)
    trailing = statements_.trailing()

    assert statements_.currency == USD
    assert statements_.period is StatementPeriod.QUARTERLY
    assert len(statements_) == 5
    revenue = statements_.item(LineItem.REVENUE)
    assert trailing[LineItem.REVENUE.value].iloc[:3].isna().all()  # fewer than four quarters
    assert trailing[LineItem.REVENUE.value].iloc[-1] == pytest.approx(revenue.iloc[-4:].sum())
    equity = statements_.item(LineItem.TOTAL_EQUITY)
    assert trailing[LineItem.TOTAL_EQUITY.value].equals(equity)  # a balance is not summed


async def test_a_quarter_the_source_already_serves_is_public_the_day_it_was_read(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("yahoo/aapl_statements_quarterly")

    statements_ = await _fetch(cassette, router)

    # The quarter to 30 September was due by 29 December, but Yahoo served it on 14 December.
    assert statements_.publication.iloc[-1] == Publication.RETRIEVED.value
    assert statements_.published.iloc[-1] == pd.Timestamp(cassette.recorded_at.date())
    assert statements_.publication.iloc[0] == Publication.DEADLINE.value


async def test_a_crypto_asset_has_no_statements(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/btc_usd_statements")

    with pytest.raises(UnsupportedRequestError, match="no annual statements"):
        await _fetch(cassette, router)


async def test_amounts_in_two_currencies_are_refused(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")
    payload = cassette.payload()
    _points(payload, "annualTotalAssets")[0]["currencyCode"] = "USD"  # the same point

    with pytest.raises(ProviderDataError, match="EUR, USD"):
        await _fetch(cassette, router, payload=payload)


async def test_the_shares_carry_no_currency_that_counts(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")
    payload = cassette.payload()
    for result in payload["timeseries"]["result"]:
        if result["meta"]["type"][0] == "annualOrdinarySharesNumber":
            for point in result["annualOrdinarySharesNumber"]:
                point["currencyCode"] = "USD"

    statements_ = await _fetch(cassette, router, payload=payload)

    assert statements_.currency == EUR


async def test_gaps_and_other_period_lengths_are_left_out(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")
    payload = cassette.payload()
    for result in payload["timeseries"]["result"]:
        if result["meta"]["type"][0] == "annualTotalDebt":
            result["annualTotalDebt"][0] = None
            result["annualTotalDebt"][1]["periodType"] = "TTM"

    statements_ = await _fetch(cassette, router, payload=payload)

    debt = statements_.item(LineItem.TOTAL_DEBT)
    assert debt.iloc[:2].isna().all()
    assert debt.iloc[2:].notna().all()


@pytest.mark.parametrize(
    ("payload", "match"),
    [
        ({"chart": {}}, "unexpected fundamentals payload"),
        ({"timeseries": {"result": None, "error": None}}, "unexpected fundamentals payload"),
        ({"timeseries": {"result": [], "error": {"code": "Bad Request"}}}, "Bad Request"),
    ],
)
async def test_an_unexpected_answer_is_refused(
    router: respx.MockRouter, payload: Any, match: str
) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")

    with pytest.raises(ProviderDataError, match=match):
        await _fetch(cassette, router, payload=payload)


async def test_a_broken_point_is_refused(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")
    payload = cassette.payload()
    for result in payload["timeseries"]["result"]:
        if result["meta"]["type"][0] == "annualTotalDebt":
            del result["annualTotalDebt"][0]["reportedValue"]

    with pytest.raises(ProviderDataError, match="unexpected annualTotalDebt"):
        await _fetch(cassette, router, payload=payload)


async def test_figures_that_break_the_domain_rules_are_refused(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_statements_annual")
    payload = cassette.payload()
    for result in payload["timeseries"]["result"]:
        if result["meta"]["type"][0] == "annualTotalDebt":
            result["annualTotalDebt"][0]["asOfDate"] = "2027-12-31"  # after it was read

    with pytest.raises(ProviderDataError, match="after the source was read"):
        await _fetch(cassette, router, payload=payload)


def test_the_query_asks_every_figure_of_the_period_from_the_start() -> None:
    now = datetime(2026, 12, 14, 13, 0, tzinfo=UTC)

    query = statements.params(StatementsRequest("ITX.MC", StatementPeriod.QUARTERLY), now)
    since = statements.params(StatementsRequest("ITX.MC", start=date(2024, 1, 1)), now)

    kinds = str(query["type"]).split(",")
    assert len(kinds) == len(statements.STATEMENT_TYPES)
    assert all(kind.startswith("quarterly") for kind in kinds)
    assert query["period2"] == int(now.timestamp())
    assert query["period1"] == int(datetime(1985, 1, 1, tzinfo=UTC).timestamp())
    assert since["period1"] == int(datetime(2024, 1, 1, tzinfo=UTC).timestamp())


async def test_splits_are_read_by_their_ex_day_in_the_market(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/aapl_splits")
    cassette.play(router)
    async with YahooFinanceProvider(clock=cassette.clock) as yahoo:
        splits = await yahoo.fetch_splits("AAPL")

    ratios = splits.ratios
    assert list(pd.DatetimeIndex(ratios.index).date) == [
        date(1987, 6, 16),
        date(2000, 6, 21),
        date(2005, 2, 28),
        date(2014, 6, 9),
        date(2020, 8, 31),
    ]
    assert list(ratios) == [2.0, 2.0, 2.0, 7.0, 4.0]
    assert splits.source.retrieved_at == cassette.recorded_at


async def test_a_bonus_issue_is_a_split_of_its_ratio(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_splits")
    cassette.play(router)
    async with YahooFinanceProvider(clock=cassette.clock) as yahoo:
        splits = await yahoo.fetch_splits("SAN.MC")

    assert list(pd.DatetimeIndex(splits.ratios.index).date) == [
        date(2011, 1, 17),
        date(2020, 11, 16),
    ]
    assert list(splits.ratios) == pytest.approx([66 / 65, 24 / 23])


async def test_a_split_that_is_not_a_positive_ratio_is_refused(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("yahoo/aapl_splits")
    payload = cassette.payload()
    events = payload["chart"]["result"][0]["events"]["splits"]
    next(iter(events.values()))["denominator"] = 0.0
    cassette.play(router, exact=False, payload=payload)
    async with YahooFinanceProvider(clock=cassette.clock) as yahoo:
        with pytest.raises(ProviderDataError, match=r"split of 2\.0:0\.0"):
            await yahoo.fetch_splits("AAPL")


async def test_two_splits_on_one_day_are_one(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/aapl_splits")
    payload = cassette.payload()
    events = payload["chart"]["result"][0]["events"]["splits"]
    last = dict(next(reversed(events.values())))
    events["copy"] = {**last, "numerator": 3.0, "denominator": 2.0}
    cassette.play(router, exact=False, payload=payload)
    async with YahooFinanceProvider(clock=cassette.clock) as yahoo:
        splits = await yahoo.fetch_splits("AAPL")

    assert splits.ratios.iloc[-1] == pytest.approx(4.0 * 1.5)
    assert len(splits) == 5
