"""Record real provider responses as test cassettes (``just record-fixtures``).

Each cassette stores the exact requests an adapter sends for one request of the platform
(a :class:`~investinglab.ports.BarsRequest`, an
:class:`~investinglab.ports.EconomicRequest`, a :class:`~investinglab.ports.RatesRequest`,
a :class:`~investinglab.ports.StatementsRequest`...)
and the responses the provider gave, so the tests replay *real* payloads with ``respx`` and
never touch the network. A cassette may record with smaller pages than the provider's
default, to exercise its pagination on a short excerpt; it says so (``page_size``).

The ranges are short excerpts, just long enough to exercise every parsing rule (session
dates, minor currency units, splits, unfinished bars...): they are test fixtures, not a
dataset. Re-record when a provider changes its format and review the diff before
committing. Cassettes whose range is relative to the recording day (the intraday ones, the
unfinished crypto session) are only valid with the clock frozen at ``recorded_at``, which
the test helpers do.

Usage::

    uv run python scripts/record_fixtures.py            # every cassette
    uv run python scripts/record_fixtures.py yahoo/btc  # only names containing the text
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from investinglab.adapters.http import HttpClient, RetryPolicy
from investinglab.adapters.providers import (
    alternative_me,
    binance,
    coinbase,
    coingecko,
    deribit,
    ecb,
    kraken,
    okx,
    sec,
    yahoo,
)
from investinglab.adapters.providers.binance import dumps as binance_dumps
from investinglab.config import LogLevel, Settings, configure_logging
from investinglab.domain.fundamentals import StatementPeriod
from investinglab.domain.instruments import AssetClass
from investinglab.domain.money import USD, Currency
from investinglab.domain.rate_series import RateKind
from investinglab.domain.time import Frequency
from investinglab.ports import (
    BarsRequest,
    BookDepthRequest,
    EconomicRequest,
    MarketCapRequest,
    MarketSnapshotRequest,
    PositioningRequest,
    ProfileRequest,
    ProviderError,
    RatesRequest,
    StatementsRequest,
    TradesRequest,
)

if TYPE_CHECKING:
    from collections.abc import Callable

type Request = (
    BarsRequest
    | EconomicRequest
    | RatesRequest
    | PositioningRequest
    | BookDepthRequest
    | MarketSnapshotRequest
    | MarketCapRequest
    | TradesRequest
    | StatementsRequest
    | SplitsRequest
    | ProfileRequest
)
type Provider = (
    yahoo.YahooFinanceProvider
    | sec.SecEdgarProvider
    | ecb.EcbProvider
    | binance.BinanceProvider
    | okx.OkxProvider
    | alternative_me.AlternativeMeProvider
    | coingecko.CoinGeckoProvider
    | kraken.KrakenProvider
    | coinbase.CoinbaseProvider
    | deribit.DeribitProvider
)

CASSETTES = Path(__file__).resolve().parents[1] / "packages/investinglab/tests/fixtures/cassettes"


def _binary(content_type: str) -> bool:
    """Bodies kept as base64: files (ZIP archives, checksums) rather than documents."""
    kind = content_type.split(";", maxsplit=1)[0].strip().lower()
    return kind in {"application/zip", "application/octet-stream", "binary/octet-stream"}


def _transient(status: int) -> bool:
    """Statuses the HTTP client retries: the cassette keeps the final answer only."""
    return status in {408, 429} or status >= 500  # noqa: PLR2004


class RecordingTransport(httpx.AsyncBaseTransport):
    """Transport that forwards every request and keeps a copy of the final exchanges.

    It forwards through a plain ``httpx.AsyncClient``, which honours the environment's proxy
    and certificate settings (a bare transport would ignore them).
    """

    def __init__(self) -> None:
        self._inner = httpx.AsyncClient(follow_redirects=False)
        self.exchanges: list[dict[str, Any]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Send ``request`` for real and keep a copy of the exchange."""
        response = await self._inner.send(request)
        body = response.content
        if not _transient(response.status_code):  # the client retries those
            content_type = response.headers.get("content-type", "")
            exchange: dict[str, Any] = {
                "method": request.method,
                "url": str(request.url.copy_with(query=None)),
                "params": dict(request.url.params),
                "status": response.status_code,
                "content_type": content_type.split(";")[0],
            }
            if "json" in content_type:
                exchange["json"] = json.loads(body)
            elif _binary(content_type):
                exchange["base64"] = base64.b64encode(body).decode("ascii")
            else:
                exchange["text"] = body.decode(response.encoding or "utf-8")
            self.exchanges.append(exchange)
        # The body is already decompressed: drop the headers that describe the wire format.
        headers = {
            name: value
            for name, value in response.headers.items()
            if name.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
        }
        return httpx.Response(response.status_code, headers=headers, content=body, request=request)

    async def aclose(self) -> None:
        """Close the forwarding client."""
        await self._inner.aclose()


