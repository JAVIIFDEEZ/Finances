from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

import pandas as pd
import pytest
import respx

from investinglab.analytics.backtest import ExitReason
from investinglab.analytics.direction import Call, Verdict
from investinglab.analytics.relative import relative_performance
from investinglab.analytics.search import GeneticConfig, SearchDirection, StrategySpec
from investinglab.analytics.validation import sharpe_consistency
from investinglab.config import Settings
from investinglab.domain import (
    EUR,
    EXCHANGES,
    OVERNIGHT_ACT_360,
    PRESETS,
    USD,
    AssetClass,
    BookDepthSeries,
    ConvictionConfig,
    DomainError,
    FinancialStatements,
    FrameIssue,
    Frequency,
    IncubationCheck,
    IncubationPolicy,
    KeptStrategy,
    LaboratoryConfig,
    LeaderLog,
    LeaderSide,
    LeaderTrade,
    MarketCapRanking,
    MarketShare,
    MarketSnapshot,
    OverlayRefusal,
    Pillar,
    PillarIssue,
    Portfolio,
    PortfolioIncubationPlan,
    PortfolioMember,
    PositioningField,
    PositioningSeries,
    PriceAdjustment,
    PriceSeries,
    RankedAsset,
    RateKind,
    RateSeries,
    Retest,
    RobustnessBudget,
    SearchRecord,
    ShareSplits,
    Standing,
    StatementPeriod,
    backtest_strategy,
    market_costs,
    price_patterns,
)
from investinglab.domain.incubation import (
    PROMISE_DAYS,
    daily_returns,
    market_utc,
    statistical_evidence,
)
from investinglab.domain.portfolio_incubation import portfolio_facts
from investinglab.domain.predictions import PredictionRecord, Status
from investinglab.domain.series import MIN_OBSERVATIONS
from investinglab.domain.strategy import strategy_from_dict
from investinglab.ports import (
    Canary,
    Dataset,
    MarketCapRequest,
    ProviderCapabilities,
    RatesRequest,
)
from investinglab.services import DataUnavailableError, ProviderRegistry
from investinglab.toolkit import (
    AsyncToolkit,
    Toolkit,
    _EventLoopThread,
    _perpetual_of,
    _prefer_fresh_funding,
)
from support.cassettes import load_cassette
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
    BARS_CAPABILITIES,
    FakeBarsProvider,
    FakeBookDepthProvider,
    FakeEconomicProvider,
    FakeFundamentalsProvider,
    FakePositioningProvider,
    FakeRatesProvider,
    FakeReferenceProvider,
    FakeTradeTapeProvider,
)
from support.repositories import InMemoryPredictionStore

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from investinglab.domain import PermutationTest
    from investinglab.services.registry import AnyProvider

INDEX = business_days(300)
MADRID = "Europe/Madrid"  # where the factories' instruments trade
A = make_series(gbm_prices(300, seed=1), symbol="A.MC", index=INDEX)
B = make_series(gbm_prices(300, seed=2), symbol="B.MC", index=INDEX)
US = make_series(gbm_prices(300, seed=3), symbol="US", index=INDEX, currency=USD)
BARS = make_series(gbm_prices(300, seed=7), symbol="BARS.MC", index=INDEX, ohlc=True)
USD_EUR = make_fx_series(
    gbm_prices(320, mu=0.0, sigma=0.05, s0=0.9, seed=4),
    pair="USDEUR",
    index=business_days(320, start="2023-12-01"),
)


def _estr() -> object:
    months = pd.date_range("2023-11-01", "2025-03-01", freq="MS")
    rows = [
        (str(month.date()), str((month + pd.offsets.MonthBegin(1)).date()), 3.5) for month in months
    ]
    return make_economic_series("ECBESTRVOLWGTTRMDMNRT", rows=rows)


def _settings(tmp_path: Path, **changes: object) -> Settings:
    return Settings(data_dir=tmp_path / "data", **changes)  # type: ignore[arg-type]


@pytest.fixture
def toolkit(tmp_path: Path) -> Iterator[Toolkit]:
    bars = FakeBarsProvider("fake", {s.symbol: s for s in (A, B, US, BARS, USD_EUR)})
    rates = FakeEconomicProvider("rates", {"ECBESTRVOLWGTTRMDMNRT": _estr()})  # type: ignore[dict-item]
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, rates], cache=False) as tk:
        yield tk


def test_series_and_concurrent_batches(toolkit: Toolkit) -> None:
    series = toolkit.series("A.MC", start=INDEX[100], end="2024-12-31")
    batch = toolkit.many(["A.MC", "B.MC", "MISSING"])

    assert series.start == INDEX[100]
    assert series.end <= pd.Timestamp("2024-12-31")
    assert batch.summary() == "2/3 succeeded; failed: MISSING"
    assert toolkit.providers == ("fake", "rates")


def test_portfolios_are_converted_to_the_base_currency(toolkit: Toolkit) -> None:
    portfolio = toolkit.portfolio("Mixed", {"A.MC": 0.5, "US": 0.5}, base_currency="EUR")

    assert isinstance(portfolio, Portfolio)
    assert portfolio.base_currency == EUR
    assert {s.currency for s in portfolio.series} == {EUR}


def test_single_currency_portfolios_need_no_base(toolkit: Toolkit) -> None:
    portfolio = toolkit.portfolio("Core", {"A.MC": 0.6, "B.MC": 0.4}, frequency="1d")

    assert portfolio.base_currency == EUR
    assert portfolio.weights.tolist() == [0.6, 0.4]


def test_mixed_currencies_need_a_base(toolkit: Toolkit) -> None:
    with pytest.raises(DomainError, match="pass base_currency"):
        toolkit.portfolio("Mixed", {"A.MC": 0.5, "US": 0.5})


def test_missing_holdings_abort_the_portfolio(toolkit: Toolkit) -> None:
    with pytest.raises(DataUnavailableError, match="1/2 succeeded; failed: MISSING"):
        toolkit.portfolio("Broken", {"A.MC": 0.5, "MISSING": 0.5})


def test_reports_use_the_point_in_time_risk_free_rate(toolkit: Toolkit) -> None:
    report = toolkit.report(A, language="en")

    # €STR at 3.5 % (ACT/360, overnight) is an effective 3.61 % a year.
    assert "| Average risk-free rate (effective annual) | 3.61% |" in report
    assert "0% risk-free" not in report
    assert "Data was checked against the official market sessions" in report


def test_explicit_rates_are_respected(toolkit: Toolkit) -> None:
    report = toolkit.report(A, language="en", risk_free_rate=0.01)

    assert "| Average risk-free rate (effective annual) | 1.00% |" in report


def test_portfolio_reports_are_enriched_too(toolkit: Toolkit) -> None:
    portfolio = toolkit.portfolio("Core", {"A.MC": 0.6, "B.MC": 0.4})

    report = toolkit.report(portfolio, language="en")

    assert "| Average risk-free rate (effective annual) | 3.61% |" in report


def test_without_a_rate_source_the_report_says_so(tmp_path: Path) -> None:
    bars = FakeBarsProvider("fake", {"A.MC": A})
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars], cache=False) as tk:
        report = tk.report(A, language="en")

    assert "Sharpe and Sortino use a 0% risk-free rate." in report


def test_currencies_without_a_rate_series_are_skipped(toolkit: Toolkit) -> None:
    chf = make_series(gbm_prices(60), symbol="CHF.S", currency=EUR.__class__("CHF"))

    assert "0% risk-free" in toolkit.report(chf, language="en")


def test_intraday_subjects_keep_the_given_rate(toolkit: Toolkit) -> None:
    index = pd.date_range("2024-03-04 14:30", periods=40, freq="1h", tz="UTC")
    intraday = make_series(gbm_prices(40), index=index, frequency=Frequency.HOUR_1)

    assert "0% risk-free" in toolkit.report(intraday, language="en")


def test_metrics_use_the_point_in_time_rate(toolkit: Toolkit) -> None:
    index = pd.date_range("2024-03-04 14:30", periods=40, freq="1h", tz="UTC")
    intraday = make_series(gbm_prices(40), index=index, frequency=Frequency.HOUR_1)

    daily = toolkit.metrics(A)
    hourly = toolkit.metrics(intraday)

    assert daily.risk_free_rate == pytest.approx(OVERNIGHT_ACT_360.effective_annual(0.035))
    assert daily.risk_free_periods == daily.periods
    assert hourly.risk_free_rate == 0.0  # no point-in-time rate for intraday data


def test_provider_capabilities_follow_the_preference_order(toolkit: Toolkit) -> None:
    capabilities = toolkit.asynchronous.provider_capabilities()

    assert list(capabilities) == ["fake", "rates"]
    assert all(isinstance(c, ProviderCapabilities) for c in capabilities.values())


def test_local_files_are_served_as_a_provider(tmp_path: Path) -> None:
    folder = tmp_path / "files"
    folder.mkdir()
    pd.DataFrame({"Date": INDEX.strftime("%Y-%m-%d"), "Close": A.prices.to_numpy()}).to_csv(
        folder / "LOCAL.csv", index=False
    )
    (folder / "instruments.toml").write_text('["LOCAL"]\ncurrency = "EUR"\nexchange = "XMAD"\n')

    with Toolkit.from_settings(_settings(tmp_path, local_data_dir=folder)) as tk:
        series = tk.series("LOCAL")
        again = tk.series("LOCAL")  # served from the Parquet cache

    assert tk.providers == ("files",)
    assert series.prices.tolist() == pytest.approx(A.prices.tolist())
    assert again.prices.equals(series.prices)


REMOTE = (
    "ecb",
    "yahoo",
    "binance",
    "kraken",
    "coinbase",
    "okx",
    "deribit",
    "alternative_me",
    "coingecko",
)


