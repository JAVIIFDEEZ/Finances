"""Routing and remembering the trades of a window (ADR-0073), over SYNTHETIC tapes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from investinglab.domain import DomainError
from investinglab.ports import (
    Dataset,
    ProviderCapabilities,
    ProviderUnavailableError,
    TradesRequest,
)
from investinglab.services import (
    CachePolicy,
    DataUnavailableError,
    MarketDataService,
    ProviderRegistry,
)
from support.factories import make_tape
from support.fakes import FakeTradeTapeProvider

TAPE = make_tape(start="2026-03-02 09:00", minutes=20)
REQUEST = TradesRequest("TEST/USDT", TAPE.start.to_pydatetime(), TAPE.end.to_pydatetime())


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 3, 2, 10, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def _service(*providers: FakeTradeTapeProvider) -> tuple[MarketDataService, _Clock]:
    registry = ProviderRegistry()
    for provider in providers:
        registry.register(provider)
    clock = _Clock()
    return MarketDataService(registry, cache_policy=CachePolicy(), clock=clock), clock


def test_trades_go_to_the_venues_that_serve_them_or_to_the_one_named() -> None:
    registry = ProviderRegistry()
    for name in ("first", "second"):
        registry.register(FakeTradeTapeProvider(name))
    pairs_only = ProviderCapabilities(datasets=frozenset({Dataset.TRADES}), identifiers=r"\w+/\w+")
    registry.register(FakeTradeTapeProvider("pairs", capabilities=pairs_only))

    assert [p.name for p in registry.trades_candidates(REQUEST)] == ["first", "second", "pairs"]
    named = TradesRequest("TEST/USDT", REQUEST.start, REQUEST.end, venue="second")
    assert [p.name for p in registry.trades_candidates(named)] == ["second"]
    swap = TradesRequest("TEST/USDT:USDT", REQUEST.start, REQUEST.end)
    assert [p.name for p in registry.trades_candidates(swap)] == ["first", "second"]


async def test_trades_fall_back_to_the_next_venue() -> None:
    down = FakeTradeTapeProvider(
        "down", errors={"TEST/USDT": ProviderUnavailableError("down", "x")}
    )
    up = FakeTradeTapeProvider("up", {"TEST/USDT": TAPE})
    service, _ = _service(down, up)

    assert await service.get_trades(REQUEST) is TAPE
    assert (len(down.calls), len(up.calls)) == (1, 1)


@pytest.mark.parametrize(
    "answer",
    [
        make_tape(start="2026-03-02 09:00", minutes=20, symbol="OTHER/USDT"),
        make_tape(start="2026-03-02 09:01", minutes=19),
        make_tape(start="2026-03-02 09:00", minutes=21),
    ],
    ids=["another symbol", "another start", "past the end"],
)
async def test_a_tape_that_is_not_the_one_asked_is_refused(answer: object) -> None:
    liar = FakeTradeTapeProvider("liar", {"TEST/USDT": answer})  # type: ignore[dict-item]
    service, _ = _service(liar)

    with pytest.raises(DataUnavailableError, match="returned the trades of"):
        await service.get_trades(REQUEST)


async def test_a_tape_may_end_before_the_window_asked() -> None:
    shorter = TAPE.between(None, TAPE.end - pd.Timedelta(minutes=5))
    venue = FakeTradeTapeProvider("venue", {"TEST/USDT": shorter})
    service, _ = _service(venue)

    found = await service.get_trades(REQUEST)

    assert found.end < pd.Timestamp(REQUEST.end)


async def test_trades_are_remembered_for_their_time_to_live() -> None:
    venue = FakeTradeTapeProvider("venue", {"TEST/USDT": TAPE})
    service, clock = _service(venue)

    await service.get_trades(REQUEST)
    clock.now += CachePolicy().trades_ttl - timedelta(seconds=1)
    await service.get_trades(REQUEST)
    clock.now += timedelta(seconds=1)
    await service.get_trades(REQUEST)
    await service.get_trades(REQUEST, refresh=True)

    assert len(venue.calls) == 3


@pytest.mark.parametrize(
    ("symbol", "start", "end", "message"),
    [
        (" ", REQUEST.start, REQUEST.end, "needs a symbol"),
        ("TEST/USDT", REQUEST.end, REQUEST.start, "not before"),
        ("TEST/USDT", REQUEST.start.replace(tzinfo=None), REQUEST.end, "start of a trades"),
        ("TEST/USDT", REQUEST.start, REQUEST.end.replace(tzinfo=None), "end of a trades"),
    ],
)
def test_a_trades_request_is_a_window_of_one_instrument(
    symbol: str, start: datetime, end: datetime, message: str
) -> None:
    with pytest.raises(DomainError, match=message):
        TradesRequest(symbol, start, end)