@dataclass(frozen=True)
class SplitsRequest:
    """The share splits of an instrument (the port asks for them by symbol alone)."""

    symbol: str


@dataclass(frozen=True)
class Recording:
    """One cassette: a name (``<provider>/<case>``), the request it answers and why it exists.

    ``page_size`` records with pages smaller than the provider's default (pagination tests);
    for Deribit, which pages by time, it is the hours asked for per call.
    """

    name: str
    request: Request
    purpose: str
    page_size: int | None = None

    @property
    def provider(self) -> str:
        """Provider slug, the first part of the name."""
        return self.name.split("/", 1)[0]


def _recordings(today: date) -> list[Recording]:
    return [
        Recording(
            "yahoo/san_mc_1d",
            BarsRequest("SAN.MC", start=date(2024, 5, 2), end=date(2024, 5, 31)),
            "Madrid equity in EUR: session dates, split-adjusted OHLC and adjusted close.",
        ),
        Recording(
            "yahoo/vod_l_1d",
            BarsRequest("VOD.L", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "London equity quoted in pence (GBp): prices scaled to GBP.",
        ),
        Recording(
            "yahoo/eurusd_1d",
            BarsRequest("EURUSD=X", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Currency pair: London-midnight bars, volume reported as 0.",
        ),
        Recording(
            "yahoo/bhp_ax_1d",
            BarsRequest("BHP.AX", start=date(2026, 10, 1), end=date(2026, 10, 9)),
            "Sydney equity: sessions open on the previous UTC day.",
        ),
        Recording(
            "yahoo/nvda_1d_split",
            BarsRequest("NVDA", start=date(2024, 6, 3), end=date(2024, 6, 14)),
            "Nasdaq equity across its 10:1 split of 2024-06-10.",
        ),
        Recording(
            "yahoo/gspc_1d",
            BarsRequest("^GSPC", start=date(2026, 1, 1), end=date(2026, 4, 30)),
            "Index with a caret symbol; aggregated to monthly bars in the tests.",
        ),
        Recording(
            "yahoo/btc_usd_1d_live",
            BarsRequest("BTC-USD", start=today - timedelta(days=6)),
            "24/7 crypto-asset: today's session is still open at recording time.",
        ),
        Recording(
            "yahoo/san_mc_1h_live",
            BarsRequest("SAN.MC", frequency=Frequency.HOUR_1, start=today - timedelta(days=3)),
            "Hourly bars, with the off-grid snapshot bar Yahoo appends.",
        ),
        Recording(
            "yahoo/san_mc_statements_annual",
            StatementsRequest("SAN.MC"),
            "A bank's annual statements in EUR: no gross profit nor current assets.",
        ),
        Recording(
            "yahoo/itx_mc_statements_annual",
            StatementsRequest("ITX.MC"),
            "Annual statements of a fiscal year that ends in January.",
        ),
        Recording(
            "yahoo/aapl_statements_quarterly",
            StatementsRequest("AAPL", StatementPeriod.QUARTERLY),
            "Quarterly statements in USD, quarters ending on the last Saturday.",
        ),
        Recording(
            "yahoo/aapl_splits",
            SplitsRequest("AAPL"),
            "Splits of a US equity: 2:1 (1987, 2000, 2005), 7:1 (2014) and 4:1 (2020).",
        ),
        Recording(
            "yahoo/san_mc_splits",
            SplitsRequest("SAN.MC"),
            "Splits of a Madrid equity, by their ex-day in Madrid.",
        ),
        Recording(
            "yahoo/btc_usd_statements",
            StatementsRequest("BTC-USD"),
            "A crypto-asset has no issuer: Yahoo answers without statements.",
        ),
        Recording(
            "yahoo/san_mc_profile",
            ProfileRequest("SAN.MC"),
            "A Madrid share found by Yahoo's search: name, exchange, sector and industry.",
        ),
        Recording(
            "yahoo/spy_profile",
            ProfileRequest("SPY"),
            "An ETF: its issuer's name and exchange, without a sector.",
        ),
        Recording(
            "yahoo/gspc_profile",
            ProfileRequest("^GSPC"),
            "An index has no issuer: refused.",
        ),
        Recording(
            "yahoo/profile_not_found",
            ProfileRequest("NOPE.XX"),
            "A search that finds nothing.",
        ),
        Recording(
            "yahoo/not_found",
            BarsRequest("NOPE.XX", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Unknown symbol (HTTP 404 with an error document).",
        ),
        Recording(
            "sec/nlsc_statements_quarterly",
            StatementsRequest("NLSC", StatementPeriod.QUARTERLY),
            "A small US filer: quarters from its 10-Q and 10-K, cash flows from year-to-date sums.",
        ),
        Recording(
            "sec/mndy_statements_annual",
            StatementsRequest("MNDY"),
            "A foreign issuer that files its 20-F in US GAAP: annual only.",
        ),
        Recording(
            "sec/srad_statements_annual",
            StatementsRequest("SRAD"),
            "A foreign issuer's IFRS 20-F, in EUR, with no share count on its cover.",
        ),
        Recording(
            "sec/nu_statements_quarterly",
            StatementsRequest("NU", StatementPeriod.QUARTERLY),
            "A foreign issuer files no 10-Q: EDGAR has no quarters of it.",
        ),
        Recording(
            "sec/nlsc_profile",
            ProfileRequest("NLSC"),
            "A small US filer based in Taiwan, with former names and late-filing notices.",
        ),
        Recording(
            "sec/mndy_profile",
            ProfileRequest("MNDY"),
            "A foreign issuer: current reports on 6-K and no employer number.",
        ),
        Recording(
            "sec/srad_profile",
            ProfileRequest("SRAD"),
            "A Swiss issuer with two former names, by its country's EDGAR code.",
        ),
        Recording(
            "sec/not_found",
            StatementsRequest("NOPEX"),
            "A ticker that is not on the SEC's list: no request for facts.",
        ),
        Recording(
            "ecb/eurusd_1d",
            BarsRequest("EURUSD=X", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Euro reference rate of the US dollar (also read inverted as USDEUR=X).",
        ),
        Recording(
            "ecb/gbpusd_1d",
            BarsRequest("GBPUSD=X", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Pair without the euro: ratio of two reference rates of the same day.",
        ),
        Recording(
            "ecb/eurusd_1d_millennium",
            BarsRequest("EURUSD=X", start=date(1999, 12, 27), end=date(2000, 1, 7)),
            "A TARGET holiday published as an empty value (31 December 1999).",
        ),
        Recording(
            "ecb/eurusd_weekend",
            BarsRequest("EURUSD=X", start=date(2026, 10, 3), end=date(2026, 10, 4)),
            "A range without fixings: the portal answers an empty body.",
        ),
        Recording(
            "ecb/estr_easter",
            EconomicRequest(ecb.ESTR, start=date(2026, 3, 30), end=date(2026, 4, 10)),
            "€STR around Easter 2026: published on the next TARGET business day.",
        ),
        Recording(
            "ecb/deposit_facility_cut",
            EconomicRequest(ecb.DEPOSIT_FACILITY, start=date(2025, 6, 6), end=date(2025, 6, 14)),
            "Deposit facility rate across the cut of 2025-06-11 (2.25 % to 2.00 %).",
        ),
        Recording(
            "binance/btc_usdt_1d",
            BarsRequest("BTC/USDT", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Spot pair quoted in USDT: UTC dates, OHLCV and the flow of each bar.",
        ),
        Recording(
            "binance/btc_usdt_1d_2025",
            BarsRequest("BTC/USDT", start=date(2025, 1, 1), end=date(2026, 1, 31)),
            "Thirteen months of daily bars: the input of the indicator parity tests.",
        ),
        Recording(
            "binance/btc_usdt_1h_2026_10",
            BarsRequest(
                "BTC/USDT",
                frequency=Frequency.HOUR_1,
                start=date(2026, 10, 1),
                end=date(2026, 10, 14),
            ),
            "Two weeks of hourly bars: the input of the session pattern (ORB) parity tests.",
        ),
        Recording(
            "binance/btc_usdt_1d_paged",
            BarsRequest("BTC/USDT", start=date(2026, 10, 1), end=date(2026, 10, 10)),
            "Pagination: ten daily bars asked for in pages of four.",
            page_size=4,
        ),
        Recording(
            "binance/eth_btc_1h_live",
            BarsRequest("ETH/BTC", frequency=Frequency.HOUR_1, start=today - timedelta(days=1)),
            "Hourly bars of a pair quoted in bitcoin: the bar in progress is left out.",
        ),
        Recording(
            "binance/not_found",
            BarsRequest("NOPE/USDT", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Unknown pair: HTTP 400 with Binance's error code -1121.",
        ),
        Recording(
            "binance/btc_usdt_trades",
            TradesRequest(
                "BTC/USDT",
                datetime(2026, 12, 10, 14, 2, tzinfo=UTC),
                datetime(2026, 12, 10, 14, 3, tzinfo=UTC),
            ),
            "A busy minute of aggregate trades: the first page by time, the next by id, "
            "with takers sweeping several levels worth more than 100,000 USDT.",
        ),
        Recording(
            "binance/eth_btc_trades",
            TradesRequest(
                "ETH/BTC",
                datetime(2026, 12, 10, 14, 0, tzinfo=UTC),
                datetime(2026, 12, 10, 15, 0, tzinfo=UTC),
            ),
            "An hour of a pair quoted in bitcoin, on a single page.",
        ),
        Recording(
            "binance/trades_before_kept",
            TradesRequest(
                "BTC/USDT",
                datetime(2024, 1, 1, tzinfo=UTC),
                datetime(2024, 1, 1, 0, 5, tzinfo=UTC),
            ),
            "A window older than what the API keeps: an empty answer, then the oldest trade.",
        ),
        Recording(
            "binance/trades_not_found",
            TradesRequest(
                "NOPE/USDT",
                datetime(2026, 12, 10, 14, 0, tzinfo=UTC),
                datetime(2026, 12, 10, 14, 1, tzinfo=UTC),
            ),
            "Unknown pair: HTTP 400 with Binance's error code -1121.",
        ),
        Recording(
            "binance/btc_usdt_swap_funding",
            RatesRequest(
                "BTC/USDT:USDT", RateKind.FUNDING, start=date(2026, 9, 1), end=date(2026, 10, 10)
            ),
            "Linear swap from the monthly dumps: the listing from the month before the range, "
            "then each file with its SHA-256 checksum.",
        ),
        Recording(
            "binance/btc_usd_inverse_funding",
            RatesRequest(
                "BTC/USD:BTC", RateKind.FUNDING, start=date(2026, 6, 1), end=date(2026, 6, 10)
            ),
            "Inverse swap settled in bitcoin (COIN-M BTCUSD_PERP), from its monthly dumps.",
        ),
        Recording(
            "binance/funding_not_published",
            RatesRequest(
                "BTC/USDT:USDT", RateKind.FUNDING, start=date(2026, 11, 1), end=date(2026, 11, 10)
            ),
            "The month in progress: its file is not published until the month ends.",
        ),
        Recording(
            "binance/inverse_funding_stopped",
            RatesRequest(
                "BTC/USD:BTC", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 10)
            ),
            "A market whose dumps stopped: nothing after the start, so the last month is told.",
        ),
        Recording(
            "binance/funding_not_found",
            RatesRequest(
                "NOPE/USDT:USDT", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 2)
            ),
            "A swap Binance does not list: its folder of dumps is empty.",
        ),
        Recording(
            "binance/btc_usdt_positioning",
            PositioningRequest("BTC/USDT:USDT", start=date(2026, 11, 14), end=date(2026, 11, 15)),
            "Linear swap: two daily metrics files of 5-minute snapshots, read hourly.",
        ),
        Recording(
            "binance/btc_usd_inverse_positioning",
            PositioningRequest("BTC/USD:BTC", start=date(2026, 11, 15), end=date(2026, 11, 15)),
            "Inverse swap: open interest in contracts and in bitcoins, no taker ratio.",
        ),
        Recording(
            "binance/positioning_not_published_live",
            PositioningRequest("BTC/USDT:USDT", start=today),
            "Today: its metrics are published tomorrow morning.",
        ),
        Recording(
            "binance/positioning_not_found",
            PositioningRequest("NOPE/USDT:USDT", start=date(2026, 11, 14), end=date(2026, 11, 14)),
            "A swap Binance does not list: its folder of metrics is empty.",
        ),
        Recording(
            "binance/btc_usdt_book_depth",
            BookDepthRequest("BTC/USDT:USDT", start=date(2026, 11, 20), end=date(2026, 11, 20)),
            "Linear swap: one daily bookDepth file, a snapshot every 30 seconds, read hourly.",
        ),
        Recording(
            "binance/btc_usd_inverse_book_depth",
            BookDepthRequest("BTC/USD:BTC", start=date(2026, 11, 20), end=date(2026, 11, 20)),
            "Inverse swap: depth in contracts and in bitcoins, without the ±0.2 % band.",
        ),
        Recording(
            "binance/book_depth_not_published_live",
            BookDepthRequest("BTC/USDT:USDT", start=today),
            "Today: its book depth is published tomorrow morning.",
        ),
        Recording(
            "binance/book_depth_not_found",
            BookDepthRequest("NOPE/USDT:USDT", start=date(2026, 11, 20), end=date(2026, 11, 20)),
            "A swap Binance does not list: its folder of book depth is empty.",
        ),
        Recording(
            "okx/btc_usdt_positioning",
            PositioningRequest("BTC/USDT:USDT", start=date(2026, 11, 15), end=date(2026, 11, 16)),
            "Hourly open interest and long/short ratios, one call per statistic.",
        ),
        Recording(
            "okx/btc_usdt_positioning_1d",
            PositioningRequest(
                "BTC/USDT:USDT",
                start=date(2026, 11, 1),
                end=date(2026, 11, 10),
                frequency=Frequency.DAY_1,
            ),
            "Daily rows, stamped at the start of OKX's day (16:00 UTC).",
        ),
        Recording(
            "okx/positioning_not_found",
            PositioningRequest("NOPE/USDT:USDT", start=date(2026, 11, 15), end=date(2026, 11, 16)),
            "Unknown swap: HTTP 200 with OKX's error code 51001.",
        ),
        Recording(
            "okx/btc_usdt_swap_funding",
            RatesRequest(
                "BTC/USDT:USDT", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 10)
            ),
            "Linear perpetual swap: funding settled every 8 hours, sign as OKX reports it.",
        ),
        Recording(
            "okx/btc_usdt_swap_paged",
            RatesRequest(
                "BTC/USDT:USDT", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 5)
            ),
            "Pagination: fifteen payments asked for in pages of six, newest first.",
            page_size=6,
        ),
        Recording(
            "deribit/btc_usd_funding",
            RatesRequest(
                "BTC/USD:BTC", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 10)
            ),
            "Inverse perpetual: the funding each hour accrued, zeros included, in one call.",
        ),
        Recording(
            "deribit/btc_usdc_funding_windows",
            RatesRequest(
                "BTC/USDC:USDC", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 3)
            ),
            "Linear perpetual in USDC, read in windows of a day, newest first.",
            page_size=24,
        ),
        Recording(
            "deribit/before_listing",
            RatesRequest(
                "BTC/USDC:USDC", RateKind.FUNDING, start=date(2019, 1, 1), end=date(2019, 1, 2)
            ),
            "Days before Deribit listed the perpetual: an empty answer, not an error.",
        ),
        Recording(
            "deribit/not_found",
            RatesRequest(
                "NOPE/USD:NOPE", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 2)
            ),
            "Unknown perpetual: HTTP 400 with JSON-RPC error -32602 on instrument_name.",
        ),
        Recording(
            "kraken/btc_usd_1d",
            BarsRequest("BTC/USD", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Pair in US dollars, which Binance does not list: daily bars with trades and VWAP.",
        ),
        Recording(
            "kraken/eth_eur_4h_live",
            BarsRequest("ETH/EUR", frequency=Frequency.HOUR_4, start=today - timedelta(days=2)),
            "Native 4-hour bars of a pair in euros: the bar in progress is left out.",
        ),
        Recording(
            "kraken/not_found",
            BarsRequest("NOPE/USD", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Unknown pair: HTTP 200 with Kraken's error EQuery:Unknown asset pair.",
        ),
        Recording(
            "coinbase/btc_usd_1d",
            BarsRequest("BTC/USD", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Pair in US dollars: daily candles, newest first, low before high.",
        ),
        Recording(
            "coinbase/btc_usd_1d_paged",
            BarsRequest("BTC/USD", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Pagination: twenty daily candles asked for in windows of seven.",
            page_size=7,
        ),
        Recording(
            "coinbase/eth_eur_4h_live",
            BarsRequest("ETH/EUR", frequency=Frequency.HOUR_4, start=today - timedelta(days=1)),
            "4-hour bars built from hourly candles: only bins whose hours have all closed.",
        ),
        Recording(
            "coinbase/not_found",
            BarsRequest("NOPE/USD", start=date(2026, 10, 1), end=date(2026, 10, 20)),
            "Unknown pair: HTTP 404.",
        ),
        Recording(
            "alternative_me/fng_october",
            EconomicRequest(
                alternative_me.FEAR_GREED, start=date(2026, 10, 1), end=date(2026, 10, 20)
            ),
            "Crypto Fear & Greed Index: one reading a day, asked for since the first day.",
        ),
        Recording(
            "coingecko/global_usd",
            MarketSnapshotRequest(AssetClass.CRYPTO, USD),
            "The whole crypto market in dollars: total, volume, change and dominance.",
        ),
        Recording(
            "coingecko/global_eur",
            MarketSnapshotRequest(AssetClass.CRYPTO, Currency("EUR")),
            "The same in euros: CoinGecko gives the 24-hour change in dollars only.",
        ),
        Recording(
            "coingecko/global_unknown_currency",
            MarketSnapshotRequest(AssetClass.CRYPTO, Currency("MAD")),
            "A currency CoinGecko does not value the market in.",
        ),
        Recording(
            "coingecko/markets_usd_top20",
            MarketCapRequest(AssetClass.CRYPTO, USD, top=20),
            "The twenty largest crypto assets by capitalisation, in dollars.",
        ),
        Recording(
            "coingecko/markets_unknown_currency",
            MarketCapRequest(AssetClass.CRYPTO, Currency("MAD"), top=5),
            "A currency CoinGecko does not know: HTTP 400 with its reason.",
        ),
        Recording(
            "okx/not_found",
            RatesRequest(
                "NOPE/USDT:USDT", RateKind.FUNDING, start=date(2026, 10, 1), end=date(2026, 10, 2)
            ),
            "Unknown swap: HTTP 200 with OKX's error code 51001.",
        ),
    ]


def _sec_user_agent() -> str:
    """Who asks EDGAR: the SEC refuses automated requests that do not say (never recorded)."""
    agent = Settings().sec_user_agent
    if agent is None:
        raise SystemExit("EDGAR needs INVESTINGLAB_SEC_USER_AGENT: a name and a contact email")
    return agent.get_secret_value()


def _provider(
    recording: Recording, transport: RecordingTransport, recorded_at: datetime
) -> Provider:
    retry = RetryPolicy(max_attempts=4, initial_backoff=2.0)

    def clock() -> datetime:
        return recorded_at

    factories: dict[str, Callable[[], Provider]] = {
        yahoo.NAME: lambda: yahoo.YahooFinanceProvider(
            client=HttpClient(
                yahoo.NAME,
                base_url=yahoo.BASE_URL,
                retry=retry,
                headers={"User-Agent": yahoo.USER_AGENT},
                transport=transport,
            ),
            clock=clock,
        ),
        sec.NAME: lambda: sec.SecEdgarProvider(
            _sec_user_agent(),
            client=HttpClient(
                sec.NAME,
                base_url=sec.BASE_URL,
                timeout=90.0,
                retry=retry,
                rate_limits=sec.RATE_LIMITS,
                headers={"User-Agent": _sec_user_agent()},
                transport=transport,
            ),
            clock=clock,
        ),
        ecb.NAME: lambda: ecb.EcbProvider(
            client=HttpClient(
                ecb.NAME, base_url=ecb.BASE_URL, timeout=90.0, retry=retry, transport=transport
            ),
            clock=clock,
        ),
        binance.NAME: lambda: binance.BinanceProvider(
            client=binance.http_client(retry=retry, transport=transport),
            dumps=binance_dumps.dumps_client(binance.NAME, retry=retry, transport=transport),
            listing=binance_dumps.listing_client(binance.NAME, retry=retry, transport=transport),
            clock=clock,
            page_size=recording.page_size or binance.PAGE_SIZE,
        ),
        kraken.NAME: lambda: kraken.KrakenProvider(
            client=kraken.http_client(retry=retry, transport=transport), clock=clock
        ),
        coinbase.NAME: lambda: coinbase.CoinbaseProvider(
            client=coinbase.http_client(retry=retry, transport=transport),
            clock=clock,
            page_size=recording.page_size or coinbase.PAGE_SIZE,
        ),
        deribit.NAME: lambda: deribit.DeribitProvider(
            client=deribit.http_client(retry=retry, transport=transport),
            clock=clock,
            window=timedelta(hours=recording.page_size) if recording.page_size else deribit.WINDOW,
        ),
        okx.NAME: lambda: okx.OkxProvider(
            client=okx.http_client(retry=retry, transport=transport),
            clock=clock,
            page_size=recording.page_size or okx.PAGE_SIZE,
        ),
        alternative_me.NAME: lambda: alternative_me.AlternativeMeProvider(
            client=alternative_me.http_client(retry=retry, transport=transport), clock=clock
        ),
        # Recorded without a key: a demo key would only raise the quota.
        coingecko.NAME: lambda: coingecko.CoinGeckoProvider(
            client=coingecko.http_client(retry=retry, transport=transport), clock=clock
        ),
    }
    return factories[recording.provider]()


def _describe_reference(request: MarketSnapshotRequest | MarketCapRequest) -> dict[str, str | None]:
    """A request for a whole market: no dates, a currency and, for a ranking, its length."""
    described: dict[str, str | None] = {
        "dataset": "market_caps" if isinstance(request, MarketCapRequest) else "market_snapshot",
        "asset_class": request.asset_class.value,
        "currency": str(request.currency),
    }
    if isinstance(request, MarketCapRequest):
        described["top"] = str(request.top)
    return described


def _describe_trades(request: TradesRequest) -> dict[str, str | None]:
    """A request for the trades of a window: its bounds are moments, not days."""
    return {
        "dataset": "trades",
        "symbol": request.symbol,
        "venue": request.venue,
        "start": request.start.isoformat(),
        "end": request.end.isoformat(),
    }


def _describe(request: Request) -> dict[str, str | None]:
    if isinstance(request, SplitsRequest):
        return {"dataset": "splits", "symbol": request.symbol}
    if isinstance(request, ProfileRequest):
        return {"dataset": "profile", "symbol": request.symbol, "filings": str(request.filings)}
    if isinstance(request, StatementsRequest):
        return {
            "dataset": "fundamentals",
            "symbol": request.symbol,
            "period": request.period.value,
            "start": request.start.isoformat() if request.start else None,
        }
    if isinstance(request, MarketSnapshotRequest | MarketCapRequest):
        return _describe_reference(request)
    if isinstance(request, TradesRequest):
        return _describe_trades(request)
    return _describe_dated(request)


def _describe_dated(
    request: BarsRequest | EconomicRequest | RatesRequest | PositioningRequest | BookDepthRequest,
) -> dict[str, str | None]:
    """A request whose bounds are days."""
    bounds = {
        "start": request.start.isoformat() if request.start else None,
        "end": request.end.isoformat() if request.end else None,
    }
    if isinstance(request, BarsRequest):
        return {"symbol": request.symbol, "frequency": request.frequency.value, **bounds}
    if isinstance(request, RatesRequest):
        return {
            "symbol": request.symbol,
            "kind": request.kind.value,
            "venue": request.venue,
            **bounds,
        }
    if isinstance(request, BookDepthRequest):
        return {
            "dataset": "book_depth",
            "symbol": request.symbol,
            "venue": request.venue,
            "frequency": request.frequency.value,
            **bounds,
        }
    if isinstance(request, PositioningRequest):
        return {
            "dataset": "positioning",
            "symbol": request.symbol,
            "venue": request.venue,
            "frequency": request.frequency.value,
            **bounds,
        }
    return {"series_id": request.series_id, "mode": request.mode.value, **bounds}


async def _reference_outcome(
    provider: coingecko.CoinGeckoProvider, request: MarketSnapshotRequest | MarketCapRequest
) -> str:
    """What CoinGecko gave for a whole market."""
    if isinstance(request, MarketCapRequest):
        return f"{len(await provider.fetch_market_caps(request))} assets"
    snapshot = await provider.fetch_market_snapshot(request)
    shares = len(snapshot.dominance)
    return f"{snapshot.total_market_cap:,.0f} {snapshot.currency}, {shares} shares"


async def _binance_outcome(
    provider: binance.BinanceProvider, request: TradesRequest | BookDepthRequest
) -> str:
    """What Binance gave for the trades of a window or the depth of a book."""
    if isinstance(request, TradesRequest):
        tape = await provider.fetch_trades(request)
        return f"{len(tape)} trades until {tape.end.isoformat()}"
    depth = await provider.fetch_book_depth(request)
    return f"{len(depth)} snapshots of {len(depth.bands)} bands"


async def _derivatives_outcome(
    provider: okx.OkxProvider | binance.BinanceProvider | deribit.DeribitProvider,
    request: PositioningRequest | RatesRequest,
) -> str:
    """What a derivatives venue gave for its positioning or its rates."""
    if isinstance(request, RatesRequest):
        return f"{len(await provider.fetch_rates(request))} payments"
    if isinstance(provider, deribit.DeribitProvider):
        raise TypeError(f"{provider.name} does not serve positioning")
    snapshots = await provider.fetch_positioning(request)
    return f"{len(snapshots)} snapshots of {len(snapshots.fields)} fields"


async def _fundamentals_outcome(
    provider: yahoo.YahooFinanceProvider | sec.SecEdgarProvider,
    request: StatementsRequest | SplitsRequest | ProfileRequest,
) -> str:
    """What a source gave for an issuer's statements, profile or an instrument's splits."""
    if isinstance(request, ProfileRequest):
        profile = await provider.fetch_profile(request)
        return f"{profile.name}, {len(profile.filings)} filings"
    if isinstance(request, SplitsRequest):
        return f"{len(await provider.fetch_splits(request.symbol))} splits"
    statements = await provider.fetch_statements(request)
    return f"{len(statements)} periods of {len(statements.items)} figures"


async def _outcome(provider: Provider, request: Request) -> str:
    """What the adapter made of the recorded responses, for the person recording."""
    if isinstance(request, BarsRequest) and isinstance(
        provider,
        yahoo.YahooFinanceProvider
        | ecb.EcbProvider
        | binance.BinanceProvider
        | kraken.KrakenProvider
        | coinbase.CoinbaseProvider,
    ):
        return f"{len(await provider.fetch_bars(request))} bars"
    if isinstance(request, StatementsRequest | SplitsRequest | ProfileRequest) and isinstance(
        provider, yahoo.YahooFinanceProvider | sec.SecEdgarProvider
    ):
        return await _fundamentals_outcome(provider, request)
    if isinstance(request, PositioningRequest | RatesRequest) and isinstance(
        provider, okx.OkxProvider | binance.BinanceProvider | deribit.DeribitProvider
    ):
        return await _derivatives_outcome(provider, request)
    if isinstance(request, MarketSnapshotRequest | MarketCapRequest) and isinstance(
        provider, coingecko.CoinGeckoProvider
    ):
        return await _reference_outcome(provider, request)
    if isinstance(request, TradesRequest | BookDepthRequest) and isinstance(
        provider, binance.BinanceProvider
    ):
        return await _binance_outcome(provider, request)
    if isinstance(request, EconomicRequest) and isinstance(
        provider, ecb.EcbProvider | alternative_me.AlternativeMeProvider
    ):
        series = await provider.fetch_economic_series(request)
        return f"{len(series.observations)} observations"
    raise TypeError(f"{provider.name} does not serve {type(request).__name__}")


async def _record(recording: Recording, recorded_at: datetime) -> dict[str, Any]:
    transport = RecordingTransport()
    async with _provider(recording, transport, recorded_at) as provider:
        try:
            outcome = await _outcome(provider, recording.request)
        except ProviderError as error:
            outcome = f"{type(error).__name__}: {error}"
    cassette: dict[str, Any] = {
        "provider": recording.provider,
        "purpose": recording.purpose,
        "recorded_at": recorded_at.isoformat(timespec="seconds"),
        "request": _describe(recording.request),
    }
    if recording.page_size:
        cassette["page_size"] = recording.page_size
    return {**cassette, "outcome": outcome, "exchanges": transport.exchanges}


async def main(selection: str | None) -> int:
    """Record the selected cassettes and return the process exit code."""
    configure_logging(LogLevel.WARNING)
    recorded_at = datetime.now(UTC).replace(microsecond=0)
    chosen = [r for r in _recordings(recorded_at.date()) if not selection or selection in r.name]
    if not chosen:
        print(f"No cassette matches {selection!r}", file=sys.stderr)  # noqa: T201
        return 1
    for recording in chosen:
        cassette = await _record(recording, recorded_at)
        path = CASSETTES / f"{recording.name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cassette, indent=1, ensure_ascii=False) + "\n", "utf-8")
        print(f"{recording.name}: {cassette['outcome']}")  # noqa: T201
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("only", nargs="?", help="record only the cassettes whose name has it")
    sys.exit(asyncio.run(main(parser.parse_args().only)))