def test_the_default_remote_providers(tmp_path: Path) -> None:
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / "instruments.toml").write_text("")
    online = _settings(tmp_path, offline=False)

    with Toolkit.from_settings(online, cache=False) as alone:
        assert alone.providers == REMOTE
    with Toolkit.from_settings(_settings(tmp_path, offline=False, local_data_dir=folder)) as tk:
        assert tk.providers == ("files", *REMOTE)  # the user's own files come first
    with Toolkit.from_settings(_settings(tmp_path, local_data_dir=folder)) as offline:
        assert offline.providers == ("files",)
    own = FakeBarsProvider("yahoo")
    with Toolkit.from_settings(online, providers=[own], cache=False) as replaced:
        assert replaced.providers == ("yahoo", *(name for name in REMOTE if name != "yahoo"))


def test_edgar_is_asked_first_for_statements_once_the_settings_say_who_asks(
    tmp_path: Path,
) -> None:
    declared = _settings(tmp_path, offline=False, sec_user_agent="SYNTHETIC a@example.com")

    with Toolkit.from_settings(declared, cache=False) as tk:
        assert tk.providers == ("ecb", "sec", *REMOTE[1:])
        registry = tk._inner._registry
        names = [p.name for p in registry.fundamentals_candidates("AAPL", AssetClass.EQUITY)]
        assert names == ["sec", "yahoo"]
        assert [p.name for p in registry.fundamentals_candidates("SAN.MC")] == ["yahoo"]
        assert [p.name for p in registry.profile_candidates("AAPL")] == ["sec", "yahoo"]
        assert [p.name for p in registry.profile_candidates("SAN.MC")] == ["yahoo"]


def test_every_default_remote_source_has_a_canary(tmp_path: Path) -> None:
    with Toolkit.from_settings(_settings(tmp_path, offline=False), cache=False) as tk:
        canaries = {p.name: p.capabilities.canary for p in tk._inner._registry.providers}

    # Each one is a request its provider serves: ProviderCapabilities checks it (ADR-0047).
    assert tuple(canaries) == REMOTE
    assert all(canary is not None for canary in canaries.values())
    assert canaries["yahoo"] == Canary(Dataset.BARS, "^GSPC")
    assert canaries["deribit"] == Canary(Dataset.HOLDING_RATES, "BTC/USD:BTC")


def test_sources_are_checked_past_the_cache(tmp_path: Path) -> None:
    capabilities = replace(BARS_CAPABILITIES, canary=Canary(Dataset.BARS, "SPY"))
    venue = FakeBarsProvider("venue", {"SPY": make_series(symbol="SPY")}, capabilities=capabilities)
    files = FakeBarsProvider("files", {"SPY": make_series(symbol="SPY")})

    with Toolkit.from_settings(_settings(tmp_path), providers=[files, venue]) as tk:
        (heartbeat,) = tk.check_sources()
        tk.check_sources(within=5.0)

    assert (heartbeat.provider, heartbeat.ok) == ("venue", True)
    assert len(venue.calls) == 2  # asked every time, never answered from the cache
    assert files.calls == []  # without a canary, not checked


def test_venue_pairs_bring_their_flow_and_listed_symbols_their_volume(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)
    pair, listed = load_cassette("binance/btc_usdt_1d"), load_cassette("yahoo/san_mc_1d")

    with respx.mock() as router, Toolkit.from_settings(online, cache=False) as tk:
        pair.play(router)
        listed.play(router)
        bars = tk.series("BTC/USDT", start="2026-10-01", end="2026-10-20")
        flow = tk.flow("BTC/USDT", start="2026-10-01", end="2026-10-20")
        volume = tk.flow("SAN.MC", start="2024-05-02", end="2024-05-31")

    assert (bars.source.provider, flow.source.provider) == ("binance", "binance")
    assert flow.aligned_with(bars).cvd.iloc[-1] == pytest.approx(flow.delta.sum())
    assert volume.source.provider == "yahoo"
    assert not volume.has_aggressor_side


def test_funding_of_a_perpetual_swap_comes_from_okx(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)
    cassette = load_cassette("okx/btc_usdt_swap_funding")

    with respx.mock() as router, Toolkit.from_settings(online, cache=False) as tk:
        cassette.play(router)
        funding = tk.holding_rates("BTC/USDT:USDT", start="2026-10-01", end="2026-10-10")
        with pytest.raises(DataUnavailableError, match="no registered provider can serve"):
            tk.holding_rates("SAN.MC", kind="borrow")

    assert (funding.venue, funding.kind, len(funding)) == ("okx", RateKind.FUNDING, 30)


def test_hourly_funding_comes_from_deribit_when_named(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)
    cassette = load_cassette("deribit/btc_usd_funding")
    request = cassette.rates_request

    with respx.mock() as router, Toolkit.from_settings(online, cache=False) as tk:
        cassette.play(router)
        funding = tk.holding_rates(
            request.symbol, venue="deribit", start=request.start, end=request.end
        )
        venues = tk.venues("BTC/USD:BTC", "holding_rates")

    assert (funding.venue, len(funding), funding.interval) == ("deribit", 240, pd.Timedelta("1h"))
    assert venues[-1] == "deribit"  # asked last when no venue is named


def test_binance_keeps_its_verified_dumps_in_the_cache_folder(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)
    cassette = load_cassette("binance/btc_usdt_swap_funding")
    request = cassette.rates_request
    kept = tmp_path / "data" / "cache" / "dumps" / "binance"

    for cache in (False, True):
        with respx.mock() as router, Toolkit.from_settings(online, cache=cache) as tk:
            cassette.play(router)
            tk.holding_rates(request.symbol, venue="binance", start=request.start, end=request.end)
        archives = sorted(path.name for path in kept.rglob("*.zip"))
        assert archives == (
            []
            if not cache
            else [f"BTCUSDT-fundingRate-2026-{month}.zip" for month in ("08", "09", "10")]
        )


def test_series_are_downloaded_from_yahoo(tmp_path: Path) -> None:
    cassette = load_cassette("yahoo/san_mc_1d")
    online = _settings(tmp_path, offline=False)

    with respx.mock() as router, Toolkit.from_settings(online) as tk:
        (route,) = cassette.play(router)
        series = tk.series("SAN.MC", start="2024-05-02", end="2024-05-31")
        again = tk.series("SAN.MC", start="2024-05-02", end="2024-05-31")  # from the cache
        assert route.call_count == 1

    assert series.source.provider == "yahoo"
    assert len(series) == len(again) == 22


@pytest.mark.parametrize(
    ("symbol", "swap"),
    [
        ("BTC/USDT", "BTC/USDT:USDT"),
        ("ETH/USDC", "ETH/USDC:USDC"),
        ("BTC/USD", "BTC/USD:BTC"),  # no venue settles a swap in dollars: the inverse one
        ("SAN.MC", None),
        ("BTC-USD", None),
        ("BTC/USDT:USDT", None),
    ],
)
def test_the_perpetual_of_a_pair(symbol: str, swap: str | None) -> None:
    assert _perpetual_of(symbol) == swap


def test_funding_is_asked_of_the_up_to_date_venue_first() -> None:
    registry = ProviderRegistry()
    for name in ("deribit", "binance", "okx", "broker"):
        registry.register(FakeRatesProvider(name))

    _prefer_fresh_funding(registry)

    funding = RatesRequest("BTC/USDT:USDT", RateKind.FUNDING)
    names = [p.name for p in registry.rates_candidates(funding)]
    assert names == ["okx", "binance", "deribit", "broker"]
    alone = ProviderRegistry()
    alone.register(FakeBarsProvider("okx"))  # a caller's provider of that name, without rates
    _prefer_fresh_funding(alone)  # nothing to order, and no error
    assert alone.names == ("okx",)


