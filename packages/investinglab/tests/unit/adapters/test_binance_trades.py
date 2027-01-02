"""Binance's tape, replayed from real recorded responses (``support.cassettes``).

The robustness tests alter a *copy* of a recorded payload (a malformed trade, an empty
hour...) or answer an error document, to prove each rule; the altered values are never used
as market data.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx
import pandas as pd
import pytest
import respx

from investinglab.adapters.providers.binance import BinanceProvider
from investinglab.adapters.providers.binance import trades as binance_trades
from investinglab.domain import Frequency, TradeTape
from investinglab.ports import (
    Dataset,
    ProviderDataError,
    SymbolNotFoundError,
    TradesRequest,
    TradeTapeProvider,
    UnsupportedRequestError,
)
from support.cassettes import Cassette, load_cassette

if TYPE_CHECKING:
    from collections.abc import Iterator

AGG_TRADES = "https://data-api.binance.vision/api/v3/aggTrades"


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock


def _provider(cassette: Cassette, clock: datetime | None = None) -> BinanceProvider:
    moment = clock or cassette.recorded_at
    return BinanceProvider(clock=lambda: moment, page_size=cassette.page_size or 1000)


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


# ── A busy minute and a quiet hour ───────────────────────────────────


async def test_every_trade_of_the_minute_with_its_side_and_fills(router: respx.MockRouter) -> None:
    cassette = load_cassette("binance/btc_usdt_trades")
    routes = cassette.play(router)
    request = cassette.trades_request

    async with _provider(cassette) as provider:
        tape = await provider.fetch_trades(request)

    assert isinstance(tape, TradeTape)
    assert all(route.call_count == 1 for route in routes)  # by time, then by id
    rows = cassette.payload(0) + cassette.payload(1)
    inside = [row for row in rows if row["T"] < _ms(request.end)]
    assert len(tape) == len(inside) == 1587
    assert (tape.symbol, tape.currency) == ("BTC/USDT", "USDT")
    assert (tape.start, tape.end) == (pd.Timestamp(request.start), pd.Timestamp(request.end))
    assert tape.source.provider == "binance"
    assert tape.source.dataset == "api/v3/aggTrades"
    first, trades = inside[0], tape.trades
    assert trades.index[0] == pd.Timestamp(first["T"], unit="ms", tz="UTC")
    assert trades["id"].iloc[0] == first["a"]
    assert trades["price"].iloc[0] == float(first["p"])
    assert trades["quantity"].iloc[0] == float(first["q"])
    assert bool(trades["buy"].iloc[0]) is (not first["m"])  # the buyer was the maker: a sale
    assert trades["fills"].iloc[0] == first["l"] - first["f"] + 1
    assert trades["id"].is_monotonic_increasing
    assert trades.index.max() < tape.end


async def test_the_minute_builds_its_bar_and_finds_its_large_takers(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("binance/btc_usdt_trades")
    cassette.play(router)

    async with _provider(cassette) as provider:
        tape = await provider.fetch_trades(cassette.trades_request)

    flow = tape.trades
    large = tape.large_trades(100_000)
    assert large.count >= 1
    assert large.notional <= large.total_notional
    assert tape.large_trades(100_000, consolidate=False).count <= large.count
    assert len(tape.prints()) < len(tape)
    vwap = tape.vwap(Frequency.MINUTE_1)
    assert flow["price"].min() <= vwap["vwap"].iloc[-1] <= flow["price"].max()


async def test_a_pair_quoted_in_bitcoin_on_a_single_page(router: respx.MockRouter) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    cassette.play(router)

    async with _provider(cassette) as provider:
        tape = await provider.fetch_trades(cassette.trades_request)

    assert (tape.symbol, tape.currency, len(tape)) == ("ETH/BTC", "BTC", len(cassette.payload()))
    assert len(tape.bars(Frequency.MINUTE_15)) == 4


# ── What Binance keeps, and what it does not list ────────────────────


async def test_a_window_older_than_what_binance_keeps_is_refused(router: respx.MockRouter) -> None:
    cassette = load_cassette("binance/trades_before_kept")
    cassette.play(router)

    async with _provider(cassette) as provider:
        with pytest.raises(UnsupportedRequestError, match="keeps trades from 2024-12-11"):
            await provider.fetch_trades(cassette.trades_request)


async def test_an_unknown_pair_is_not_found(router: respx.MockRouter) -> None:
    cassette = load_cassette("binance/trades_not_found")
    cassette.play(router)

    async with _provider(cassette) as provider:
        with pytest.raises(SymbolNotFoundError, match="Invalid symbol"):
            await provider.fetch_trades(cassette.trades_request)


async def test_a_quiet_hour_is_searched_past_until_the_first_trade(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    recorded = cassette.payload()
    start = datetime(2026, 12, 10, 13, 0, tzinfo=UTC)
    request = TradesRequest("ETH/BTC", start, datetime(2026, 12, 10, 15, 0, tzinfo=UTC))
    oldest = [dict(recorded[0], T=_ms(start - timedelta(days=300)))]
    quiet = router.get(AGG_TRADES, params__contains={"startTime": str(_ms(start))}).mock(
        return_value=httpx.Response(200, json=[])
    )
    kept = router.get(AGG_TRADES, params__contains={"fromId": "0"}).mock(
        return_value=httpx.Response(200, json=oldest)
    )
    busy = router.get(
        AGG_TRADES, params__contains={"startTime": str(_ms(start + timedelta(hours=1)))}
    ).mock(return_value=httpx.Response(200, json=recorded))

    async with _provider(cassette) as provider:
        tape = await provider.fetch_trades(request)

    assert (quiet.call_count, kept.call_count, busy.call_count) == (1, 1, 1)
    assert len(tape) == len(recorded)
    assert tape.start == pd.Timestamp(start)


async def test_a_window_without_a_single_trade_is_an_empty_tape(router: respx.MockRouter) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    request = cassette.trades_request
    oldest = [dict(cassette.payload()[0], T=_ms(request.start - timedelta(days=300)))]
    router.get(AGG_TRADES, params__contains={"fromId": "0"}).mock(
        return_value=httpx.Response(200, json=oldest)
    )
    empty = router.get(AGG_TRADES).mock(return_value=httpx.Response(200, json=[]))

    async with _provider(cassette) as provider:
        tape = await provider.fetch_trades(request)

    assert len(tape) == 0
    assert empty.call_count == 1  # one hour asked, and nothing printed in it


# ── Bounds ───────────────────────────────────────────────────────────


async def test_the_tape_ends_before_the_moment_it_was_asked(router: respx.MockRouter) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    request = cassette.trades_request
    asked = request.start + timedelta(minutes=30)
    route = router.get(AGG_TRADES).mock(return_value=httpx.Response(200, json=[]))
    router.get(AGG_TRADES, params__contains={"fromId": "0"}).mock(
        return_value=httpx.Response(200, json=[])
    )

    async with _provider(cassette, clock=asked) as provider:
        tape = await provider.fetch_trades(request)

    assert tape.end == pd.Timestamp(asked - binance_trades.SETTLE)
    assert route.calls[0].request.url.params["endTime"] == str(_ms(tape.end.to_pydatetime()) - 1)


async def test_a_window_that_has_not_happened_is_refused_without_a_request(
    router: respx.MockRouter,
) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    route = router.get(AGG_TRADES)

    async with _provider(cassette, clock=cassette.trades_request.start) as provider:
        with pytest.raises(UnsupportedRequestError, match="has not happened yet"):
            await provider.fetch_trades(cassette.trades_request)
    assert route.call_count == 0


async def test_a_window_needing_too_many_calls_is_refused(
    router: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    cassette = load_cassette("binance/btc_usdt_trades")
    cassette.play(router)
    monkeypatch.setattr(binance_trades, "MAX_PAGES", 1)

    async with _provider(cassette) as provider:
        with pytest.raises(UnsupportedRequestError, match="more than 1 calls"):
            await provider.fetch_trades(cassette.trades_request)


@pytest.mark.parametrize(
    ("symbol", "venue", "message"),
    [
        ("BTCUSDT", None, "BASE/QUOTE"),
        ("BTC/USDT", "kraken", "not kraken's"),
    ],
)
async def test_what_binance_cannot_answer_is_refused_without_a_request(
    router: respx.MockRouter, symbol: str, venue: str | None, message: str
) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    request = cassette.trades_request
    route = router.get(AGG_TRADES)

    async with _provider(cassette) as provider:
        with pytest.raises(UnsupportedRequestError, match=message):
            await provider.fetch_trades(
                TradesRequest(symbol, request.start, request.end, venue=venue)
            )
    assert route.call_count == 0


# ── Malformed payloads ───────────────────────────────────────────────


def _altered(cassette: Cassette, change: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = cassette.payload()
    change(rows)
    return rows


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"trades": []}, "expected a list of trades"),
        ([{"a": 1}], "unexpected trade"),
        ([{"a": 1, "p": "x", "q": "1", "f": 1, "l": 1, "T": 1, "m": True}], "unexpected trade"),
        ([{"a": 1, "p": "1", "q": "1", "f": 1, "l": 1, "T": 1, "m": "yes"}], "unexpected trade"),
    ],
)
async def test_malformed_trades_are_a_data_error(
    router: respx.MockRouter, payload: Any, message: str
) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    cassette.play(router, payload=payload)

    async with _provider(cassette) as provider:
        with pytest.raises(ProviderDataError, match=message):
            await provider.fetch_trades(cassette.trades_request)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda rows: rows[3].update(p="0"), "'price' has 1"),
        (lambda rows: rows[3].update(l=rows[3]["f"] - 1), "at least one fill"),
        (lambda rows: rows[3].update(T=rows[2]["T"] - 60_000), "time order"),
    ],
)
async def test_trades_that_break_the_tape_rules_are_a_data_error(
    router: respx.MockRouter, change: Any, message: str
) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    cassette.play(router, payload=_altered(cassette, change))

    async with _provider(cassette) as provider:
        with pytest.raises(ProviderDataError, match=message):
            await provider.fetch_trades(cassette.trades_request)


async def test_a_repeated_trade_is_kept_once(router: respx.MockRouter) -> None:
    cassette = load_cassette("binance/eth_btc_trades")
    rows = cassette.payload()
    cassette.play(router, payload=[rows[0], *rows])

    async with _provider(cassette) as provider:
        tape = await provider.fetch_trades(cassette.trades_request)

    assert len(tape) == len(rows)


# ── Capabilities ─────────────────────────────────────────────────────


def test_binance_serves_the_trades_of_its_pairs() -> None:
    provider = BinanceProvider()
    start = datetime(2026, 12, 10, tzinfo=UTC)
    pair = TradesRequest("BTC/USDT", start, start + timedelta(minutes=1))
    swap = TradesRequest("BTC/USDT:USDT", start, start + timedelta(minutes=1))

    assert isinstance(provider, TradeTapeProvider)
    assert Dataset.TRADES in provider.capabilities.datasets
    assert provider.capabilities.can_serve_trades(pair)
    assert not provider.capabilities.can_serve_trades(swap)
