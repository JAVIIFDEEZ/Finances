"""Contract of the providers of financial statements (ADR-0082).

Whatever the source, its statements must be of the symbol and period asked for, in one
reporting currency, dated by period end and never public before the period ended nor after
the source was read. An issuer it has no statements for is an unsupported request, never an
empty set of statements. A new source is one more case in :data:`CASES`: its adapter and
recordings of an issuer with statements and of a symbol without them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd
import pytest
import respx

from investinglab.adapters.providers.yahoo import YahooFinanceProvider
from investinglab.domain import FinancialStatements, Publication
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
        lambda clock: YahooFinanceProvider(clock=clock),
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