def test_positioning_reads_the_last_days_and_venues_lists_who_serves(tmp_path: Path) -> None:
    swap = make_instrument(
        "BTC/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    hours = pd.date_range("2026-11-15", periods=3, freq="1h", tz="UTC")
    frame = pd.DataFrame({PositioningField.OPEN_INTEREST.value: [1.0, 2.0, 3.0]}, hours)
    series = {
        name: PositioningSeries(swap, name, SYNTHETIC_SOURCE, Frequency.HOUR_1, frame)
        for name in ("okx", "binance")
    }
    binance = FakePositioningProvider("binance", {"BTC/USDT:USDT": series["binance"]})
    okx = FakePositioningProvider("okx", {"BTC/USDT:USDT": series["okx"]})
    funding = FakeRatesProvider("swaps")
    providers: list[AnyProvider] = [binance, okx, funding]
    with Toolkit.from_settings(_settings(tmp_path), providers=providers, cache=False) as tk:
        found = tk.positioning("BTC/USDT:USDT", end="2026-11-16")
        on_binance = tk.positioning("BTC/USDT:USDT", venue="binance", start="2026-11-01")
        venues = tk.venues("BTC/USDT:USDT", "positioning")
        funding_venues = tk.venues("BTC/USDT:USDT", Dataset.HOLDING_RATES)
        with pytest.raises(DomainError, match="not served per venue"):
            tk.venues("BTC/USDT", "bars")

    assert venues == ("okx", "binance")  # the up-to-date venue first, whatever the order given
    assert funding_venues == ("swaps",)
    assert found.venue == "okx"
    asked = okx.calls[0]
    assert (asked.start, asked.end, asked.frequency) == (
        date(2026, 10, 17),  # thirty days before the end
        date(2026, 11, 16),
        Frequency.HOUR_1,
    )
    assert on_binance.venue == "binance"
    assert binance.calls[0].start == date(2026, 11, 1)


def test_book_depth_reads_the_last_week_and_venues_lists_who_serves(tmp_path: Path) -> None:
    swap = make_instrument(
        "BTC/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    hours = pd.date_range("2026-11-15", periods=2, freq="1h", tz="UTC")
    values = {("quantity", "bid", 1.0): [10.0, 11.0], ("quantity", "ask", 1.0): [9.0, 12.0]}
    frame = pd.DataFrame(values, index=hours)
    frame.columns = pd.MultiIndex.from_tuples(list(values))
    book = BookDepthSeries(swap, "binance", SYNTHETIC_SOURCE, Frequency.HOUR_1, frame)
    binance = FakeBookDepthProvider("binance", {"BTC/USDT:USDT": book})
    with Toolkit.from_settings(_settings(tmp_path), providers=[binance], cache=False) as tk:
        found = tk.book_depth("BTC/USDT:USDT", end="2026-11-16")
        venues = tk.venues("BTC/USDT:USDT", "book_depth")

    assert venues == ("binance",)
    assert found.imbalance(1.0).iloc[0] == pytest.approx(1 / 19)
    asked = binance.calls[0]
    assert (asked.start, asked.end, asked.frequency) == (
        date(2026, 11, 9),  # a week before the end
        date(2026, 11, 16),
        Frequency.HOUR_1,
    )


def test_trades_read_the_last_minutes_up_to_now_or_the_window_asked(tmp_path: Path) -> None:
    tape = make_tape(start="2026-03-02 09:00", minutes=15)
    venue = FakeTradeTapeProvider("venue", {"TEST/USDT": tape})
    with Toolkit.from_settings(_settings(tmp_path), providers=[venue], cache=False) as tk:
        found = tk.trades("TEST/USDT", end="2026-03-02 09:15")
        # The fake answers the same tape: a window it does not cover is refused.
        with pytest.raises(DataUnavailableError, match="returned the trades of"):
            tk.trades("TEST/USDT", start="2026-03-02 10:00+01:00", end="2026-03-02 09:10")
        before = datetime.now(UTC).replace(second=0, microsecond=0)
        with pytest.raises(DataUnavailableError):
            tk.trades("TEST/USDT", window=timedelta(minutes=5), venue="venue")
        venues = tk.venues("TEST/USDT", "trades")

    assert found is tape
    assert venues == ("venue",)
    window, moments, latest = venue.calls
    # A moment without a timezone is read as UTC; the default window is the last 15 minutes.
    assert (window.start, window.end) == (tape.start, tape.end)
    assert (moments.start, moments.end) == (
        datetime(2026, 3, 2, 9, tzinfo=UTC),
        datetime(2026, 3, 2, 9, 10, tzinfo=UTC),
    )
    assert latest.end >= before  # the start of the minute it was asked in: whole minutes
    assert (latest.end.second, latest.end.microsecond) == (0, 0)
    assert latest.end - latest.start == timedelta(minutes=5)
    assert latest.venue == "venue"


def test_the_crypto_market_is_read_as_dated_snapshots(tmp_path: Path) -> None:
    now = pd.Timestamp("2026-11-22 15:00", tz="UTC").to_pydatetime()
    snapshot = MarketSnapshot(
        AssetClass.CRYPTO, USD, now, SYNTHETIC_SOURCE, 2.0e12, dominance=(MarketShare("BTC", 0.6),)
    )
    assets = tuple(RankedAsset(rank, f"c{rank}", f"C{rank}", f"Coin {rank}") for rank in (1, 2, 3))
    ranking = MarketCapRanking(AssetClass.CRYPTO, USD, now, SYNTHETIC_SOURCE, assets)
    gecko = FakeReferenceProvider("gecko", snapshot=snapshot, ranking=ranking)
    with Toolkit.from_settings(_settings(tmp_path), providers=[gecko], cache=False) as tk:
        found = tk.market_snapshot()
        top = tk.market_caps(2)
        everything = tk.market_caps()

    assert found.share_of("BTC") == 0.6
    assert [asset.symbol for asset in top.assets] == ["C1", "C2"]
    assert len(everything) == 3
    asked = gecko.calls[-1]
    assert isinstance(asked, MarketCapRequest)
    assert (asked.asset_class, str(asked.currency), asked.top) == (AssetClass.CRYPTO, "USD", 100)


def test_an_issuers_statements_and_their_ratios(tmp_path: Path) -> None:
    ends = pd.DatetimeIndex(["2023-12-31", "2024-12-31"])
    figures = pd.DataFrame({"revenue": [100.0, 110.0], "net_income": [10.0, 12.1]}, index=ends)
    annual = FinancialStatements("SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, figures)
    filings = FakeFundamentalsProvider("filings", {"SYN.MC": annual})
    with Toolkit.from_settings(_settings(tmp_path), providers=[filings], cache=False) as tk:
        found = tk.statements("SYN.MC")
        with pytest.raises(DataUnavailableError, match="annual statements"):
            tk.statements("SYN.MC", "quarterly")  # it only has annual ones

    assert found.ratios()["net_margin"].tolist() == pytest.approx([0.1, 0.11])
    assert [call.period for call in filings.calls] == [
        StatementPeriod.ANNUAL,
        StatementPeriod.QUARTERLY,
    ]


def test_an_issuers_valuation_reads_its_prices_statements_and_splits(tmp_path: Path) -> None:
    ends = pd.DatetimeIndex(["2023-12-31", "2024-12-31"])
    figures = pd.DataFrame(
        {"net_income": [10.0, 12.0], "shares_outstanding": [10.0, 10.0]}, index=ends
    )
    annual = FinancialStatements("SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, figures)
    days = pd.bdate_range("2025-05-05", periods=5)
    prices = make_series([10.0] * 5, symbol="SYN.MC", index=days)
    prices = prices.with_bars(prices.bars, adjustment=PriceAdjustment.SPLITS)
    split = ShareSplits("SYN.MC", SYNTHETIC_SOURCE, pd.Series([2.0], index=ends[-1:]))
    filings = FakeFundamentalsProvider("filings", {"SYN.MC": annual}, splits={"SYN.MC": split})
    bars = FakeBarsProvider("fake", {"SYN.MC": prices})
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, filings], cache=False) as tk:
        found = tk.valuation("SYN.MC")
        splits = tk.splits("SYN.MC")

    assert found.latest()["market_cap"] == pytest.approx(100.0)  # the split was before the end
    assert found.latest()["price_to_earnings"] == pytest.approx(100 / 12)
    assert splits.ratios.tolist() == [2.0]
    assert [call.period for call in filings.calls] == [StatementPeriod.ANNUAL]


def test_an_issuer_reporting_in_another_currency_is_valued_with_each_days_fixing(
    tmp_path: Path,
) -> None:
    ends = pd.DatetimeIndex(["2023-12-31", "2024-12-31"])
    figures = pd.DataFrame(
        {"net_income": [10.0, 12.0], "shares_outstanding": [10.0, 10.0]}, index=ends
    )
    annual = FinancialStatements("SYN.US", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, figures)
    days = pd.bdate_range("2025-05-05", periods=5)
    prices = make_series([10.0] * 5, symbol="SYN.US", index=days, currency=USD)
    fixings = make_fx_series(
        [1.25] * 15, pair="EURUSD", index=pd.bdate_range("2025-04-21", periods=15)
    )
    filings = FakeFundamentalsProvider("filings", {"SYN.US": annual})
    bars = FakeBarsProvider("fake", {"SYN.US": prices, "EURUSD=X": fixings})
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, filings], cache=False) as tk:
        found = tk.valuation("SYN.US")
        receipts = tk.valuation("SYN.US", shares_per_unit=5.0)

    assert (found.currency, found.reporting_currency) == (USD, EUR)
    assert found.latest()["price_to_earnings"] == pytest.approx(100 / (12 * 1.25))
    assert receipts.latest()["market_cap"] == pytest.approx(20.0)


def test_yahoo_gives_the_statements_by_default(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)

    with respx.mock(assert_all_called=False) as router, Toolkit.from_settings(online) as tk:
        load_cassette("yahoo/itx_mc_statements_annual").play(router, exact=False)
        statements = tk.statements("ITX.MC")

    assert statements.source.provider == "yahoo"
    assert statements.currency == EUR
    assert all(end.month == 1 for end in statements.ends)


def test_an_issuers_profile_comes_from_yahoo_by_default(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)

    with respx.mock(assert_all_called=False) as router, Toolkit.from_settings(online) as tk:
        load_cassette("yahoo/san_mc_profile").play(router)
        profile = tk.profile("SAN.MC")
        with pytest.raises(DomainError, match="0 to 100 filings"):
            tk.profile("SAN.MC", filings=101)

    assert profile.source.provider == "yahoo"
    assert profile.name == "Banco Santander, S.A."


def test_a_us_issuers_profile_comes_from_edgar_once_declared(tmp_path: Path) -> None:
    declared = _settings(tmp_path, offline=False, sec_user_agent="SYNTHETIC a@example.com")

    with respx.mock(assert_all_called=False) as router, Toolkit.from_settings(declared) as tk:
        load_cassette("sec/srad_profile").play(router, exact=False)
        profile = tk.profile("SRAD", filings=5)

    assert profile.source.provider == "sec"
    assert len(profile.filings) == 5
    assert profile.identifiers["cik"] == "0001836470"


def test_euro_fixings_and_rates_come_from_the_ecb(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)
    after_easter = pd.DatetimeIndex(["2026-04-07"])

    with respx.mock(assert_all_called=False) as router, Toolkit.from_settings(online) as tk:
        load_cassette("ecb/eurusd_1d").play(router)
        # The risk-free service asks for the whole history: answer with the recordings.
        load_cassette("ecb/estr_easter").play(router, exact=False)
        load_cassette("ecb/deposit_facility_cut").play(router, exact=False)
        series = tk.series("EURUSD=X", start="2026-10-01", end="2026-10-20")
        rates = tk.risk_free("EUR", after_easter)

    assert series.source.provider == "ecb"
    assert len(series) == 14
    # On Tuesday 7 April the latest known €STR is Thursday 2 April's (1.931 %).
    assert rates.iloc[0] == pytest.approx(OVERNIGHT_ACT_360.effective_annual(0.01931))


