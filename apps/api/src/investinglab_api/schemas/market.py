"""Market data: instruments, bars, statistics, metrics, comparisons and data quality."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from investinglab.domain.card import Pillar, PillarIssue, Unit
from investinglab.domain.flow import FlowField
from investinglab.domain.instruments import AssetClass
from investinglab.domain.positioning import PositioningField
from investinglab.domain.quality import IssueKind, Severity
from investinglab.domain.rate_series import RateKind
from investinglab.domain.series import PriceAdjustment, PriceField
from investinglab.domain.time import Frequency
from investinglab_api.schemas.common import ApiModel, DateRange, Matrix, Point

__all__ = [
    "BarOut",
    "BookBandOut",
    "BookDepthOut",
    "CardOut",
    "CompareRequest",
    "CompareSeriesOut",
    "ComparisonOut",
    "ConfluenceOut",
    "DivergenceOut",
    "ExchangeOut",
    "FailureOut",
    "FibonacciLevelOut",
    "FlowBarOut",
    "FlowOut",
    "FlowSummaryOut",
    "FrameOut",
    "IndicatorOut",
    "InstrumentOut",
    "IssueOut",
    "LargeTradesOut",
    "MarketCapsOut",
    "MarketShareOut",
    "MarketSnapshotOut",
    "MetricsOut",
    "PatternEventOut",
    "PatternOut",
    "PatternsOut",
    "PositioningColumnOut",
    "PositioningOut",
    "QualityOut",
    "RankedAssetOut",
    "RatePointOut",
    "RatesOut",
    "RatesSummaryOut",
    "RuleOut",
    "SeriesOut",
    "SessionVwapOut",
    "SkippedRuleOut",
    "SourceOut",
    "StatsOut",
    "StructureLevelOut",
    "StructureOut",
    "SwingOut",
    "Symbol",
    "TailRiskOut",
    "TapeBarOut",
    "TapeInterval",
    "TapeOut",
    "TapePrintOut",
    "TechnicalOut",
    "TrendOut",
    "UnavailableIndicatorOut",
    "UnavailablePatternOut",
    "VenueDataset",
    "VenuesOut",
    "VwapAnchor",
]

Symbol = Annotated[
    str,
    Field(
        min_length=1,
        max_length=32,
        pattern=r"^[A-Za-z0-9.^=\-_/:]+$",
        examples=["SAN.MC", "^GSPC", "EURUSD=X", "BTC/USDT", "BTC/USDT:USDT"],
    ),
]


class ExchangeOut(ApiModel):
    """Trading venue."""

    code: str = Field(description="ISO 10383 MIC, or FX / CRYPTO.")
    name: str
    timezone: str = Field(description="IANA timezone of the sessions.")


class InstrumentOut(ApiModel):
    """What a series measures."""

    symbol: str
    name: str
    asset_class: AssetClass
    currency: str = Field(description="ISO 4217 code of the prices.")
    exchange: ExchangeOut | None


class SourceOut(ApiModel):
    """Provenance of the data."""

    provider: str = Field(description="Provider slug (yahoo, ecb, files...).")
    dataset: str | None
    retrieved_at: datetime


class StatsOut(ApiModel):
    """Statistics computed when the series was built (per period unless annualised)."""

    n_observations: int
    start: date | datetime
    end: date | datetime
    periods_per_year: float
    mean_return: float | None
    std_return: float | None
    total_return: float | None
    annualized_return: float | None
    annualized_volatility: float | None
    max_drawdown: float | None
    skewness: float | None
    excess_kurtosis: float | None


class BarOut(ApiModel):
    """One bar; absent columns are ``null``."""

    time: date | datetime = Field(description="Session date (daily and above) or UTC open.")
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    adj_close: float | None = None
    volume: float | None = None


class SeriesOut(ApiModel):
    """A validated price series."""

    instrument: InstrumentOut
    frequency: Frequency
    adjustment: PriceAdjustment
    price_field: PriceField = Field(description="Column used for returns and statistics.")
    source: SourceOut
    stats: StatsOut
    bars: list[BarOut]


class TailRiskOut(ApiModel):
    """VaR and CVaR per period, as positive loss fractions."""

    level: float
    method: str
    value_at_risk: float | None
    conditional_value_at_risk: float | None


class MetricsOut(ApiModel):
    """Performance and risk metrics of a return series."""

    start: date | datetime
    end: date | datetime
    periods: int
    periods_per_year: float
    total_return: float | None
    annualized_return: float | None
    annualized_volatility: float | None
    sharpe_ratio: float | None
    sharpe_standard_error: float | None
    sortino_ratio: float | None
    calmar_ratio: float | None
    max_drawdown: float | None
    best_period: float | None
    worst_period: float | None
    positive_ratio: float | None
    skewness: float | None
    excess_kurtosis: float | None
    risk_free_rate: float | None = Field(
        description="Average effective annual risk-free rate used (point-in-time)."
    )
    risk_free_coverage: float | None = Field(
        description="Share of periods with a known risk-free rate (0 = none was available)."
    )
    tail: list[TailRiskOut]


class CompareRequest(DateRange):
    """Several instruments to compare on a common footing."""

    symbols: list[Symbol] = Field(min_length=1, examples=[["SAN.MC", "BBVA.MC", "^IBEX"]])


class CompareSeriesOut(ApiModel):
    """One instrument of a comparison."""

    instrument: InstrumentOut
    performance: list[Point] = Field(description="Value rebased to 100 at its first date.")
    drawdown: list[Point] = Field(description="Decline from the running peak (non-positive).")
    stats: StatsOut
    metrics: MetricsOut


class FailureOut(ApiModel):
    """An instrument that could not be obtained."""

    symbol: str
    reason: str


class ComparisonOut(ApiModel):
    """Rebased performance, drawdowns, metrics and correlation of several instruments."""

    series: list[CompareSeriesOut]
    correlation: Matrix | None = Field(
        description="Correlation of returns on common dates (null with fewer than two series)."
    )
    failed: list[FailureOut]


class IssueOut(ApiModel):
    """One data-quality issue."""

    kind: IssueKind
    severity: Severity
    message: str
    count: int = Field(description="Number of affected dates (0 for whole-series issues).")
    examples: list[date | datetime] = Field(description="First affected dates.")


class QualityOut(ApiModel):
    """Data-quality diagnosis against the market's official calendar."""

    symbol: str
    observations: int
    start: date | datetime
    end: date | datetime
    expected_sessions: int | None
    ok: bool
    worst_severity: Severity | None
    issues: list[IssueOut]


