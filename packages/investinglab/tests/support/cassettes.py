"""Replay of recorded provider responses ("cassettes") with respx.

A cassette lives in ``tests/fixtures/cassettes/<provider>/<name>.json`` and is written by
``just record-fixtures`` (``scripts/record_fixtures.py``). It holds the REAL requests an
adapter sent for one platform request and the REAL responses the provider gave: short
excerpts kept to test the parsing rules, never synthetic prices.

Replaying matches every recorded exchange by URL and *exact* query parameters, so a change
in what the adapter sends fails the test instead of passing silently. Tests that move the
clock or the requested range use ``exact=False`` (URL only).
"""

from __future__ import annotations

import base64
import copy
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from investinglab.domain.fundamentals import StatementPeriod
from investinglab.domain.instruments import AssetClass
from investinglab.domain.money import Currency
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
    RatesRequest,
    StatementsRequest,
    TradesRequest,
    VintageMode,
)

if TYPE_CHECKING:
    import respx

__all__ = ["CASSETTES", "Cassette", "Exchange", "SplitsRequest", "load_cassette"]

CASSETTES = Path(__file__).resolve().parents[1] / "fixtures" / "cassettes"


@dataclass(frozen=True, slots=True)
class SplitsRequest:
    """A recorded request for an instrument's share splits (the port asks by symbol)."""

    symbol: str


@dataclass(frozen=True, slots=True)
class Exchange:
    """One recorded HTTP request and its response."""

    url: str
    params: dict[str, str]
    status: int
    payload: Any = None
    text: str | None = None
    content_type: str = "application/json"
    content: bytes | None = None
    """A file's bytes (a ZIP archive, a checksum), recorded in base64."""

    def response(self, payload: Any = None, text: str | None = None) -> httpx.Response:
        """The recorded response, or one with the same status and another body."""
        if payload is not None:
            return httpx.Response(self.status, json=payload)
        if self.content is not None and text is None:
            return httpx.Response(
                self.status, content=self.content, headers={"content-type": self.content_type}
            )
        body = text if text is not None else self.text
        if body is not None:
            return httpx.Response(
                self.status, text=body, headers={"content-type": self.content_type}
            )
        return httpx.Response(self.status, json=self.payload)


