"""Binance: spot bars, flow and trades; funding, positioning and book depth of its swaps.

Binance publishes its spot market data without an API key. The adapter reads it from
``data-api.binance.vision``, the mirror of the ``/api/v3`` market endpoints that answers
from every country (``api.binance.com`` refuses some of them with HTTP 451), through the
shared :class:`~investinglab.adapters.http.HttpClient`. One endpoint, ``/api/v3/klines``,
gives both the bars and their flow: units and value traded, number of trades and the
taker (aggressor) buying of every bar.

What the adapter guarantees, beyond the domain's validation:

* **Pairs.** Symbols are written ``BASE/QUOTE`` (``BTC/USDT``, ``ETH/BTC``). The quote
  asset is the currency of the prices, so it must be a currency the domain knows; any
  other pair is refused before asking Binance.
* **Times.** Bars open on UTC boundaries, as in any 24/7 market: daily bars are labelled
  with their UTC date and intraday bars keep their open time in UTC. Weekly and coarser
  bars are aggregated from daily bars by the domain.
* **Only finished bars, nothing invented.** The bar in progress is left out. Binance reports
  every bar of a listed pair, with zero volume when nothing traded; a bar it does not
  report (a maintenance window) stays absent.
* **Bounded downloads.** At most :data:`MAX_PAGES` pages of :data:`PAGE_SIZE` bars per
  request: a longer history must be asked for in shorter ranges.

The trades of a pair, one by one, come from ``/api/v3/aggTrades``
(:mod:`~investinglab.adapters.providers.binance.trades`, ADR-0073).

The funding of its perpetual swaps (``BTC/USDT:USDT``) comes from Binance's public dumps,
verified against their SHA-256 (:mod:`~investinglab.adapters.providers.binance.funding`):
Binance's futures API refuses some countries, its dumps do not.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Self

import numpy as np
import pandas as pd

from investinglab.adapters.http import HttpClient, retry_after
from investinglab.adapters.providers import venues
from investinglab.adapters.providers.binance import book_depth, positioning, trades
from investinglab.adapters.providers.binance import dumps as _dumps
from investinglab.adapters.providers.binance.contracts import PERPETUAL
from investinglab.adapters.providers.binance.funding import fetch_funding
from investinglab.domain.errors import DomainError
from investinglab.domain.flow import FlowField
from investinglab.domain.instruments import AssetClass
from investinglab.domain.positioning import POSITIONING_FREQUENCIES
from investinglab.domain.rate_series import RateKind
from investinglab.domain.series import DataSource, PriceField
from investinglab.domain.time import Frequency
from investinglab.ports.errors import (
    BannedError,
    ProviderDataError,
    SymbolNotFoundError,
    UnsupportedRequestError,
)
from investinglab.ports.market_data import Canary, Dataset, ProviderCapabilities, RateLimit

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import TracebackType

    import httpx

    from investinglab.adapters.http import RetryPolicy
    from investinglab.adapters.storage.published import PublishedFileCache
    from investinglab.domain.book_depth import BookDepthSeries
    from investinglab.domain.flow import FlowSeries
    from investinglab.domain.positioning import PositioningSeries
    from investinglab.domain.rate_series import RateSeries
    from investinglab.domain.series import PriceSeries
    from investinglab.domain.tape import TradeTape
    from investinglab.ports.errors import ProviderError
    from investinglab.ports.market_data import (
        BarsRequest,
        BookDepthRequest,
        PositioningRequest,
        RatesRequest,
        TradesRequest,
    )

__all__ = [
    "BASE_URL",
    "DATASET",
    "MAX_PAGES",
    "NAME",
    "PAGE_SIZE",
    "PAIR",
    "PERPETUAL",
    "BinanceProvider",
    "explain_error",
    "http_client",
    "split_pair",
]

NAME: Final = "binance"
BASE_URL: Final = "https://data-api.binance.vision"
DATASET: Final = "api/v3/klines"

PAIR: Final = venues.PAIR
"""A spot pair: base and quote assets separated by a slash (``BTC/USDT``)."""

PAGE_SIZE: Final = 1_000
"""Most bars Binance returns per call."""

MAX_PAGES: Final = 50
"""Most calls per request (50,000 bars): a longer history is asked for in shorter ranges."""

RATE_LIMITS: Final = (RateLimit(10, 1.0), RateLimit(1_000, 60.0))
"""Self-imposed quotas: a klines call weighs 2 and an address may spend 6,000 a minute."""

INVALID_SYMBOL: Final = -1121
"""Binance's error code for a pair it does not list."""