def test_files_and_dataframes_can_be_imported(toolkit: Toolkit, tmp_path: Path) -> None:
    frame = pd.DataFrame(
        {"date": INDEX[:5].strftime("%Y-%m-%d"), "close": [1.0, 1.1, 1.2, 1.1, 1.3]}
    )
    frame.to_csv(tmp_path / "x.csv", index=False)

    loaded = toolkit.load(tmp_path / "x.csv", symbol="X", currency="EUR")
    validated = toolkit.from_dataframe(frame, symbol="X", currency="EUR")

    assert isinstance(loaded, PriceSeries)
    assert loaded.bars.equals(validated.bars)
    assert validated.source.dataset == "dataframe"


def test_quality_uses_the_official_calendar(toolkit: Toolkit) -> None:
    assert toolkit.quality(A).expected_sessions is not None


def test_risk_free_rates_on_demand(toolkit: Toolkit) -> None:
    rates = toolkit.risk_free("EUR", pd.DatetimeIndex(INDEX[:5]))

    assert rates.tolist() == pytest.approx([OVERNIGHT_ACT_360.effective_annual(0.035)] * 5)


def test_the_sync_toolkit_works_inside_a_running_event_loop(toolkit: Toolkit) -> None:
    async def notebook_cell() -> PriceSeries:
        return toolkit.series("A.MC")  # Jupyter already runs a loop: asyncio.run would fail

    assert asyncio.run(notebook_cell()).symbol == "A.MC"
    assert isinstance(toolkit.asynchronous, AsyncToolkit)


@dataclass
class ClosingProvider(FakeBarsProvider):
    closed: list[bool] = field(default_factory=list)

    async def aclose(self) -> None:
        self.closed.append(True)


def test_closing_releases_provider_clients(tmp_path: Path) -> None:
    provider = ClosingProvider("closing")

    tk = Toolkit.from_settings(_settings(tmp_path), providers=[provider], cache=False)
    tk.close()
    tk.close()  # idempotent

    assert provider.closed == [True]


async def test_async_toolkit_context_manager(tmp_path: Path) -> None:
    provider = ClosingProvider("closing", {"A.MC": A})

    async with AsyncToolkit.from_settings(
        _settings(tmp_path), providers=[provider], cache=False
    ) as tk:
        series = await tk.series("A.MC")

    assert series.symbol == "A.MC"
    assert provider.closed == [True]


# ── Interruptions and timeouts ───────────────────────────────────────


def test_a_call_that_takes_too_long_is_cancelled(tmp_path: Path) -> None:
    slow = FakeBarsProvider("slow", {"A.MC": A}, delay=30.0)
    settings = _settings(tmp_path, toolkit_timeout_seconds=0.2)

    with Toolkit.from_settings(settings, providers=[slow], cache=False) as tk:
        with pytest.raises(TimeoutError, match=r"Cancelled after 0\.2 s"):
            tk.series("A.MC")
        deadline = time.monotonic() + 5
        while slow.in_flight and time.monotonic() < deadline:
            time.sleep(0.01)

    assert slow.calls
    assert slow.in_flight == 0  # the download was cancelled, not left running


def test_an_interrupted_call_is_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = _EventLoopThread()
    started, cancelled = threading.Event(), threading.Event()

    async def download() -> None:
        started.set()
        try:
            await asyncio.sleep(3_600)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    def interrupted(self: Future[None], timeout: float | None = None) -> None:
        started.wait(5)
        raise KeyboardInterrupt  # Ctrl+C while the notebook waits

    monkeypatch.setattr(Future, "result", interrupted)
    try:
        with pytest.raises(KeyboardInterrupt):
            runner.run(download())
        assert cancelled.wait(5)
    finally:
        monkeypatch.undo()
        runner.close()


def test_a_call_finishing_at_the_deadline_keeps_its_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = _EventLoopThread()
    original = Future.result

    def at_the_deadline(self: Future[int], timeout: float | None = None) -> int:
        if timeout is None:
            return original(self)
        original(self)  # the result arrives...
        raise TimeoutError  # ...just as the wait gives up

    async def answer() -> int:
        return 42

    monkeypatch.setattr(Future, "result", at_the_deadline)
    try:
        assert runner.run(answer(), timeout=1.0) == 42
    finally:
        monkeypatch.undo()
        runner.close()


def test_the_timeout_must_be_positive(tmp_path: Path) -> None:
    inner = AsyncToolkit.from_settings(_settings(tmp_path), cache=False)

    with pytest.raises(DomainError, match="timeout must be positive"):
        Toolkit(inner, timeout=0.0)


def test_the_crypto_fear_and_greed_index_is_an_economic_series(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)
    cassette = load_cassette("alternative_me/fng_october")

    with respx.mock() as router, Toolkit.from_settings(online, cache=False) as tk:
        cassette.play(router, exact=False)
        index = tk.economic("FNG", start="2026-10-01", end="2026-10-20")

    assert index.series_id == "FNG"
    assert len(index.observations) == 20
    assert index.source.provider == "alternative_me"


def test_a_pair_binance_does_not_list_falls_back_on_the_next_venue(tmp_path: Path) -> None:
    online = _settings(tmp_path, offline=False)
    kraken = load_cassette("kraken/btc_usd_1d")

    with (
        respx.mock(assert_all_called=False) as router,
        Toolkit.from_settings(online, cache=False) as tk,
    ):
        load_cassette("binance/not_found").play(router, exact=False)  # Binance: unknown pair
        kraken.play(router, exact=False)
        bars = tk.series("BTC/USD", start="2026-10-01", end="2026-10-20")

    assert bars.source.provider == "kraken"
    assert len(bars) == 20


def test_technical_indicators_are_warm_at_the_first_date_shown(toolkit: Toolkit) -> None:
    indicators = toolkit.technical("A.MC", start=INDEX[260], names=["SMA", "RSI"])

    assert indicators.values.index[0] == INDEX[260]
    assert not indicators.values.isna().any().any()  # 260 earlier bars kept them warm


def test_patterns_count_what_the_bars_before_the_start_set_up(toolkit: Toolkit) -> None:
    patterns = toolkit.patterns("BARS.MC", start=INDEX[260], names=["SWEEP_LOW", "FVG_BULL"])

    whole = price_patterns(BARS, ["SWEEP_LOW", "FVG_BULL"])
    assert patterns.flags.index[0] == INDEX[260]
    assert patterns.flags.equals(whole.flags.loc[INDEX[260] :])  # same as with all the history
    assert patterns.unavailable == {}


def test_patterns_of_closes_only_say_what_is_missing(toolkit: Toolkit) -> None:
    patterns = toolkit.patterns("A.MC", names=["DOJI", "ORB_UP"])

    assert patterns.names == ()
    assert patterns.unavailable == {
        "DOJI": ("high", "low", "open"),
        "ORB_UP": ("high", "low", "intraday"),
    }


def test_the_structure_of_the_bars_shown(toolkit: Toolkit) -> None:
    structure = toolkit.structure("BARS.MC", start=INDEX[100])

    assert structure.basis == "range"
    assert structure.last_at == INDEX[-1]
    assert all(t >= INDEX[100] for level in structure.levels for t in level.touched_at)
    assert toolkit.structure("A.MC").basis == "close"


def test_the_confluence_reads_daily_weekly_and_monthly_from_one_download(tmp_path: Path) -> None:
    bars = FakeBarsProvider("fake", {"BARS.MC": BARS})
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars], cache=False) as tk:
        found = tk.confluence("BARS.MC", end=INDEX[-1])

    assert [(call.symbol, call.frequency) for call in bars.calls] == [("BARS.MC", Frequency.DAY_1)]
    assert bars.calls[0].start == INDEX[-1].date() - timedelta(days=12 * 366)  # the monthly need
    daily, weekly, monthly = found.frames
    assert (daily.frequency, daily.bars, daily.derived, daily.issue) == (
        Frequency.DAY_1,
        300,
        False,
        None,
    )
    assert (weekly.frequency, weekly.derived, weekly.issue) == (Frequency.WEEK_1, True, None)
    assert weekly.bars == len(BARS.resample("1w").bars)
    assert (monthly.issue, monthly.bars) == (
        FrameIssue.TOO_FEW_BARS,
        len(BARS.resample("1mo").bars),
    )
    assert found.summary.frames == 2  # 300 sessions are 14 months: too few for the monthly panel