class FlowBarOut(ApiModel):
    """The flow of one bar; what the source does not report is ``null``."""

    time: date | datetime = Field(description="Session date (daily and above) or UTC open.")
    volume: float = Field(description="Units of the instrument traded.")
    quote_volume: float | None = Field(default=None, description="Value traded, quote currency.")
    trades: float | None = Field(default=None, description="Number of trades.")
    buy_volume: float | None = Field(default=None, description="Units bought by the aggressor.")
    sell_volume: float | None = Field(default=None, description="Units sold by the aggressor.")
    delta: float | None = Field(default=None, description="Aggressive buying minus selling.")
    cvd: float | None = Field(default=None, description="Cumulative delta since the first bar.")
    buy_ratio: float | None = Field(
        default=None, description="Share of the volume bought by the aggressor."
    )
    vwap: float | None = Field(default=None, description="Volume-weighted average price.")


class FlowSummaryOut(ApiModel):
    """Totals over the whole range."""

    volume: float
    quote_volume: float | None
    trades: float | None
    delta: float | None = Field(description="Net aggressive buying (the last CVD).")
    buy_ratio: float | None = Field(description="Share of all the volume bought by aggressors.")


class FlowOut(ApiModel):
    """Trade flow per bar of an instrument (ADR-0031)."""

    instrument: InstrumentOut
    frequency: Frequency
    source: SourceOut
    has_aggressor_side: bool = Field(
        description="Whether the source reports the aggressor (then delta and CVD exist)."
    )
    columns: list[FlowField] = Field(description="Columns the source reports.")
    summary: FlowSummaryOut
    bars: list[FlowBarOut]


