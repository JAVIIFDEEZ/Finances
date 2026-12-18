"""SEC EDGAR provider: finding the issuer and asking for its facts (ADR-0085).

The recorded answers (``cassettes/sec``) check the rules on real filings: figures as first
reported, quarters from year-to-date sums, IFRS in another currency. The other bodies are
SYNTHETIC (a made-up list of tickers and issuer); the rules one by one are in
``test_sec_facts.py``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

import httpx
import pandas as pd
import pytest
import respx

from investinglab.adapters.http import RetryPolicy
from investinglab.adapters.providers.sec import BASE_URL, SYMBOLS, SecEdgarProvider
from investinglab.adapters.providers.sec.tickers import TICKERS, parse_tickers
from investinglab.domain import AssetClass, Domicile, LineItem, Publication, StatementPeriod
from investinglab.domain.money import USD, Currency
from investinglab.ports import (
    AuthenticationError,
    Dataset,
    FundamentalsProvider,
    IssuerProfileProvider,
    ProfileRequest,
    StatementsRequest,
    SymbolNotFoundError,
    UnsupportedRequestError,
)
from support.cassettes import load_cassette

if TYPE_CHECKING:
    from collections.abc import Iterator

    from investinglab.domain import FinancialStatements, IssuerProfile

NOW = datetime(2026, 12, 18, tzinfo=UTC)
AGENT = "SYNTHETIC tester tester@example.com"
TICKER_LIST = "syn\t1\nsyn-b\t1\nfund\t2\nbroken line\n"
FACTS = f"{BASE_URL}/api/xbrl/companyfacts/CIK0000000001.json"
SYNTHETIC_FACTS: dict[str, Any] = {
    "cik": 1,
    "entityName": "SYNTHETIC ISSUER",
    "facts": {
        "us-gaap": {
            "Revenues": {
                "units": {
                    "USD": [
                        {
                            "start": "2022-10-01",
                            "end": "2023-09-30",
                            "val": 120.0,
                            "accn": "0000000001-23-000010",
                            "form": "10-K",
                            "filed": "2023-11-03",
                        }
                    ]
                }
            }
        }
    },
}


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock


def _provider() -> SecEdgarProvider:
    return SecEdgarProvider(AGENT, retry=RetryPolicy(max_attempts=1), clock=lambda: NOW)


def test_sec_declares_the_statements_and_profile_of_us_tickers() -> None:
    sec = _provider()
    capabilities = sec.capabilities

    assert isinstance(sec, FundamentalsProvider)
    assert isinstance(sec, IssuerProfileProvider)
    assert capabilities.datasets == frozenset({Dataset.FUNDAMENTALS, Dataset.PROFILE})
    assert capabilities.can_serve_profile("AAPL", AssetClass.EQUITY)
    assert not capabilities.can_serve_profile("SAN.MC", None)
    assert capabilities.asset_classes == frozenset({AssetClass.EQUITY})
    assert capabilities.canary is None
    assert capabilities.can_serve_fundamentals("AAPL", AssetClass.EQUITY)
    assert capabilities.can_serve_fundamentals("BRK-B", None)
    for symbol in ("SAN.MC", "^GSPC", "EURUSD=X", "BTC/USDT", "aapl"):
        assert not capabilities.serves(symbol, Dataset.FUNDAMENTALS), symbol
    assert not capabilities.can_serve_fundamentals("SPY", AssetClass.ETF)
    assert SYMBOLS


def test_the_list_of_tickers_maps_each_one_to_its_issuer() -> None:
    assert parse_tickers(TICKER_LIST) == {"SYN": 1, "SYN-B": 1, "FUND": 2}


async def test_the_statements_are_read_from_the_issuers_facts(router: respx.MockRouter) -> None:
    tickers = router.get(TICKERS).mock(return_value=httpx.Response(200, text=TICKER_LIST))
    facts = router.get(FACTS).mock(return_value=httpx.Response(200, json=SYNTHETIC_FACTS))

    async with _provider() as sec:
        annual = await sec.fetch_statements(StatementsRequest("SYN"))
        again = await sec.fetch_statements(StatementsRequest("SYN-B"))

    assert annual.item(LineItem.REVENUE).tolist() == [120.0]
    assert annual.published.iloc[0].date() == date(2023, 11, 3)
    assert again.symbol == "SYN-B"
    assert tickers.call_count == 1  # the list is read once
    assert facts.call_count == 2
    assert tickers.calls[0].request.headers["User-Agent"] == AGENT


async def test_a_ticker_not_on_the_list_is_not_found(router: respx.MockRouter) -> None:
    router.get(TICKERS).mock(return_value=httpx.Response(200, text=TICKER_LIST))

    async with _provider() as sec:
        with pytest.raises(SymbolNotFoundError, match="not on the SEC's list"):
            await sec.fetch_statements(StatementsRequest("NOPE"))


async def test_an_issuer_without_structured_facts_has_no_statements(
    router: respx.MockRouter,
) -> None:
    router.get(TICKERS).mock(return_value=httpx.Response(200, text=TICKER_LIST))
    router.get(f"{BASE_URL}/api/xbrl/companyfacts/CIK0000000002.json").mock(
        return_value=httpx.Response(404)
    )

    async with _provider() as sec:
        with pytest.raises(UnsupportedRequestError, match="no structured statements"):
            await sec.fetch_statements(StatementsRequest("FUND", StatementPeriod.QUARTERLY))


async def test_an_undeclared_client_is_told_what_the_sec_asks(router: respx.MockRouter) -> None:
    router.get(TICKERS).mock(return_value=httpx.Response(403))

    async with _provider() as sec:
        with pytest.raises(AuthenticationError, match="INVESTINGLAB_SEC_USER_AGENT"):
            await sec.fetch_statements(StatementsRequest("SYN"))


async def test_edgar_gives_no_splits() -> None:
    async with _provider() as sec:
        with pytest.raises(UnsupportedRequestError, match="does not publish share splits"):
            await sec.fetch_splits("SYN")


async def _recorded(name: str, router: respx.MockRouter) -> FinancialStatements:
    cassette = load_cassette(name)
    cassette.play(router)
    async with SecEdgarProvider(AGENT, clock=cassette.clock) as sec:
        return await sec.fetch_statements(cassette.statements_request)


def _on(statements: FinancialStatements, item: LineItem, day: str) -> float:
    return float(statements.item(item).loc[pd.Timestamp(day)])


async def test_a_quarter_is_the_difference_of_two_year_to_dates(router: respx.MockRouter) -> None:
    quarters = await _recorded("sec/nlsc_statements_quarterly", router)

    # Its 10-Qs report the cash flows since 1 January: -28,505 to March, -45,679 to June,
    # -49,766 to September, and its 10-K -53,821 for the year.
    cash = LineItem.OPERATING_CASH_FLOW
    assert _on(quarters, cash, "2022-03-31") == -28_505
    assert _on(quarters, cash, "2022-06-30") == -45_679 + 28_505
    assert _on(quarters, cash, "2022-09-30") == -49_766 + 45_679
    assert _on(quarters, cash, "2022-12-31") == -53_821 + 49_766
    published = quarters.published
    assert published.loc[pd.Timestamp("2022-06-30")] == pd.Timestamp("2022-08-10")
    assert published.loc[pd.Timestamp("2022-12-31")] == pd.Timestamp("2023-03-15")  # the 10-K
    assert set(quarters.publication) == {Publication.FILED.value}
    assert quarters.currency == USD


async def test_a_quarter_is_as_first_reported_not_as_restated(router: respx.MockRouter) -> None:
    quarters = await _recorded("sec/nlsc_statements_quarterly", router)

    # Filed on 10 May 2018 as -11,025; a year later the comparative says -11,205.
    assert _on(quarters, LineItem.NET_INCOME, "2018-03-31") == -11_025


async def test_a_reclassified_year_keeps_what_was_filed(router: respx.MockRouter) -> None:
    years = await _recorded("sec/srad_statements_annual", router)

    # Sportradar filed 2022's amortisation as EUR 184.8m; its 2024 report shows 44.6m.
    assert _on(years, LineItem.DEPRECIATION, "2022-12-31") == 184_813_000
    assert years.currency == Currency("EUR")
    assert years.published.loc[pd.Timestamp("2022-12-31")] == pd.Timestamp("2023-03-15")
    assert LineItem.SHARES_OUTSTANDING not in years.items  # no count on its cover


async def test_a_foreign_issuer_in_us_gaap_is_read_from_its_20f(router: respx.MockRouter) -> None:
    years = await _recorded("sec/mndy_statements_annual", router)

    assert years.currency == USD
    assert all(end.month == 12 and end.day == 31 for end in years.ends)
    # The count of the 20-F filed in March 2022, not the one the next report gave.
    assert _on(years, LineItem.SHARES_OUTSTANDING, "2021-12-31") == 44_924_038


async def test_a_recorded_ticker_off_the_list_is_not_found(router: respx.MockRouter) -> None:
    with pytest.raises(SymbolNotFoundError, match="NOPEX"):
        await _recorded("sec/not_found", router)


SUBMISSIONS = f"{BASE_URL}/submissions/CIK0000000001.json"


async def test_the_profile_is_read_from_the_issuers_submissions(
    router: respx.MockRouter,
) -> None:
    router.get(TICKERS).mock(return_value=httpx.Response(200, text=TICKER_LIST))
    payload = {
        "cik": "0000000001",
        "name": "SYNTHETIC ISSUER",
        "filings": {"recent": {key: [] for key in _RECENT_COLUMNS}},
    }
    route = router.get(SUBMISSIONS).mock(return_value=httpx.Response(200, json=payload))

    async with _provider() as sec:
        profile = await sec.fetch_profile(ProfileRequest("SYN-B"))

    assert route.called
    assert (profile.symbol, profile.name, profile.filings) == ("SYN-B", "SYNTHETIC ISSUER", ())


async def test_an_issuer_without_submissions_has_no_profile(router: respx.MockRouter) -> None:
    router.get(TICKERS).mock(return_value=httpx.Response(200, text=TICKER_LIST))
    router.get(SUBMISSIONS).mock(return_value=httpx.Response(404))

    async with _provider() as sec:
        with pytest.raises(UnsupportedRequestError, match="no submissions"):
            await sec.fetch_profile(ProfileRequest("SYN"))


_RECENT_COLUMNS = (
    "accessionNumber",
    "filingDate",
    "reportDate",
    "acceptanceDateTime",
    "form",
    "items",
    "primaryDocument",
    "primaryDocDescription",
)


async def _recorded_profile(router: respx.MockRouter, name: str) -> IssuerProfile:
    cassette = load_cassette(name)
    cassette.play(router)
    async with SecEdgarProvider(AGENT, clock=cassette.clock) as sec:
        return await sec.fetch_profile(cassette.profile_request)


async def test_a_small_filer_abroad_is_incorporated_in_a_state(router: respx.MockRouter) -> None:
    profile = await _recorded_profile(router, "sec/nlsc_profile")

    assert profile.name == "Namliong SkyCosmos, Inc."
    assert profile.incorporation == Domicile("United States", "NV")
    assert profile.domicile is not None
    assert profile.domicile.country == "Taiwan"
    assert profile.industry is not None
    assert (profile.industry.code, profile.industry.name) == (
        "2860",
        "Industrial Organic Chemicals",
    )
    assert profile.filer_category == ("Non-accelerated filer", "Smaller reporting company")
    assert profile.former_names[0].name == "Kreido Biofuels, Inc."
    assert profile.former_names[0].until == date(2022, 4, 19)
    assert len(profile.filings) == 20
    assert profile.filings[0].form == "NT 10-Q"
    last = profile.last_report()
    assert last is not None
    assert (last.form, last.filed, last.period) == ("10-Q", date(2024, 5, 20), date(2024, 3, 31))


async def test_a_foreign_issuer_files_current_reports_on_6k(router: respx.MockRouter) -> None:
    profile = await _recorded_profile(router, "sec/mndy_profile")

    assert profile.domicile is not None
    assert (profile.domicile.country, profile.domicile.city) == ("Israel", "TEL AVIV-YAFO")
    assert "ein" not in profile.identifiers
    assert profile.listings[0].exchange == "Nasdaq"
    assert {filing.form.removesuffix("/A") for filing in profile.filings} <= {"6-K", "20-F"}
    assert profile.filings[0].filed == date(2026, 11, 30)
    assert profile.filings == tuple(sorted(profile.filings, key=lambda f: f.accepted, reverse=True))


async def test_a_swiss_issuer_keeps_its_former_names(router: respx.MockRouter) -> None:
    profile = await _recorded_profile(router, "sec/srad_profile")

    assert profile.incorporation == Domicile("Switzerland")
    assert profile.sector is not None
    assert profile.sector.name == "Services"
    assert [name.name for name in profile.former_names] == [
        "Sportradar Holding AG",
        "Sportrader Holding AG",
    ]
    assert str(profile.fiscal_year_end) == "12-31"