def test_a_card_reads_every_pillar_of_the_asset_class(tmp_path: Path) -> None:
    coin = make_series(
        gbm_prices(300, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=INDEX,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    swap = make_instrument("BTC/USDT:USDT", asset_class=AssetClass.CRYPTO, exchange=None)
    paid = pd.Series(
        [0.0001, 0.0003, -0.0002],
        index=pd.date_range(INDEX[-1] - pd.Timedelta(days=1), periods=3, freq="8h", tz="UTC"),
    )
    funding = RateSeries(swap, "fake", RateKind.FUNDING, SYNTHETIC_SOURCE, paid)
    days = pd.date_range(INDEX[-1] - pd.Timedelta(days=2), periods=2, freq="D", tz="UTC")
    open_interest = pd.DataFrame({PositioningField.OPEN_INTEREST.value: [100.0, 120.0]}, days)
    standing = PositioningSeries(swap, "venue", SYNTHETIC_SOURCE, Frequency.DAY_1, open_interest)
    bars = FakeBarsProvider("fake", {"BARS.MC": BARS, "BTC/USDT": coin})
    rates = FakeRatesProvider("swaps", {"BTC/USDT:USDT": funding})
    venue = FakePositioningProvider("venue", {"BTC/USDT:USDT": standing})
    years = pd.DatetimeIndex(["2022-12-31", "2023-12-31", "2024-12-31"])
    figures = pd.DataFrame({"revenue": [90.0, 100.0, 120.0]}, index=years)
    filed = pd.Series(pd.to_datetime(["2023-02-28", "2024-02-27", "2025-02-25"]), index=years)
    accounts = FinancialStatements(
        "BARS.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, figures, filed
    )
    filings = FakeFundamentalsProvider("filings", {"BARS.MC": accounts})
    providers: list[AnyProvider] = [bars, rates, venue, filings]
    with Toolkit.from_settings(_settings(tmp_path), providers=providers, cache=False) as tk:
        share = tk.card("BARS.MC", end=INDEX[-1])
        crypto = tk.card("BTC/USDT", end=INDEX[-1])

    assert [r.pillar for r in share.pillars] == [
        Pillar.TECHNICAL,
        Pillar.RISK,
        Pillar.FUNDAMENTALS,
        Pillar.QUALITY,
    ]
    assert share.not_applicable == (Pillar.DERIVATIVES,)
    fundamentals = share.pillar(Pillar.FUNDAMENTALS)
    # 2024 was filed on 25 February 2025, the day after the card: it reads 2023.
    assert fundamentals.fact("period_end").value == "2023-12-31"
    assert fundamentals.fact("revenue_growth").value == pytest.approx(100 / 90 - 1)
    assert [call.symbol for call in filings.calls] == ["BARS.MC"]  # never for a coin
    assert crypto.not_applicable == (Pillar.FUNDAMENTALS,)
    assert (share.as_of, share.last_close) == (INDEX[-1], float(BARS.prices.iloc[-1]))
    technical = share.pillar(Pillar.TECHNICAL)
    assert technical.score is not None
    assert technical.fact("frames_read").value == 2  # daily and weekly; too few months
    assert share.pillar(Pillar.RISK).fact("volatility").value == pytest.approx(
        BARS.stats.annualized_volatility
    )
    assert [call.symbol for call in rates.calls] == ["BTC/USDT:USDT"]  # never asked for a share
    assert rates.calls[0].start == INDEX[-1].date() - timedelta(days=90)
    derivatives = crypto.pillar(Pillar.DERIVATIVES)
    assert derivatives.issue is None
    assert derivatives.fact("payments").value == 3
    assert derivatives.fact("funding_positive").value == pytest.approx(2 / 3)
    [asked] = venue.calls  # never for a share either
    assert (asked.symbol, asked.frequency) == ("BTC/USDT:USDT", Frequency.DAY_1)
    assert asked.start == INDEX[-1].date() - timedelta(days=30)
    assert derivatives.fact("open_interest_change").value == pytest.approx(0.2)
    assert derivatives.fact("positioning_venue").value == "venue"


def test_a_card_says_which_pillar_it_could_not_read(tmp_path: Path) -> None:
    coin = make_series(
        gbm_prices(40, seed=9),
        symbol="NEW/USDT",
        index=INDEX[-40:],
        asset_class=AssetClass.CRYPTO,
        exchange=None,
    )
    yahoo_style = make_series(
        gbm_prices(300, seed=9),
        symbol="BTC-USD",
        index=INDEX,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
    )
    bars = FakeBarsProvider("fake", {"NEW/USDT": coin, "BTC-USD": yahoo_style})
    rates = FakeRatesProvider("swaps", {})
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, rates], cache=False) as tk:
        young = tk.card("NEW/USDT", end=INDEX[-1])
        unnamed = tk.card("BTC-USD", end=INDEX[-1])
        with pytest.raises(DataUnavailableError):
            tk.card("MISSING")

    # Forty bars: no frame can be read, and nobody serves the funding or the positioning
    # of its swap (no provider of positioning is even registered).
    assert young.pillar(Pillar.TECHNICAL).fact("frames_read").value == 0
    assert young.pillar(Pillar.TECHNICAL).score is None
    assert young.pillar(Pillar.DERIVATIVES).issue is PillarIssue.NO_DATA
    assert young.pillar(Pillar.RISK).issue is None
    # A symbol that does not name its quote asset does not say which swap is its own.
    assert unnamed.pillar(Pillar.DERIVATIVES).issue is PillarIssue.NO_DATA
    assert [call.symbol for call in rates.calls] == ["NEW/USDT:USDT"]


def test_a_frame_nobody_serves_is_reported_and_the_rest_are_read(toolkit: Toolkit) -> None:
    found = toolkit.confluence("BARS.MC", frames=["1h", "1d", "1w"], end=INDEX[-1])

    assert found.frame(Frequency.HOUR_1).issue is FrameIssue.NO_DATA
    assert found.frame(Frequency.DAY_1).panel is not None
    assert found.summary.frames == 2


def test_a_frame_without_bars_in_the_dates_read_is_a_frame_without_data(tmp_path: Path) -> None:
    hours = pd.date_range("2024-03-04 08:00", periods=80, freq="1h", tz="UTC")
    old_hours = make_series(
        gbm_prices(80, seed=9), symbol="BARS.MC", index=hours, frequency=Frequency.HOUR_1
    )
    daily = FakeBarsProvider("daily", {"BARS.MC": BARS})
    hourly = FakeBarsProvider("hourly", {"BARS.MC": old_hours})
    with Toolkit.from_settings(_settings(tmp_path), providers=[daily, hourly], cache=False) as tk:
        found = tk.confluence("BARS.MC", frames=["1h", "1d", "1w"], end=INDEX[-1])
        with pytest.raises(DomainError, match="needs at least 3 observations"):
            tk.confluence("BARS.MC", frames=["1h"], end=INDEX[-1])  # nothing at all to read

    assert found.frame(Frequency.HOUR_1).issue is FrameIssue.NO_DATA  # its bars ended in 2024
    assert found.summary.frames == 2


def test_the_confluence_refuses_what_it_cannot_read(toolkit: Toolkit) -> None:
    with pytest.raises(DomainError, match=r"Frames \['1y'\] cannot be read"):
        toolkit.confluence("BARS.MC", frames=["1d", "1y"])
    with pytest.raises(DomainError, match="cannot be read"):
        toolkit.confluence("BARS.MC", frames=[])
    with pytest.raises(DataUnavailableError):
        toolkit.confluence("MISSING")


def test_technical_indicators_without_a_start_show_their_warm_up(toolkit: Toolkit) -> None:
    indicators = toolkit.technical("A.MC", names=["SMA"])

    assert indicators.values.index[0] == INDEX[0]
    assert indicators.values["SMA"].iloc[:49].isna().all()


# ── Backtests with the market's costs (ADR-0051) ───────────────────


def test_a_backtest_warms_up_before_its_start_and_pays_the_markets_costs(
    toolkit: Toolkit,
) -> None:
    result = toolkit.backtest("BARS.MC", "sma_crossover", start="2024-12-02")

    assert result.equity.index[0] == pd.Timestamp("2024-12-02")  # it trades from the start...
    assert result.ready_at is not None
    assert result.ready_at < pd.Timestamp("2024-12-02")  # ...with its averages already warm
    assert result.market is not None
    assert result.market.profile.key == "XMAD"
    assert result.market.tax_presumed  # no ISIN: presumed a large Spanish company
    assert result.config.costs.commission_bps == 10.0


def test_a_backtest_takes_a_strategy_its_json_or_a_classics_name(toolkit: Toolkit) -> None:
    from investinglab.analytics.search import CLASSICS  # noqa: PLC0415

    spec = CLASSICS["rsi_reversal"]
    mine = toolkit.backtest("BARS.MC", spec.to_dict(), commission_bps=2, taxable=False)

    assert mine.strategy == spec
    assert mine.config.costs.commission_bps == 2
    assert mine.costs.tax == 0
    with pytest.raises(DomainError, match="Unknown strategy 'nope'"):
        toolkit.backtest("BARS.MC", "nope")
    with pytest.raises(DomainError, match="Invalid strategy"):
        toolkit.backtest("BARS.MC", {"entry": {}})


def test_strategies_are_compared_on_the_same_bars_with_the_same_costs(toolkit: Toolkit) -> None:
    from investinglab.analytics.search import CLASSICS  # noqa: PLC0415

    names = ["sma_crossover", "rsi_reversal", "ema_trend"]
    comparison = toolkit.compare("BARS.MC", names, start="2024-12-02", commission_bps=2)

    alone = toolkit.backtest("BARS.MC", "rsi_reversal", start="2024-12-02", commission_bps=2)
    assert [r.strategy for r in comparison.results] == [CLASSICS[n] for n in names]
    assert comparison.results[1].equity.equals(alone.equity)  # each one as a backtest
    assert {r.equity.index[0] for r in comparison.results} == {pd.Timestamp("2024-12-02")}
    assert [(p.first, p.second) for p in comparison.pairs] == [(0, 1), (0, 2), (1, 2)]
    assert comparison.bars == len(alone.equity)


def test_a_comparison_needs_two_to_four_different_strategies(toolkit: Toolkit) -> None:
    with pytest.raises(DomainError, match="2 to 4"):
        toolkit.compare("BARS.MC", ["sma_crossover"])
    with pytest.raises(DomainError, match="itself"):
        toolkit.compare("BARS.MC", ["sma_crossover", "sma_crossover"])


