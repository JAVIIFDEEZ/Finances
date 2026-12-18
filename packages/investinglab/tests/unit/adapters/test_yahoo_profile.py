"""An issuer's profile from Yahoo's search, replayed from real recorded responses (ADR-0086).

The robustness tests alter a *copy* of a recorded payload (a missing name, another type) to
prove each rule; the altered values never stand for an issuer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
import respx

from investinglab.adapters.providers.yahoo import YahooFinanceProvider, profile
from investinglab.domain import Classification, Listing
from investinglab.ports import (
    Dataset,
    IssuerProfileProvider,
    ProviderDataError,
    SymbolNotFoundError,
    UnsupportedRequestError,
)
from support.cassettes import Cassette, load_cassette

if TYPE_CHECKING:
    from collections.abc import Iterator

    from investinglab.domain import IssuerProfile


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock


async def _fetch(
    cassette: Cassette, router: respx.MockRouter, *, payload: Any = None
) -> IssuerProfile:
    cassette.play(router, payload=payload)
    async with YahooFinanceProvider(clock=cassette.clock) as yahoo:
        return await yahoo.fetch_profile(cassette.profile_request)


def test_yahoo_declares_and_implements_the_profile() -> None:
    yahoo = YahooFinanceProvider()

    assert isinstance(yahoo, IssuerProfileProvider)
    assert Dataset.PROFILE in yahoo.capabilities.datasets
    assert yahoo.capabilities.can_serve_profile("SAN.MC", None)
    assert profile.params("SAN.MC")["enableFuzzyQuery"] == "false"


async def test_a_share_has_yahoos_sector_and_industry(router: respx.MockRouter) -> None:
    found = await _fetch(load_cassette("yahoo/san_mc_profile"), router)

    assert (found.symbol, found.name) == ("SAN.MC", "Banco Santander, S.A.")
    assert found.sector == Classification("yahoo", None, "Financial Services")
    assert found.industry == Classification("yahoo", None, "Banks—Diversified")
    assert found.listings == (Listing("SAN.MC", "Madrid Stock Exchange CATS"),)
    assert (found.source.provider, found.source.dataset) == ("yahoo", "v1/finance/search")
    assert dict(found.identifiers) == {}
    assert (found.domicile, found.fiscal_year_end, found.filings) == (None, None, ())


async def test_an_etf_has_an_issuer_but_no_sector(router: respx.MockRouter) -> None:
    found = await _fetch(load_cassette("yahoo/spy_profile"), router)

    assert found.name == "State Street SPDR S&P 500 ETF Trust"
    assert (found.sector, found.industry) == (None, None)
    assert found.listings == (Listing("SPY", "NYSEArca"),)


async def test_an_index_has_no_issuer(router: respx.MockRouter) -> None:
    with pytest.raises(UnsupportedRequestError, match="INDEX, without an issuer"):
        await _fetch(load_cassette("yahoo/gspc_profile"), router)


async def test_a_search_that_finds_nothing_is_not_found(router: respx.MockRouter) -> None:
    with pytest.raises(SymbolNotFoundError, match="does not find it"):
        await _fetch(load_cassette("yahoo/profile_not_found"), router)


async def test_a_lookalike_does_not_stand_for_the_symbol(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_profile")
    payload = cassette.payload()
    payload["quotes"][0]["symbol"] = "SAN.PA"

    with pytest.raises(SymbolNotFoundError):
        await _fetch(cassette, router, payload=payload)


async def test_the_short_name_stands_in_for_a_missing_long_one(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_profile")
    payload = cassette.payload()
    payload["quotes"][0]["longname"] = None

    found = await _fetch(cassette, router, payload=payload)

    assert found.name == payload["quotes"][0]["shortname"]


async def test_a_quote_without_any_name_is_refused(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_profile")
    payload = cassette.payload()
    payload["quotes"][0].update(longname=None, shortname=" ")

    with pytest.raises(ProviderDataError, match="no name"):
        await _fetch(cassette, router, payload=payload)


async def test_an_unknown_type_has_no_issuer(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_profile")
    payload = cassette.payload()
    del payload["quotes"][0]["quoteType"]

    with pytest.raises(UnsupportedRequestError, match="an unknown type"):
        await _fetch(cassette, router, payload=payload)


async def test_an_unexpected_payload_is_refused(router: respx.MockRouter) -> None:
    with pytest.raises(ProviderDataError, match="unexpected search"):
        await _fetch(load_cassette("yahoo/san_mc_profile"), router, payload={"count": 0})


async def test_an_empty_exchange_is_absent(router: respx.MockRouter) -> None:
    cassette = load_cassette("yahoo/san_mc_profile")
    payload = cassette.payload()
    payload["quotes"][0]["exchDisp"] = ""

    found = await _fetch(cassette, router, payload=payload)

    assert found.listings == (Listing("SAN.MC"),)
