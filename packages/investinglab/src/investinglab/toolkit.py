"""Public facade and composition root for notebooks and scripts (B1-T1).

One object gives access to the whole platform: download several series at once from every
configured source, build portfolios in a base currency, diagnose data quality against the
official calendars and write reports that already use the point-in-time risk-free rate::

    from investinglab.toolkit import Toolkit

    with Toolkit.from_settings() as tk:
        batch = tk.many(["SAN.MC", "ITX.MC", "IBE.MC"], start="2019-01-01")
        portfolio = tk.portfolio("Core", {"SAN.MC": 0.4, "ITX.MC": 0.3, "IBE.MC": 0.3})
        tk.report(portfolio).save("core.md")

:class:`Toolkit` is synchronous and works both in scripts and inside Jupyter (it runs the
asynchronous :class:`AsyncToolkit` on its own event-loop thread); use :class:`AsyncToolkit`
directly from async code. This module is the only place, besides the API's bootstrap,
where adapters are instantiated (ADR-0002).
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import threading
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, Self, Unpack

import numpy as np
import pandas as pd

from investinglab.adapters.calendars import ExchangeCalendarsAdapter
from investinglab.adapters.files import ImportSpec, SeriesImporter
from investinglab.adapters.http import RetryPolicy
from investinglab.adapters.providers.alternative_me import AlternativeMeProvider
from investinglab.adapters.providers.binance import BinanceProvider
from investinglab.adapters.providers.coinbase import CoinbaseProvider
from investinglab.adapters.providers.coingecko import CoinGeckoProvider
from investinglab.adapters.providers.deribit import DeribitProvider
from investinglab.adapters.providers.ecb import EcbProvider
from investinglab.adapters.providers.files import LocalFilesProvider
from investinglab.adapters.providers.kraken import KrakenProvider
from investinglab.adapters.providers.okx import OkxProvider
from investinglab.adapters.providers.sec import SecEdgarProvider
from investinglab.adapters.providers.yahoo import YahooFinanceProvider
from investinglab.adapters.storage import ParquetSeriesStore, PublishedFileCache
from investinglab.analytics.conformal import DEFAULT_ALPHA
from investinglab.analytics.direction import DEFAULT_HORIZON, DEFAULT_SEED
from investinglab.analytics.search import STRATEGIES, SearchDirection, StrategySpec
from investinglab.analytics.validation import GRID_POINTS, MAX_COMBOS
from investinglab.config.logging import get_logger
from investinglab.config.settings import Settings, get_settings
from investinglab.domain.card import Pillar, asset_card, pillars_for
from investinglab.domain.champions import champion_portfolio
from investinglab.domain.comparison import (
    COMPARISON_CONFIDENCE,
    COMPARISON_LEVEL,
    MAX_COMPARED,
    MIN_COMPARED,
    StrategyComparison,
    compare_strategies,
)
from investinglab.domain.confluence import timeframe_confluence
from investinglab.domain.conviction import ConvictionConfig, conviction_overlay
from investinglab.domain.copying import CopyResult, LeaderLog, copy_leader
from investinglab.domain.costs import Product, funding_per_bar, market_costs
from investinglab.domain.dossier import strategy_dossier
from investinglab.domain.errors import DomainError, InvalidSeriesError, InvestingLabError
from investinglab.domain.fundamentals import StatementPeriod
from investinglab.domain.incubation import (
    PROMISE_DAYS,
    IncubationFacts,
    IncubationPolicy,
    evaluate,
    first_bar_since,
    forward_comparison,
    incubation_facts,
)
from investinglab.domain.instruments import AssetClass
from investinglab.domain.laboratory import (
    LABORATORY_PRESETS,
    KeptStrategy,
    LaboratoryConfig,
    SearchRecord,
    laboratory,
)
from investinglab.domain.metrics import DEFAULT_CONFIDENCE_LEVELS
from investinglab.domain.money import Currency, CurrencyPair
from investinglab.domain.parameter_space import parameter_permutation
from investinglab.domain.patterns import price_patterns
from investinglab.domain.portfolio import Portfolio
from investinglab.domain.portfolio_incubation import judge_portfolio, portfolio_comparison
from investinglab.domain.predictions import forecast
from investinglab.domain.rate_series import RateKind
from investinglab.domain.retests import retest_cascade
from investinglab.domain.robustness import PRESETS, strategy_robustness
from investinglab.domain.series import MIN_OBSERVATIONS
from investinglab.domain.strategy import backtest_strategy, permutation_test, strategy_from_dict
from investinglab.domain.structure import price_structure
from investinglab.domain.technical import technical_indicators
from investinglab.domain.time import Frequency
from investinglab.domain.valuation import valuation
from investinglab.ports.fundamentals import StatementsRequest
from investinglab.ports.market_data import (
    BarsRequest,
    BookDepthRequest,
    Dataset,
    EconomicRequest,
    PositioningRequest,
    RatesRequest,
    TradesRequest,
    VintageMode,
)
from investinglab.ports.profile import ProfileRequest
from investinglab.ports.reference import MarketCapRequest, MarketSnapshotRequest
from investinglab.reporting.options import ReportOptions
from investinglab.services.fx import FX_LOOKBACK, CurrencyService
from investinglab.services.heartbeat import CHECK_TIMEOUT, check_sources
from investinglab.services.market_data import DataUnavailableError, MarketDataService
from investinglab.services.predictions import settle_due
from investinglab.services.quality import DataQualityService
from investinglab.services.registry import ProviderRegistry
from investinglab.services.risk_free import RiskFreeRateService

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
    from concurrent.futures import Future
    from pathlib import Path
    from types import TracebackType

    from investinglab.analytics.search import Generation
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.book_depth import BookDepthSeries
    from investinglab.domain.card import AssetCard
    from investinglab.domain.champions import ChampionPortfolio
    from investinglab.domain.confluence import TimeframeConfluence
    from investinglab.domain.conviction import ConvictionOverlay
    from investinglab.domain.costs import MarketCosts
    from investinglab.domain.dossier import StrategyDossier
    from investinglab.domain.economic import EconomicSeries
    from investinglab.domain.flow import FlowSeries
    from investinglab.domain.fundamentals import FinancialStatements, ShareSplits
    from investinglab.domain.heartbeat import SourceHeartbeat
    from investinglab.domain.incubation import IncubationVerdict
    from investinglab.domain.issuer import IssuerProfile
    from investinglab.domain.laboratory import Laboratory
    from investinglab.domain.market_reference import MarketCapRanking, MarketSnapshot
    from investinglab.domain.metrics import RiskMetrics
    from investinglab.domain.parameter_space import ParameterPermutation
    from investinglab.domain.patterns import PricePatterns
    from investinglab.domain.portfolio import RebalancePolicy
    from investinglab.domain.portfolio_incubation import (
        PortfolioIncubationPlan,
        PortfolioIncubationVerdict,
    )
    from investinglab.domain.positioning import PositioningSeries
    from investinglab.domain.predictions import DirectionForecast
    from investinglab.domain.quality import DataQualityReport
    from investinglab.domain.rate_series import RateSeries
    from investinglab.domain.retests import Retest, RetestCascade
    from investinglab.domain.robustness import StrategyRobustness
    from investinglab.domain.series import PriceSeries
    from investinglab.domain.strategy import PermutationTest
    from investinglab.domain.structure import PriceStructure
    from investinglab.domain.tape import TradeTape
    from investinglab.domain.technical import TechnicalIndicators
    from investinglab.domain.valuation import Valuation
    from investinglab.ports.market_data import ProviderCapabilities
    from investinglab.ports.predictions import PredictionStore
    from investinglab.reporting.markdown import MarkdownReport
    from investinglab.reporting.options import ReportSettings
    from investinglab.services.market_data import BatchResult
    from investinglab.services.predictions import Settlement
    from investinglab.services.registry import AnyProvider

__all__ = ["AsyncToolkit", "Toolkit"]

log = get_logger(__name__)

type DateLike = date | datetime | pd.Timestamp | str | None
type RemoteProvider = (
    EcbProvider
    | SecEdgarProvider
    | YahooFinanceProvider
    | BinanceProvider
    | KrakenProvider
    | CoinbaseProvider
    | OkxProvider
    | DeribitProvider
    | AlternativeMeProvider
    | CoinGeckoProvider
)


def _as_date(value: DateLike) -> date | None:
    return None if value is None else pd.Timestamp(value).date()


def _in_zone(moment: pd.Timestamp, timezone: str) -> pd.Timestamp:
    """``moment``, read in ``timezone`` if it has none (the market's day, for a date)."""
    if moment.tzinfo is not None:
        return moment
    return moment.tz_localize(timezone, ambiguous=True, nonexistent="shift_forward")


def _as_moment(value: DateLike) -> datetime | None:
    """A moment in time, timezone-aware: one without a timezone is read as UTC."""
    if value is None:
        return None
    stamp = pd.Timestamp(value)
    aware = stamp.tz_localize(UTC) if stamp.tzinfo is None else stamp
    return aware.to_pydatetime()


CONFLUENCE_FRAMES: Final = (Frequency.DAY_1, Frequency.WEEK_1, Frequency.MONTH_1)
"""Frames read by default: every source serves daily bars, and the other two derive from them."""

CONFLUENCE_HISTORY: Final[dict[Frequency, timedelta]] = {
    Frequency.MINUTE_15: timedelta(days=21),
    Frequency.MINUTE_30: timedelta(days=40),
    Frequency.HOUR_1: timedelta(days=75),
    Frequency.HOUR_4: timedelta(days=300),
    Frequency.DAY_1: timedelta(days=450),
    Frequency.WEEK_1: timedelta(days=6 * 366),
    Frequency.MONTH_1: timedelta(days=12 * 366),
}
"""Frames the confluence can read, with the history fetched for each.

About 300 bars of an exchange with a short session (more of a market that never closes), so
that the panel's averages have settled; within what the sources keep of each frequency.
"""

CARD_HISTORY: Final = timedelta(days=3 * 366)
"""Daily bars a card reads its risk, structure and data quality from: three years."""

CARD_FUNDING: Final = timedelta(days=90)
"""Funding payments a card reads: a quarter."""

CARD_POSITIONING: Final = timedelta(days=30)
"""Daily positioning a card reads; the change of the open interest is measured over it."""

_SPOT_PAIR: Final = re.compile(r"^([A-Z0-9]{2,15})/([A-Z0-9]{2,10})$")
_INVERSE_QUOTE: Final = "USD"
"""Quote of the pairs whose perpetual is inverse: settled in the base asset, not in dollars."""


def _perpetual_of(symbol: str) -> str | None:
    """The perpetual swap of a venue's spot pair.

    The linear swap settled in the quote asset (``BTC/USDT`` → ``BTC/USDT:USDT``); for a pair
    in US dollars, the inverse swap settled in the base asset (``BTC/USD`` → ``BTC/USD:BTC``),
    since the venues list no swap settled in dollars. ``None`` for any other notation: a
    symbol that does not name its quote asset does not say which swap is its own.
    """
    pair = _SPOT_PAIR.match(symbol)
    if pair is None:
        return None
    base, quote = pair[1], pair[2]
    return f"{base}/{quote}:{base if quote == _INVERSE_QUOTE else quote}"


def _check_incubated(frequency: Frequency) -> None:
    """Incubation reads a daily equity: bars of a day or less."""
    if not (frequency is Frequency.DAY_1 or frequency.is_intraday):
        raise DomainError(
            f"incubation reads a daily equity: bars of a day or less, not {frequency}"
        )


@dataclass(frozen=True, slots=True)
class _Costs:
    """What the caller says of their orders' costs, over the profile's."""

    taxable: bool | None
    commission_bps: float | None
    minimum_commission: float | None
    slippage_bps: float | None


@dataclass(frozen=True, slots=True)
class _MarketRun:
    """What a backtest on a market needs: what :meth:`AsyncToolkit._market_run` prepares."""

    strategy: StrategySpec
    series: PriceSeries
    costs: MarketCosts
    funding: pd.Series | None
    trade_from: pd.Timestamp | None


@dataclass(frozen=True, slots=True)
class _ForwardRun:
    """A strategy fixed at ``fixed``, ready to be traded forward on its market's bars."""

    series: PriceSeries
    spec: StrategySpec
    market: MarketCosts
    funding: pd.Series | None
    initial_capital: float
    trade_from: pd.Timestamp | None
    fixed: pd.Timestamp
    judged: pd.Timestamp

    @property
    def periods_per_year(self) -> float:
        """Its market's sessions in a year."""
        return float(self.series.instrument.schedule.sessions_per_year)

    def result(self) -> BacktestResult | None:
        """Its backtest traded from the first bar since it was fixed.

        ``None`` until it has the bars a backtest needs (:data:`MIN_OBSERVATIONS`): one or
        two bars are not a record yet, and what they did is judged once there are more (a
        decay is dated at the bar where it happened).
        """
        if self.trade_from is None:
            return None
        if int((self.series.bars.index >= self.trade_from).sum()) < MIN_OBSERVATIONS:
            return None
        return backtest_strategy(
            self.series,
            self.spec,
            costs=self.market,
            initial_capital=self.initial_capital,
            funding=self.funding,
            trade_from=self.trade_from,
        )


def _strategy(strategy: StrategySpec | Mapping[str, Any] | str) -> StrategySpec:
    """A strategy from itself, its JSON form or a name (a classic or one of the library)."""
    if isinstance(strategy, StrategySpec):
        return strategy
    if isinstance(strategy, str):
        found = STRATEGIES.get(strategy)
        if found is None:
            raise DomainError(f"Unknown strategy {strategy!r}; known: {sorted(STRATEGIES)}")
        return found.spec
    return strategy_from_dict(strategy)


WARMUP: Final[dict[Frequency, timedelta]] = {
    Frequency.DAY_1: timedelta(days=400),
    Frequency.WEEK_1: timedelta(days=5 * 366),
    Frequency.MONTH_1: timedelta(days=20 * 366),
    Frequency.QUARTER_1: timedelta(days=40 * 366),
    Frequency.YEAR_1: timedelta(days=60 * 366),
}
"""History fetched before the start so that the indicators are warm at the first date shown.

The patterns use it too: an order block or a swing set up before the start counts after it.

About 250 bars, enough for a 200-bar average or a triple exponential average. Intraday bars
get none: providers keep little intraday history, so their warm-up shows.
"""


def _remote_providers(
    config: Settings, registry: ProviderRegistry, *, cache: bool = True
) -> list[RemoteProvider]:
    """Default remote providers, in order, except those a caller's provider replaces.

    The ECB comes first: its reference rates are the official daily fixings of the euro
    and it only serves currency pairs and euro rates. SEC EDGAR, when the settings say who
    asks it (``sec_user_agent``), gives the statements of the issuers with a US ticker as they
    were filed, with the day (ADR-0085), before Yahoo's. Yahoo serves every other symbol of
    its own notation (``SAN.MC``, ``^GSPC``, ``BTC-USD``...). The venues serve theirs:
    the spot pairs written ``BASE/QUOTE`` come from Binance, with their trade flow, and fall
    back on Kraken (its last 720 bars) and Coinbase, which also list the pairs in dollars and
    euros. The funding of perpetual swaps written ``BASE/QUOTE:SETTLE`` comes from OKX's
    API, up to date, and from Binance's monthly dumps, which keep the whole history
    (ADR-0032, ADR-0041); Deribit adds the hourly funding of its perpetuals in dollars and
    USDC; ``venue`` picks one. alternative.me
    publishes the crypto Fear & Greed Index (``FNG``), and CoinGecko the size, dominance and
    ranking of the crypto market (ADR-0045).

    With ``cache``, Binance keeps the dump files it verifies under
    ``<cache_dir>/dumps/binance`` and reads them from there while they are not published
    again (ADR-0043).
    """
    retry = RetryPolicy(max_attempts=config.http_max_attempts)
    timeout = config.http_timeout_seconds
    dumps = PublishedFileCache(config.effective_cache_dir / "dumps" / "binance") if cache else None
    agent = config.sec_user_agent
    factories: dict[str, Callable[[], RemoteProvider]] = {
        "ecb": lambda: EcbProvider(timeout=timeout, retry=retry),
        **(
            {}
            if agent is None
            else {
                "sec": lambda: SecEdgarProvider(
                    agent.get_secret_value(), timeout=timeout, retry=retry
                )
            }
        ),
        "yahoo": lambda: YahooFinanceProvider(timeout=timeout, retry=retry),
        "binance": lambda: BinanceProvider(timeout=timeout, retry=retry, dump_cache=dumps),
        "kraken": lambda: KrakenProvider(timeout=timeout, retry=retry),
        "coinbase": lambda: CoinbaseProvider(timeout=timeout, retry=retry),
        "okx": lambda: OkxProvider(timeout=timeout, retry=retry),
        "deribit": lambda: DeribitProvider(timeout=timeout, retry=retry),
        "alternative_me": lambda: AlternativeMeProvider(timeout=timeout, retry=retry),
        "coingecko": lambda: CoinGeckoProvider(
            api_key=config.coingecko_api_key, timeout=timeout, retry=retry
        ),
    }
    return [build() for name, build in factories.items() if name not in registry]


FUNDING_ORDER: Final = ("okx", "binance", "deribit")
"""Venues asked for funding when none is named: OKX's API is up to date, and Binance's
monthly dumps (published once each month ends) add the history OKX does not keep. Deribit
comes last: its funding accrues every hour, a different period from the others' payments, so
it answers when named (``venue="deribit"``) or when they cannot."""


POSITIONING_ORDER: Final = ("okx", "binance")
"""Venues asked for positioning when none is named: OKX's API is up to date and says when a
range starts before what it keeps; Binance's daily dumps keep 5-minute snapshots since 2021."""

POSITIONING_DAYS: Final = 30
"""Days of positioning read when no start is given."""

BOOK_DEPTH_DAYS: Final = 7
"""Days of book depth read when no start is given (a day of Binance's dumps is ~560 kB)."""

TRADES_WINDOW: Final = timedelta(minutes=15)
"""The window of trades read when no start is given (a busy pair prints thousands a minute)."""


def _prefer_fresh_funding(registry: ProviderRegistry) -> None:
    """Ask the up-to-date sources of funding and positioning first, among those registered."""
    registered = set(registry.names)
    order = [name for name in FUNDING_ORDER if name in registered]
    with contextlib.suppress(DomainError):  # a caller's provider of that name may serve no rates
        registry.prefer_rates(order, kind=RateKind.FUNDING)
    order = [name for name in POSITIONING_ORDER if name in registered]
    with contextlib.suppress(DomainError):  # ...or no positioning
        registry.prefer_positioning(order)


class AsyncToolkit:
    """Asynchronous facade over the market-data, currency, risk-free and quality services.

    Build it with :meth:`from_settings`; the constructor is for tests and custom wiring.
    """

    def __init__(
        self,
        *,
        registry: ProviderRegistry,
        market_data: MarketDataService,
        currency: CurrencyService,
        risk_free: RiskFreeRateService,
        quality: DataQualityService,
        importer: SeriesImporter | None = None,
        closeables: Sequence[object] = (),
    ) -> None:
        self._registry = registry
        self._market_data = market_data
        self._currency = currency
        self._risk_free = risk_free
        self._quality = quality
        self._importer = importer or SeriesImporter()
        self._closeables = tuple(closeables)

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        providers: Iterable[AnyProvider] = (),
        cache: bool = True,
    ) -> AsyncToolkit:
        """Wire every adapter from the configuration (``INVESTINGLAB_*`` variables).

        Providers are tried in this order: the ``providers`` given here, the user's own
        files (``local_data_dir``) and then, unless ``offline`` is set, the ECB (euro
        reference rates, €STR), Yahoo Finance, Binance, Kraken and Coinbase (spot pairs and
        their flow), OKX (funding of perpetual swaps) and alternative.me (crypto Fear & Greed).

        Args:
            settings: Configuration; the process-wide settings by default.
            providers: Extra providers, registered first (highest priority).
            cache: Keep downloaded data in the local cache: bars and economic series in
                Parquet, and the verified dump files of Binance as published.
        """
        config = settings or get_settings()
        registry = ProviderRegistry()
        for provider in providers:
            registry.register(provider)
        if config.local_data_dir is not None:
            registry.register(LocalFilesProvider(config.local_data_dir))
        remote = [] if config.offline else _remote_providers(config, registry, cache=cache)
        for provider in remote:
            registry.register(provider)
        _prefer_fresh_funding(registry)
        store = ParquetSeriesStore(config.effective_cache_dir) if cache else None
        market_data = MarketDataService(
            registry, store=store, max_concurrency=config.max_concurrency
        )
        return cls(
            registry=registry,
            market_data=market_data,
            currency=CurrencyService(market_data),
            risk_free=RiskFreeRateService(market_data),
            quality=DataQualityService(ExchangeCalendarsAdapter()),
            closeables=[*(p for p in providers if hasattr(p, "aclose")), *remote],
        )

    @property
    def providers(self) -> tuple[str, ...]:
        """Names of the registered providers."""
        return self._registry.names

    def provider_capabilities(self) -> dict[str, ProviderCapabilities]:
        """What each registered provider can serve, in order of preference."""
        return self._registry.capabilities()

    async def check_sources(self, *, within: float = CHECK_TIMEOUT) -> tuple[SourceHeartbeat, ...]:
        """Ask every registered source its canary, past every cache, and say how it went.

        Example: ``tk.check_sources()`` gives one heartbeat per remote source: whether it
        answered, in how long, and the instant of its latest observation (ADR-0047). A local
        source, without a canary, is not checked.
        """
        return await check_sources(self._registry.providers, within=within)

    # ── Data ─────────────────────────────────────────────────────────

    async def series(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        refresh: bool = False,
    ) -> PriceSeries:
        """One price series, from the cache or the first provider able to serve it.

        Raises:
            DataUnavailableError: If no provider could deliver it.
        """
        request = BarsRequest(symbol, Frequency(frequency), _as_date(start), _as_date(end))
        return await self._market_data.get_bars(request, refresh=refresh)

    async def many(
        self,
        symbols: Iterable[str],
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        refresh: bool = False,
    ) -> BatchResult[PriceSeries]:
        """Several series downloaded concurrently; failures never abort the batch (B1-T1 §4.2)."""
        requests = [
            BarsRequest(symbol, Frequency(frequency), _as_date(start), _as_date(end))
            for symbol in symbols
        ]
        return await self._market_data.get_many_bars(requests, refresh=refresh)

    async def economic(
        self,
        series_id: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        mode: VintageMode | str = VintageMode.FIRST_RELEASE,
        refresh: bool = False,
    ) -> EconomicSeries:
        """An economic series with its publication dates (point-in-time by default).

        Example: ``tk.economic("FNG", start="2026-01-01")`` is the crypto Fear & Greed Index.

        Raises:
            DataUnavailableError: If no provider could deliver it.
        """
        request = EconomicRequest(series_id, _as_date(start), _as_date(end), VintageMode(mode))
        return await self._market_data.get_economic_series(request, refresh=refresh)

    async def technical(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        names: Iterable[str] | None = None,
        parameters: Mapping[str, Mapping[str, float]] | None = None,
    ) -> TechnicalIndicators:
        """Technical indicators of a symbol's bars from ``start`` (ADR-0034).

        For daily and coarser bars, :data:`WARMUP` of earlier history is fetched too, so
        that the indicators are already defined at ``start``; the result starts at ``start``.

        Args:
            symbol: Any symbol (``SAN.MC``, ``^GSPC``, ``EURUSD=X``, ``BTC/USDT``).
            start: First date shown.
            end: Last date shown.
            frequency: Bar frequency.
            names: Indicators of the catalogue to compute (all by default).
            parameters: Parameters by indicator (each one's defaults otherwise).

        Raises:
            DataUnavailableError: If no provider could deliver the bars.
            DomainError: An unknown indicator or invalid parameters.
        """
        series, first = await self._with_history(symbol, start, end, frequency)
        indicators = technical_indicators(series, names, parameters)
        return indicators if first is None else indicators.between(first, None)

    async def patterns(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        names: Iterable[str] | None = None,
        parameters: Mapping[str, Mapping[str, float]] | None = None,
    ) -> PricePatterns:
        """Price patterns of a symbol's bars from ``start`` (ADR-0035).

        For daily and coarser bars, :data:`WARMUP` of earlier history is fetched too, so that
        what the bars before ``start`` set up (an order block, the swing of a sweep or of a
        Fibonacci zone) counts from ``start``; the result starts at ``start``. The session
        patterns need intraday bars.

        Args:
            symbol: Any symbol (``SAN.MC``, ``^GSPC``, ``EURUSD=X``, ``BTC/USDT``).
            start: First date shown.
            end: Last date shown.
            frequency: Bar frequency.
            names: Patterns of the catalogue to evaluate (all by default).
            parameters: Parameters by pattern (each one's defaults otherwise).

        Raises:
            DataUnavailableError: If no provider could deliver the bars.
            DomainError: An unknown pattern or invalid parameters.
        """
        series, first = await self._with_history(symbol, start, end, frequency)
        found = price_patterns(series, names, parameters)
        return found if first is None else found.between(first, None)

    async def structure(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
    ) -> PriceStructure:
        """Support and resistance, divergences and Fibonacci levels of a symbol (ADR-0036).

        The structure of the bars shown, as of the last one: no earlier history is fetched,
        so the levels are those of the period asked for.

        Args:
            symbol: Any symbol (``SAN.MC``, ``^GSPC``, ``EURUSD=X``, ``BTC/USDT``).
            start: First date.
            end: Last date.
            frequency: Bar frequency.

        Raises:
            DataUnavailableError: If no provider could deliver the bars.
        """
        series = await self.series(symbol, start=start, end=end, frequency=Frequency(frequency))
        return price_structure(series)

    async def confluence(
        self,
        symbol: str,
        *,
        frames: Iterable[Frequency | str] | None = None,
        end: DateLike = None,
    ) -> TimeframeConfluence:
        """The signal panel and the trend of a symbol on several timeframes (ADR-0038).

        The daily, weekly and monthly frames come from one download of daily bars (the
        coarser two are aggregated from it, so the three share source and adjustment); each
        intraday frame is asked of the sources. A frame nobody serves, or without bars in
        the dates read, is reported as such and the rest are still read.

        Args:
            symbol: Any symbol (``SAN.MC``, ``^GSPC``, ``EURUSD=X``, ``BTC/USDT``).
            frames: Frames to read, among those of :data:`CONFLUENCE_HISTORY`; daily, weekly
                and monthly by default.
            end: Last date read (today by default).

        Raises:
            DataUnavailableError: If no provider could deliver the bars of any frame.
            DomainError: A frame that cannot be read, or none at all.
        """
        wanted = sorted(
            {Frequency(frame) for frame in (CONFLUENCE_FRAMES if frames is None else frames)},
            key=lambda frame: frame.rank,
        )
        unknown = [frame.value for frame in wanted if frame not in CONFLUENCE_HISTORY]
        if unknown or not wanted:
            allowed = [frame.value for frame in CONFLUENCE_HISTORY]
            raise DomainError(f"Frames {unknown} cannot be read; choose among {allowed}")
        last = _as_date(end) or datetime.now(UTC).date()
        coarse = [frame for frame in wanted if not frame.is_intraday]
        history = {frame: CONFLUENCE_HISTORY[frame] for frame in wanted if frame.is_intraday}
        if coarse:
            history[Frequency.DAY_1] = max(CONFLUENCE_HISTORY[frame] for frame in coarse)

        async def fetch(frequency: Frequency) -> PriceSeries | InvestingLabError:
            try:
                return await self.series(
                    symbol, start=last - history[frequency], end=end, frequency=frequency
                )
            except (DataUnavailableError, InvalidSeriesError) as error:
                return error  # nobody serves it, or it has no bars in these dates

        answers = dict(
            zip(history, await asyncio.gather(*(fetch(f) for f in history)), strict=True)
        )
        failures = [a for a in answers.values() if isinstance(a, InvestingLabError)]
        if len(failures) == len(answers):
            unavailable = (f for f in failures if isinstance(f, DataUnavailableError))
            raise next(unavailable, failures[0])
        found: dict[Frequency, PriceSeries | None] = {}
        for frame in wanted:
            base = answers[frame if frame.is_intraday else Frequency.DAY_1]
            if isinstance(base, InvestingLabError):
                found[frame] = None
            elif frame.is_intraday or frame is Frequency.DAY_1:
                found[frame] = base
            else:
                found[frame] = base.resample(frame)
        derived = [frame for frame in coarse if frame is not Frequency.DAY_1]
        return timeframe_confluence(found, derived=derived)

    async def card(self, symbol: str, *, end: DateLike = None) -> AssetCard:
        """The card of a symbol: what each pillar of its asset class says (ADR-0040).

        Every instrument has a technical reading (its timeframes and price structure), a
        risk profile and the quality of its data, over three years of daily bars; a share
        also has its issuer's last annual accounts public by ``end`` (ADR-0082), and a crypto
        pair its perpetual swap: a quarter of funding and a month of daily positioning. A
        pillar whose data no source serves is reported as unread and the rest are still
        read.

        Args:
            symbol: Any symbol (``SAN.MC``, ``^GSPC``, ``EURUSD=X``, ``BTC/USDT``).
            end: Last date read (today by default).

        Raises:
            DataUnavailableError: If no provider could deliver its daily bars.
        """
        last = _as_date(end) or datetime.now(UTC).date()
        series = await self.series(symbol, start=last - CARD_HISTORY, end=end)

        async def frames() -> TimeframeConfluence | None:
            try:
                return await self.confluence(symbol, end=end)
            except (DataUnavailableError, DomainError):
                return None

        wanted = {spec.pillar for spec in pillars_for(series.asset_class)}
        swap = _perpetual_of(series.symbol) if Pillar.DERIVATIVES in wanted else None

        async def funding() -> RateSeries | None:
            if swap is None:
                return None
            try:
                return await self.holding_rates(swap, start=last - CARD_FUNDING, end=end)
            except (DataUnavailableError, InvalidSeriesError):
                return None

        async def positioning() -> PositioningSeries | None:
            if swap is None:
                return None
            try:
                return await self.positioning(
                    swap, start=last - CARD_POSITIONING, end=end, frequency=Frequency.DAY_1
                )
            except (DataUnavailableError, InvalidSeriesError):
                return None

        async def accounts() -> FinancialStatements | None:
            if Pillar.FUNDAMENTALS not in wanted:
                return None
            try:
                statements = await self.statements(symbol)
            except DataUnavailableError:
                return None
            return statements.known_on(last)  # never before they were public

        confluence, rates, standing, published = await asyncio.gather(
            frames(), funding(), positioning(), accounts()
        )
        return asset_card(
            series,
            confluence=confluence,
            structure=price_structure(series),
            quality=self.quality(series),
            funding=rates,
            positioning=standing,
            statements=published,
        )

    async def backtest(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
    ) -> BacktestResult:
        """Backtest a strategy on a symbol with the costs of its market (ADR-0051).

        The bars from :data:`WARMUP` before ``start`` warm the indicators up, so that the
        first signals are already informed; the strategy trades from ``start``. The costs are
        the profile's: its commission (yours if given), its tax on each day's purchases and
        the borrow of a short; a perpetual's funding is downloaded from its venue and paid
        bar by bar, and the backtest ends at the last bar whose funding has settled.

        Example: ``tk.backtest("SAN.MC", "sma_crossover", start="2021-01-01")``.

        Args:
            symbol: Any symbol (``SAN.MC``, ``^GSPC``, ``BTC/USDT``).
            strategy: A strategy, its JSON form, or the name of a classic or of the library
                (:data:`~investinglab.analytics.search.STRATEGIES`).
            start: First date traded.
            end: Last date traded.
            frequency: Bar frequency.
            profile: A cost profile (``XMAD``, ``binance-usdm``...); where it trades by default.
            taxable: Whether its purchases pay the market's tax, if not presumed right.
            commission_bps: Your broker's commission.
            minimum_commission: Your broker's minimum per order.
            slippage_bps: Your estimate of half the spread plus the impact.
            initial_capital: Equity before the first bar, in the instrument's currency.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: An invalid strategy, an unknown profile, or a market it cannot trade.
        """
        run = await self._market_run(
            symbol,
            strategy,
            start=start,
            end=end,
            frequency=frequency,
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
        )
        return await asyncio.to_thread(  # bar by bar: off the event loop
            backtest_strategy,
            run.series,
            run.strategy,
            costs=run.costs,
            initial_capital=initial_capital,
            funding=run.funding,
            trade_from=run.trade_from,
        )

    async def compare(
        self,
        symbol: str,
        strategies: Sequence[StrategySpec | Mapping[str, Any] | str],
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        level: float = COMPARISON_LEVEL,
        confidence: float = COMPARISON_CONFIDENCE,
    ) -> StrategyComparison:
        """Compare two to four strategies on the same bars with the same costs (ADR-0080).

        Each one is backtested as :meth:`backtest` does, on one download of the bars, and
        each pair is compared: the correlation of their returns, the difference of their
        Sharpe ratios with its interval (Ledoit and Wolf's paired test) and its p-value
        corrected by Holm for the pairs tested together. A strategy leads only when it beats
        every other one beyond noise.

        Example: ``tk.compare("SAN.MC", ["sma_crossover", "rsi_reversion"]).leader``.

        Args:
            symbol: The instrument they trade.
            strategies: Two to four different strategies, as :meth:`backtest` takes them.
            start: First date traded.
            end: Last date traded.
            frequency: Bar frequency.
            profile: The market's cost profile, as :meth:`backtest`.
            taxable: As :meth:`backtest`.
            commission_bps: As :meth:`backtest`.
            minimum_commission: As :meth:`backtest`.
            slippage_bps: As :meth:`backtest`.
            initial_capital: Equity before the first bar of each.
            level: The probability of any false "A beats B" allowed across the pairs.
            confidence: Level of each difference's interval.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: As :meth:`backtest`, too few or too many strategies, or one twice.
        """
        specs = [_strategy(strategy) for strategy in strategies]
        if not MIN_COMPARED <= len(specs) <= MAX_COMPARED:
            raise DomainError(
                f"A comparison takes {MIN_COMPARED} to {MAX_COMPARED} strategies, got {len(specs)}"
            )
        if len({spec.definition_hash for spec in specs}) < len(specs):
            raise DomainError("The same strategy cannot be compared with itself")
        run = await self._market_run(
            symbol,
            specs[0],
            start=start,
            end=end,
            frequency=frequency,
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
        )

        def backtests() -> list[BacktestResult]:
            return [
                backtest_strategy(
                    run.series,
                    spec,
                    costs=run.costs,
                    initial_capital=initial_capital,
                    funding=run.funding,
                    trade_from=run.trade_from,
                )
                for spec in specs
            ]

        results = await asyncio.to_thread(backtests)  # bar by bar: off the event loop
        return compare_strategies(results, level=level, confidence=confidence)

    async def copy_leader(
        self,
        symbol: str,
        log: LeaderLog,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        delays: int = 5,
    ) -> CopyResult:
        """What copying a leader's trades in ``symbol`` would have earned (ADR-0062).

        Each trade is copied at the open of the first bar after it was published, and then
        up to ``delays`` bars late, with the costs of the market like any backtest: the
        result says what the leader earned at their prices and what the bars, the costs and
        each bar of delay took from it.

        Example: ``tk.copy_leader("BTC/USDT", log, delays=3)``.

        Args:
            symbol: The instrument the leader traded.
            log: The leader's trades in it.
            start: First date of the bars (the day of the leader's first trade by default).
            end: Last date of the bars.
            frequency: Daily or intraday bars.
            profile: A cost profile (``XMAD``, ``binance-spot``...); where it trades by default.
            taxable: Whether its purchases pay the market's tax, if not presumed right.
            commission_bps: Your broker's commission.
            minimum_commission: Your broker's minimum per order.
            slippage_bps: Your estimate of half the spread plus the impact.
            initial_capital: Equity before the first bar, in the instrument's currency.
            delays: The longest delay to measure, in bars.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: Coarser bars than daily, no trade during the bars, or a market it
                cannot trade.
        """
        first = start if start is not None else log.trades[0].executed_at.date()
        series = await self.series(symbol, start=first, end=end, frequency=frequency)
        series, market, funding = await self._market(
            series,
            profile,
            _Costs(taxable, commission_bps, minimum_commission, slippage_bps),
            end,
        )
        return await asyncio.to_thread(  # bar by bar, once per delay: off the event loop
            copy_leader,
            series,
            log,
            delays=delays,
            costs=market,
            initial_capital=initial_capital,
            funding=funding,
        )

    async def permutation_test(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        permutations: int = 200,
        seed: int = 42,
    ) -> PermutationTest:
        """Whether a strategy needs the order its history happened in (ADR-0053).

        The same backtest as :meth:`backtest` (warm-up, costs, funding), then again on
        ``permutations`` shuffles of its bars, each with its own shape and every cost on its
        date: a low ``p_value`` says the result comes from the order of the moves, not from
        the drift and the volatility of the period. One backtest per shuffle: hundreds.

        Example: ``tk.permutation_test("BTC/USDT", "ema_trend", start="2022-01-01")``.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: As :meth:`backtest`, or fewer than one permutation.
        """
        run = await self._market_run(
            symbol,
            strategy,
            start=start,
            end=end,
            frequency=frequency,
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
        )
        return await asyncio.to_thread(
            permutation_test,
            run.series,
            run.strategy,
            costs=run.costs,
            initial_capital=initial_capital,
            funding=run.funding,
            trade_from=run.trade_from,
            permutations=permutations,
            seed=seed,
        )

    async def robustness(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        preset: str = "balanced",
    ) -> StrategyRobustness:
        """Every robustness control of a strategy and its verdict (ADR-0055).

        The same backtest as :meth:`backtest` (warm-up, costs, funding), then its
        neighbours (for the PBO and the deflated Sharpe), its walk-forward, its trade
        bootstrap, its permutation test and its bias checks, weighed into a score and a
        verdict. Hundreds of backtests: ``fast``, ``balanced`` or ``thorough`` say how many.

        Example: ``tk.robustness("SAN.MC", "sma_crossover", start="2021-01-01").verdict``.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: As :meth:`backtest`, or an unknown preset.
        """
        budget = PRESETS.get(preset)
        if budget is None:
            raise DomainError(f"Unknown preset {preset!r}; known: {sorted(PRESETS)}")
        run = await self._market_run(
            symbol,
            strategy,
            start=start,
            end=end,
            frequency=frequency,
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
        )
        return await asyncio.to_thread(
            strategy_robustness,
            run.series,
            run.strategy,
            costs=run.costs,
            initial_capital=initial_capital,
            funding=run.funding,
            trade_from=run.trade_from,
            budget=budget,
        )

    async def retests(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        noise_runs: int = 10,
        seed: int = 42,
        on_retest: Callable[[Retest], None] | None = None,
    ) -> RetestCascade:
        """The retest cascade of a strategy: what its result depends on (ADR-0063).

        The same backtest as :meth:`backtest` (warm-up, costs, funding), then again with
        noise on its prices, with its history started later and with its neighbours; its
        trades missed at random, its profit by period and its result by volatility regime.
        About thirty backtests. It reports: ``survived`` is ``None`` when a retest could not
        measure.

        ``on_retest`` is called before each retest that backtests, with its name, from the
        thread that runs them.

        Example: ``tk.retests("BTC/USDT", "ema_trend", start="2022-01-01").checks``.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: As :meth:`backtest`, or fewer than one run with noise.
        """
        run = await self._market_run(
            symbol,
            strategy,
            start=start,
            end=end,
            frequency=frequency,
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
        )
        return await asyncio.to_thread(
            retest_cascade,
            run.series,
            run.strategy,
            costs=run.costs,
            initial_capital=initial_capital,
            funding=run.funding,
            trade_from=run.trade_from,
            noise_runs=noise_runs,
            seed=seed,
            on_retest=on_retest,
        )

    async def parameter_permutation(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        points: int = GRID_POINTS,
        max_combos: int = MAX_COMBOS,
        seed: int = 42,
        progress: Callable[[float], None] | None = None,
    ) -> ParameterPermutation | None:
        """A strategy's whole parameter space, backtested: SPP (ADR-0064).

        The same backtest as :meth:`backtest` (warm-up, costs, funding) for each combination
        of a grid over every number the Laboratory searches, within its range: the median
        Sharpe ratio is the estimate nobody picked for being good, and its gap to the best
        and to the strategy's own is what hitting the parameters adds. Up to ``max_combos``
        backtests, drawn at random (``seed``) from a larger grid. ``None`` if the strategy has
        no number to move. ``progress`` is called with the share of the combinations done,
        from the thread that backtests them.

        Example: ``tk.parameter_permutation("BTC/USDT", "rsi_reversal").spread.median``.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: As :meth:`backtest`.
        """
        run = await self._market_run(
            symbol,
            strategy,
            start=start,
            end=end,
            frequency=frequency,
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
        )
        return await asyncio.to_thread(
            parameter_permutation,
            run.series,
            run.strategy,
            costs=run.costs,
            initial_capital=initial_capital,
            funding=run.funding,
            trade_from=run.trade_from,
            points=points,
            max_combos=max_combos,
            seed=seed,
            progress=progress,
        )

    async def conviction(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        config: ConvictionConfig | None = None,
    ) -> ConvictionOverlay:
        """A strategy sized by its meta-model's conviction, measured out of sample (ADR-0066).

        Each entry signal is labelled by the triple barrier (target, stop or time), a forest
        learns from the market's state when the signal is right, and, if it is right beyond
        luck on the trades it did not see, its probability sizes each signal of that last
        stretch. The same backtest as :meth:`backtest`, with and without the conviction,
        from the first bar the meta-model did not train on. A trade counts as right when it
        beats its round-trip costs. Needs the optional ``ml`` extra (scikit-learn).

        Example: ``tk.conviction("BTC/USDT", "sma_crossover").improves``.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: As :meth:`backtest`.
            ImportError: Without scikit-learn.
        """
        run = await self._market_run(
            symbol,
            strategy,
            start=start,
            end=end,
            frequency=frequency,
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
        )
        return await asyncio.to_thread(
            conviction_overlay,
            run.series,
            run.strategy,
            costs=run.costs,
            initial_capital=initial_capital,
            funding=run.funding,
            trade_from=run.trade_from,
            config=config,
        )

    async def incubation(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        since: date | datetime | pd.Timestamp | str,
        as_of: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        policy: IncubationPolicy | None = None,
    ) -> IncubationVerdict:
        """Whether a strategy fixed at ``since`` has earned real money by now (ADR-0074).

        Its forward record is the same backtest as :meth:`backtest` (warm-up, costs,
        funding), trading from the first bar that opens at or after ``since``, as a paper
        account would have; then the gate: least days and trades, no decay along the way
        and a probabilistic Sharpe ratio of at least ``policy.min_psr`` on its daily equity,
        with what is still missing for each. Only a ``since`` recorded before the bars after
        it existed makes the record forward: one chosen after looking at them is a backtest.

        Without ``as_of`` it is judged now, on bars downloaded afresh; with it, on the bars to
        its day. A moment without a time zone is read in the market's (``since="2026-11-02"``
        is that day's session on its exchange, and midnight UTC for crypto).

        Example: ``tk.incubation("BTC/USDT", "ema_trend", since="2026-11-01").missing``.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: Bars coarser than a day (the gate reads a daily equity), ``as_of``
                before ``since``, or as :meth:`backtest`.
        """
        if since is None:
            raise DomainError("since is when the strategy was fixed: it is required")
        asked = policy or IncubationPolicy()
        run = await self._forward(
            symbol,
            _strategy(strategy),
            since=pd.Timestamp(since),
            as_of=as_of,
            frequency=Frequency(frequency),
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
            initial_capital=initial_capital,
        )

        promised = await self._promise(
            symbol,
            run,
            frequency=Frequency(frequency),
            profile=profile,
            costs=_Costs(taxable, commission_bps, minimum_commission, slippage_bps),
            initial_capital=initial_capital,
        )

        def judge() -> IncubationVerdict:
            result = run.result()
            if result is None:  # no bar has opened since it was fixed
                bars = run.series.bars.index
                facts = IncubationFacts(
                    days_running=(run.judged - run.fixed) / pd.Timedelta(days=1),
                    trades=0,
                    realized_pnl=0.0,
                    last_bar=pd.Timestamp(bars[-1]) if len(bars) else None,
                    currency=str(run.series.instrument.currency),
                )
            else:
                facts = incubation_facts(
                    result, since=run.fixed, as_of=run.judged, rule=asked.decay
                )
            verdict = evaluate(facts, asked, periods_per_year=run.periods_per_year)
            comparison = forward_comparison(
                facts,
                backtest=promised,
                forward=result,
                trade_from=run.trade_from,
                periods_per_year=run.periods_per_year,
            )
            return replace(verdict, comparison=comparison)

        return await asyncio.to_thread(judge)

    async def _promise(
        self,
        symbol: str,
        run: _ForwardRun,
        *,
        frequency: Frequency,
        profile: str | None,
        costs: _Costs,
        initial_capital: float,
    ) -> BacktestResult | None:
        """What a strategy fixed at ``run.fixed`` promised: its backtest on the bars before.

        The same strategy and costs over the :data:`PROMISE_DAYS` before the day it was
        fixed (ADR-0095). ``None`` when its market has no such history (a new listing) or
        too little of it for a backtest.
        """
        end = (run.fixed - pd.Timedelta(days=1)).date()
        try:
            return await self.backtest(
                symbol,
                run.spec,
                start=end - timedelta(days=PROMISE_DAYS),
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=costs.taxable,
                commission_bps=costs.commission_bps,
                minimum_commission=costs.minimum_commission,
                slippage_bps=costs.slippage_bps,
                initial_capital=initial_capital,
            )
        except (DataUnavailableError, DomainError) as error:
            log.info("incubation_without_promise", symbol=symbol, reason=str(error))
            return None

    async def portfolio_incubation(
        self,
        plan: PortfolioIncubationPlan,
        *,
        since: date | datetime | pd.Timestamp | str,
        as_of: DateLike = None,
        family: int = 1,
    ) -> PortfolioIncubationVerdict:
        """Whether a portfolio of strategies fixed at ``since`` has earned real money (ADR-0090).

        Each member trades its share of the capital alone, as :meth:`incubation` trades a
        strategy, from the first bar of its market that opens at or after ``since``. Their
        equities are read once a session and added up on the sessions every market shared,
        and the portfolio's joint value faces the same gate as a strategy, with
        ``plan.policy``: least days and trades (all its members'), no decay along the way
        and a probabilistic Sharpe ratio of at least ``min_psr`` on its daily returns. Each
        member's own record comes with it, not gated. Only a ``since`` recorded before the
        bars after it existed makes the record forward.

        A ``since`` without a time zone is read as UTC: the members' markets may have
        different zones.

        ``family`` counts the portfolios its owner has fixed, this one included (ADR-0092):
        whoever fixes several and trusts the one that passes chose among them, so each must
        reach ``min_psr ** (1 / family)`` (Šidák) for the family to ask ``min_psr``.

        Raises:
            DataUnavailableError: If no provider could deliver a member's bars or funding.
            DomainError: ``as_of`` before ``since``, or as :meth:`incubation`.
        """
        fixed_at = pd.Timestamp(since)
        if fixed_at.tzinfo is None:
            fixed_at = fixed_at.tz_localize("UTC")
        runs = await asyncio.gather(
            *(
                self._forward(
                    member.symbol,
                    member.strategy,
                    since=fixed_at,
                    as_of=as_of,
                    frequency=member.frequency,
                    profile=member.profile,
                    costs=_Costs(
                        member.taxable,
                        member.commission_bps,
                        member.minimum_commission,
                        member.slippage_bps,
                    ),
                    initial_capital=member_plan.initial_capital,
                )
                for member, member_plan in zip(plan.members, plan.plans(), strict=True)
            )
        )
        judged_at = max(run.judged for run in runs)

        promised = await asyncio.gather(
            *(
                self._promise(
                    member.symbol,
                    run,
                    frequency=member.frequency,
                    profile=member.profile,
                    costs=_Costs(
                        member.taxable,
                        member.commission_bps,
                        member.minimum_commission,
                        member.slippage_bps,
                    ),
                    initial_capital=member_plan.initial_capital,
                )
                for member, member_plan, run in zip(plan.members, plan.plans(), runs, strict=True)
            )
        )
        before = [result for result in promised if result is not None]

        def judge() -> PortfolioIncubationVerdict:
            forward = [run.result() for run in runs]
            verdict = judge_portfolio(
                forward,
                plan,
                since=fixed_at,
                as_of=judged_at,
                periods_per_year=[run.periods_per_year for run in runs],
                currencies=[str(run.series.instrument.currency) for run in runs],
                family=family,
            )
            return portfolio_comparison(
                verdict,
                forward=forward,
                promised=before if len(before) == len(promised) else None,
                since=fixed_at,
            )

        return await asyncio.to_thread(judge)

    async def incubation_costs(
        self,
        symbol: str,
        *,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
    ) -> MarketCosts:
        """The costs a strategy fixed now on ``symbol`` would be judged with.

        What fixing an incubation checks first (ADR-0090): that its bars answer and its
        market's costs resolve. A fixed incubation is kept for good and the same one fixed
        again is the first, so one that could never be judged must never be fixed.

        Raises:
            DomainError: Bars longer than a day, or no cost profile for where it trades.
            DataUnavailableError: If no provider could deliver its bars.
        """
        frequency = Frequency(frequency)
        _check_incubated(frequency)
        series = await self.series(symbol, frequency=frequency)
        costs = _Costs(taxable, commission_bps, minimum_commission, slippage_bps)
        _, market, _ = await self._market(series, profile, costs, None)
        return market

    async def _forward(
        self,
        symbol: str,
        spec: StrategySpec,
        *,
        since: pd.Timestamp,
        as_of: DateLike,
        frequency: Frequency,
        profile: str | None,
        costs: _Costs,
        initial_capital: float,
    ) -> _ForwardRun:
        """What a strategy fixed at ``since`` needs to be traded forward on its market."""
        _check_incubated(frequency)
        judged_at = pd.Timestamp(datetime.now(UTC) if as_of is None else as_of)
        padding = WARMUP.get(frequency)
        first = since.date()
        end = None if as_of is None else judged_at.date()
        live = end is None or end >= datetime.now(UTC).date()
        series = await self.series(
            symbol,
            start=first - padding if padding is not None else first,
            end=end,
            frequency=frequency,
            refresh=live,
        )
        zone = series.instrument.timezone
        fixed, judged = _in_zone(since, zone), _in_zone(judged_at, zone)
        if judged < fixed:
            raise DomainError(f"as_of ({judged}) is before since ({fixed})")
        series, market, funding = await self._market(series, profile, costs, end)
        return _ForwardRun(
            series=series,
            spec=spec,
            market=market,
            funding=funding,
            initial_capital=initial_capital,
            trade_from=first_bar_since(series.bars.index, fixed, zone),
            fixed=fixed,
            judged=judged,
        )

    async def direction(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        horizon: int = DEFAULT_HORIZON,
        alpha: float = DEFAULT_ALPHA,
        seed: int = DEFAULT_SEED,
    ) -> DirectionForecast:
        """Where the price goes in ``horizon`` bars, and whether that beats knowing nothing.

        The direction model of ADR-0069, judged out of sample against the majority class
        and persistence, with its conformal set and what drove its call on the last bar
        (:func:`~investinglab.domain.predictions.forecast`). Without ``end``, or with one
        from today on, the bars are downloaded afresh (a cached series may stop bars ago)
        and the call is written down as the record keeps it: a call on the latest finished
        bar, made now. Needs the optional ``ml`` extra (scikit-learn).

        Example: ``tk.direction("BTC/USDT", horizon=1).model.assessment.verdict``.

        Raises:
            DataUnavailableError: If no provider could deliver the bars.
            DomainError: Bars without highs or lows, a horizon below one or an invalid
                ``alpha``.
            ImportError: Without scikit-learn.
        """
        last = _as_date(end)
        live = last is None or last >= datetime.now(UTC).date()
        series = await self.series(symbol, start=start, end=end, frequency=frequency, refresh=live)

        def fit() -> DirectionForecast:
            return forecast(
                series,
                horizon=horizon,
                alpha=alpha,
                seed=seed,
                made_at=datetime.now(UTC) if live else None,
            )

        return await asyncio.to_thread(fit)

    async def settle_predictions(self, store: PredictionStore, owner: str) -> Settlement:
        """Resolve the owner's direction calls that are due and keep their final outcomes.

        Each symbol's bars are downloaded afresh from its oldest bar called, and every call
        on it is resolved on that one series (ADR-0070). A source that fails leaves its
        calls pending (:func:`~investinglab.services.predictions.settle_due`).
        """

        async def fetch(symbol: str, frequency: Frequency, start: pd.Timestamp) -> PriceSeries:
            return await self.series(symbol, start=start, frequency=frequency, refresh=True)

        return await settle_due(store, owner, fetch, now=datetime.now(UTC))

    async def laboratory(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        preset: str | LaboratoryConfig = "balanced",
        direction: SearchDirection | str | None = None,
        seed: int | None = None,
        on_generation: Callable[[int, Generation], None] | None = None,
        prior_trials: int = 0,
    ) -> Laboratory:
        """Search the bars for strategies and put the best through the robustness gate.

        The Laboratory (ADR-0060): a genetic search ranked by an out-of-sample fitness, net of
        the market's costs, on all but the last fifth of the bars; the robustness verdict
        with the search's trials as its gate; and the last fifth, never seen by either, to
        tell a validated strategy from a candidate. Thousands of backtests: ``fast``,
        ``balanced`` or ``thorough`` say how many.

        Example: ``tk.laboratory("BTC/USDT", start="2022-01-01", preset="fast").finalists``.

        Args:
            symbol: What to search.
            start: First bar.
            end: Last bar.
            frequency: Bar frequency.
            profile: The market's cost profile, as :meth:`backtest`.
            taxable: As :meth:`backtest`.
            commission_bps: As :meth:`backtest`.
            minimum_commission: As :meth:`backtest`.
            slippage_bps: As :meth:`backtest`.
            initial_capital: Equity before the first bar.
            preset: How much to search and test: ``fast``, ``balanced``, ``thorough`` or
                settings of one's own.
            direction: The side the search explores (the preset's, long, by default).
            seed: The search's seed (the preset's by default).
            on_generation: Called with the round and each generation once scored, from the
                thread the search runs on.
            prior_trials: Strategies earlier searches of this market tried: the gate
                deflates by them too (ADR-0076).

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: Too few bars, an unknown preset, a short side on a market that
                cannot be shorted, or negative ``prior_trials``.
        """
        config = preset if isinstance(preset, LaboratoryConfig) else LABORATORY_PRESETS.get(preset)
        if config is None:
            raise DomainError(f"Unknown preset {preset!r}; known: {sorted(LABORATORY_PRESETS)}")
        search = config.search
        if direction is not None:
            search = replace(search, direction=SearchDirection(direction))
        if seed is not None:
            search = replace(search, seed=seed)
        series = await self.series(symbol, start=start, end=end, frequency=frequency)
        series, market, funding = await self._market(
            series,
            profile,
            _Costs(taxable, commission_bps, minimum_commission, slippage_bps),
            end,
        )
        return await asyncio.to_thread(
            laboratory,
            series,
            config=replace(config, search=search),
            costs=market,
            initial_capital=initial_capital,
            funding=funding,
            on_generation=on_generation,
            prior_trials=prior_trials,
        )

    async def dossier(
        self,
        search: SearchRecord,
        strategy: KeptStrategy | str,
        *,
        as_of: DateLike = None,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
    ) -> StrategyDossier:
        """The dossier of a strategy a search kept: its evidence beside what came after.

        The bars from the search's first are downloaded afresh, to ``as_of`` (the last
        available by default), and the strategy is backtested on its search's bars, on its
        holdout, as the Laboratory measured it, and on the bars since the search ended
        (ADR-0088). The costs are the market's, as :meth:`backtest`: with those the search
        had, the holdout gives the figures the registry kept (``reproduced``).

        Example: ``tk.dossier(record, record.finalists[0]).evidence``.

        Args:
            search: The search, as the registry keeps it.
            strategy: One of the strategies it kept, or its definition's hash.
            as_of: Last date of the bars since the search.
            profile: The market's cost profile, as :meth:`backtest`.
            taxable: As :meth:`backtest`.
            commission_bps: As :meth:`backtest`.
            minimum_commission: As :meth:`backtest`.
            slippage_bps: As :meth:`backtest`.
            initial_capital: Equity before each period's first bar.

        Raises:
            DataUnavailableError: If no provider could deliver the bars or the funding.
            DomainError: A strategy the search did not keep, bars that no longer cover the
                search, or as :meth:`backtest`.
        """
        if isinstance(strategy, str):
            kept = next(
                (k for k in search.strategies if k.definition_hash == strategy.strip()), None
            )
            if kept is None:
                raise DomainError(f"The search of {search.symbol} kept no strategy {strategy}")
        elif strategy not in search.strategies:
            raise DomainError(f"The search of {search.symbol} did not keep that strategy")
        else:
            kept = strategy
        series = await self.series(
            search.symbol,
            start=(search.start - pd.Timedelta(days=1)).date(),  # the whole session
            end=as_of,
            frequency=search.frequency,
        )
        try:
            series = series.between(search.start, None)
        except InvalidSeriesError as error:
            raise DomainError(f"{search.symbol} has no bars since {search.start}") from error
        series, market, funding = await self._market(
            series,
            profile,
            _Costs(taxable, commission_bps, minimum_commission, slippage_bps),
            as_of,
        )
        return await asyncio.to_thread(
            strategy_dossier,
            series,
            kept,
            holdout_start=search.holdout_start,
            search_end=search.end,
            costs=market,
            initial_capital=initial_capital,
            funding=funding,
        )

    async def champion_portfolio(
        self,
        choices: Sequence[tuple[SearchRecord, KeptStrategy | str]],
        *,
        as_of: DateLike = None,
        initial_capital: float = 10_000.0,
    ) -> ChampionPortfolio:
        """Saved strategies of several markets held together (ADR-0089).

        Each strategy's dossier is measured afresh (:meth:`dossier`, with its market's
        costs), and their values are compared on the sessions every market shared. The
        weights are decided up to the day the last search ended, and judged on the sessions
        after it, which no search and no weight saw.

        Example: ``tk.champion_portfolio(champions(records)).evidence``, with
        :func:`~investinglab.domain.champions.champions` picking each market's best
        validated strategy.

        Args:
            choices: Each strategy with the search that kept it (or its definition's hash).
            as_of: Last date of the bars.
            initial_capital: Equity of each strategy before its first bar.

        Raises:
            DataUnavailableError: If no provider could deliver a market's bars.
            DomainError: As :meth:`dossier`, or as
                :func:`~investinglab.domain.champions.champion_portfolio`.
        """
        dossiers = await asyncio.gather(
            *(
                self.dossier(search, strategy, as_of=as_of, initial_capital=initial_capital)
                for search, strategy in choices
            )
        )
        return await asyncio.to_thread(champion_portfolio, dossiers)

    async def _market_run(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike,
        end: DateLike,
        frequency: Frequency | str,
        profile: str | None,
        costs: _Costs,
    ) -> _MarketRun:
        """The strategy, its bars with their warm-up, its market's costs and its funding."""
        spec = _strategy(strategy)
        series, first = await self._with_history(symbol, start, end, frequency)
        series, market, funding = await self._market(series, profile, costs, end)
        return _MarketRun(spec, series, market, funding, first)

    async def _market(
        self, series: PriceSeries, profile: str | None, costs: _Costs, end: DateLike
    ) -> tuple[PriceSeries, MarketCosts, pd.Series | None]:
        """The market's costs of ``series`` and, for a perpetual, its funding.

        The last bars of a perpetual whose funding has not settled yet are dropped: a cost
        not yet known is not a zero.
        """
        market = market_costs(
            series,
            profile,
            taxable=costs.taxable,
            commission_bps=costs.commission_bps,
            minimum_commission=costs.minimum_commission,
            slippage_bps=costs.slippage_bps,
        )
        funding = None
        if market.profile.product is Product.PERPETUAL:
            swap = _perpetual_of(series.symbol)
            if swap is None:
                raise DomainError(f"{series.symbol} names no perpetual swap: give a spot pair")
            last = _as_date(end)
            rates = await self.holding_rates(
                swap,
                venue=market.profile.venue,
                start=series.start.date() - timedelta(days=1),
                end=None if last is None else last + timedelta(days=1),  # its last bar's end
            )
            funding = funding_per_bar(rates, series)
            settled = funding.notna().to_numpy()
            if settled.any() and not settled[-1]:  # the last bars have not settled yet
                through = funding.index[int(np.flatnonzero(settled)[-1])]
                series = series.between(None, through)
                funding = funding.loc[series.bars.index]
                market = market.on(series.bars.index)
        return series, market, funding

    async def _with_history(
        self, symbol: str, start: DateLike, end: DateLike, frequency: Frequency | str
    ) -> tuple[PriceSeries, pd.Timestamp | None]:
        """The bars from :data:`WARMUP` before ``start``, and where to cut them (if anywhere)."""
        wanted = Frequency(frequency)
        first = _as_date(start)
        padding = WARMUP.get(wanted)
        fetch_from = first - padding if first is not None and padding is not None else first
        series = await self.series(symbol, start=fetch_from, end=end, frequency=wanted)
        cut = None if first is None or fetch_from == first else pd.Timestamp(first)
        return series, cut

    async def flow(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        refresh: bool = False,
    ) -> FlowSeries:
        """Trade flow of the same bars :meth:`series` returns (ADR-0031).

        A venue's pair (``BTC/USDT``) brings the aggressor side, hence delta and CVD; a
        listed instrument (``SAN.MC``, ``^GSPC``) brings its volume only.

        Raises:
            DataUnavailableError: If no provider could deliver it (a currency pair has no
                volume, for instance).
        """
        request = BarsRequest(symbol, Frequency(frequency), _as_date(start), _as_date(end))
        return await self._market_data.get_flow(request, refresh=refresh)

    async def holding_rates(
        self,
        symbol: str,
        *,
        kind: RateKind | str = RateKind.FUNDING,
        venue: str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        refresh: bool = False,
    ) -> RateSeries:
        """What holding ``symbol`` paid or earned per period: funding, borrow or financing.

        Example: ``tk.holding_rates("BTC/USDT:USDT", start="2026-10-01")`` is the funding of
        the USDT-settled bitcoin perpetual swap.

        Raises:
            DataUnavailableError: If no provider could deliver them.
        """
        request = RatesRequest(symbol, RateKind(kind), venue, _as_date(start), _as_date(end))
        return await self._market_data.get_rates(request, refresh=refresh)

    async def positioning(
        self,
        symbol: str,
        *,
        venue: str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.HOUR_1,
        refresh: bool = False,
    ) -> PositioningSeries:
        """Open interest and long/short ratios of a derivative on one venue (ADR-0042).

        Example: ``tk.positioning("BTC/USDT:USDT", venue="binance", start="2026-10-01")``.

        Args:
            symbol: The derivative, as a perpetual swap (``BTC/USDT:USDT``).
            venue: Where it trades; the preferred venue that serves it by default.
            start: First day (UTC); the last :data:`POSITIONING_DAYS` days by default.
            end: Last day (UTC); up to the latest by default.
            frequency: Spacing of the snapshots, from 5 minutes to a day.
            refresh: Download again even if a recent answer is remembered.

        Raises:
            DataUnavailableError: If no provider could deliver them.
        """
        last = _as_date(end) or datetime.now(UTC).date()
        first = _as_date(start) or last - timedelta(days=POSITIONING_DAYS)
        request = PositioningRequest(symbol, venue, first, _as_date(end), Frequency(frequency))
        return await self._market_data.get_positioning(request, refresh=refresh)

    async def book_depth(
        self,
        symbol: str,
        *,
        venue: str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.HOUR_1,
        refresh: bool = False,
    ) -> BookDepthSeries:
        """Depth of the order book within bands around the price, on one venue (ADR-0044).

        Example: ``tk.book_depth("BTC/USDT:USDT", start="2026-11-01").liquidity(2.0)`` is the
        value resting within ±2 % of the price at the end of each hour.

        Args:
            symbol: The instrument, as a perpetual swap (``BTC/USDT:USDT``).
            venue: Whose book; the first venue that serves it by default.
            start: First day (UTC); the last :data:`BOOK_DEPTH_DAYS` days by default.
            end: Last day (UTC); up to the latest by default.
            frequency: Spacing of the snapshots, from 5 minutes to a day.
            refresh: Download again even if a recent answer is remembered.

        Raises:
            DataUnavailableError: If no provider could deliver it.
        """
        last = _as_date(end) or datetime.now(UTC).date()
        first = _as_date(start) or last - timedelta(days=BOOK_DEPTH_DAYS)
        request = BookDepthRequest(symbol, venue, first, _as_date(end), Frequency(frequency))
        return await self._market_data.get_book_depth(request, refresh=refresh)

    async def trades(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        window: timedelta = TRADES_WINDOW,
        venue: str | None = None,
        refresh: bool = False,
    ) -> TradeTape:
        """Every trade a venue printed in a window, one by one (ADR-0073).

        Example: ``tk.trades("BTC/USDT").large_trades(100_000)`` are the prints worth
        100,000 USDT or more of the last :data:`TRADES_WINDOW`; ``.bars("1m")`` builds the
        candles of the minutes the window covers and ``.vwap()`` the session VWAP.

        Args:
            symbol: The instrument, as a pair (``BTC/USDT``).
            start: Start of the window; ``window`` before ``end`` by default. A moment
                without a timezone is read as UTC.
            end: End of the window (exclusive); the start of the current minute by default,
                so that the window holds whole minutes. The tape never reaches past the
                moment it is asked at, and its ``end`` says where it stops.
            window: Length of the window when no ``start`` is given.
            venue: Whose trades; the first venue that serves them by default.
            refresh: Download again even if a recent answer is remembered.

        Raises:
            DomainError: If the window is empty.
            DataUnavailableError: If no provider could deliver it.
        """
        last = _as_moment(end) or datetime.now(UTC).replace(second=0, microsecond=0)
        first = _as_moment(start) or last - window
        request = TradesRequest(symbol, first, last, venue=venue)
        return await self._market_data.get_trades(request, refresh=refresh)

    async def market_snapshot(
        self,
        asset_class: AssetClass | str = AssetClass.CRYPTO,
        *,
        currency: Currency | str = "USD",
        refresh: bool = False,
    ) -> MarketSnapshot:
        """The whole market of an asset class as its source last computed it (ADR-0045).

        Example: ``tk.market_snapshot().share_of("BTC")`` is bitcoin's dominance. It is a
        snapshot, dated by :attr:`~investinglab.domain.MarketSnapshot.as_of`: no free source
        keeps its history.

        Raises:
            DataUnavailableError: If no provider could deliver it.
        """
        request = MarketSnapshotRequest(AssetClass(asset_class), Currency(str(currency)))
        return await self._market_data.get_market_snapshot(request, refresh=refresh)

    async def market_caps(
        self,
        top: int = 100,
        *,
        asset_class: AssetClass | str = AssetClass.CRYPTO,
        currency: Currency | str = "USD",
        refresh: bool = False,
    ) -> MarketCapRanking:
        """The ``top`` largest assets of a market by capitalisation, as last ranked.

        Example: ``tk.market_caps(10).frame()``. A snapshot, like :meth:`market_snapshot`.

        Raises:
            DataUnavailableError: If no provider could deliver it.
        """
        request = MarketCapRequest(AssetClass(asset_class), Currency(str(currency)), top)
        return await self._market_data.get_market_caps(request, refresh=refresh)

    async def statements(
        self,
        symbol: str,
        period: StatementPeriod | str = StatementPeriod.ANNUAL,
        *,
        refresh: bool = False,
    ) -> FinancialStatements:
        """The financial statements of ``symbol``'s issuer, point in time (ADR-0082).

        Example: ``tk.statements("ITX.MC").ratios()`` are its margins, returns on capital,
        leverage and growth by fiscal year; ``.known_on("2024-03-01")`` keeps only the
        periods already public that day, and ``.published`` says when each one became so.

        Raises:
            DataUnavailableError: If no provider could deliver them; a fund, an index or a
                crypto-asset has no issuer that reports any.
        """
        request = StatementsRequest(symbol, StatementPeriod(period))
        return await self._market_data.get_statements(request, refresh=refresh)

    async def profile(
        self, symbol: str, *, filings: int = 20, refresh: bool = False
    ) -> IssuerProfile:
        """Who ``symbol``'s issuer is, as its source says it today (ADR-0086).

        For a US ticker with a declared User-Agent, EDGAR: its SIC industry and division,
        incorporation, business address, fiscal year end, tickers, former names and latest
        ``filings`` reports, each with its link. Otherwise Yahoo: its name, exchange and, for
        a share, Yahoo's sector and industry.

        Example: ``tk.profile("AAPL").last_report()`` is its latest 10-K or 10-Q, and
        ``.filings_of("8-K")`` its latest current reports.

        A snapshot, not a history: the sector is today's. Grouping a past universe by it
        uses what was not known then.

        Raises:
            DataUnavailableError: If no provider could deliver it; an index, a currency pair
                or a crypto-asset has no issuer.
            DomainError: ``filings`` outside 0 to 100.
        """
        request = ProfileRequest(symbol, filings)
        return await self._market_data.get_profile(request, refresh=refresh)

    async def splits(self, symbol: str, *, refresh: bool = False) -> ShareSplits:
        """Every share split of ``symbol`` (ADR-0083): new shares per old one, by ex-day.

        Raises:
            DataUnavailableError: If no provider of statements could deliver them.
        """
        return await self._market_data.get_splits(symbol, refresh=refresh)

    async def valuation(
        self,
        symbol: str,
        *,
        period: StatementPeriod | str = StatementPeriod.ANNUAL,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        shares_per_unit: float = 1.0,
        refresh: bool = False,
    ) -> Valuation:
        """What the market paid for ``symbol``'s issuer on each bar, point in time (ADR-0083).

        Each bar reads the statements published before its session, with the reported
        shares counted in the unit of the price through its splits. Annual statements by
        default: quarterly ones are fresher, but a quarter the source lacks leaves the
        trailing twelve months, and the multiples on flows, undefined.

        An issuer that reports in another currency than it trades in (ASML reports in
        euros and trades in New York in dollars) has its figures converted with the fixing
        of each session; a session without one is dropped (ADR-0084). A depositary receipt
        that stands for several shares needs ``shares_per_unit`` (TSM: 5): the source does
        not say.

        Example: ``tk.valuation("ITX.MC").latest()`` is its P/E, EV/EBITDA, free cash flow
        yield… on the last session; ``.percentile("price_to_earnings")`` says where that
        P/E stands among its own of the last five years.

        Raises:
            DataUnavailableError: No prices, statements or splits for the symbol.
            DomainError: No session has a fixing to convert its figures with, or
                ``shares_per_unit`` is not positive.
        """
        series, statements, splits = await asyncio.gather(
            self.series(symbol, start=start, end=end, frequency=frequency, refresh=refresh),
            self.statements(symbol, period, refresh=refresh),
            self.splits(symbol, refresh=refresh),
        )
        fx = None
        if statements.currency != series.currency:
            fx = await self._currency.get_rates(
                CurrencyPair(statements.currency, series.currency),
                start=series.start.date() - FX_LOOKBACK,
                end=series.end.date(),
            )
        return valuation(statements, series, splits, fx=fx, shares_per_unit=shares_per_unit)

    def venues(self, symbol: str, dataset: Dataset | str) -> tuple[str, ...]:
        """The venues that serve ``dataset`` of ``symbol``, in the order they are asked.

        Example: ``tk.venues("BTC/USDT:USDT", "positioning")`` is ``("okx", "binance")``. A
        provider registered later appears here on its own: interfaces list these instead of
        a fixed set.

        Raises:
            DomainError: If ``dataset`` is not one served per venue (funding, positioning,
                book depth, trades).
        """
        wanted = Dataset(dataset)
        if wanted is Dataset.HOLDING_RATES:
            funding = RatesRequest(symbol, RateKind.FUNDING)
            return tuple(p.name for p in self._registry.rates_candidates(funding))
        if wanted is Dataset.POSITIONING:
            request = PositioningRequest(symbol)
            return tuple(p.name for p in self._registry.positioning_candidates(request))
        if wanted is Dataset.BOOK_DEPTH:
            book = BookDepthRequest(symbol)
            return tuple(p.name for p in self._registry.book_depth_candidates(book))
        if wanted is Dataset.TRADES:
            now = datetime.now(UTC)
            tape = TradesRequest(symbol, now - TRADES_WINDOW, now)
            return tuple(p.name for p in self._registry.trades_candidates(tape))
        raise DomainError(
            f"{wanted.value} is not served per venue; ask for holding_rates, positioning, "
            "book_depth or trades"
        )

    def load(self, path: str | Path, **spec: Any) -> PriceSeries:  # noqa: ANN401
        """Import a CSV or Parquet file (see :class:`~investinglab.adapters.files.ImportSpec`).

        Examples:
            >>> tk.load("SAN.csv", symbol="SAN.MC", currency="EUR", exchange="XMAD")
        """
        return self._importer.from_file(path, ImportSpec(**spec))

    def from_dataframe(self, frame: pd.DataFrame, **spec: Any) -> PriceSeries:  # noqa: ANN401
        """Validate a DataFrame of bars as a price series (same options as :meth:`load`)."""
        return self._importer.from_dataframe(frame, ImportSpec(**spec), dataset="dataframe")

    async def portfolio(
        self,
        name: str,
        weights: Mapping[str, float],
        *,
        base_currency: Currency | str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        rebalance: RebalancePolicy | None = None,
        allow_short: bool = False,
    ) -> Portfolio:
        """Download the holdings, convert them to the base currency and build the portfolio.

        Args:
            name: Portfolio name.
            weights: Target weight of each symbol (summing to 1).
            base_currency: Valuation currency; the holdings' common currency by default.
            start: First date of the history.
            end: Last date of the history.
            frequency: Bar frequency.
            rebalance: Rebalancing policy (monthly by default).
            allow_short: Accept negative weights.

        Raises:
            DataUnavailableError: If any holding (or FX fixing) could not be obtained.
            InvalidPortfolioError: If the weights or the series are not valid together.
        """
        batch = await self.many(weights, start=start, end=end, frequency=frequency)
        if not batch.ok:
            attempts = tuple(a for failure in batch.failed.values() for a in failure.attempts)
            raise DataUnavailableError(name, attempts, reason=batch.summary())
        holdings = [batch.succeeded[symbol] for symbol in weights]
        target = self._base_currency(name, holdings, base_currency)
        converted = await self._currency.convert_all(holdings, target)
        return Portfolio.from_weights(
            name,
            converted,
            dict(weights),
            base_currency=target,
            rebalance=rebalance,
            allow_short=allow_short,
        )

    async def risk_free(self, currency: Currency | str, dates: pd.DatetimeIndex) -> pd.Series:
        """Annual risk-free rate (decimal) known at each date, point-in-time (ADR-0014)."""
        return await self._risk_free.annual_rates(Currency(str(currency)), dates)

    # ── Analysis ─────────────────────────────────────────────────────

    def quality(self, series: PriceSeries) -> DataQualityReport:
        """Data-quality diagnosis, checked against the market's official calendar."""
        return self._quality.assess(series)

    async def metrics(
        self,
        subject: PriceSeries | Portfolio,
        *,
        levels: Sequence[float] = DEFAULT_CONFIDENCE_LEVELS,
    ) -> RiskMetrics:
        """Performance and risk metrics with the point-in-time risk-free rate.

        Sharpe and Sortino use the rate of the subject's currency known at each date, as
        the reports do; when no source can provide it (or for intraday data) they use 0 %,
        which :attr:`~investinglab.domain.RiskMetrics.risk_free_periods` makes visible.
        """
        rate = await self._point_in_time_rate(subject)
        return subject.metrics(risk_free_rate=0.0 if rate is None else rate, levels=levels)

    async def report(
        self,
        subject: PriceSeries | Portfolio,
        options: ReportOptions | None = None,
        **settings: Unpack[ReportSettings],
    ) -> MarkdownReport:
        """The subject's report, enriched with what only the platform knows.

        Unless a ``risk_free_rate`` is given, Sharpe and Sortino use the point-in-time
        risk-free rate of the subject's currency (when a source can provide it), and data
        quality is checked against the official calendar of every market.
        """
        resolved = ReportOptions.resolve(options, settings)
        explicit_rate = "risk_free_rate" in settings or (
            options is not None and not options.uses_constant_zero_rate
        )
        series = subject.series if isinstance(subject, Portfolio) else (subject,)
        changes: dict[str, Any] = {}
        if not explicit_rate:
            rate = await self._point_in_time_rate(subject)
            if rate is not None:
                changes["risk_free_rate"] = rate
        if resolved.quality is None:
            changes["quality"] = self._quality.assess_many(series)
        return subject.report(replace(resolved, **changes) if changes else resolved)

    async def _point_in_time_rate(self, subject: PriceSeries | Portfolio) -> pd.Series | None:
        if isinstance(subject, Portfolio):
            currency, frequency = subject.base_currency, subject.frequency
            dates = pd.DatetimeIndex(subject.returns().index)
        else:
            currency, frequency = subject.currency, subject.frequency
            dates = pd.DatetimeIndex(subject.returns().index)
        if frequency.is_intraday or not self._risk_free.supports(currency):
            return None
        try:
            return await self._risk_free.annual_rates(currency, dates)
        except InvestingLabError as error:
            log.warning("risk_free_unavailable", currency=str(currency), detail=str(error))
            return None

    @staticmethod
    def _base_currency(
        name: str, holdings: Sequence[PriceSeries], requested: Currency | str | None
    ) -> Currency:
        if requested is not None:
            return requested if isinstance(requested, Currency) else Currency(requested)
        currencies = {s.currency for s in holdings}
        if len(currencies) != 1:
            found = sorted(str(c) for c in currencies)
            raise DomainError(f"Portfolio {name!r} mixes currencies {found}: pass base_currency")
        return currencies.pop()

    # ── Lifecycle ────────────────────────────────────────────────────

    async def aclose(self) -> None:
        """Release network clients held by the providers."""
        for resource in self._closeables:
            await resource.aclose()  # type: ignore[attr-defined]

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()


