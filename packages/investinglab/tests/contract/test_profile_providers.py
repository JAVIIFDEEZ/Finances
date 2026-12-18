"""Contract of the providers of issuers' profiles (ADR-0086).

Whatever the source, a profile is of the symbol asked for, named, read no later than now, and
lists no more filings than asked, from the most recent, none accepted after it was read. A
symbol without an issuer (an index) is an unsupported request, never an empty profile. A new
source is one more case in :data:`CASES`: its adapter and recordings of issuers it profiles
and of a symbol it does not.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
import respx

from investinglab.adapters.providers.sec import SecEdgarProvider
from investinglab.adapters.providers.yahoo import YahooFinanceProvider
from investinglab.domain import IssuerProfile
from investinglab.ports import (
    Dataset,
    IssuerProfileProvider,
    ProfileRequest,
    ProviderError,
    SymbolNotFoundError,
    UnsupportedRequestError,
)
from support.cassettes import load_cassette

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from datetime import datetime

SLUG = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True, slots=True)
class Case:
    """A provider of profiles over its recordings."""

    name: str
    profiles: tuple[str, ...]
    none: str
    """A recording of a symbol it does not profile (its first request is the one asked)."""
    none_symbol: str
    build: Callable[[Callable[[], datetime]], IssuerProfileProvider]


CASES = (
    Case(
        "yahoo",
        ("yahoo/san_mc_profile", "yahoo/spy_profile"),
        "yahoo/gspc_profile",
        "^GSPC",
        lambda clock: YahooFinanceProvider(clock=clock),
    ),
    Case(
        "sec",
        ("sec/nlsc_profile", "sec/mndy_profile", "sec/srad_profile"),
        "sec/not_found",  # off the list of tickers: nothing else is asked
        "NOPEX",
        lambda clock: SecEdgarProvider("SYNTHETIC tester tester@example.com", clock=clock),
    ),
)
RECORDINGS = [(case, name) for case in CASES for name in case.profiles]


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_providers_implement_the_port(case: Case) -> None:
    cassette = load_cassette(case.profiles[0])
    built = case.build(cassette.clock)

    assert isinstance(built, IssuerProfileProvider)
    assert built.name == case.name
    assert SLUG.fullmatch(built.name)
    assert Dataset.PROFILE in built.capabilities.datasets
    assert built.capabilities.can_serve_profile(cassette.profile_request.symbol, None)


@pytest.mark.parametrize(("case", "name"), RECORDINGS, ids=[name for _, name in RECORDINGS])
async def test_the_profile_is_of_the_issuer_asked_for(
    router: respx.MockRouter, case: Case, name: str
) -> None:
    cassette = load_cassette(name)
    request = cassette.profile_request
    cassette.play(router)
    built = case.build(cassette.clock)

    profile = await built.fetch_profile(request)
    await built.aclose()  # type: ignore[attr-defined]

    assert isinstance(profile, IssuerProfile)
    assert profile.symbol == request.symbol
    assert profile.name.strip()
    assert profile.source.provider == built.name
    assert profile.source.retrieved_at == cassette.recorded_at
    assert len(profile.filings) <= request.filings
    accepted = [filing.accepted for filing in profile.filings]
    assert accepted == sorted(accepted, reverse=True)
    assert all(moment <= cassette.recorded_at for moment in accepted)
    assert all(f.filed <= cassette.recorded_at.date() for f in profile.filings)
    assert all(former.until <= cassette.recorded_at.date() for former in profile.former_names)


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
async def test_a_symbol_without_a_profile_is_refused(router: respx.MockRouter, case: Case) -> None:
    cassette = load_cassette(case.none)
    cassette.play(router)
    built = case.build(cassette.clock)

    with pytest.raises((UnsupportedRequestError, SymbolNotFoundError)) as refused:
        await built.fetch_profile(ProfileRequest(case.none_symbol))
    await built.aclose()  # type: ignore[attr-defined]

    assert isinstance(refused.value, ProviderError)