class RatePointOut(ApiModel):
    """One settled holding rate."""

    time: datetime = Field(description="Settlement instant (UTC).")
    rate: float = Field(description="Rate of the period as a decimal (0.0001 = 0.01 %).")
    annualized: float = Field(description="The rate times the periods in a year.")
    accumulated_long: float = Field(
        description="What a long unit position received so far (negative: paid)."
    )


class RatesSummaryOut(ApiModel):
    """The rates over the whole range."""

    payments: int
    mean_rate: float | None
    mean_annualized: float | None
    positive_share: float | None = Field(description="Share of periods with a positive rate.")
    accumulated_long: float = Field(
        description="Received by a long unit position (negative: paid)."
    )
    accumulated_short: float = Field(
        description="Received by a short unit position (negative: paid)."
    )


class RatesOut(ApiModel):
    """Funding, borrow fees or financing costs of an instrument on a venue (ADR-0031)."""

    instrument: InstrumentOut
    venue: str
    kind: RateKind
    payer: Literal["long", "short"] = Field(description="Side that pays when the rate is positive.")
    exchanged: bool = Field(
        description="Whether the other side receives what the payer pays (funding)."
    )
    source: SourceOut
    interval_hours: float = Field(description="Length of an accrual period.")
    periods_per_year: float
    summary: RatesSummaryOut
    rates: list[RatePointOut]


class PositioningColumnOut(ApiModel):
    """The snapshots of one positioning field, aligned on :attr:`PositioningOut.times`."""

    field: PositioningField
    kind: Literal["amount", "ratio"] = Field(
        description="An amount (open interest) or a ratio of two amounts (long/short)."
    )
    first: float | None = Field(description="First value in the range.")
    latest: float | None = Field(description="Last value in the range.")
    minimum: float | None
    maximum: float | None
    values: list[float | None] = Field(
        description="One value per instant of ``times`` (null where the venue skipped one)."
    )


class PositioningOut(ApiModel):
    """Open interest and long/short ratios of a derivative on one venue (ADR-0042)."""

    instrument: InstrumentOut
    venue: str
    frequency: Frequency
    source: SourceOut
    value_currency: str | None = Field(
        description="Currency of ``open_interest_value`` (null when the venue gives none)."
    )
    times: list[datetime] = Field(
        description="Start of each period (UTC); its value is the state when it ended."
    )
    columns: list[PositioningColumnOut] = Field(
        description="Only the fields the venue publishes, in the vocabulary's order."
    )


class BookBandOut(ApiModel):
    """Depth within one distance from the price, aligned on :attr:`BookDepthOut.times`.

    Depth is cumulative: a wider band holds at least what a narrower one does. A value is
    null where the venue skipped a snapshot.
    """

    band: float = Field(description="Distance from the price, in percent (2.0 is ±2 %).")
    bid: list[float | None] = Field(description="Quantity to buy, in the base asset.")
    ask: list[float | None] = Field(description="Quantity to sell, in the base asset.")
    bid_notional: list[float | None] | None = Field(
        description="Value to buy, in ``notional_currency`` (null when the venue gives none)."
    )
    ask_notional: list[float | None] | None = Field(
        description="Value to sell, in ``notional_currency`` (null when the venue gives none)."
    )
    imbalance: list[float | None] = Field(
        description="(bid - ask) / (bid + ask) in quantity: from -1 (only offers) to +1."
    )
    liquidity: list[float | None] | None = Field(
        description="Value on both sides, in ``notional_currency`` (null without notional)."
    )
    latest_bid: float | None
    latest_ask: float | None
    latest_imbalance: float | None
    latest_liquidity: float | None