INTERVALS: Final[dict[Frequency, str]] = {
    Frequency.MINUTE_1: "1m",
    Frequency.MINUTE_5: "5m",
    Frequency.MINUTE_15: "15m",
    Frequency.MINUTE_30: "30m",
    Frequency.HOUR_1: "1h",
    Frequency.HOUR_4: "4h",
    Frequency.DAY_1: "1d",
}
"""Frequencies downloaded natively; coarser ones are aggregated from daily bars."""

_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)

# Positions in a kline row: open time, OHLC, volume, close time, value traded, trades and
# taker buying (units and value). Later positions are ignored.
_COLUMNS: Final[dict[str, int]] = {
    "open_time": 0,
    PriceField.OPEN: 1,
    PriceField.HIGH: 2,
    PriceField.LOW: 3,
    PriceField.CLOSE: 4,
    FlowField.VOLUME: 5,
    FlowField.QUOTE_VOLUME: 7,
    FlowField.TRADES: 8,
    FlowField.BUY_VOLUME: 9,
    FlowField.BUY_QUOTE_VOLUME: 10,
}


def _utc_now() -> datetime:
    return datetime.now(UTC)


def split_pair(symbol: str) -> tuple[str, str]:
    """Base and quote assets of a ``BASE/QUOTE`` symbol.

    Raises:
        UnsupportedRequestError: If the symbol is not written as a pair.
    """
    return venues.split_pair(NAME, symbol)


def explain_error(response: httpx.Response, path: str) -> ProviderError | None:
    """Translate the error documents Binance answers (``{"code": ..., "msg": ...}``).

    An unknown pair is HTTP 400 with code -1121, and HTTP 418 means the address is banned
    for having exceeded the limits. ``None`` leaves the generic translation by status.
    """
    status = response.status_code
    where = f"HTTP {status} on {path}"
    if status == 418:  # noqa: PLR2004 - Binance's ban status
        return BannedError(
            NAME,
            f"{where}: Binance banned this address for exceeding its limits",
            retry_after(response),
        )
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    code, message = body.get("code"), str(body.get("msg") or "no detail")
    if code == INVALID_SYMBOL:
        return SymbolNotFoundError(NAME, f"{where}: {message}")
    if status == 400:  # noqa: PLR2004
        return UnsupportedRequestError(NAME, f"{where}: {message} (code {code})")
    return None