def test_a_perpetual_backtest_pays_its_venues_funding(tmp_path: Path) -> None:
    days = pd.date_range("2026-01-01", periods=120, freq="D")
    coin = make_series(
        gbm_prices(120, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=days,
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    swap = make_instrument(
        "BTC/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    stamps = pd.date_range("2025-12-31 00:00", periods=3 * 122, freq="8h", tz="UTC")
    funding = RateSeries(
        swap, "binance", RateKind.FUNDING, SYNTHETIC_SOURCE, pd.Series(0.0001, index=stamps)
    )
    bars = FakeBarsProvider("fake", {"BTC/USDT": coin, "A.MC": A})
    rates = FakeRatesProvider("binance", {"BTC/USDT:USDT": funding})
    short = {**_short_swing(), "direction": "short"}

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, rates], cache=False) as tk:
        result = tk.backtest("BTC/USDT", short, profile="binance-usdm")
        with pytest.raises(DomainError, match="cannot be sold short"):
            tk.backtest("BTC/USDT", short, profile="binance-spot")
        with pytest.raises(DomainError, match="names no perpetual swap"):
            tk.backtest("A.MC", short, profile="binance-usdm")

    assert result.costs.funding < 0  # a short earns a positive funding
    assert rates.calls[0].venue == "binance"


def test_a_perpetual_backtest_ends_where_its_funding_has_settled(tmp_path: Path) -> None:
    days = pd.date_range("2026-01-01", periods=60, freq="D")
    coin = make_series(
        gbm_prices(60, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=days,
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    swap = make_instrument(
        "BTC/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    stamps = pd.date_range("2025-12-31 00:00", periods=3 * 50, freq="8h", tz="UTC")  # to 18 Feb
    funding = RateSeries(
        swap, "binance", RateKind.FUNDING, SYNTHETIC_SOURCE, pd.Series(0.0001, index=stamps)
    )
    bars = FakeBarsProvider("fake", {"BTC/USDT": coin})
    rates = FakeRatesProvider("binance", {"BTC/USDT:USDT": funding})

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, rates], cache=False) as tk:
        result = tk.backtest("BTC/USDT", _short_swing(), profile="binance-usdm")

    assert result.equity.index[-1] == pd.Timestamp("2026-02-17")  # the last bar settled
    assert result.market is not None
    assert result.market.profile.key == "binance-usdm"


def test_a_permutation_test_shuffles_the_same_backtest(toolkit: Toolkit) -> None:
    backtest = toolkit.backtest("BARS.MC", _short_swing(), start="2024-12-02")

    def shuffled() -> PermutationTest:
        return toolkit.permutation_test(
            "BARS.MC", _short_swing(), start="2024-12-02", permutations=4, seed=3
        )

    found = shuffled()

    sharpe = backtest.significance().sharpe
    assert sharpe is not None
    assert found.observed == pytest.approx(sharpe.point)  # the history as it happened
    assert found.permutations == 4
    assert found.p_value is not None
    assert shuffled() == found  # the same seed, the same shuffles


def test_a_copy_starts_at_the_leaders_first_trade_and_pays_the_markets_costs(
    toolkit: Toolkit,
) -> None:
    def at(bar: int, side: LeaderSide) -> LeaderTrade:
        noon = pd.Timestamp(f"{INDEX[bar].date()} 12:00", tz="Europe/Madrid")
        price = float(BARS.bars["close"].iloc[bar])
        return LeaderTrade(noon, noon, side, quantity=3.0, price=price)

    log = LeaderLog(
        "synthetic-leader", "synthetic", (at(200, LeaderSide.BUY), at(220, LeaderSide.SELL))
    )
    result = toolkit.copy_leader("BARS.MC", log, delays=2)

    closes = BARS.bars["close"]
    assert result.frictionless.equity.index[0] == INDEX[200]  # from the day of its first trade
    assert result.leader_return == pytest.approx(closes.iloc[220] / closes.iloc[200] - 1.0)
    assert [d.delay for d in result.delays] == [0, 1, 2]
    copy = result.delays[0].result
    assert copy.config.costs.commission_bps == 10.0  # the Madrid profile
    assert copy.costs.tax > 0  # and its tax on the purchase
    assert result.costs_cost > 0
    assert result.off_range == 0


def test_a_perpetuals_permutation_test_keeps_each_funding_on_its_date(tmp_path: Path) -> None:
    days = pd.date_range("2026-01-01", periods=60, freq="D")
    coin = make_series(
        gbm_prices(60, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=days,
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    swap = make_instrument(
        "BTC/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    stamps = pd.date_range("2025-12-31 00:00", periods=3 * 62, freq="8h", tz="UTC")
    funding = RateSeries(
        swap, "binance", RateKind.FUNDING, SYNTHETIC_SOURCE, pd.Series(0.0001, index=stamps)
    )
    bars = FakeBarsProvider("fake", {"BTC/USDT": coin})
    rates = FakeRatesProvider("binance", {"BTC/USDT:USDT": funding})
    short = {**_short_swing(), "direction": "short"}

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, rates], cache=False) as tk:
        backtest = tk.backtest("BTC/USDT", short, profile="binance-usdm")
        found = tk.permutation_test("BTC/USDT", short, profile="binance-usdm", permutations=3)
        with pytest.raises(DomainError, match="cannot be sold short"):
            tk.permutation_test("BTC/USDT", short, profile="binance-spot", permutations=3)

    sharpe = backtest.significance().sharpe
    assert sharpe is not None
    assert found.observed == pytest.approx(sharpe.point)
    assert found.permutations == 3


def test_the_robustness_of_a_strategy_runs_on_the_same_backtest(toolkit: Toolkit) -> None:
    backtest = toolkit.backtest("BARS.MC", _short_swing(), start="2024-12-02")

    found = toolkit.robustness("BARS.MC", _short_swing(), start="2024-12-02", preset="fast")

    assert found.backtest.equity.equals(backtest.equity)
    assert found.budget == PRESETS["fast"]
    assert 0 <= found.verdict.score <= 100
    with pytest.raises(DomainError, match="Unknown preset 'quick'"):
        toolkit.robustness("BARS.MC", _short_swing(), preset="quick")


def test_a_perpetuals_robustness_pays_its_funding_in_every_fold(tmp_path: Path) -> None:
    days = pd.date_range("2026-01-01", periods=200, freq="D")
    coin = make_series(
        gbm_prices(200, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=days,
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    swap = make_instrument(
        "BTC/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    stamps = pd.date_range("2025-12-31 00:00", periods=3 * 202, freq="8h", tz="UTC")
    funding = RateSeries(
        swap, "binance", RateKind.FUNDING, SYNTHETIC_SOURCE, pd.Series(0.0001, index=stamps)
    )
    bars = FakeBarsProvider("fake", {"BTC/USDT": coin})
    rates = FakeRatesProvider("binance", {"BTC/USDT:USDT": funding})
    short = {**_short_swing(), "direction": "short"}

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, rates], cache=False) as tk:
        found = tk.robustness("BTC/USDT", short, profile="binance-usdm", preset="fast")

    assert found.backtest.costs.funding < 0  # a short earns a positive funding
    assert PRESETS["fast"].splits == 3
    assert len(found.walk_forward.folds) == 2  # the first cut leaves 50 bars: too few to train
    assert all(f.out_of_sample is not None for f in found.walk_forward.folds)


def test_the_retests_of_a_strategy_run_on_the_same_backtest(toolkit: Toolkit) -> None:
    backtest = toolkit.backtest("BARS.MC", _short_swing(), start="2024-12-02")

    announced: list[Retest] = []
    found = toolkit.retests(
        "BARS.MC", _short_swing(), start="2024-12-02", noise_runs=2, on_retest=announced.append
    )

    assert found.backtest.equity.equals(backtest.equity)
    assert found.noise is None or len(found.noise.sharpes) == 2
    assert set(found.checks) == set(Retest)
    if found.noise is not None:  # each retest that backtests is announced before it runs
        assert announced == [Retest.NOISE, Retest.STARTING_BAR, Retest.PARAMETER_SENSITIVITY]


def test_a_perpetuals_retests_pay_its_funding_from_every_start(tmp_path: Path) -> None:
    days = pd.date_range("2026-01-01", periods=200, freq="D")
    coin = make_series(
        gbm_prices(200, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=days,
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    swap = make_instrument(
        "BTC/USDT:USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
    )
    stamps = pd.date_range("2025-12-31 00:00", periods=3 * 202, freq="8h", tz="UTC")
    funding = RateSeries(
        swap, "binance", RateKind.FUNDING, SYNTHETIC_SOURCE, pd.Series(0.0001, index=stamps)
    )
    bars = FakeBarsProvider("fake", {"BTC/USDT": coin})
    rates = FakeRatesProvider("binance", {"BTC/USDT:USDT": funding})
    short = {**_short_swing(), "direction": "short"}

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars, rates], cache=False) as tk:
        found = tk.retests("BTC/USDT", short, profile="binance-usdm", noise_runs=1, seed=3)

    assert found.backtest.costs.funding < 0  # a short earns a positive funding
    assert found.regimes is not None
    assert len(found.regimes.labels) == 200


def test_a_strategys_parameter_space_runs_on_the_same_backtest(toolkit: Toolkit) -> None:
    backtest = toolkit.backtest("BARS.MC", _short_swing(), start="2024-12-02")

    done: list[float] = []

    found = toolkit.parameter_permutation(
        "BARS.MC", _short_swing(), start="2024-12-02", points=2, max_combos=3, progress=done.append
    )

    assert found is not None
    assert len(found.grid.combos) == 3
    assert done == pytest.approx([1 / 3, 2 / 3, 1])
    own = backtest.significance().sharpe
    assert found.observed == (None if own is None else own.point)


def test_a_strategys_conviction_is_measured_on_the_same_market(toolkit: Toolkit) -> None:
    found = toolkit.conviction("BARS.MC", _short_swing(), start="2024-12-02")

    assert found.refusal is OverlayRefusal.INSUFFICIENT_EVENTS  # a few weeks of bars
    assert found.signals < ConvictionConfig().min_events


def test_incubation_trades_the_backtest_from_the_moment_the_strategy_was_fixed(
    toolkit: Toolkit,
) -> None:
    since = INDEX[200]

    verdict = toolkit.incubation("BARS.MC", _short_swing(), since=since, as_of=INDEX[-1])

    backtest = toolkit.backtest("BARS.MC", _short_swing(), start=since)
    closed = [trade for trade in backtest.trades if trade.exit_reason is not ExitReason.END_OF_DATA]
    assert verdict.facts.trades == len(closed) > 0
    assert verdict.facts.realized_pnl == pytest.approx(sum(trade.pnl for trade in closed))
    assert verdict.statistical.observations == len(backtest.equity) == len(INDEX) - 200
    elapsed = pd.Timestamp(INDEX[-1]).tz_localize(MADRID) - since.tz_localize(MADRID)
    assert verdict.facts.days_running == elapsed / pd.Timedelta(days=1)  # an hour of DST more
    assert verdict.facts.last_bar == INDEX[-1]
    assert verdict.facts.currency == str(backtest.instrument.currency)


def test_incubation_sets_its_record_against_its_backtest_before_and_against_holding(
    toolkit: Toolkit,
) -> None:
    since = INDEX[200]

    verdict = toolkit.incubation("BARS.MC", _short_swing(), since=since, as_of=INDEX[-1])

    comparison = verdict.comparison
    assert comparison is not None
    day_before = (since - pd.Timedelta(days=1)).date()
    promised = toolkit.backtest(
        "BARS.MC",
        _short_swing(),
        start=day_before - pd.Timedelta(days=PROMISE_DAYS),
        end=day_before,
    )
    assert comparison.backtest_start == promised.equity.index[0]
    assert comparison.backtest_end == promised.equity.index[-1] < since  # only bars before
    expected = sharpe_consistency(
        daily_returns(promised.equity.tz_localize(MADRID)),
        verdict.facts.daily_returns,
        periods_per_year=252,
    )
    assert comparison.promise == expected
    assert comparison.promise is not None
    assert comparison.promise.later_observations == verdict.statistical.observations
    forward = toolkit.backtest("BARS.MC", _short_swing(), start=since).relative()
    assert comparison.relative is not None
    assert forward is not None
    assert comparison.relative.bars == forward.bars == len(INDEX) - 201
    assert comparison.relative.beta == pytest.approx(forward.beta)
    assert comparison.relative.alpha == pytest.approx(forward.alpha)
    assert verdict.missing == replace(verdict, comparison=None).missing  # not gated


def test_without_history_before_it_was_fixed_there_is_no_promise(toolkit: Toolkit) -> None:
    verdict = toolkit.incubation("BARS.MC", _short_swing(), since=INDEX[0], as_of=INDEX[-1])

    assert verdict.comparison is not None
    assert verdict.comparison.promise is None
    assert verdict.comparison.backtest_start is None
    assert verdict.comparison.relative is not None  # its record still faces holding


def test_a_record_too_short_is_not_set_against_anything_yet(toolkit: Toolkit) -> None:
    verdict = toolkit.incubation("BARS.MC", _short_swing(), since=INDEX[-3], as_of=INDEX[-1])

    assert verdict.comparison is not None
    assert verdict.comparison.promise is None  # three sessions
    assert verdict.comparison.relative is None
    assert verdict.comparison.backtest_end is not None  # its backtest is there


def test_a_session_already_open_when_the_strategy_was_fixed_is_not_its_own(
    toolkit: Toolkit,
) -> None:
    since = INDEX[200] + pd.Timedelta(hours=12)

    verdict = toolkit.incubation("BARS.MC", _short_swing(), since=since, as_of=INDEX[-1])

    assert verdict.statistical.observations == len(INDEX) - 201  # from the next session


def test_a_record_starts_with_the_bars_a_backtest_needs(toolkit: Toolkit) -> None:
    """One or two bars since it was fixed are not a record yet: its verdict waits, not fails."""
    early = toolkit.incubation("BARS.MC", _short_swing(), since=INDEX[-2], as_of=INDEX[-1])
    started = toolkit.incubation("BARS.MC", _short_swing(), since=INDEX[-3], as_of=INDEX[-1])

    assert (early.statistical.observations, early.facts.trades, early.incubated) == (0, 0, False)
    assert started.statistical.observations == MIN_OBSERVATIONS


def test_incubation_measures_the_edge_on_the_markets_own_year(toolkit: Toolkit) -> None:
    policy = IncubationPolicy(benchmark_sharpe=0.5)

    verdict = toolkit.incubation(
        "BARS.MC", _short_swing(), since=INDEX[100], as_of=INDEX[-1], policy=policy
    )

    sessions = statistical_evidence(verdict.facts.daily_returns, policy, periods_per_year=252)
    assert verdict.policy is policy
    assert verdict.statistical == sessions


def test_a_strategy_fixed_after_the_last_bar_has_no_record_yet(toolkit: Toolkit) -> None:
    since = pd.Timestamp(INDEX[-1]) + pd.Timedelta(days=1)

    verdict = toolkit.incubation(
        "BARS.MC", _short_swing(), since=since, as_of=since + pd.Timedelta(days=3)
    )

    assert verdict.facts.trades == 0
    assert verdict.facts.daily_returns == ()
    assert verdict.facts.days_running == pytest.approx(3.0)
    assert verdict.facts.last_bar == INDEX[-1]  # the data ends before it was fixed
    assert verdict.facts.currency == "EUR"  # still the instrument's
    assert verdict.missing == (
        IncubationCheck.MIN_DAYS,
        IncubationCheck.MIN_TRADES,
        IncubationCheck.STATISTICAL_EDGE,
    )


def test_incubation_asks_for_a_daily_equity_and_moments_in_order(toolkit: Toolkit) -> None:
    with pytest.raises(DomainError, match="daily equity"):
        toolkit.incubation("BARS.MC", "ema_trend", since=INDEX[100], frequency=Frequency.WEEK_1)
    with pytest.raises(DomainError, match="before"):
        toolkit.incubation("BARS.MC", "ema_trend", since=INDEX[100], as_of=INDEX[50])
    with pytest.raises(DomainError, match="required"):
        toolkit.incubation("BARS.MC", "ema_trend", since=None)  # type: ignore[arg-type]


def test_what_an_incubation_would_be_judged_with_is_known_before_it_is_fixed(
    toolkit: Toolkit,
) -> None:
    found = toolkit.incubation_costs("BARS.MC", slippage_bps=7.0)
    fx = toolkit.incubation_costs(USD_EUR.symbol, profile="XMAD")

    assert (found.profile.key, found.costs.slippage_bps) == ("XMAD", 7.0)
    assert fx.profile.key == "XMAD"  # costs named where the market has none of its own
    with pytest.raises(DomainError, match="No cost profile"):
        toolkit.incubation_costs(USD_EUR.symbol)
    with pytest.raises(DomainError, match="daily equity"):
        toolkit.incubation_costs("BARS.MC", frequency=Frequency.WEEK_1)


def test_the_direction_model_calls_the_latest_bar_downloaded_afresh(tmp_path: Path) -> None:
    bars = FakeBarsProvider("fake", {"BARS.MC": BARS})
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars]) as tk:
        tk.series("BARS.MC")  # in the cache now, which may stop bars ago
        before = datetime.now(UTC).replace(second=0, microsecond=0)
        found = tk.direction("BARS.MC", horizon=1)

    assert len(bars.calls) == 2  # the call did not trust the cache
    assert found.record is not None
    assert found.record.bar == found.last == INDEX[-1]
    assert found.record.made_at >= before
    assert found.record.call is found.model.call
    assert found.bars == len(INDEX)


def test_a_direction_on_the_past_is_not_written_down(toolkit: Toolkit) -> None:
    found = toolkit.direction("BARS.MC", end=INDEX[-20], horizon=1)

    assert found.last == INDEX[-20]
    assert found.model.call is not None
    assert found.record is None


def test_due_calls_are_resolved_on_bars_downloaded_afresh(tmp_path: Path) -> None:
    bars = FakeBarsProvider("fake", {"BARS.MC": BARS})
    store = InMemoryPredictionStore()
    called = PredictionRecord(
        symbol="BARS.MC",
        frequency=Frequency.DAY_1,
        horizon=5,
        bar=INDEX[-10],
        close=float(BARS.prices.iloc[-10]),
        call=Call.UP,
        probability=0.6,
        verdict=Verdict.WEAK,
        promised=0.55,
        made_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    with Toolkit.from_settings(_settings(tmp_path), providers=[bars]) as tk:
        tk.series("BARS.MC")  # in the cache, which the resolution does not trust
        tk._run(store.record("ana", called))
        settled = tk.settle_predictions(store, "ana")
        [(_, outcome)] = tk._run(store.history("ana"))

    assert (settled.resolved, settled.pending, settled.retry_at) == (1, 0, None)
    assert len(bars.calls) == 2  # downloaded again, from the bar called
    assert outcome.status is Status.RESOLVED
    assert outcome.target == INDEX[-5]
    assert outcome.end == pytest.approx(float(BARS.prices.iloc[-5]))


def test_the_laboratory_searches_the_bars_with_their_market(tmp_path: Path) -> None:
    days = pd.date_range("2025-01-01", periods=330, freq="D")
    coin = make_series(
        gbm_prices(330, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=days,
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    bars = FakeBarsProvider("fake", {"BTC/USDT": coin})
    tiny = LaboratoryConfig(
        search=GeneticConfig(population_size=6, generations=1, elitism=1, random_injection=1),
        budget=RobustnessBudget(neighbours=2, permutations=2, simulations=10, splits=2),
        finalists=1,
        attempts=1,
        trials=4,
    )
    rounds: list[int] = []

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars], cache=False) as tk:
        found = tk.laboratory(
            "BTC/USDT",
            profile="binance-spot",
            preset=tiny,
            seed=7,
            on_generation=lambda r, _: rounds.append(r),
            prior_trials=123,
        )
        with pytest.raises(DomainError, match="Unknown preset 'quick'"):
            tk.laboratory("BTC/USDT", preset="quick")
        with pytest.raises(DomainError, match="cannot be sold short"):
            tk.laboratory("BTC/USDT", profile="binance-spot", preset=tiny, direction="short")

    assert found.config.search.seed == 7
    assert (found.prior_tried, found.deflated_by) == (123, found.tried + 123)
    assert found.holdout_start == days[round(330 * 0.8)]
    assert rounds == [0]  # one round of one generation
    assert found.gated
    for finalist in found.gated:
        assert finalist.robustness.backtest.market is not None
        assert finalist.robustness.backtest.market.profile.name.startswith("Binance spot")
        assert finalist.holdout.market is not None


def test_a_dossier_measures_what_a_search_kept_on_bars_downloaded_afresh(
    tmp_path: Path,
) -> None:
    days = pd.date_range("2025-01-01", periods=330, freq="D")
    coin = make_series(
        gbm_prices(330, sigma=0.6, seed=9),
        symbol="BTC/USDT",
        index=days,
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    spec = StrategySpec.from_dict(_short_swing())
    searched = coin.between(None, days[249])
    holdout = backtest_strategy(
        searched, spec, costs=market_costs(searched, "binance-spot"), trade_from=days[200]
    )
    sharpe = holdout.sharpe() if holdout.trades else None
    kept = KeptStrategy(
        strategy=spec,
        standing=Standing.VALIDATED if sharpe is not None and sharpe > 0 else Standing.CANDIDATE,
        fitness=0.4,
        score=70,
        holdout_sharpe=sharpe,
        holdout_return=holdout.total_return,
        holdout_trades=len(holdout.trades),
    )
    record = SearchRecord(
        symbol="BTC/USDT",
        frequency=Frequency.DAY_1,
        start=days[0],
        end=days[249],
        holdout_start=days[200],
        preset="fast",
        seed=1,
        direction=SearchDirection.LONG,
        tried=40,
        prior_tried=0,
        refused=0,
        gated=1,
        finalists=(kept.definition_hash,),
        strategies=(kept,),
    )
    bars = FakeBarsProvider("fake", {"BTC/USDT": coin})

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars], cache=False) as tk:
        found = tk.dossier(record, kept.definition_hash, profile="binance-spot")
        then = tk.dossier(record, kept, as_of=days[249].date(), profile="binance-spot")
        with pytest.raises(DomainError, match="kept no strategy"):
            tk.dossier(record, "0" * 12)
        with pytest.raises(DomainError, match="did not keep"):
            tk.dossier(record, replace(kept, fitness=0.1))

    assert found.reproduced
    assert found.search_start == days[0]
    assert found.since is not None
    assert (found.since.start, found.since.bars) == (days[250], 80)
    assert found.holdout.result.market is not None
    assert found.holdout.result.market.profile.name.startswith("Binance spot")
    assert then.reproduced
    assert then.since is None


def _kept_by_search(
    series: PriceSeries, profile: str | None, holdout: int, end: int
) -> SearchRecord:
    """What a SYNTHETIC search of ``series`` to its bar ``end`` would have kept."""
    index = series.bars.index
    spec = StrategySpec.from_dict(_short_swing())
    searched = series.between(None, index[end])
    run = backtest_strategy(
        searched, spec, costs=market_costs(searched, profile), trade_from=index[holdout]
    )
    sharpe = run.sharpe() if run.trades else None
    kept = KeptStrategy(
        strategy=spec,
        standing=Standing.VALIDATED if sharpe is not None and sharpe > 0 else Standing.CANDIDATE,
        fitness=0.4,
        score=70,
        holdout_sharpe=sharpe,
        holdout_return=run.total_return,
        holdout_trades=len(run.trades),
    )
    return SearchRecord(
        symbol=series.symbol,
        frequency=Frequency.DAY_1,
        start=index[0],
        end=index[end],
        holdout_start=index[holdout],
        preset="fast",
        seed=1,
        direction=SearchDirection.LONG,
        tried=40,
        prior_tried=0,
        refused=0,
        gated=1,
        finalists=(kept.definition_hash,),
        strategies=(kept,),
    )


def test_saved_strategies_of_two_markets_are_held_together_on_fresh_bars(
    tmp_path: Path,
) -> None:
    """SYNTHETIC: a Spanish stock and an American one, which misses a session of Madrid's."""
    sessions = pd.bdate_range("2025-01-01", periods=300)
    american = make_series(
        gbm_prices(299, sigma=0.4, seed=9),
        symbol="SYNTH",
        index=sessions.delete(150),
        currency=USD,
        exchange=EXCHANGES["XNYS"],
        ohlc=True,
    )
    spanish = make_series(gbm_prices(300, sigma=0.3, seed=4), index=sessions, ohlc=True)
    first = _kept_by_search(american, None, 200, 249)
    second = _kept_by_search(spanish, None, 120, 179)
    bars = FakeBarsProvider("fake", {"SYNTH": american, spanish.symbol: spanish})

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars], cache=False) as tk:
        found = tk.champion_portfolio(
            [(first, first.strategies[0]), (second, second.strategies[0].definition_hash)]
        )
        with pytest.raises(DomainError, match="2 to 8"):
            tk.champion_portfolio([(first, first.strategies[0])])

    assert [m.reproduced for m in found.members] == [True, True]
    assert found.sessions == 299  # Madrid's session that New York missed is skipped
    assert found.formed == american.bars.index[249].tz_localize("UTC")  # the later search
    assert found.currencies == ("USD", "EUR")
    assert found.forward_sessions == 299 - 250


