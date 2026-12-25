"""Contract of the providers of trades, one by one (ADR-0073).

Every venue prints its trades its own way; whatever it does, its adapter must answer the
symbol asked for, a tape that starts where the window starts, never ends after it nor after
the moment it was asked, and holds only trades inside it. A new venue is one more case in
:data:`CASES`: its adapter, a recording it answers and one of a symbol it does not list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd
import pytest
import respx

from investinglab.adapters.providers.binance import BinanceProvider
from investinglab.domain import TradeTape
from investinglab.ports import Dataset, SymbolNotFoundError, TradeTapeProvider
from support.cassettes import load_cassette

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable
    from datetime import datetime

SLUG = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True, slots=True)
class Case:
    """A provider of trades over its recordings."""

    name: str
    known: str
    """Cassette of a symbol it serves."""
    unknown: str
    """Cassette of a symbol it does not list."""
    build: Callable[[Callable[[], datetime]], TradeTapeProvider]


CASES = (
    Case(
        "binance",
        "binance/btc_usdt_trades",
        "binance/trades_not_found",
        lambda clock: BinanceProvider(clock=clock),
    ),
)


@pytest.fixture(params=CASES, ids=[case.name for case in CASES])
async def provider(
    request: pytest.FixtureRequest,
) -> AsyncIterator[tuple[Case, TradeTapeProvider, datetime]]:
    case: Case = request.param
    known = load_cassette(case.known)
    with respx.mock(assert_all_called=False) as router:
        known.play(router)
        load_cassette(case.unknown).play(router)
        built = case.build(known.clock)
        yield case, built, known.recorded_at
        await built.aclose()  # type: ignore[attr-defined]


async def test_providers_implement_the_port(
    provider: tuple[Case, TradeTapeProvider, datetime],
) -> None:
    case, built, _ = provider

    assert isinstance(built, TradeTapeProvider)
    assert built.name == case.name
    assert SLUG.fullmatch(built.name)
    assert Dataset.TRADES in built.capabilities.datasets
    assert built.capabilities.can_serve_trades(load_cassette(case.known).trades_request)


async def test_the_tape_is_the_window_asked_and_nothing_else(
    provider: tuple[Case, TradeTapeProvider, datetime],
) -> None:
    case, built, recorded_at = provider
    request = load_cassette(case.known).trades_request

    tape = await built.fetch_trades(request)

    assert isinstance(tape, TradeTape)
    assert tape.symbol == request.symbol
    assert tape.source.provider == built.name
    assert tape.start == pd.Timestamp(request.start)
    assert tape.end <= pd.Timestamp(request.end)
    assert tape.end <= pd.Timestamp(recorded_at)  # never past the moment it was asked
    assert len(tape) > 0
    times = tape.trades.index
    assert times.min() >= tape.start
    assert times.max() < tape.end
    assert times.is_monotonic_increasing
    assert (tape.trades["price"] > 0).all()
    assert (tape.trades["quantity"] > 0).all()


async def test_a_symbol_the_venue_does_not_list_is_not_found(
    provider: tuple[Case, TradeTapeProvider, datetime],
) -> None:
    case, built, _ = provider

    with pytest.raises(SymbolNotFoundError):
        await built.fetch_trades(load_cassette(case.unknown).trades_request)