class BookDepthOut(ApiModel):
    """Depth of the order book within bands around the price, on one venue (ADR-0044)."""

    instrument: InstrumentOut
    venue: str
    frequency: Frequency
    source: SourceOut
    notional_currency: str | None = Field(
        description="Currency of the notional values (null when the venue gives none)."
    )
    times: list[datetime] = Field(
        description="Start of each period (UTC); its values are the book when it ended."
    )
    bands: list[BookBandOut] = Field(description="The bands the venue publishes, narrowest first.")


TapeInterval = Literal["1m", "5m"]
"""Bars built from a tape: a few minutes of trades hold a handful of 5-minute bars at most."""

VwapAnchor = Literal["1d", "4h", "1h", "tape"]
"""Where the session VWAP restarts: each day (UTC for crypto), each 4 or 1 hours, or the tape."""


class TapeBarOut(ApiModel):
    """One bar built from the trades of the tape, with the session VWAP after its last trade."""

    time: datetime = Field(description="Open of the bar (UTC).")
    open: float
    high: float
    low: float
    close: float
    volume: float = Field(description="Units of the instrument traded.")
    trades: int = Field(description="Trades printed in the bar.")
    delta: float | None = Field(
        description="Units bought minus sold by the aggressor (null when the venue does not say)."
    )
    vwap: float | None = Field(description="The session VWAP after the bar's last trade.")
    sigma: float | None = Field(
        description="Volume-weighted deviation of the session's prices around the VWAP."
    )


class TapePrintOut(ApiModel):
    """One print: a trade, or the consecutive trades one taker printed at one moment."""

    time: datetime = Field(description="When it printed (UTC, to the millisecond).")
    buy: bool | None = Field(description="Whether the aggressor bought (null when unknown).")
    price: float = Field(description="Its price; the VWAP of the trades joined.")
    quantity: float = Field(description="Units traded.")
    notional: float = Field(description="Value, in the quote currency.")
    trades: int = Field(description="Trades joined into it (1 for a single trade).")


class SessionVwapOut(ApiModel):
    """The session VWAP after the last trade of the tape (ADR-0073)."""

    anchor: VwapAnchor
    since: datetime | None = Field(
        description="When its running sums started: the session's open, or the start of the "
        "tape when the tape began later (then it is the VWAP since the tape started)."
    )
    vwap: float | None
    sigma: float | None
    volume: float = Field(description="Units traded since ``since``.")
    last_price: float | None = Field(description="Price of the tape's last trade.")
    distance: float | None = Field(
        description="(last price - VWAP) / sigma: how many deviations the price is away."
    )


class LargeTradesOut(ApiModel):
    """The prints whose value reached a threshold, and what they amounted to (ADR-0073)."""

    min_notional: float | None = Field(
        description="The threshold in the quote currency (null: a percentile of no prints)."
    )
    percentile: float | None = Field(
        description="The percentile of the prints' values the threshold is, when asked as one."
    )
    consolidated: bool = Field(description="Whether one taker's sweeps were joined first.")
    count: int
    notional: float = Field(description="Value of the large prints together.")
    share: float | None = Field(description="Share of the tape's value they carried.")
    buy_notional: float | None
    sell_notional: float | None
    imbalance: float | None = Field(
        description="(buy - sell) / (buy + sell) of their value: from -1 (only sells) to +1."
    )
    prints: list[TapePrintOut] = Field(description="The large prints, in time order.")


class TapeOut(ApiModel):
    """Every trade of a pair in a window, read as bars, session VWAP and large prints."""

    instrument: InstrumentOut
    source: SourceOut
    start: datetime = Field(description="Start of the window covered (UTC).")
    end: datetime = Field(description="End of the window covered, exclusive (UTC).")
    frequency: TapeInterval
    has_aggressor_side: bool
    trades: int = Field(description="Trades in the window.")
    volume: float = Field(description="Units traded in the window.")
    notional: float = Field(description="Value traded in the window, in the quote currency.")
    bars: list[TapeBarOut] = Field(description="Only the bars the window covers whole.")
    vwap: SessionVwapOut
    large: LargeTradesOut
    recent: list[TapePrintOut] = Field(description="The latest prints, newest first.")