class _EventLoopThread:
    """A private event loop on a daemon thread.

    It runs coroutines from synchronous code, even inside Jupyter, whose own loop is already
    running (``asyncio.run`` would fail there).
    """

    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._loop.run_forever, name="investinglab-toolkit", daemon=True
        )
        self._thread.start()

    def run[T](self, coroutine: Coroutine[Any, Any, T], timeout: float | None = None) -> T:
        """Run ``coroutine`` on the private loop and wait for its result.

        When the wait ends early, because ``timeout`` seconds passed or the user
        interrupted it (Ctrl+C, the stop button of a notebook), the coroutine is cancelled:
        nothing keeps downloading in the background.

        Raises:
            TimeoutError: If the coroutine did not finish within ``timeout`` seconds.
        """
        future: Future[T] = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        try:
            return future.result(timeout)
        except TimeoutError:
            if future.done():  # finished right at the deadline, or failed on its own
                return future.result()
            future.cancel()
            message = f"Cancelled after {timeout:g} s without finishing"
            raise TimeoutError(message) from None
        except BaseException:
            future.cancel()  # interrupted: stop the work instead of leaving it running
            raise

    def close(self) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join()
        self._loop.close()


class Toolkit:
    """Synchronous facade for notebooks and scripts (same methods as :class:`AsyncToolkit`).

    Interrupting a call (Ctrl+C, the stop button of a notebook) cancels the work in
    progress, and ``timeout`` bounds how long a call may take.

    Args:
        inner: The asynchronous toolkit to drive.
        timeout: Longest a call may run before it is cancelled, in seconds (``None``
            waits until it ends).
    """

    def __init__(self, inner: AsyncToolkit, *, timeout: float | None = None) -> None:
        if timeout is not None and not timeout > 0:
            raise DomainError("timeout must be positive")
        self._inner = inner
        self._runner = _EventLoopThread()
        self._timeout = timeout
        self._closed = False

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        providers: Iterable[AnyProvider] = (),
        cache: bool = True,
    ) -> Toolkit:
        """Wire every adapter from the configuration (see :meth:`AsyncToolkit.from_settings`).

        The call timeout comes from ``toolkit_timeout_seconds``.
        """
        resolved = settings or get_settings()
        inner = AsyncToolkit.from_settings(resolved, providers=providers, cache=cache)
        return cls(inner, timeout=resolved.toolkit_timeout_seconds)

    @property
    def asynchronous(self) -> AsyncToolkit:
        """The underlying asynchronous toolkit."""
        return self._inner

    @property
    def providers(self) -> tuple[str, ...]:
        """Names of the registered providers."""
        return self._inner.providers

    def series(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        refresh: bool = False,
    ) -> PriceSeries:
        """One price series (see :meth:`AsyncToolkit.series`)."""
        return self._run(
            self._inner.series(symbol, start=start, end=end, frequency=frequency, refresh=refresh)
        )

    def many(
        self,
        symbols: Iterable[str],
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        refresh: bool = False,
    ) -> BatchResult[PriceSeries]:
        """Several series downloaded concurrently (see :meth:`AsyncToolkit.many`)."""
        return self._run(
            self._inner.many(symbols, start=start, end=end, frequency=frequency, refresh=refresh)
        )

    def economic(
        self,
        series_id: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        mode: VintageMode | str = VintageMode.FIRST_RELEASE,
        refresh: bool = False,
    ) -> EconomicSeries:
        """An economic series (see :meth:`AsyncToolkit.economic`)."""
        return self._run(
            self._inner.economic(series_id, start=start, end=end, mode=mode, refresh=refresh)
        )

    def technical(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        names: Iterable[str] | None = None,
        parameters: Mapping[str, Mapping[str, float]] | None = None,
    ) -> TechnicalIndicators:
        """Technical indicators of a symbol (see :meth:`AsyncToolkit.technical`)."""
        return self._run(
            self._inner.technical(
                symbol,
                start=start,
                end=end,
                frequency=frequency,
                names=names,
                parameters=parameters,
            )
        )

    def patterns(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        names: Iterable[str] | None = None,
        parameters: Mapping[str, Mapping[str, float]] | None = None,
    ) -> PricePatterns:
        """Price patterns of a symbol (see :meth:`AsyncToolkit.patterns`)."""
        return self._run(
            self._inner.patterns(
                symbol,
                start=start,
                end=end,
                frequency=frequency,
                names=names,
                parameters=parameters,
            )
        )

    def structure(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
    ) -> PriceStructure:
        """Price structure of a symbol (see :meth:`AsyncToolkit.structure`)."""
        return self._run(self._inner.structure(symbol, start=start, end=end, frequency=frequency))

    def confluence(
        self,
        symbol: str,
        *,
        frames: Iterable[Frequency | str] | None = None,
        end: DateLike = None,
    ) -> TimeframeConfluence:
        """Confluence across timeframes (see :meth:`AsyncToolkit.confluence`)."""
        return self._run(self._inner.confluence(symbol, frames=frames, end=end))

    def card(self, symbol: str, *, end: DateLike = None) -> AssetCard:
        """The card of a symbol (see :meth:`AsyncToolkit.card`)."""
        return self._run(self._inner.card(symbol, end=end))

    def flow(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        refresh: bool = False,
    ) -> FlowSeries:
        """Trade flow of the same bars :meth:`series` returns (see :meth:`AsyncToolkit.flow`)."""
        return self._run(
            self._inner.flow(symbol, start=start, end=end, frequency=frequency, refresh=refresh)
        )

    def holding_rates(
        self,
        symbol: str,
        *,
        kind: RateKind | str = RateKind.FUNDING,
        venue: str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        refresh: bool = False,
    ) -> RateSeries:
        """Funding, borrow or financing rates (see :meth:`AsyncToolkit.holding_rates`)."""
        return self._run(
            self._inner.holding_rates(
                symbol, kind=kind, venue=venue, start=start, end=end, refresh=refresh
            )
        )

    def backtest(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
    ) -> BacktestResult:
        """A strategy with its market's costs (see :meth:`AsyncToolkit.backtest`)."""
        return self._run(
            self._inner.backtest(
                symbol,
                strategy,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
            )
        )

    def compare(
        self,
        symbol: str,
        strategies: Sequence[StrategySpec | Mapping[str, Any] | str],
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        level: float = COMPARISON_LEVEL,
        confidence: float = COMPARISON_CONFIDENCE,
    ) -> StrategyComparison:
        """Strategies compared on the same bars (see :meth:`AsyncToolkit.compare`)."""
        return self._run(
            self._inner.compare(
                symbol,
                strategies,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                level=level,
                confidence=confidence,
            )
        )

    def copy_leader(
        self,
        symbol: str,
        log: LeaderLog,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        delays: int = 5,
    ) -> CopyResult:
        """What copying a leader would have earned (see :meth:`AsyncToolkit.copy_leader`)."""
        return self._run(
            self._inner.copy_leader(
                symbol,
                log,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                delays=delays,
            )
        )

    def permutation_test(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        permutations: int = 200,
        seed: int = 42,
    ) -> PermutationTest:
        """A strategy against shuffles of its bars (see :meth:`AsyncToolkit.permutation_test`)."""
        return self._run(
            self._inner.permutation_test(
                symbol,
                strategy,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                permutations=permutations,
                seed=seed,
            )
        )

    def robustness(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        preset: str = "balanced",
    ) -> StrategyRobustness:
        """Every robustness control and the verdict (see :meth:`AsyncToolkit.robustness`)."""
        return self._run(
            self._inner.robustness(
                symbol,
                strategy,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                preset=preset,
            )
        )

    def retests(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        noise_runs: int = 10,
        seed: int = 42,
        on_retest: Callable[[Retest], None] | None = None,
    ) -> RetestCascade:
        """The retest cascade of a strategy (see :meth:`AsyncToolkit.retests`)."""
        return self._run(
            self._inner.retests(
                symbol,
                strategy,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                noise_runs=noise_runs,
                seed=seed,
                on_retest=on_retest,
            )
        )

    def parameter_permutation(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        points: int = GRID_POINTS,
        max_combos: int = MAX_COMBOS,
        seed: int = 42,
        progress: Callable[[float], None] | None = None,
    ) -> ParameterPermutation | None:
        """A strategy's whole parameter space (see :meth:`AsyncToolkit.parameter_permutation`)."""
        return self._run(
            self._inner.parameter_permutation(
                symbol,
                strategy,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                points=points,
                max_combos=max_combos,
                seed=seed,
                progress=progress,
            )
        )

    def conviction(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        config: ConvictionConfig | None = None,
    ) -> ConvictionOverlay:
        """A strategy sized by its meta-model's conviction (see :meth:`AsyncToolkit.conviction`)."""
        return self._run(
            self._inner.conviction(
                symbol,
                strategy,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                config=config,
            )
        )

    def incubation(
        self,
        symbol: str,
        strategy: StrategySpec | Mapping[str, Any] | str,
        *,
        since: date | datetime | pd.Timestamp | str,
        as_of: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        policy: IncubationPolicy | None = None,
    ) -> IncubationVerdict:
        """Whether a strategy has incubated (see :meth:`AsyncToolkit.incubation`)."""
        return self._run(
            self._inner.incubation(
                symbol,
                strategy,
                since=since,
                as_of=as_of,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                policy=policy,
            )
        )

    def incubation_costs(
        self,
        symbol: str,
        *,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
    ) -> MarketCosts:
        """The costs an incubation would be judged with.

        See :meth:`AsyncToolkit.incubation_costs`.
        """
        return self._run(
            self._inner.incubation_costs(
                symbol,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
            )
        )

    def portfolio_incubation(
        self,
        plan: PortfolioIncubationPlan,
        *,
        since: date | datetime | pd.Timestamp | str,
        as_of: DateLike = None,
        family: int = 1,
    ) -> PortfolioIncubationVerdict:
        """Whether a portfolio has incubated (see :meth:`AsyncToolkit.portfolio_incubation`)."""
        return self._run(
            self._inner.portfolio_incubation(plan, since=since, as_of=as_of, family=family)
        )

    def direction(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        horizon: int = DEFAULT_HORIZON,
        alpha: float = DEFAULT_ALPHA,
        seed: int = DEFAULT_SEED,
    ) -> DirectionForecast:
        """The direction model and its call (see :meth:`AsyncToolkit.direction`)."""
        return self._run(
            self._inner.direction(
                symbol,
                start=start,
                end=end,
                frequency=frequency,
                horizon=horizon,
                alpha=alpha,
                seed=seed,
            )
        )

    def settle_predictions(self, store: PredictionStore, owner: str) -> Settlement:
        """Resolve the owner's due calls (see :meth:`AsyncToolkit.settle_predictions`)."""
        return self._run(self._inner.settle_predictions(store, owner))

    def laboratory(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
        preset: str | LaboratoryConfig = "balanced",
        direction: SearchDirection | str | None = None,
        seed: int | None = None,
        on_generation: Callable[[int, Generation], None] | None = None,
        prior_trials: int = 0,
    ) -> Laboratory:
        """Search for strategies and gate them (see :meth:`AsyncToolkit.laboratory`)."""
        return self._run(
            self._inner.laboratory(
                symbol,
                start=start,
                end=end,
                frequency=frequency,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
                preset=preset,
                direction=direction,
                seed=seed,
                on_generation=on_generation,
                prior_trials=prior_trials,
            )
        )

    def dossier(
        self,
        search: SearchRecord,
        strategy: KeptStrategy | str,
        *,
        as_of: DateLike = None,
        profile: str | None = None,
        taxable: bool | None = None,
        commission_bps: float | None = None,
        minimum_commission: float | None = None,
        slippage_bps: float | None = None,
        initial_capital: float = 10_000.0,
    ) -> StrategyDossier:
        """A kept strategy's dossier (see :meth:`AsyncToolkit.dossier`)."""
        return self._run(
            self._inner.dossier(
                search,
                strategy,
                as_of=as_of,
                profile=profile,
                taxable=taxable,
                commission_bps=commission_bps,
                minimum_commission=minimum_commission,
                slippage_bps=slippage_bps,
                initial_capital=initial_capital,
            )
        )

    def champion_portfolio(
        self,
        choices: Sequence[tuple[SearchRecord, KeptStrategy | str]],
        *,
        as_of: DateLike = None,
        initial_capital: float = 10_000.0,
    ) -> ChampionPortfolio:
        """Saved strategies held together (see :meth:`AsyncToolkit.champion_portfolio`)."""
        return self._run(
            self._inner.champion_portfolio(choices, as_of=as_of, initial_capital=initial_capital)
        )

    def portfolio(
        self,
        name: str,
        weights: Mapping[str, float],
        *,
        base_currency: Currency | str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        rebalance: RebalancePolicy | None = None,
        allow_short: bool = False,
    ) -> Portfolio:
        """Download, convert and build a portfolio (see :meth:`AsyncToolkit.portfolio`)."""
        return self._run(
            self._inner.portfolio(
                name,
                weights,
                base_currency=base_currency,
                start=start,
                end=end,
                frequency=frequency,
                rebalance=rebalance,
                allow_short=allow_short,
            )
        )

    def risk_free(self, currency: Currency | str, dates: pd.DatetimeIndex) -> pd.Series:
        """Point-in-time risk-free rates (see :meth:`AsyncToolkit.risk_free`)."""
        return self._run(self._inner.risk_free(currency, dates))

    def metrics(
        self,
        subject: PriceSeries | Portfolio,
        *,
        levels: Sequence[float] = DEFAULT_CONFIDENCE_LEVELS,
    ) -> RiskMetrics:
        """Metrics with the point-in-time risk-free rate (see :meth:`AsyncToolkit.metrics`)."""
        return self._run(self._inner.metrics(subject, levels=levels))

    def positioning(
        self,
        symbol: str,
        *,
        venue: str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.HOUR_1,
        refresh: bool = False,
    ) -> PositioningSeries:
        """Open interest and long/short ratios (see :meth:`AsyncToolkit.positioning`)."""
        return self._run(
            self._inner.positioning(
                symbol, venue=venue, start=start, end=end, frequency=frequency, refresh=refresh
            )
        )

    def book_depth(
        self,
        symbol: str,
        *,
        venue: str | None = None,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.HOUR_1,
        refresh: bool = False,
    ) -> BookDepthSeries:
        """Depth of the order book (see :meth:`AsyncToolkit.book_depth`)."""
        return self._run(
            self._inner.book_depth(
                symbol, venue=venue, start=start, end=end, frequency=frequency, refresh=refresh
            )
        )

    def trades(
        self,
        symbol: str,
        *,
        start: DateLike = None,
        end: DateLike = None,
        window: timedelta = TRADES_WINDOW,
        venue: str | None = None,
        refresh: bool = False,
    ) -> TradeTape:
        """Every trade of a window, one by one (see :meth:`AsyncToolkit.trades`)."""
        return self._run(
            self._inner.trades(
                symbol, start=start, end=end, window=window, venue=venue, refresh=refresh
            )
        )

    def market_snapshot(
        self,
        asset_class: AssetClass | str = AssetClass.CRYPTO,
        *,
        currency: Currency | str = "USD",
        refresh: bool = False,
    ) -> MarketSnapshot:
        """The whole market of an asset class (see :meth:`AsyncToolkit.market_snapshot`)."""
        return self._run(
            self._inner.market_snapshot(asset_class, currency=currency, refresh=refresh)
        )

    def market_caps(
        self,
        top: int = 100,
        *,
        asset_class: AssetClass | str = AssetClass.CRYPTO,
        currency: Currency | str = "USD",
        refresh: bool = False,
    ) -> MarketCapRanking:
        """The largest assets of a market (see :meth:`AsyncToolkit.market_caps`)."""
        return self._run(
            self._inner.market_caps(
                top, asset_class=asset_class, currency=currency, refresh=refresh
            )
        )

    def statements(
        self,
        symbol: str,
        period: StatementPeriod | str = StatementPeriod.ANNUAL,
        *,
        refresh: bool = False,
    ) -> FinancialStatements:
        """An issuer's financial statements (see :meth:`AsyncToolkit.statements`)."""
        return self._run(self._inner.statements(symbol, period, refresh=refresh))

    def profile(self, symbol: str, *, filings: int = 20, refresh: bool = False) -> IssuerProfile:
        """An issuer's profile (see :meth:`AsyncToolkit.profile`)."""
        return self._run(self._inner.profile(symbol, filings=filings, refresh=refresh))

    def splits(self, symbol: str, *, refresh: bool = False) -> ShareSplits:
        """An instrument's share splits (see :meth:`AsyncToolkit.splits`)."""
        return self._run(self._inner.splits(symbol, refresh=refresh))

    def valuation(
        self,
        symbol: str,
        *,
        period: StatementPeriod | str = StatementPeriod.ANNUAL,
        start: DateLike = None,
        end: DateLike = None,
        frequency: Frequency | str = Frequency.DAY_1,
        shares_per_unit: float = 1.0,
        refresh: bool = False,
    ) -> Valuation:
        """An issuer's valuation on each bar (see :meth:`AsyncToolkit.valuation`)."""
        return self._run(
            self._inner.valuation(
                symbol,
                period=period,
                start=start,
                end=end,
                frequency=frequency,
                shares_per_unit=shares_per_unit,
                refresh=refresh,
            )
        )

    def venues(self, symbol: str, dataset: Dataset | str) -> tuple[str, ...]:
        """The venues that serve ``dataset`` of ``symbol`` (see :meth:`AsyncToolkit.venues`)."""
        return self._inner.venues(symbol, dataset)

    def check_sources(self, *, within: float = CHECK_TIMEOUT) -> tuple[SourceHeartbeat, ...]:
        """Check every source within ``within`` s (see :meth:`AsyncToolkit.check_sources`)."""
        return self._run(self._inner.check_sources(within=within))

    def load(self, path: str | Path, **spec: Any) -> PriceSeries:  # noqa: ANN401
        """Import a CSV or Parquet file (see :meth:`AsyncToolkit.load`)."""
        return self._inner.load(path, **spec)

    def from_dataframe(self, frame: pd.DataFrame, **spec: Any) -> PriceSeries:  # noqa: ANN401
        """Validate a DataFrame of bars (see :meth:`AsyncToolkit.from_dataframe`)."""
        return self._inner.from_dataframe(frame, **spec)

    def quality(self, series: PriceSeries) -> DataQualityReport:
        """Calendar-aware data-quality diagnosis."""
        return self._inner.quality(series)

    def report(
        self,
        subject: PriceSeries | Portfolio,
        options: ReportOptions | None = None,
        **settings: Unpack[ReportSettings],
    ) -> MarkdownReport:
        """Enriched report (see :meth:`AsyncToolkit.report`)."""
        return self._run(self._inner.report(subject, options, **settings))

    def _run[T](self, coroutine: Coroutine[Any, Any, T]) -> T:
        return self._runner.run(coroutine, self._timeout)

    def close(self) -> None:
        """Release network clients and stop the private event loop (idempotent)."""
        if self._closed:
            return
        self._closed = True
        try:
            self._runner.run(self._inner.aclose())
        finally:
            self._runner.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