def test_a_portfolio_incubates_as_its_members_would_alone_on_their_shared_sessions(
    tmp_path: Path,
) -> None:
    """SYNTHETIC: a Spanish stock and an American one, which misses a session of Madrid's."""
    sessions = pd.bdate_range("2025-01-01", periods=300)
    american = make_series(
        gbm_prices(299, sigma=0.4, seed=9),
        symbol="SYNTH",
        index=sessions.delete(250),
        currency=USD,
        exchange=EXCHANGES["XNYS"],
        ohlc=True,
    )
    spanish = make_series(gbm_prices(300, sigma=0.3, seed=4), index=sessions, ohlc=True)
    bars = FakeBarsProvider("fake", {"SYNTH": american, spanish.symbol: spanish})
    swing = strategy_from_dict(_short_swing())  # the same rule on both markets
    plan = PortfolioIncubationPlan(
        members=(
            PortfolioMember(spanish.symbol, swing, 0.7),
            PortfolioMember("SYNTH", swing, 0.3, slippage_bps=5.0),
        ),
        initial_capital=20_000.0,
    )
    since, as_of = pd.Timestamp(sessions[200]), pd.Timestamp(sessions[-1], tz="UTC")

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars], cache=False) as tk:
        found = tk.portfolio_incubation(plan, since=since, as_of=as_of)
        alone = [
            tk.incubation(
                member.symbol,
                member.strategy,
                since=since.tz_localize("UTC"),
                as_of=as_of,
                slippage_bps=member.slippage_bps,
                initial_capital=20_000.0 * member.weight,
            )
            for member in plan.members
        ]
        late = tk.portfolio_incubation(
            plan,
            since=sessions[-1] + pd.Timedelta(days=3),
            as_of=sessions[-1] + pd.Timedelta(days=5),
        )

    assert found.members == tuple(verdict.facts for verdict in alone)
    assert found.sessions == 99 - 1  # from the next session of Madrid's; New York's gap skipped
    assert found.verdict.facts.trades == sum(verdict.facts.trades for verdict in alone)
    assert found.verdict.facts.currency is None
    assert found.periods_per_year == 252.0
    assert late.sessions == 0  # no bar has opened since
    assert not late.incubated


