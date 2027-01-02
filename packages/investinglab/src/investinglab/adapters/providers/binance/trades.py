"""Binance's tape: every aggregate trade of a spot pair in a window (ADR-0073).

``/api/v3/aggTrades`` gives each *aggregate trade*: the fills of one taker order at one
price and one moment, with the taker's side (``m`` says the buyer was the maker, so the
aggressor sold). The adapter reads them from ``data-api.binance.vision`` without a key:

* **The first trade by time, the rest by id.** A call bounded by time may span an hour at
  most, so the window is searched hour by hour until a trade appears; from it on, pages
  follow the trade ids (``fromId``), which neither skip nor repeat a trade.
* **What Binance keeps.** Its API keeps about two years of trades and answers an empty
  list for older windows, the same answer as for an hour without trades. Before saying
  that an hour was quiet the adapter asks for the oldest trade kept, and refuses a window
  that starts before it: that history is in Binance's daily dumps, not in its API.
* **Never past the moment asked.** The tape covers up to :data:`SETTLE` before the request
  was made at most: the trades of the last seconds may still be on their way.
* **Bounded downloads.** At most :data:`MAX_PAGES` calls per request: a busier window must
  be asked for in shorter ones.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

import numpy as np
import pandas as pd

from investinglab.adapters.providers import venues
from investinglab.domain.errors import DomainError
from investinglab.domain.series import DataSource
from investinglab.domain.tape import TradeField, TradeTape
from investinglab.ports.errors import ProviderDataError, UnsupportedRequestError

if TYPE_CHECKING:
    from investinglab.adapters.http import HttpClient
    from investinglab.ports.market_data import TradesRequest

__all__ = ["DATASET", "MAX_PAGES", "SETTLE", "WINDOW", "fetch_trades"]

DATASET: Final = "api/v3/aggTrades"

WINDOW: Final = timedelta(hours=1)
"""The longest window a call bounded by time may ask for."""

MAX_PAGES: Final = 60
"""Most calls per request: a busier window is asked for in shorter ones."""

SETTLE: Final = timedelta(seconds=10)
"""How long before the moment asked the tape ends at most."""

_WINDOW_MS: Final = int(WINDOW / timedelta(milliseconds=1))

_KEYS: Final = ("a", "p", "q", "f", "l", "T", "m")


def _milliseconds(moment: datetime | pd.Timestamp) -> int:
    return int(pd.Timestamp(moment).value // 1_000_000)


async def fetch_trades(
    name: str,
    client: HttpClient,
    request: TradesRequest,
    *,
    now: datetime,
    page_size: int,
) -> TradeTape:
    """Every aggregate trade of ``request``'s pair printed in its window.

    Raises:
        UnsupportedRequestError: If the symbol is not a pair whose quote asset is a known
            currency, the request names another venue, the window has not started
            :data:`SETTLE` before now, starts before the oldest trade Binance keeps, or
            needs more than :data:`MAX_PAGES` calls.
        SymbolNotFoundError: If Binance does not list the pair.
        ProviderDataError: If a payload is malformed or breaks the tape's rules.
    """
    if request.venue not in {None, name}:
        raise UnsupportedRequestError(name, f"Binance serves its own trades, not {request.venue}'s")
    instrument = venues.pair_instrument(name, request.symbol, "Binance")
    base, quote = venues.split_pair(name, request.symbol)
    start = pd.Timestamp(request.start).tz_convert(UTC)
    end = min(pd.Timestamp(request.end).tz_convert(UTC), pd.Timestamp(now - SETTLE))
    if end <= start:
        raise UnsupportedRequestError(
            name,
            f"{request.symbol}: the window starting at {start} has not happened yet "
            f"(the tape ends {SETTLE.seconds} seconds before now)",
        )
    pages = _Pages(name, client, base + quote, page_size)
    rows = await pages.between(_milliseconds(start), _milliseconds(end))
    try:
        return TradeTape(instrument, DataSource(name, now, DATASET), start, end, _frame(rows))
    except DomainError as error:
        raise ProviderDataError(name, f"{request.symbol}: {error}") from None


class _Pages:
    """The calls of one download, and how many are left."""

    def __init__(self, name: str, client: HttpClient, pair: str, page_size: int) -> None:
        self._name = name
        self._client = client
        self._pair = pair
        self._page_size = page_size
        self._calls = 0

    async def _get(self, limit: int | None = None, **params: int) -> list[dict[str, Any]]:
        if self._calls >= MAX_PAGES:
            raise UnsupportedRequestError(
                self._name,
                f"{self._pair}: the window needs more than {MAX_PAGES} calls; "
                "ask for a shorter one",
            )
        self._calls += 1
        query: dict[str, str | int] = {
            "symbol": self._pair,
            **params,
            "limit": limit or self._page_size,
        }
        return _rows(await self._client.get_json(f"/{DATASET}", query), self._name, self._pair)

    async def between(self, first: int, last: int) -> list[dict[str, Any]]:
        """Rows of every trade from ``first`` (inclusive) to ``last`` (exclusive), in ms."""
        cursor = first
        checked = False
        while True:
            window_end = min(cursor + _WINDOW_MS, last) - 1
            page = await self._get(startTime=cursor, endTime=window_end)
            if page:
                break
            if not checked:
                await self._kept_since(cursor)
                checked = True
            cursor = window_end + 1
            if cursor >= last:
                return []
        rows: list[dict[str, Any]] = []
        while True:
            inside = [row for row in page if row["T"] < last]
            rows.extend(inside)
            if len(inside) < len(page) or len(page) < self._page_size:
                return rows
            page = await self._get(fromId=int(page[-1]["a"]) + 1)

    async def _kept_since(self, cursor: int) -> None:
        """Refuse a window older than the oldest trade Binance still keeps."""
        oldest = await self._get(limit=1, fromId=0)
        if oldest and oldest[0]["T"] > cursor:
            kept = pd.Timestamp(oldest[0]["T"], unit="ms", tz="UTC")
            raise UnsupportedRequestError(
                self._name,
                f"{self._pair}: Binance's API keeps trades from {kept} on; an older window "
                "is in its daily dumps, not in its API",
            )


def _rows(raw: Any, name: str, pair: str) -> list[dict[str, Any]]:  # noqa: ANN401 - JSON
    """The fields of one page of aggregate trades, typed."""
    if not isinstance(raw, list):
        raise ProviderDataError(
            name, f"{pair}: expected a list of trades, got {type(raw).__name__}"
        )
    try:
        return [
            {
                "a": int(row["a"]),
                "p": float(row["p"]),
                "q": float(row["q"]),
                "fills": int(row["l"]) - int(row["f"]) + 1,
                "T": int(row["T"]),
                "m": _flag(row["m"]),
            }
            for row in raw
        ]
    except (TypeError, ValueError, KeyError) as error:
        raise ProviderDataError(name, f"{pair}: unexpected trade ({error!r})") from None


def _flag(value: object) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"'m' must be true or false, got {value!r}")
    return value


def _frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Trades indexed by their time in UTC, in the order of their ids, each one once."""
    frame = pd.DataFrame(
        {
            TradeField.ID.value: np.array([row["a"] for row in rows], dtype="int64"),
            TradeField.PRICE.value: np.array([row["p"] for row in rows], dtype="float64"),
            TradeField.QUANTITY.value: np.array([row["q"] for row in rows], dtype="float64"),
            TradeField.BUY.value: np.array([not row["m"] for row in rows], dtype=bool),
            TradeField.FILLS.value: np.array([row["fills"] for row in rows], dtype="int64"),
        },
        index=pd.to_datetime(
            np.array([row["T"] for row in rows], dtype="int64"), unit="ms", utc=True
        ),
    )
    ordered = frame.sort_values(TradeField.ID.value, kind="stable")
    return ordered[~ordered[TradeField.ID.value].duplicated(keep="first")]