class MarketShareOut(ApiModel):
    """The share of a market's capitalisation one asset holds."""

    symbol: str = Field(description="Ticker, in capitals (BTC).")
    share: float = Field(description="Share of the total, from 0 to 1.")


class MarketSnapshotOut(ApiModel):
    """The whole market of an asset class at one instant (ADR-0045).

    A snapshot, not a series: no free source keeps its history.
    """

    asset_class: AssetClass
    currency: str
    as_of: datetime = Field(description="The instant the source computed it (UTC).")
    source: SourceOut
    total_market_cap: float
    total_volume_24h: float | None = Field(description="Volume of the last 24 hours, if given.")
    market_cap_change_24h: float | None = Field(
        description="Relative change in 24 hours (null when the source gives it in another "
        "currency only)."
    )
    assets: int | None = Field(description="How many assets the source tracks, if given.")
    dominance: list[MarketShareOut] = Field(description="The largest assets, largest first.")
    others: float = Field(description="The share of every asset outside ``dominance``.")


class RankedAssetOut(ApiModel):
    """One asset of a ranking by capitalisation; a figure not given is null."""

    rank: int
    id: str = Field(description="The source's identifier (bitcoin).")
    symbol: str
    name: str
    price: float | None
    market_cap: float | None
    volume_24h: float | None
    circulating_supply: float | None
    max_supply: float | None
    updated: datetime | None = Field(description="When the source last updated these figures.")


class MarketCapsOut(ApiModel):
    """The largest assets of a market by capitalisation, at one instant (ADR-0045)."""

    asset_class: AssetClass
    currency: str
    as_of: datetime = Field(description="The latest update among the assets (UTC).")
    source: SourceOut
    assets: list[RankedAssetOut]


VenueDataset = Literal["holding_rates", "positioning", "book_depth", "trades"]
"""Datasets served per venue."""


class VenuesOut(ApiModel):
    """The venues that serve a dataset of an instrument, in the order they are asked."""

    symbol: str
    dataset: VenueDataset
    venues: list[str] = Field(description="First the one asked when no venue is named.")


class IndicatorOut(ApiModel):
    """One technical indicator over the bars (ADR-0034)."""

    name: str = Field(description="Name in the catalogue (RSI, BB_UPPER, DONCH_UPPER...).")
    kind: Literal["oscillator", "level"] = Field(
        description="An oscillator is read against thresholds; a level, against the price."
    )
    parameters: dict[str, float]
    threshold: tuple[float, float] | None = Field(
        description="Range of meaningful thresholds of an oscillator (null for a level)."
    )
    latest: float | None = Field(description="Value on the last bar (null in warm-up).")
    values: list[Point] = Field(description="One value per bar (null in warm-up).")
    family: Literal["trend", "momentum", "volatility", "volume", "price"] = Field(
        description="What it measures."
    )
    zone: tuple[float, float] | None = Field(
        description="Conventional zone of an oscillator (Wilder's 30/70 for the RSI...), "
        "not the search range of `threshold` (ADR-0037)."
    )
    reading: Literal["high", "low", "neutral", "above", "below"] | None = Field(
        description="Where it stands on the last bar: in its upper or lower zone, or the close "
        "above or below a level (null in warm-up or for the price itself)."
    )
    percentile: float | None = Field(
        description="For the ATR in percent and the volume ratio: share of their values over "
        "these bars at or below the last one."
    )


class UnavailableIndicatorOut(ApiModel):
    """An indicator the series cannot have, and the price columns it lacks for it."""

    name: str
    missing: list[Literal["high", "low", "close", "volume"]] = Field(
        description="Price columns the series does not have (a currency pair has no volume)."
    )


class TechnicalOut(ApiModel):
    """Technical indicators of an instrument, for any asset class."""

    instrument: InstrumentOut
    frequency: Frequency
    source: SourceOut
    indicators: list[IndicatorOut]
    unavailable: list[UnavailableIndicatorOut]


