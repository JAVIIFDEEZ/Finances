"""Test doubles for providers and stores. They serve SYNTHETIC series only."""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from investinglab.domain import (
    BOOK_DEPTH_FREQUENCIES,
    POSITIONING_FREQUENCIES,
    AssetClass,
    Frequency,
    PositioningField,
    RateKind,
    ShareSplits,
)
from investinglab.ports import (
    BarsRequest,
    BookDepthRequest,
    CachedBars,
    CachedEconomicSeries,
    Dataset,
    EconomicRequest,
    MarketCapRequest,
    MarketSnapshotRequest,
    PositioningRequest,
    ProfileRequest,
    ProviderCapabilities,
    RatesRequest,
    StatementsRequest,
    SymbolNotFoundError,
    TradesRequest,
    UnsupportedRequestError,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

    from investinglab.domain import (
        BookDepthSeries,
        EconomicSeries,
        FinancialStatements,
        FlowSeries,
        IssuerProfile,
        MarketCapRanking,
        MarketSnapshot,
        PositioningSeries,
        PriceSeries,
        RateSeries,
        TradeTape,
    )
    from investinglab.ports import ProviderError

BARS_CAPABILITIES = ProviderCapabilities(
    datasets=frozenset({Dataset.BARS}),
    asset_classes=frozenset(AssetClass),
    frequencies=frozenset(Frequency),
)
ECONOMIC_CAPABILITIES = ProviderCapabilities(datasets=frozenset({Dataset.ECONOMIC}))
FLOW_CAPABILITIES = ProviderCapabilities(
    datasets=frozenset({Dataset.FLOW}),
    asset_classes=frozenset(AssetClass),
    frequencies=frozenset(Frequency),
)
RATES_CAPABILITIES = ProviderCapabilities(
    datasets=frozenset({Dataset.HOLDING_RATES}), rate_kinds=frozenset(RateKind)
)
POSITIONING_CAPABILITIES = ProviderCapabilities(
    datasets=frozenset({Dataset.POSITIONING}),
    frequencies_by_dataset={Dataset.POSITIONING: frozenset(POSITIONING_FREQUENCIES)},
    positioning_fields=frozenset(PositioningField),
)
REFERENCE_CAPABILITIES = ProviderCapabilities(
    datasets=frozenset({Dataset.REFERENCE}), asset_classes=frozenset({AssetClass.CRYPTO})
)
BOOK_DEPTH_CAPABILITIES = ProviderCapabilities(
    datasets=frozenset({Dataset.BOOK_DEPTH}),
    frequencies_by_dataset={Dataset.BOOK_DEPTH: frozenset(BOOK_DEPTH_FREQUENCIES)},
    book_bands=frozenset({1.0, 2.0, 5.0}),
)
TRADES_CAPABILITIES = ProviderCapabilities(datasets=frozenset({Dataset.TRADES}))
FUNDAMENTALS_CAPABILITIES = ProviderCapabilities(datasets=frozenset({Dataset.FUNDAMENTALS}))
PROFILE_CAPABILITIES = ProviderCapabilities(datasets=frozenset({Dataset.PROFILE}))


@dataclass
class FakeBarsProvider:
    """Serves pre-built series; raises configured errors; records calls.

    With ``slice_requests`` it answers only the requested dates, like a real provider.
    """

    name: str
    series: Mapping[str, PriceSeries] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = BARS_CAPABILITIES
    delay: float = 0.0
    slice_requests: bool = False
    calls: list[BarsRequest] = field(default_factory=list)
    in_flight: int = 0
    max_in_flight: int = 0

    async def fetch_bars(self, request: BarsRequest) -> PriceSeries:
        self.calls.append(request)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            if request.symbol in self.errors:
                raise self.errors[request.symbol]
            if request.symbol not in self.series:
                raise SymbolNotFoundError(self.name, f"unknown symbol {request.symbol}")
            series = self.series[request.symbol]
            if self.slice_requests:
                return series.between(request.start, request.end)
            return series
        finally:
            self.in_flight -= 1


@dataclass
class FakeEconomicProvider:
    """Serves pre-built economic series."""

    name: str
    series: Mapping[str, EconomicSeries] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = ECONOMIC_CAPABILITIES
    calls: list[EconomicRequest] = field(default_factory=list)

    async def fetch_economic_series(self, request: EconomicRequest) -> EconomicSeries:
        self.calls.append(request)
        if request.series_id in self.errors:
            raise self.errors[request.series_id]
        if request.series_id not in self.series:
            raise SymbolNotFoundError(self.name, f"unknown series {request.series_id}")
        return self.series[request.series_id]


@dataclass
class FakeFlowProvider:
    """Serves pre-built flow by symbol; raises configured errors; records calls."""

    name: str
    flow: Mapping[str, FlowSeries] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = FLOW_CAPABILITIES
    calls: list[BarsRequest] = field(default_factory=list)

    async def fetch_flow(self, request: BarsRequest) -> FlowSeries:
        self.calls.append(request)
        if request.symbol in self.errors:
            raise self.errors[request.symbol]
        if request.symbol not in self.flow:
            raise SymbolNotFoundError(self.name, f"unknown symbol {request.symbol}")
        return self.flow[request.symbol]


@dataclass
class FakeRatesProvider:
    """Serves pre-built holding rates by symbol; raises configured errors; records calls."""

    name: str
    rates: Mapping[str, RateSeries] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = RATES_CAPABILITIES
    calls: list[RatesRequest] = field(default_factory=list)

    async def fetch_rates(self, request: RatesRequest) -> RateSeries:
        self.calls.append(request)
        if request.symbol in self.errors:
            raise self.errors[request.symbol]
        if request.symbol not in self.rates:
            raise SymbolNotFoundError(self.name, f"unknown symbol {request.symbol}")
        return self.rates[request.symbol]


@dataclass
class FakePositioningProvider:
    """Serves pre-built positioning by symbol; raises configured errors; records calls."""

    name: str
    series: Mapping[str, PositioningSeries] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = POSITIONING_CAPABILITIES
    calls: list[PositioningRequest] = field(default_factory=list)

    async def fetch_positioning(self, request: PositioningRequest) -> PositioningSeries:
        self.calls.append(request)
        if request.symbol in self.errors:
            raise self.errors[request.symbol]
        if request.symbol not in self.series:
            raise SymbolNotFoundError(self.name, f"unknown symbol {request.symbol}")
        return self.series[request.symbol]


@dataclass
class FakeReferenceProvider:
    """Serves a pre-built snapshot and ranking of the crypto market; records calls."""

    name: str
    snapshot: MarketSnapshot | None = None
    ranking: MarketCapRanking | None = None
    error: ProviderError | None = None
    capabilities: ProviderCapabilities = REFERENCE_CAPABILITIES
    calls: list[MarketSnapshotRequest | MarketCapRequest] = field(default_factory=list)

    async def fetch_market_snapshot(self, request: MarketSnapshotRequest) -> MarketSnapshot:
        self.calls.append(request)
        if self.error is not None:
            raise self.error
        if self.snapshot is None:
            raise SymbolNotFoundError(self.name, "no snapshot")
        return self.snapshot

    async def fetch_market_caps(self, request: MarketCapRequest) -> MarketCapRanking:
        self.calls.append(request)
        if self.error is not None:
            raise self.error
        if self.ranking is None:
            raise SymbolNotFoundError(self.name, "no ranking")
        return self.ranking.top(request.top) if len(self.ranking) > request.top else self.ranking


@dataclass
class FakeBookDepthProvider:
    """Serves pre-built book depth by symbol; raises configured errors; records calls."""

    name: str
    series: Mapping[str, BookDepthSeries] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = BOOK_DEPTH_CAPABILITIES
    calls: list[BookDepthRequest] = field(default_factory=list)

    async def fetch_book_depth(self, request: BookDepthRequest) -> BookDepthSeries:
        self.calls.append(request)
        if request.symbol in self.errors:
            raise self.errors[request.symbol]
        if request.symbol not in self.series:
            raise SymbolNotFoundError(self.name, f"unknown symbol {request.symbol}")
        return self.series[request.symbol]


@dataclass
class FakeTradeTapeProvider:
    """Serves pre-built tapes by symbol; raises configured errors; records calls."""

    name: str
    tapes: Mapping[str, TradeTape] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = TRADES_CAPABILITIES
    calls: list[TradesRequest] = field(default_factory=list)

    async def fetch_trades(self, request: TradesRequest) -> TradeTape:
        self.calls.append(request)
        if request.symbol in self.errors:
            raise self.errors[request.symbol]
        if request.symbol not in self.tapes:
            raise SymbolNotFoundError(self.name, f"unknown symbol {request.symbol}")
        return self.tapes[request.symbol]


@dataclass
class FakeFundamentalsProvider:
    """Serves pre-built statements by symbol; raises configured errors; records calls."""

    name: str
    statements: Mapping[str, FinancialStatements] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = FUNDAMENTALS_CAPABILITIES
    calls: list[StatementsRequest] = field(default_factory=list)
    splits: Mapping[str, ShareSplits] = field(default_factory=dict)
    split_calls: list[str] = field(default_factory=list)

    async def fetch_statements(self, request: StatementsRequest) -> FinancialStatements:
        self.calls.append(request)
        if request.symbol in self.errors:
            raise self.errors[request.symbol]
        if request.symbol not in self.statements:
            raise UnsupportedRequestError(self.name, f"no statements of {request.symbol}")
        return self.statements[request.symbol]

    async def fetch_splits(self, symbol: str) -> ShareSplits:
        self.split_calls.append(symbol)
        if symbol in self.errors:
            raise self.errors[symbol]
        if symbol in self.splits:
            return self.splits[symbol]
        if symbol not in self.statements:
            raise UnsupportedRequestError(self.name, f"no splits of {symbol}")
        return ShareSplits(symbol, self.statements[symbol].source)  # none


@dataclass
class FakeProfileProvider:
    """Serves pre-built profiles by symbol; raises configured errors; records calls."""

    name: str
    profiles: Mapping[str, IssuerProfile] = field(default_factory=dict)
    errors: Mapping[str, ProviderError] = field(default_factory=dict)
    capabilities: ProviderCapabilities = PROFILE_CAPABILITIES
    calls: list[ProfileRequest] = field(default_factory=list)

    async def fetch_profile(self, request: ProfileRequest) -> IssuerProfile:
        self.calls.append(request)
        if request.symbol in self.errors:
            raise self.errors[request.symbol]
        if request.symbol not in self.profiles:
            raise UnsupportedRequestError(self.name, f"no profile of {request.symbol}")
        return self.profiles[request.symbol]


@dataclass
class InMemoryStore:
    """Minimal SeriesStore keeping entries in dictionaries; records the calling threads."""

    now: datetime
    bars: dict[tuple[str, Frequency], CachedBars] = field(default_factory=dict)
    economic: dict[str, CachedEconomicSeries] = field(default_factory=dict)
    fail_reads: bool = False
    fail_writes: bool = False
    threads: list[str] = field(default_factory=list)

    def load_bars(self, request: BarsRequest) -> CachedBars | None:
        self._enter(write=False)
        return self.bars.get((request.symbol, request.frequency))

    def save_bars(self, series: PriceSeries, coverage: BarsRequest) -> None:
        self._enter(write=True)
        self.bars[series.symbol, series.frequency] = CachedBars(series, coverage, self.now)

    def load_economic(self, request: EconomicRequest) -> CachedEconomicSeries | None:
        self._enter(write=False)
        return self.economic.get(request.series_id)

    def save_economic(self, series: EconomicSeries, coverage: EconomicRequest) -> None:
        self._enter(write=True)
        self.economic[series.series_id] = CachedEconomicSeries(series, coverage, self.now)

    def _enter(self, *, write: bool) -> None:
        self.threads.append(threading.current_thread().name)
        if self.fail_writes if write else self.fail_reads:
            raise OSError("disk full" if write else "unreadable")
