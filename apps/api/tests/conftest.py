"""Fixtures of the API tests: the app over SYNTHETIC series, never the network.

The series come from ``support.factories`` (seeded geometric Brownian motion, provider
``synthetic``): they prove the API works, not any market result.
"""

from __future__ import annotations

import os
import secrets
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from investinglab.config import Settings, get_settings
from investinglab.domain import (
    EUR,
    USD,
    AssetClass,
    BookDepthSeries,
    Currency,
    FlowSeries,
    Frequency,
    MarketCapRanking,
    MarketShare,
    MarketSnapshot,
    PositioningField,
    PositioningSeries,
    PriceSeries,
    RankedAsset,
    RateKind,
    RateSeries,
)
from investinglab.domain.fundamentals import FinancialStatements, StatementPeriod
from investinglab.domain.issuer import (
    Classification,
    Domicile,
    Filing,
    FiscalYearEnd,
    FormerName,
    IssuerProfile,
    Listing,
)
from investinglab.toolkit import AsyncToolkit
from investinglab_api.app import create_app
from investinglab_api.persistence import Database
from investinglab_api.persistence.ddl import APP_ROLE
from investinglab_api.persistence.migrate import upgrade
from investinglab_api.settings import ApiSettings, get_api_settings
from support.factories import (
    SYNTHETIC_SOURCE,
    business_days,
    gbm_prices,
    make_economic_series,
    make_fx_series,
    make_instrument,
    make_series,
    make_tape,
)
from support.fakes import (
    FakeBarsProvider,
    FakeBookDepthProvider,
    FakeEconomicProvider,
    FakeFlowProvider,
    FakeFundamentalsProvider,
    FakePositioningProvider,
    FakeProfileProvider,
    FakeRatesProvider,
    FakeReferenceProvider,
    FakeTradeTapeProvider,
)
from support.repositories import (
    InMemoryHeartbeatStore,
    InMemoryIncubationStore,
    InMemoryJobRepository,
    InMemoryPortfolioIncubationStore,
    InMemoryPortfolioRepository,
    InMemoryPredictionStore,
    InMemorySearchRegistry,
    InMemoryWatchStore,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Iterator
    from pathlib import Path

DAYS = business_days(600, start="2023-01-02")

# Read at import: the tests then run without any INVESTINGLAB_* variable (see below).
TEST_DATABASE_URL = os.environ.get("INVESTINGLAB_TEST_DATABASE_URL")
"""Administrator URL of a PostgreSQL server for the tests (they create their own database)."""
EUROPEAN = ("AAA.MC", "BBB.MC", "CCC.MC")


def synthetic_bars(symbol: str, index: pd.DatetimeIndex, *, seed: int) -> PriceSeries:
    """SYNTHETIC open, high, low and close: a random walk, open and close within each range."""
    rng = np.random.default_rng(seed)
    close = gbm_prices(len(index), seed=seed)
    spread = rng.uniform(0.002, 0.02, len(index))
    high, low = close * (1 + spread), close * (1 - spread)
    frequency = Frequency.HOUR_1 if index.tz is not None else Frequency.DAY_1
    return PriceSeries(
        instrument=make_instrument(symbol),
        frequency=frequency,
        source=SYNTHETIC_SOURCE,
        data=pd.DataFrame(
            {
                "open": low + rng.uniform(0, 1, len(index)) * (high - low),
                "high": high,
                "low": low,
                "close": close,
            },
            index=index,
        ),
    )


def market_hours(days: int) -> pd.DatetimeIndex:
    """Hourly bars of the Madrid session (09:00-16:00 local) over ``days`` business days."""
    local = [
        pd.Timestamp(f"{day.date()} {hour:02d}:00", tz="Europe/Madrid")
        for day in business_days(days, start="2024-03-04")
        for hour in range(9, 17)
    ]
    return pd.DatetimeIndex(local).tz_convert("UTC")


def synthetic_series() -> list[PriceSeries]:
    """Three EUR equities, a USD equity, its USD→EUR fixings, an hourly series, and two with
    open, high and low (daily and hourly, for the price patterns)."""
    series = [
        make_series(
            gbm_prices(len(DAYS), mu=0.04 + 0.02 * i, sigma=0.15 + 0.05 * i, seed=i + 1),
            symbol=symbol,
            index=DAYS,
        )
        for i, symbol in enumerate(EUROPEAN)
    ]
    series.append(
        make_series(gbm_prices(len(DAYS), seed=11), symbol="USD.US", index=DAYS, currency=USD)
    )
    series.append(
        make_fx_series(
            gbm_prices(len(DAYS), mu=0.0, sigma=0.05, s0=0.9, seed=12), pair="USDEUR", index=DAYS
        )
    )
    hours = pd.date_range("2024-03-04 08:00", periods=40, freq="1h", tz="UTC")
    series.append(
        make_series(
            gbm_prices(len(hours), seed=13),
            symbol="HOURLY.MC",
            index=hours,
            frequency=Frequency.HOUR_1,
        )
    )
    series.append(synthetic_bars("BARS.MC", DAYS, seed=31))
    series.append(synthetic_bars("SESSION.MC", market_hours(20), seed=32))
    return series


def synthetic_flow() -> list[FlowSeries]:
    """SYNTHETIC flow: a pair with its aggressor side and a listed share with volume only."""
    rng = np.random.default_rng(21)
    days = DAYS[:60]
    volume = rng.uniform(100.0, 200.0, len(days))
    pair = make_instrument("SYN/USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None)
    traded = pd.DataFrame(
        {
            "volume": volume,
            "quote_volume": volume * 50.0,
            "trades": rng.integers(10, 50, len(days)).astype(float),
            "buy_volume": volume * rng.uniform(0.3, 0.7, len(days)),
        },
        index=days,
    )
    listed = pd.DataFrame({"volume": volume * 1_000}, index=days)
    return [
        FlowSeries(pair, Frequency.DAY_1, SYNTHETIC_SOURCE, traded),
        FlowSeries(make_instrument("AAA.MC"), Frequency.DAY_1, SYNTHETIC_SOURCE, listed),
    ]


def synthetic_funding() -> RateSeries:
    """SYNTHETIC funding of a perpetual swap, settled every 8 hours."""
    instants = pd.date_range("2024-03-01", periods=30, freq="8h", tz="UTC")
    rates = np.random.default_rng(22).normal(0.0001, 0.0001, len(instants))
    swap = make_instrument(
        "SYN/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    return RateSeries(
        swap,
        "synthetic-venue",
        RateKind.FUNDING,
        SYNTHETIC_SOURCE,
        pd.Series(rates, index=instants),
    )


def synthetic_positioning() -> PositioningSeries:
    """SYNTHETIC hourly positioning of a perpetual swap: open interest, its value and a ratio.

    One hour misses its ratio, as a venue sometimes skips a snapshot: it must stay null.
    """
    instants = pd.date_range("2024-03-01", periods=48, freq="1h", tz="UTC")
    rng = np.random.default_rng(23)
    contracts = 1_000.0 + rng.normal(0.0, 10.0, len(instants)).cumsum()
    ratio = rng.uniform(0.8, 1.6, len(instants))
    ratio[5] = np.nan
    swap = make_instrument(
        "SYN/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    frame = pd.DataFrame(
        {
            PositioningField.OPEN_INTEREST.value: contracts,
            PositioningField.OPEN_INTEREST_VALUE.value: contracts * 50.0,
            PositioningField.LONG_SHORT_ACCOUNTS.value: ratio,
        },
        index=instants,
    )
    return PositioningSeries(
        swap, "synthetic-oi", SYNTHETIC_SOURCE, Frequency.HOUR_1, frame, value_currency=USD
    )


def synthetic_book() -> BookDepthSeries:
    """SYNTHETIC hourly book depth of a perpetual swap within ±1 % and ±2 %.

    Cumulative by construction (±2 % holds at least ±1 %); one hour misses its asks within
    ±2 %, as a venue sometimes skips a band: they must stay null.
    """
    hours = pd.date_range("2024-03-01", periods=24, freq="1h", tz="UTC")
    rng = np.random.default_rng(24)
    columns: dict[tuple[str, str, float], np.ndarray] = {}
    for side in ("bid", "ask"):
        narrow = rng.uniform(50.0, 150.0, len(hours))
        wide = narrow + rng.uniform(0.0, 300.0, len(hours))
        for band, quantity in ((1.0, narrow), (2.0, wide)):
            columns["quantity", side, band] = quantity
            columns["notional", side, band] = quantity * 50.0
    columns["quantity", "ask", 2.0][3] = np.nan
    columns["notional", "ask", 2.0][3] = np.nan
    frame = pd.DataFrame(columns, index=hours)
    frame.columns = pd.MultiIndex.from_tuples(list(columns))
    swap = make_instrument(
        "SYN/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    return BookDepthSeries(
        swap, "synthetic-book", SYNTHETIC_SOURCE, Frequency.HOUR_1, frame, notional_currency=USD
    )


TAPE_START = pd.Timestamp("2026-03-02 09:00", tz="UTC")
"""Start of the SYNTHETIC tape of SYN/USDT: 15 minutes of trades (``support.factories``)."""


SNAPSHOT_TIME = pd.Timestamp("2024-03-01 12:00", tz="UTC").to_pydatetime()


def synthetic_market() -> tuple[MarketSnapshot, MarketCapRanking]:
    """A SYNTHETIC crypto market: its snapshot and its three largest assets."""
    snapshot = MarketSnapshot(
        AssetClass.CRYPTO,
        USD,
        SNAPSHOT_TIME,
        SYNTHETIC_SOURCE,
        total_market_cap=1.0e12,
        total_volume_24h=5.0e10,
        market_cap_change_24h=0.02,
        assets=100,
        dominance=(MarketShare("SYNA", 0.5), MarketShare("SYNB", 0.2)),
    )
    assets = (
        RankedAsset(1, "synthetic-a", "SYNA", "Synthetic A", price=100.0, market_cap=5.0e11),
        RankedAsset(2, "synthetic-b", "SYNB", "Synthetic B", price=10.0, market_cap=2.0e11),
        RankedAsset(3, "synthetic-c", "SYNC", "Synthetic C"),  # nothing known but its name
    )
    ranking = MarketCapRanking(AssetClass.CRYPTO, USD, SNAPSHOT_TIME, SYNTHETIC_SOURCE, assets)
    return snapshot, ranking


def synthetic_statements(symbol: str = "BARS.MC", currency: Currency = EUR) -> FinancialStatements:
    """SYNTHETIC annual accounts of BARS.MC (or ``symbol``, in ``currency``), 2021-2024.

    The first three years carry a filing date; 2024 has none, so it is public at its legal
    deadline (2025-04-30), after the last bar (2025-04-18): a card on the last day reads 2023.
    The issuer reports no gross profit (``null``), like a bank.
    """
    years = pd.DatetimeIndex(["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31"])
    figures = pd.DataFrame(
        {
            "revenue": [80.0, 90.0, 100.0, 120.0],
            "operating_income": [12.0, 14.0, 16.0, 20.0],
            "ebit": [12.0, 14.0, 16.0, 20.0],
            "depreciation": [3.0, 3.0, 4.0, 4.0],
            "interest_expense": [-2.0, -2.0, -2.0, -2.5],
            "pretax_income": [10.0, 12.0, 14.0, 17.5],
            "tax_provision": [2.5, 3.0, 3.5, 4.375],
            "net_income": [7.5, 9.0, 10.5, 13.125],
            "total_assets": [200.0, 210.0, 220.0, 240.0],
            "total_equity": [50.0, 55.0, 60.0, 66.0],
            "total_debt": [60.0, 58.0, 55.0, 50.0],
            "cash": [10.0, 12.0, 15.0, 20.0],
            "current_assets": [40.0, 42.0, 45.0, 48.0],
            "current_liabilities": [30.0, 30.0, 30.0, 32.0],
            "shares_outstanding": [10.0, 10.0, 10.0, 10.0],
            "operating_cash_flow": [9.0, 10.0, 12.0, 15.0],
            "free_cash_flow": [6.0, 7.0, 8.0, 10.0],
            "dividends_paid": [-3.0, -3.6, -4.2, -5.25],
        },
        index=years,
    )
    days = [pd.Timestamp(day) for day in ("2022-02-25", "2023-02-24", "2024-02-23")]
    filed = pd.Series([*days, pd.NaT], index=years, dtype="datetime64[ns]")
    return FinancialStatements(
        symbol, currency, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, figures, filed
    )


def synthetic_profile() -> IssuerProfile:
    """The SYNTHETIC issuer of BARS.MC: an annual report, a current one and a former name."""
    annual = Filing(
        "10-K",
        date(2025, 2, 24),
        datetime(2025, 2, 24, 21, 5, tzinfo=UTC),
        date(2024, 12, 31),
        "0000000001-25-000002",
        "https://example.com/synthetic/10k.htm",
        "Annual report",
    )
    current = Filing(
        "8-K",
        date(2025, 4, 1),
        datetime(2025, 4, 1, 20, 30, tzinfo=UTC),
        date(2025, 4, 1),
        "0000000001-25-000003",
        "https://example.com/synthetic/8k.htm",
        items=("2.02", "9.01"),
    )
    return IssuerProfile(
        "BARS.MC",
        "SYNTHETIC BARS SA",
        SYNTHETIC_SOURCE,
        identifiers={"cik": "0000000001"},
        sector=Classification("SIC division", "D", "Manufacturing"),
        industry=Classification("SIC", "3571", "Electronic Computers"),
        fiscal_year_end=FiscalYearEnd(12, 31),
        incorporation=Domicile("Spain"),
        domicile=Domicile("Spain", None, "Madrid"),
        filer_category=("Non-accelerated filer",),
        listings=(Listing("BARS.MC", "BME"),),
        former_names=(FormerName("SYNTHETIC OLD SA", date(2010, 1, 4), date(2019, 6, 28)),),
        filings=(current, annual),
    )


def synthetic_estr() -> object:
    """A synthetic €STR at 3 %, each month published at the start of the next."""
    months = pd.date_range("2022-12-01", "2025-06-01", freq="MS")
    rows = [
        (str(month.date()), str((month + pd.offsets.MonthBegin(1)).date()), 3.0) for month in months
    ]
    return make_economic_series("ECBESTRVOLWGTTRMDMNRT", rows=rows)


@pytest.fixture(autouse=True)
def _isolated_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[None]:
    """Ignore the developer's environment and never reach the network."""
    for key in list(os.environ):
        if key.startswith("INVESTINGLAB_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("INVESTINGLAB_OFFLINE", "true")
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
    get_settings.cache_clear()
    get_api_settings.cache_clear()
    yield
    get_settings.cache_clear()
    get_api_settings.cache_clear()


@pytest.fixture
def bars() -> FakeBarsProvider:
    """The synthetic bars provider (inspect its calls or add errors in a test)."""
    return FakeBarsProvider("synthetic", {s.symbol: s for s in synthetic_series()})


@pytest.fixture
def core_settings(tmp_path: Path) -> Settings:
    """Core settings with a private data folder."""
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def toolkit(bars: FakeBarsProvider, core_settings: Settings) -> AsyncToolkit:
    """A toolkit over the synthetic providers."""
    rates = FakeEconomicProvider("rates", {"ECBESTRVOLWGTTRMDMNRT": synthetic_estr()})  # type: ignore[dict-item]
    flow = FakeFlowProvider("synthetic-flow", {f.symbol: f for f in synthetic_flow()})
    funding = FakeRatesProvider("synthetic-venue", {"SYN/USDT:USDT": synthetic_funding()})
    positioning = FakePositioningProvider(
        "synthetic-oi", {"SYN/USDT:USDT": synthetic_positioning()}
    )
    book = FakeBookDepthProvider("synthetic-book", {"SYN/USDT:USDT": synthetic_book()})
    tape = make_tape(600, start="2026-03-02 09:00", minutes=15, symbol="SYN/USDT")
    trades = FakeTradeTapeProvider("synthetic-tape", {"SYN/USDT": tape})
    snapshot, ranking = synthetic_market()
    market = FakeReferenceProvider("synthetic-market", snapshot=snapshot, ranking=ranking)
    # CCC.MC trades in euros and reports in dollars: its accounts need the USDEUR fixings.
    accounts = FakeFundamentalsProvider(
        "synthetic-filings",
        {"BARS.MC": synthetic_statements(), "CCC.MC": synthetic_statements("CCC.MC", USD)},
    )
    issuers = FakeProfileProvider("synthetic-issuers", {"BARS.MC": synthetic_profile()})
    return AsyncToolkit.from_settings(
        core_settings,
        providers=[
            bars,
            rates,
            flow,
            funding,
            positioning,
            book,
            trades,
            market,
            accounts,
            issuers,
        ],
        cache=False,
    )


@pytest.fixture
def saved() -> InMemoryPortfolioRepository:
    """The in-memory repository the ``client`` saves portfolios in."""
    return InMemoryPortfolioRepository()


@pytest.fixture
def jobs() -> InMemoryJobRepository:
    """The in-memory repository the ``client`` submits jobs to (``queue`` is what was queued)."""
    return InMemoryJobRepository()


@pytest.fixture
def heartbeats() -> InMemoryHeartbeatStore:
    """The in-memory status of the data sources the ``client`` reads (the worker records it)."""
    return InMemoryHeartbeatStore()


@pytest.fixture
def predictions() -> InMemoryPredictionStore:
    """The in-memory record of direction calls the ``client`` reads (the worker keeps them)."""
    return InMemoryPredictionStore()


@pytest.fixture
def incubations() -> InMemoryIncubationStore:
    """The in-memory incubations the ``client`` fixes and reads."""
    return InMemoryIncubationStore()


@pytest.fixture
def portfolio_incubations() -> InMemoryPortfolioIncubationStore:
    """The in-memory portfolio incubations the ``client`` fixes and reads."""
    return InMemoryPortfolioIncubationStore()


@pytest.fixture
def searches() -> InMemorySearchRegistry:
    """The in-memory Laboratory searches the ``client`` lists (the worker records them)."""
    return InMemorySearchRegistry()


@pytest.fixture
def watches(jobs: InMemoryJobRepository) -> InMemoryWatchStore:
    """The in-memory watched markets the ``client`` keeps; their nights queue on ``jobs``."""
    return InMemoryWatchStore(jobs)


@pytest.fixture
def client(  # noqa: PLR0917 - every store the API is given
    toolkit: AsyncToolkit,
    core_settings: Settings,
    saved: InMemoryPortfolioRepository,
    jobs: InMemoryJobRepository,
    heartbeats: InMemoryHeartbeatStore,
    predictions: InMemoryPredictionStore,
    incubations: InMemoryIncubationStore,
    portfolio_incubations: InMemoryPortfolioIncubationStore,
    searches: InMemorySearchRegistry,
    watches: InMemoryWatchStore,
) -> Iterator[TestClient]:
    """A client of the API wired to the synthetic providers and in-memory repositories."""
    app = create_app(
        ApiSettings(),
        core_settings=core_settings,
        toolkit=toolkit,
        portfolios=saved,
        jobs_repository=jobs,
        heartbeats=heartbeats,
        prediction_store=predictions,
        incubation_store=incubations,
        portfolio_incubation_store=portfolio_incubations,
        search_registry=searches,
        watch_store=watches,
    )
    with TestClient(app) as test_client:
        yield test_client


# ── PostgreSQL ─────────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def postgres() -> Iterator[dict[str, str]]:
    """A fresh, migrated database: its administrator URL and the application's.

    The application connects with a role that only has the privileges of ``investinglab_app``
    (no superuser, no ownership), as in production: row-level security and the append-only
    triggers bind it. Skipped without ``INVESTINGLAB_TEST_DATABASE_URL``; in CI that is an
    error, never a silent skip.
    """
    if TEST_DATABASE_URL is None:
        if os.environ.get("CI"):
            pytest.fail(
                "CI must set INVESTINGLAB_TEST_DATABASE_URL: the database tests ran nowhere"
            )
        pytest.skip("needs PostgreSQL: set INVESTINGLAB_TEST_DATABASE_URL")
    server = make_url(TEST_DATABASE_URL)
    suffix = secrets.token_hex(4)
    name, role, password = (
        f"investinglab_test_{suffix}",
        f"investinglab_app_{suffix}",
        secrets.token_hex(8),
    )
    connection = server.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(connection, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    owner = server.set(database=name)
    upgrade(owner.render_as_string(hide_password=False))
    with psycopg.connect(connection, autocommit=True) as admin:
        admin.execute(f"CREATE ROLE \"{role}\" LOGIN PASSWORD '{password}' IN ROLE {APP_ROLE}")
    try:
        yield {
            "owner": owner.render_as_string(hide_password=False),
            "app": owner.set(username=role, password=password).render_as_string(
                hide_password=False
            ),
        }
    finally:
        with psycopg.connect(connection, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
            admin.execute(f'DROP ROLE "{role}"')


@pytest.fixture
async def database(postgres: dict[str, str]) -> AsyncIterator[Database]:
    """The database as the application sees it (restricted role)."""
    db = Database(postgres["app"])
    yield db
    await db.dispose()


type Body = dict[str, object]


@pytest.fixture
def portfolio() -> Callable[..., Body]:
    """Build the request body of a portfolio of the synthetic equities (fields overridable)."""

    def build(**changes: object) -> Body:
        body: Body = {
            "name": "Synthetic core",
            "holdings": [
                {"symbol": "AAA.MC", "weight": 0.5},
                {"symbol": "BBB.MC", "weight": 0.3},
                {"symbol": "CCC.MC", "weight": 0.2},
            ],
        }
        body.update(changes)
        return body

    return build