@dataclass(frozen=True, slots=True)
class Cassette:
    """Recorded exchanges for one platform request."""

    name: str
    recorded_at: datetime
    request: (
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
    exchanges: tuple[Exchange, ...]
    page_size: int | None = None
    """Page size the cassette was recorded with, when smaller than the provider's default."""

    @property
    def bars_request(self) -> BarsRequest:
        """The recorded request, which must be one for price bars."""
        assert isinstance(self.request, BarsRequest), f"{self.name} records an economic request"
        return self.request

    @property
    def economic_request(self) -> EconomicRequest:
        """The recorded request, which must be one for an economic series."""
        assert isinstance(self.request, EconomicRequest), f"{self.name} records no economic series"
        return self.request

    @property
    def rates_request(self) -> RatesRequest:
        """The recorded request, which must be one for holding rates."""
        assert isinstance(self.request, RatesRequest), f"{self.name} records no holding rates"
        return self.request

    @property
    def snapshot_request(self) -> MarketSnapshotRequest:
        """The recorded request, which must be one for a market snapshot."""
        assert isinstance(self.request, MarketSnapshotRequest), f"{self.name} records no snapshot"
        return self.request

    @property
    def ranking_request(self) -> MarketCapRequest:
        """The recorded request, which must be one for a market-cap ranking."""
        assert isinstance(self.request, MarketCapRequest), f"{self.name} records no ranking"
        return self.request

    @property
    def book_depth_request(self) -> BookDepthRequest:
        """The recorded request, which must be one for book depth."""
        assert isinstance(self.request, BookDepthRequest), f"{self.name} records no book depth"
        return self.request

    @property
    def positioning_request(self) -> PositioningRequest:
        """The recorded request, which must be one for positioning."""
        assert isinstance(self.request, PositioningRequest), f"{self.name} records no positioning"
        return self.request

    @property
    def trades_request(self) -> TradesRequest:
        """The recorded request, which must be one for trades."""
        assert isinstance(self.request, TradesRequest), f"{self.name} records no trades"
        return self.request

    @property
    def statements_request(self) -> StatementsRequest:
        """The recorded request, which must be one for financial statements."""
        assert isinstance(self.request, StatementsRequest), f"{self.name} records no statements"
        return self.request

    @property
    def profile_request(self) -> ProfileRequest:
        """The recorded request, which must be one for an issuer's profile."""
        assert isinstance(self.request, ProfileRequest), f"{self.name} records no profile"
        return self.request

    @property
    def splits_symbol(self) -> str:
        """The symbol of the recorded request, which must be one for share splits."""
        assert isinstance(self.request, SplitsRequest), f"{self.name} records no splits"
        return self.request.symbol

    def clock(self) -> datetime:
        """The recording time: the adapter must judge which bars were finished then."""
        return self.recorded_at

    def payload(self, index: int = 0) -> Any:
        """A deep copy of a recorded JSON body, to alter in robustness tests."""
        return copy.deepcopy(self.exchanges[index].payload)

    def text(self, index: int = 0) -> str:
        """A recorded text body (CSV, XML...), to alter in robustness tests."""
        body = self.exchanges[index].text
        assert body is not None, f"{self.name} exchange {index} has no text body"
        return body

    def play(
        self,
        router: respx.MockRouter,
        *,
        exact: bool = True,
        payload: Any = None,
        text: str | None = None,
    ) -> list[respx.Route]:
        """Register every exchange on ``router``, optionally answering another body."""
        routes = []
        for exchange in self.exchanges:
            route = (
                router.get(exchange.url, params__eq=exchange.params)
                if exact
                else router.get(exchange.url)
            )
            routes.append(route.mock(return_value=exchange.response(payload, text)))
        return routes


def _day(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)


def _reference_request(raw: dict[str, Any]) -> MarketSnapshotRequest | MarketCapRequest | None:
    """A recorded request for a whole market, if it is one."""
    dataset = raw.get("dataset")
    if dataset not in {"market_snapshot", "market_caps"}:
        return None
    asset_class, currency = AssetClass(raw["asset_class"]), Currency(raw["currency"])
    if dataset == "market_caps":
        return MarketCapRequest(asset_class, currency, int(raw["top"]))
    return MarketSnapshotRequest(asset_class, currency)


def _trades_request(raw: dict[str, Any]) -> TradesRequest | None:
    """A recorded request for the trades of a window, if it is one (moments, not days)."""
    if raw.get("dataset") != "trades":
        return None
    return TradesRequest(
        raw["symbol"],
        datetime.fromisoformat(raw["start"]),
        datetime.fromisoformat(raw["end"]),
        venue=raw["venue"],
    )


def _statements_request(raw: dict[str, Any]) -> StatementsRequest | None:
    """A recorded request for an issuer's statements, if it is one."""
    if raw.get("dataset") != "fundamentals":
        return None
    return StatementsRequest(
        raw["symbol"], StatementPeriod(raw["period"]), start=_day(raw["start"])
    )


def _splits_request(raw: dict[str, Any]) -> SplitsRequest | None:
    """A recorded request for an instrument's splits, if it is one."""
    return SplitsRequest(raw["symbol"]) if raw.get("dataset") == "splits" else None


def _profile_request(raw: dict[str, Any]) -> ProfileRequest | None:
    """A recorded request for an issuer's profile, if it is one."""
    if raw.get("dataset") != "profile":
        return None
    return ProfileRequest(raw["symbol"], int(raw["filings"]))


def _request(
    raw: dict[str, Any],
) -> (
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
):
    other = (
        _reference_request(raw)
        or _trades_request(raw)
        or _statements_request(raw)
        or _splits_request(raw)
        or _profile_request(raw)
    )
    if other is not None:
        return other
    start, end = _day(raw["start"]), _day(raw["end"])
    if raw.get("dataset") == "book_depth":
        return BookDepthRequest(
            raw["symbol"],
            venue=raw["venue"],
            start=start,
            end=end,
            frequency=Frequency(raw["frequency"]),
        )
    if raw.get("dataset") == "positioning":
        return PositioningRequest(
            raw["symbol"],
            venue=raw["venue"],
            start=start,
            end=end,
            frequency=Frequency(raw["frequency"]),
        )
    if "series_id" in raw:
        return EconomicRequest(
            raw["series_id"], start=start, end=end, mode=VintageMode(raw["mode"])
        )
    if "kind" in raw:
        return RatesRequest(
            raw["symbol"], RateKind(raw["kind"]), venue=raw["venue"], start=start, end=end
        )
    return BarsRequest(raw["symbol"], frequency=Frequency(raw["frequency"]), start=start, end=end)


def load_cassette(name: str) -> Cassette:
    """Load ``fixtures/cassettes/<name>.json`` (``name`` like ``"yahoo/san_mc_1d"``)."""
    raw = json.loads((CASSETTES / f"{name}.json").read_text(encoding="utf-8"))
    return Cassette(
        name=name,
        recorded_at=datetime.fromisoformat(raw["recorded_at"]),
        request=_request(raw["request"]),
        exchanges=tuple(
            Exchange(
                url=exchange["url"],
                params=exchange["params"],
                status=exchange["status"],
                payload=exchange.get("json"),
                text=exchange.get("text"),
                content_type=exchange.get("content_type", "application/json"),
                content=base64.b64decode(exchange["base64"]) if "base64" in exchange else None,
            )
            for exchange in raw["exchanges"]
        ),
        page_size=raw.get("page_size"),
    )
