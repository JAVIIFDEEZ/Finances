"""Contract of the providers of financial statements (ADR-0082).

Whatever the source, its statements must be of the symbol and period asked for, in one
reporting currency, dated by period end and never public before the period ended nor after
the source was read. An issuer it has no statements for is an unsupported request, never an
empty set of statements. Its splits (ADR-0083) are of the symbol asked for, by increasing
ex-day, each a positive ratio, none after the source was read; a source that does not publish
splits (EDGAR) says so with an unsupported request, so the next one is asked. A new source is
one more case in :data:`CASES`: its adapter and recordings of an issuer with statements, of a
symbol without them and of an instrument's splits, if it gives them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd
import pytest
import respx

from investinglab.adapters.providers.sec import SecEdgarProvider
from investinglab.adapters.providers.yahoo import YahooFinanceProvider
from investinglab.domain import FinancialStatements, Publication, ShareSplits
from investinglab.ports import Dataset, FundamentalsProvider, UnsupportedRequestError
from support.cassettes import load_cassette

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from datetime import datetime

SLUG = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True, slots=True)
class Case:
    """A provider of statements over its recordings."""

    name: str
    statements: tuple[str, ...]
    none: str
    splits: tuple[str, ...]
    build: Callable[[Callable[[], datetime]], FundamentalsProvider]


CASES = (
    Case(
        "yahoo",
        (
            "yahoo/san_mc_statements_annual",
            "yahoo/itx_mc_statements_annual",
            "yahoo/aapl_statements_quarterly",
        ),
        "yahoo/btc_usd_statements",
        ("yahoo/aapl_splits", "yahoo/san_mc_splits"),
        lambda clock: YahooFinanceProvider(clock=clock),
    ),
    Case(
        "sec",
        (
            "sec/nlsc_statements_quarterly",
            "sec/mndy_statements_annual",
            "sec/srad_statements_annual",
        ),
        "sec/nu_statements_quarterly",
        (),
        lambda clock: SecEdgarProvider("SYNTHETIC tester tester@example.com", clock=clock),
    ),
)
RECORDINGS = [(case, name) for case in CASES for name in case.statements]


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_providers_implement_the_port(case: Case) -> None:
    cassette = load_cassette(case.statements[0])
    built = case.build(cassette.clock)

    assert isinstance(built, FundamentalsProvider)
    assert built.name == case.name
    assert SLUG.fullmatch(built.name)
    assert Dataset.FUNDAMENTALS in built.capabilities.datasets
    assert built.capabilities.can_serve_fundamentals(cassette.statements_request.symbol, None)


@pytest.mark.parametrize(("case", "name"), RECORDINGS, ids=[name for _, name in RECORDINGS])
async def test_the_statements_are_of_the_issuer_and_period_asked_for(
    router: respx.MockRouter, case: Case, name: str
) -> None:
    cassette = load_cassette(name)
    request = cassette.statements_request
    cassette.play(router)
    built = case.build(cassette.clock)

    statements = await built.fetch_statements(request)
    await built.aclose()  # type: ignore[attr-defined]

    assert isinstance(statements, FinancialStatements)
    assert (statements.symbol, statements.period) == (request.symbol, request.period)
    assert statements.source.provider == built.name
    assert len(statements) > 0
    assert statements.ends.is_monotonic_increasing
    read = pd.Timestamp(cassette.recorded_at.date())
    assert (statements.ends <= read).all()
    published = statements.published
    assert (published >= statements.ends).all()  # never public before it ended
    assert (published <= read).all()  # and public by the day it was read, at the latest
    assert set(statements.publication) <= {p.value for p in Publication}


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
async def test_a_symbol_without_statements_is_an_unsupported_request(
    router: respx.MockRouter, case: Case
) -> None:
    cassette = load_cassette(case.none)
    cassette.play(router)
    built = case.build(cassette.clock)

    with pytest.raises(UnsupportedRequestError):
        await built.fetch_statements(cassette.statements_request)
    await built.aclose()  # type: ignore[attr-defined]


SPLITS = [(case, name) for case in CASES for name in case.splits]


@pytest.mark.parametrize(("case", "name"), SPLITS, ids=[name for _, name in SPLITS])
async def test_the_splits_are_of_the_instrument_asked_for(
    router: respx.MockRouter, case: Case, name: str
) -> None:
    cassette = load_cassette(name)
    cassette.play(router)
    built = case.build(cassette.clock)

    splits = await built.fetch_splits(cassette.splits_symbol)
    await built.aclose()  # type: ignore[attr-defined]

    assert isinstance(splits, ShareSplits)
    assert splits.symbol == cassette.splits_symbol
    assert splits.source.provider == built.name
    ratios = splits.ratios
    assert len(ratios) > 0
    assert ratios.index.is_monotonic_increasing
    assert not ratios.index.has_duplicates
    assert (ratios > 0).all()
    read = pd.Timestamp(cassette.recorded_at).tz_convert("UTC").tz_localize(None)
    assert (ratios.index <= read).all()


WITHOUT_SPLITS = [case for case in CASES if not case.splits]


@pytest.mark.parametrize("case", WITHOUT_SPLITS, ids=[case.name for case in WITHOUT_SPLITS])
async def test_a_source_without_splits_says_so(case: Case) -> None:
    built = case.build(load_cassette(case.statements[0]).clock)

    with pytest.raises(UnsupportedRequestError):
        await built.fetch_splits("AAPL")
    await built.aclose()  # type: ignore[attr-defined]