def http_client(
    *,
    timeout: float = 30.0,
    retry: RetryPolicy | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> HttpClient:
    """An HTTP client for Binance: its base URL, quotas and error documents."""
    return HttpClient(
        NAME,
        base_url=BASE_URL,
        timeout=timeout,
        retry=retry,
        rate_limits=RATE_LIMITS,
        transport=transport,
        explain=explain_error,
    )


class BinanceProvider:
    """Bars and flow of Binance's spot pairs and funding of its swaps, without an API key.

    Args:
        client: HTTP client of the market-data API; :func:`http_client` by default.
        dumps: HTTP client of the public dumps (:func:`dumps.dumps_client` by default).
        listing: HTTP client of their listing (:func:`dumps.listing_client` by default).
        timeout: Seconds before a request times out (default client only).
        retry: Retry policy for transient failures (default client only).
        clock: Current time (injectable for tests); decides which bars are finished.
        page_size: Bars or trades per call, up to :data:`PAGE_SIZE` (smaller pages are for
            tests).
        dump_cache: Where verified dump files are kept so that they are downloaded once
            (ADR-0043); none by default.

    Raises:
        DomainError: If ``page_size`` is out of range.
    """

    def __init__(
        self,
        *,
        client: HttpClient | None = None,
        dumps: HttpClient | None = None,
        listing: HttpClient | None = None,
        timeout: float = 30.0,
        retry: RetryPolicy | None = None,
        clock: Callable[[], datetime] = _utc_now,
        page_size: int = PAGE_SIZE,
        dump_cache: PublishedFileCache | None = None,
    ) -> None:
        if not 1 <= page_size <= PAGE_SIZE:
            raise DomainError(f"page_size must be between 1 and {PAGE_SIZE}, got {page_size}")
        self._client = client or http_client(timeout=timeout, retry=retry)
        self._dumps = dumps or _dumps.dumps_client(NAME, retry=retry)
        self._listing = listing or _dumps.listing_client(NAME, timeout=timeout, retry=retry)
        self._clock = clock
        self._page_size = page_size
        self._dump_cache = dump_cache

    @property
    def name(self) -> str:
        """Provider slug."""
        return NAME

    @property
    def capabilities(self) -> ProviderCapabilities:
        """Bars, flow and trades of pairs; funding, positioning and book depth of swaps."""
        swaps = {
            Dataset.HOLDING_RATES: PERPETUAL,
            Dataset.POSITIONING: PERPETUAL,
            Dataset.BOOK_DEPTH: PERPETUAL,
        }
        snapshots = frozenset(POSITIONING_FREQUENCIES)
        return ProviderCapabilities(
            canary=Canary(Dataset.BARS, "BTC/USDT"),
            datasets=frozenset(
                {
                    Dataset.BARS,
                    Dataset.FLOW,
                    Dataset.HOLDING_RATES,
                    Dataset.POSITIONING,
                    Dataset.BOOK_DEPTH,
                    Dataset.TRADES,
                }
            ),
            asset_classes=frozenset({AssetClass.CRYPTO}),
            frequencies=frozenset(Frequency),
            rate_limits=RATE_LIMITS,
            identifiers=PAIR,
            identifiers_by_dataset=swaps,
            frequencies_by_dataset={
                Dataset.POSITIONING: snapshots,
                Dataset.BOOK_DEPTH: snapshots,
            },
            rate_kinds=frozenset({RateKind.FUNDING}),
            positioning_fields=positioning.FIELDS,
            book_bands=book_depth.BANDS,
        )

    async def fetch_bars(self, request: BarsRequest) -> PriceSeries:
        """Download the bars of a pair between ``request.start`` and ``request.end`` (UTC dates).

        Prices are as traded (Binance adjusts nothing) and the volume is in units of the base
        asset.

        Raises:
            UnsupportedRequestError: If the symbol is not a pair, its quote asset is not a
                known currency or the range needs more than :data:`MAX_PAGES` calls.
            SymbolNotFoundError: If Binance does not list the pair.
            ProviderDataError: If the payload is malformed or fewer than three finished
                bars remain.
            ProviderError: Any other failure, translated by the HTTP client.
        """
        return venues.price_series(NAME, request, await self._download(request))

    async def fetch_flow(self, request: BarsRequest) -> FlowSeries:
        """Download the flow of the same bars :meth:`fetch_bars` returns.

        Every bar carries the units and value traded, the number of trades and the taker
        buying, so delta and CVD are available.

        Raises:
            ProviderError: As :meth:`fetch_bars`.
        """
        return venues.flow_series(NAME, request, await self._download(request))

    async def fetch_trades(self, request: TradesRequest) -> TradeTape:
        """Download every aggregate trade of a pair in a window (see :mod:`.trades`).

        Each trade carries its id, price, size, fills and the taker's side; the tape ends
        :data:`~.trades.SETTLE` before now at the latest.

        Raises:
            UnsupportedRequestError: If the symbol is not a pair, the request names another
                venue, the window has not happened yet, starts before the oldest trade
                Binance keeps or needs more than :data:`~.trades.MAX_PAGES` calls.
            SymbolNotFoundError: If Binance does not list the pair.
            ProviderDataError: If a payload is malformed or breaks the tape's rules.
        """
        return await trades.fetch_trades(
            NAME, self._client, request, now=self._clock(), page_size=self._page_size
        )

    async def fetch_rates(self, request: RatesRequest) -> RateSeries:
        """Read the funding settled between ``request.start`` and ``end`` (UTC dates).

        Raises:
            UnsupportedRequestError: If the request is not for the funding of a perpetual swap
                Binance could list, or spans more months than are read at once.
            SymbolNotFoundError: If Binance publishes no funding of the swap.
            ProviderDataError: If nothing is published in the range (the month in progress
                is published once it ends), or a file is damaged.
            ProviderError: Any other failure, translated by the HTTP clients.
        """
        if request.kind is not RateKind.FUNDING:
            raise UnsupportedRequestError(NAME, f"Binance serves funding, not {request.kind.value}")
        if request.venue not in {None, NAME}:
            raise UnsupportedRequestError(
                NAME, f"Binance serves its own rates, not {request.venue}'s"
            )
        return await fetch_funding(
            NAME,
            self._listing,
            self._dumps,
            request.symbol,
            start=request.start,
            end=request.end,
            now=self._clock(),
            cache=self._dump_cache,
        )

    async def fetch_positioning(self, request: PositioningRequest) -> PositioningSeries:
        """Read the open interest and long/short ratios of a swap (see :mod:`.positioning`).

        Raises:
            UnsupportedRequestError: If the request is not for a swap Binance could list, has
                no start, or spans more days than are read at once.
            SymbolNotFoundError: If Binance publishes no metrics of the swap.
            ProviderDataError: If nothing is published in the range (today is published
                tomorrow), or a file is damaged.
        """
        if request.venue not in {None, NAME}:
            raise UnsupportedRequestError(
                NAME, f"Binance serves its own positioning, not {request.venue}'s"
            )
        return await positioning.fetch_positioning(
            NAME, self._listing, self._dumps, request, now=self._clock(), cache=self._dump_cache
        )

    async def fetch_book_depth(self, request: BookDepthRequest) -> BookDepthSeries:
        """Read the depth of the book of a swap (see :mod:`.book_depth`).

        Raises:
            UnsupportedRequestError: If the request is not for a swap Binance could list, has
                no start, or spans more days than are read at once.
            SymbolNotFoundError: If Binance publishes no book depth of the swap.
            ProviderDataError: If nothing is published in the range (today is published
                tomorrow), or a file is damaged.
        """
        if request.venue not in {None, NAME}:
            raise UnsupportedRequestError(
                NAME, f"Binance serves its own book depth, not {request.venue}'s"
            )
        return await book_depth.fetch_book_depth(
            NAME, self._listing, self._dumps, request, now=self._clock(), cache=self._dump_cache
        )

    async def aclose(self) -> None:
        """Close the HTTP connection pools."""
        await self._client.aclose()
        await self._dumps.aclose()
        await self._listing.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    # ── Internals ────────────────────────────────────────────────────

    async def _download(self, request: BarsRequest) -> venues.VenueBars:
        instrument = venues.pair_instrument(NAME, request.symbol, "Binance")
        base, quote = split_pair(request.symbol)
        native = venues.native_frequency(NAME, request.frequency, INTERVALS)
        now = self._clock()
        first, last = venues.utc_bounds(NAME, request, now)
        rows = await self._klines(base + quote, native, first or _EPOCH, last)
        frame = venues.finished_bars(_frame(rows, request.symbol), native, now)
        return venues.VenueBars(instrument, native, frame, DataSource(NAME, now, DATASET), now)

    async def _klines(
        self, pair: str, native: Frequency, first: datetime, last: datetime
    ) -> list[np.ndarray]:
        """Rows of every page from ``first`` (inclusive) to ``last`` (exclusive)."""
        step = _step(native)
        end = _milliseconds(last) - 1
        cursor = _milliseconds(first)
        pages: list[np.ndarray] = []
        for _ in range(MAX_PAGES):
            params: dict[str, str | int] = {
                "symbol": pair,
                "interval": INTERVALS[native],
                "startTime": cursor,
                "endTime": end,
                "limit": self._page_size,
            }
            page = _rows(await self._client.get_json(f"/{DATASET}", params), pair)
            pages.append(page)
            if len(page) < self._page_size:
                return pages
            cursor = int(page[-1, 0]) + step
            if cursor > end:
                return pages
        raise UnsupportedRequestError(
            NAME,
            f"{pair}: more than {MAX_PAGES * self._page_size} {INTERVALS[native]} bars; "
            "ask for a shorter range",
        )


def _milliseconds(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _step(native: Frequency) -> int:
    """Length of a bar in milliseconds."""
    return int(venues.bar_length(native) / pd.Timedelta(milliseconds=1))


# ──────────────────────────────────────────────────────────────────────
# Payload → bars and flow
# ──────────────────────────────────────────────────────────────────────


def _rows(raw: Any, pair: str) -> np.ndarray:  # noqa: ANN401 - decoded JSON
    """The numeric columns of one page of klines, one row per bar."""
    if not isinstance(raw, list):
        raise ProviderDataError(
            NAME, f"{pair}: expected a list of klines, got {type(raw).__name__}"
        )
    positions = list(_COLUMNS.values())
    try:
        table = np.array(
            [[float(row[position]) for position in positions] for row in raw], dtype="float64"
        )
    except (TypeError, ValueError, IndexError, KeyError) as error:
        raise ProviderDataError(NAME, f"{pair}: unexpected kline ({error})") from None
    return table.reshape(len(raw), len(positions))


def _frame(pages: list[np.ndarray], symbol: str) -> pd.DataFrame:
    """Bars indexed by their open time in UTC, sorted and without repeated bars."""
    table = np.concatenate(pages)
    columns = list(_COLUMNS)
    frame = pd.DataFrame(table[:, 1:], columns=columns[1:])
    frame.index = pd.to_datetime(table[:, 0].astype("int64"), unit="ms", utc=True)
    if not np.isfinite(table).all():
        raise ProviderDataError(NAME, f"{symbol}: Binance sent non-finite values")
    ordered = frame.sort_index(kind="stable")
    return ordered[~ordered.index.duplicated(keep="last")]