def test_a_portfolio_is_set_against_its_members_backtests_and_holding_their_instruments(
    tmp_path: Path,
) -> None:
    """SYNTHETIC: the portfolio of the test above, against its promise and its basket."""
    sessions = pd.bdate_range("2025-01-01", periods=300)
    american = make_series(
        gbm_prices(299, sigma=0.4, seed=9),
        symbol="SYNTH",
        index=sessions.delete(250),
        currency=USD,
        exchange=EXCHANGES["XNYS"],
        ohlc=True,
    )
    spanish = make_series(gbm_prices(300, sigma=0.3, seed=4), index=sessions, ohlc=True)
    bars = FakeBarsProvider("fake", {"SYNTH": american, spanish.symbol: spanish})
    swing = strategy_from_dict(_short_swing())
    plan = PortfolioIncubationPlan(
        members=(PortfolioMember(spanish.symbol, swing, 0.7), PortfolioMember("SYNTH", swing, 0.3)),
        initial_capital=20_000.0,
    )
    since, as_of = pd.Timestamp(sessions[200], tz="UTC"), pd.Timestamp(sessions[-1], tz="UTC")

    with Toolkit.from_settings(_settings(tmp_path), providers=[bars], cache=False) as tk:
        found = tk.portfolio_incubation(plan, since=since, as_of=as_of)
        day_before = (since - pd.Timedelta(days=1)).date()
        promised = [
            tk.backtest(
                member.symbol,
                member.strategy,
                start=day_before - pd.Timedelta(days=PROMISE_DAYS),
                end=day_before,
                initial_capital=20_000.0 * member.weight,
            )
            for member in plan.members
        ]

    comparison = found.verdict.comparison
    assert comparison is not None
    first = min(  # each backtest's first bar, opening in its own market's zone
        market_utc(result.equity.index[:1], result.instrument.timezone)[0] for result in promised
    )
    before, value = portfolio_facts(promised, since=first, as_of=since)
    assert comparison.backtest_end == value.index[-1] < since  # only sessions before
    assert comparison.promise == sharpe_consistency(
        before.daily_returns, found.verdict.facts.daily_returns, periods_per_year=252
    )
    assert comparison.promise is not None
    # holding each instrument with its weight, on the sessions the portfolio shares
    shared = pd.DatetimeIndex(found.value.index).tz_localize(None)
    closes = [
        series.bars["close"].reindex(shared).to_numpy(dtype=float) for series in (spanish, american)
    ]
    basket = pd.Series(0.7 * closes[0] / closes[0][0] + 0.3 * closes[1] / closes[1][0])
    expected = relative_performance(
        pd.Series(found.value.to_numpy()).pct_change().iloc[1:],
        basket.pct_change().iloc[1:],
        periods_per_year=252,
    )
    assert comparison.relative is not None
    assert expected is not None
    assert comparison.relative.bars == expected.bars == found.sessions - 1
    assert comparison.relative.beta == pytest.approx(expected.beta)
    assert comparison.relative.alpha == pytest.approx(expected.alpha)
    assert found.verdict.missing == replace(found.verdict, comparison=None).missing  # not gated


def _short_swing() -> dict[str, object]:
    def slope(op: str) -> dict[str, object]:
        return {"type": "slope", "indicator": "PRICE", "op": op, "bars": 1}

    return {
        "entry": {"combine": "AND", "conditions": [slope("rising")]},
        "exit": {"combine": "AND", "conditions": [slope("falling")]},
    }