class PatternOut(ApiModel):
    """One price pattern over the bars (ADR-0035)."""

    name: str = Field(description="Name in the catalogue (BULL_ENGULF, FVG_BULL, ORB_UP...).")
    family: Literal["candle", "liquidity", "session", "zone"] = Field(
        description="Candles, structure and liquidity, session openings or Fibonacci zones."
    )
    direction: Literal["bullish", "bearish", "neutral"] = Field(
        description="The way the definition points (mirror patterns are opposite); no forecast."
    )
    state: bool = Field(description="A zone the price stays in, rather than an event on a bar.")
    parameters: dict[str, float]
    count: int = Field(description="Bars flagged (for a zone, the bars spent in it).")
    last: date | datetime | None = Field(description="The last bar flagged (null if none).")
    active: bool = Field(description="Whether the last bar is flagged.")


class PatternEventOut(ApiModel):
    """An occurrence of an event pattern: the bar that completed it."""

    time: date | datetime
    name: str


class UnavailablePatternOut(ApiModel):
    """A pattern the series cannot have, and what it lacks for it."""

    name: str
    missing: list[Literal["open", "high", "low", "close", "intraday"]] = Field(
        description="Price columns the series does not have, or intraday bars for a session "
        "pattern on daily bars."
    )


class StructureLevelOut(ApiModel):
    """A support or resistance level (ADR-0036)."""

    price: float = Field(description="Mean price of the pivots that touched it.")
    touches: int = Field(description="Pivots that touched it: its strength.")
    kind: Literal["support", "resistance"]
    distance_pct: float = Field(description="Distance from the last close, in percent.")
    touched_at: list[date | datetime] = Field(description="Bars of those pivots, oldest first.")


class DivergenceOut(ApiModel):
    """The close and its RSI disagree on the last two pivots."""

    kind: Literal["bearish", "bullish"]
    first_at: date | datetime
    second_at: date | datetime
    confirmed_at: date | datetime = Field(
        description="Bar that confirmed the later pivot: the divergence is known from here."
    )
    price_first: float
    price_second: float
    rsi_first: float
    rsi_second: float


class FibonacciLevelOut(ApiModel):
    """One retracement level of the swing."""

    ratio: float
    price: float


class SwingOut(ApiModel):
    """The recent swing and its Fibonacci retracement levels."""

    high: float
    low: float
    high_at: date | datetime
    low_at: date | datetime
    rising: bool = Field(description="The low came first: the levels retrace down from the high.")
    levels: list[FibonacciLevelOut]
    nearest: float | None = Field(description="Ratio of the level closest to the last close.")


class StructureOut(ApiModel):
    """Support and resistance, divergences and Fibonacci levels, as of the last bar."""

    instrument: InstrumentOut
    frequency: Frequency
    source: SourceOut
    basis: Literal["range", "close"] = Field(
        description="Levels from the highs and lows, or from the closes of a series without them."
    )
    last_at: date | datetime | None
    last_close: float | None
    levels: list[StructureLevelOut]
    nearest_support: float | None
    nearest_resistance: float | None
    divergences: list[DivergenceOut]
    fibonacci: SwingOut | None
    parameters: dict[str, float]


class RuleOut(ApiModel):
    """What one rule of the signal panel says on the last bar (ADR-0038)."""

    name: str = Field(description="RSI, MACD, SMA_20, SMA_50, EMA_12, EMA_26, BOLLINGER...")
    style: Literal["trend", "reversal"] = Field(
        description="Whether the rule follows a move or fades it: opposite readings of a trend."
    )
    bias: Literal["bullish", "bearish", "neutral"] = Field(
        description="The way the rule points; what it says, not a forecast."
    )
    values: dict[str, float] = Field(description="The figures the rule compared.")
    parameters: dict[str, float]


class SkippedRuleOut(ApiModel):
    """A rule that could not be read, and what it lacks."""

    name: str
    missing: list[Literal["high", "low", "undefined"]] = Field(
        description="Price columns the series does not have, or `undefined` when its bars give "
        "the rule no value (too few of them, or a price that never moves)."
    )


class TrendOut(ApiModel):
    """The background trend: the close against a long average and the slope of a medium one."""

    direction: Literal["up", "down", "sideways"]
    sma_window: int = Field(description="Bars of the long average (200, fewer on a short series).")
    sma: float
    price_vs_sma_pct: float
    ema_window: int = Field(description="Bars of the medium average (50, fewer on a short one).")
    ema_slope_pct: float = Field(description="Its change over the last ten bars, in percent.")


class FrameOut(ApiModel):
    """One timeframe of the instrument: its signal panel and its trend."""

    frequency: Frequency
    weight: float = Field(description="Weight in the alignment: coarser frames weigh more.")
    bars: int
    last_at: date | datetime | None = Field(
        description="Its last bar; for a derived frame, a period that may still be in progress."
    )
    derived: bool = Field(description="Aggregated from the daily bars of the same source.")
    issue: Literal["no_data", "too_few_bars"] | None = Field(
        description="Why the frame could not be read (null if it was)."
    )
    score: float | None = Field(description="Net of its rules, in [-1, 1].")
    verdict: Literal["strong_bullish", "bullish", "neutral", "bearish", "strong_bearish"] | None
    bullish: int
    bearish: int
    neutral: int
    trend_score: float | None = Field(description="Net of its trend-following rules.")
    reversal_score: float | None = Field(description="Net of its reversal rules.")
    trend: TrendOut | None
    rules: list[RuleOut]
    skipped: list[SkippedRuleOut]


class ConfluenceOut(ApiModel):
    """The frames of an instrument and whether they agree (ADR-0038)."""

    instrument: InstrumentOut
    source: SourceOut
    verdict: Literal["aligned_bullish", "aligned_bearish", "mixed", "neutral", "insufficient"] = (
        Field(
            description="Aligned needs a direction and three quarters of the frames sharing it; "
            "insufficient means fewer than two frames could be read."
        )
    )
    alignment: float | None = Field(description="Weighted mean of the frames' scores, in [-1, 1].")
    agreement: float | None = Field(description="Share of the frames read pointing that way.")
    frames_read: int
    min_bars: int = Field(description="Bars a frame needs to be read.")
    frames: list[FrameOut] = Field(description="Finest first.")


class FactOut(ApiModel):
    """One figure of a pillar: data, not a sentence."""

    key: str = Field(description="What it is (alignment, volatility, funding_mean...).")
    value: float | str | None = Field(description="``null`` when it could not be told.")
    unit: Unit = Field(
        description="A ratio is a fraction to show as a percentage; a code is a word to translate."
    )


class PillarOut(ApiModel):
    """What one pillar of evidence says about the instrument."""

    pillar: Pillar
    directional: bool = Field(description="Whether its reading points up or down.")
    score: float | None = Field(
        description="Its direction in [-1, 1]; ``null`` if not directional or not told."
    )
    issue: PillarIssue | None = Field(description="Why it could not be read; ``null`` if it was.")
    facts: list[FactOut]


class CardOut(ApiModel):
    """The card of an instrument: its pillars on the last bar (ADR-0040)."""

    instrument: InstrumentOut
    source: SourceOut
    as_of: datetime
    last_close: float
    pillars: list[PillarOut] = Field(description="Those its asset class has, in a fixed order.")
    not_applicable: list[Pillar] = Field(
        description="Pillars of the registry its asset class does not have."
    )


class PatternsOut(ApiModel):
    """Price patterns of an instrument, for any asset class."""

    instrument: InstrumentOut
    frequency: Frequency
    source: SourceOut
    patterns: list[PatternOut]
    events: list[PatternEventOut] = Field(
        description="Every occurrence, oldest first; zones aside."
    )
    unavailable: list[UnavailablePatternOut]
