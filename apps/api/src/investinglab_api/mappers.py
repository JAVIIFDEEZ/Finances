"""Translation of domain objects into response schemas (no business logic here).

Every figure the core computes is passed through as it is; the mappers only change its
shape (DataFrames to lists, timestamps to ISO dates) and turn undefined numbers (NaN) into
``null``, because JSON has no NaN.
"""

from __future__ import annotations

import math
from functools import cache
from typing import TYPE_CHECKING, Any, Final, cast

import numpy as np
import pandas as pd

from investinglab import __version__ as core_version
from investinglab.analytics.labeling import Outcome, meta_labels
from investinglab.analytics.search import STRATEGIES
from investinglab.analytics.validation import CALIBRATED, CRYPTOWORLD, PASS_SHARE
from investinglab.analytics.validation.calibration import FALSE_POSITIVE_LIMIT
from investinglab.domain.book_depth import BookSide, DepthMeasure
from investinglab.domain.calibration import EDGE_WORTH_FINDING
from investinglab.domain.calibration_measured import APPROVALS as VERDICT_APPROVALS
from investinglab.domain.calibration_measured import SET_TESTS as CALIBRATION_TESTS
from investinglab.domain.calibration_measured import SET_WORLDS as CALIBRATION_WORLDS
from investinglab.domain.calibration_measured import TRUE_SHARPES
from investinglab.domain.confluence import MIN_BARS
from investinglab.domain.dossier import FORWARD_CONFIDENCE
from investinglab.domain.flow import FlowField
from investinglab.domain.fundamentals import LineItem, Publication
from investinglab.domain.laboratory import Standing
from investinglab.domain.positioning import AMOUNTS, PositioningField
from investinglab.domain.predictions import DRIFT_LEVEL, MIN_CALLS, WATCH_LEVEL, covered, hit
from investinglab.domain.retests import NEIGHBOUR_PASS_SHARE
from investinglab.domain.series import PriceField
from investinglab.domain.time import Frequency
from investinglab.domain.valuation import DAYS_PER_YEAR, MULTIPLES
from investinglab.ports import PortfolioSpec
from investinglab.reporting.i18n import Language
from investinglab.reporting.methodology import AREA_TITLES, decision_path
from investinglab_api import __version__
from investinglab_api.problems import DOCS, ProblemType
from investinglab_api.schemas.analysis import (
    AssetPointOut,
    CalibrationOut,
    EstimateOut,
    FanPointOut,
    FrontierPointOut,
    HistogramBinOut,
    OptimizationOut,
    OptimizedOut,
    PlanFanPointOut,
    PlanOut,
    SimulationIn,
    SimulationOut,
    WeightOut,
)
from investinglab_api.schemas.backtest import (
    BacktestIn,
    BacktestOut,
    ClassicOut,
    CostProfileOut,
    CostsOut,
    MarketOut,
    RelativeOut,
    SignificanceOut,
    StrategyIn,
    TradeOut,
    TradeStatisticsOut,
    YearOut,
)
from investinglab_api.schemas.common import Matrix, Point, finite
from investinglab_api.schemas.conviction import (
    BarrierLabelsOut,
    ConvictionIn,
    ConvictionOut,
    ConvictionSizeOut,
    MetaEvaluationOut,
    MetaModelOut,
)
from investinglab_api.schemas.copying import CopyDelayOut, CopyOut
from investinglab_api.schemas.direction import (
    ConformalCoverageOut,
    ConformalOut,
    DirectionAssessmentOut,
    DirectionDriverOut,
    DirectionIn,
    DirectionOut,
    DirectionWalkOut,
    FeatureImportanceOut,
    HitRateOut,
    KeptCallOut,
    PersistenceOut,
    PredictionSetOut,
    ProbabilityCalibrationOut,
)
from investinglab_api.schemas.economic import EconomicObservationOut, EconomicSeriesOut
from investinglab_api.schemas.fundamentals import FiscalPeriodOut, FundamentalsOut, RatiosOut
from investinglab_api.schemas.incubation import (
    IncubationCheckOut,
    IncubationEvidenceOut,
    IncubationJobParameters,
    IncubationListOut,
    IncubationOut,
    IncubationPolicyOut,
    IncubationPromiseOut,
    IncubationVerdictOut,
)
from investinglab_api.schemas.jobs import (
    BacktestJobOut,
    ConvictionJobOut,
    DirectionJobOut,
    IncubationJobOut,
    JobErrorOut,
    JobOut,
    JobPage,
    LaboratoryJobOut,
    ParameterSpaceJobOut,
    PortfolioIncubationJobOut,
    RetestsJobOut,
    RobustnessJobOut,
    SimulationJobOut,
)
from investinglab_api.schemas.laboratory import (
    BookMemberOut,
    BookOut,
    BookVariantOut,
    ChampionPortfolioOut,
    DossierOut,
    DossierPeriodOut,
    GatedOut,
    GenerationOut,
    HeldTogetherOut,
    HoldoutOut,
    HoldoutRecordOut,
    LaboratoryIn,
    LaboratoryOut,
    LaboratorySearchesOut,
    LaboratoryWatchesOut,
    LuckOut,
    LuckPointOut,
    NearMissOut,
    ParetoPointOut,
    PortfolioHeldOut,
    PortfolioMemberOut,
    PortfolioRecordOut,
    SameSourceOut,
    SavedStrategiesOut,
    SavedStrategyOut,
    ScoredOut,
    SearchFamilyOut,
    SearchOut,
    WatchIn,
    WatchOut,
)
from investinglab_api.schemas.market import (
    BarOut,
    BookBandOut,
    BookDepthOut,
    CardOut,
    CompareSeriesOut,
    ComparisonOut,
    ConfluenceOut,
    DivergenceOut,
    ExchangeOut,
    FactOut,
    FailureOut,
    FibonacciLevelOut,
    FlowBarOut,
    FlowOut,
    FlowSummaryOut,
    FrameOut,
    IndicatorOut,
    InstrumentOut,
    IssueOut,
    LargeTradesOut,
    MarketCapsOut,
    MarketShareOut,
    MarketSnapshotOut,
    MetricsOut,
    PatternEventOut,
    PatternOut,
    PatternsOut,
    PillarOut,
    PositioningColumnOut,
    PositioningOut,
    QualityOut,
    RankedAssetOut,
    RatePointOut,
    RatesOut,
    RatesSummaryOut,
    RuleOut,
    SeriesOut,
    SessionVwapOut,
    SkippedRuleOut,
    SourceOut,
    StatsOut,
    StructureLevelOut,
    StructureOut,
    SwingOut,
    TailRiskOut,
    TapeBarOut,
    TapeInterval,
    TapeOut,
    TapePrintOut,
    TechnicalOut,
    TrendOut,
    UnavailableIndicatorOut,
    UnavailablePatternOut,
    VenueDataset,
    VenuesOut,
    VwapAnchor,
)
from investinglab_api.schemas.meta import (
    CanaryOut,
    HealthOut,
    ModuleOut,
    ProviderOut,
    RateLimitOut,
    RequirementOut,
    RiskFreeOut,
    SourceStatusOut,
)
from investinglab_api.schemas.methodology import (
    FIGURES,
    ApprovalOut,
    DecisionOut,
    MethodNoteOut,
    PolicyOut,
    VerdictCalibrationOut,
    WorldTruthOut,
)
from investinglab_api.schemas.parameter_space import (
    ParameterAxisOut,
    ParameterComboOut,
    ParameterSpaceIn,
    ParameterSpaceOut,
    ParameterSpreadOut,
)
from investinglab_api.schemas.portfolio import (
    DrawdownEpisodeOut,
    HoldingIn,
    HoldingOut,
    PortfolioAnalyticsOut,
    PortfolioIn,
    RebalanceIn,
    RiskContributionOut,
    SavedPortfolioOut,
    SavedPortfolioPage,
)
from investinglab_api.schemas.portfolio_incubation import (
    IncubatedMemberOut,
    IncubatedMemberRecordOut,
    IncubatedValueOut,
    PortfolioIncubationJobParameters,
    PortfolioIncubationListOut,
    PortfolioIncubationOut,
    PortfolioIncubationVerdictOut,
)
from investinglab_api.schemas.predictions import (
    FollowedCallsOut,
    LiveCoverageOut,
    LiveHitsOut,
    LiveSkillOut,
    PredictionCallOut,
    PredictionHistoryOut,
    PredictionOutcomeOut,
    ReliabilityBandOut,
    SymbolHitsOut,
    TrackRecordOut,
    TrackWindowOut,
    VerdictHitsOut,
)
from investinglab_api.schemas.profile import (
    ClassificationOut,
    DomicileOut,
    FilingOut,
    FormerNameOut,
    ListingOut,
    ProfileOut,
)
from investinglab_api.schemas.retests import (
    LaterStartOut,
    NoiseRetestOut,
    ParameterSensitivityOut,
    RegimeResultOut,
    RetestCheckOut,
    RetestsIn,
    RetestsOut,
    SkippedTradesOut,
    StartingBarOut,
    TemporalStabilityOut,
    VolatilityRegimesOut,
)
from investinglab_api.schemas.robustness import (
    BiasOut,
    BootstrapOut,
    BudgetOut,
    DeflatedOut,
    DriftOut,
    FoldOut,
    OverfittingOut,
    PermutationOut,
    RobustnessIn,
    RobustnessOut,
    VerdictOut,
    WalkForwardOut,
)
from investinglab_api.schemas.strategies import (
    GrammarIndicatorOut,
    GrammarOut,
    GrammarPatternOut,
    NamedStrategyOut,
    ParameterOut,
    StrategyCheckOut,
)
from investinglab_api.schemas.strategy_comparison import (
    ComparedStrategyOut,
    SharpeDifferenceOut,
    StrategyComparisonOut,
    StrategyPairOut,
)
from investinglab_api.schemas.valuation import (
    ConversionOut,
    MultiplesOut,
    PercentilesOut,
    SplitOut,
    ValuationOut,
    ValuationPointOut,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
    from datetime import date, datetime, time

    from investinglab.analytics.conformal import Threshold
    from investinglab.analytics.direction import Assessment, WalkForward
    from investinglab.analytics.monitoring import Shortfall
    from investinglab.analytics.patterns import Pattern
    from investinglab.analytics.relative import RelativePerformance
    from investinglab.analytics.scoring import BrierSkill, FollowedCalls
    from investinglab.analytics.search import NamedStrategy, StrategySpec
    from investinglab.analytics.technical import Indicator, Parameter
    from investinglab.analytics.validation import DeflatedSharpe, NearMiss, VerdictPolicy
    from investinglab.domain.backtest import BacktestResult, BacktestTrade, SharpeSignificance
    from investinglab.domain.book_depth import BookDepthSeries
    from investinglab.domain.calibration import Approval
    from investinglab.domain.card import AssetCard
    from investinglab.domain.champions import ChampionPortfolio, HeldAcross, SessionRecord
    from investinglab.domain.comparison import StrategyComparison, StrategyPair
    from investinglab.domain.confluence import FrameReading, TimeframeConfluence
    from investinglab.domain.conviction import ConvictionConfig, ConvictionOverlay
    from investinglab.domain.copying import CopyResult
    from investinglab.domain.costs import CostProfile, MarketCosts
    from investinglab.domain.dossier import DossierPeriod, StrategyDossier
    from investinglab.domain.economic import EconomicSeries
    from investinglab.domain.flow import FlowSeries
    from investinglab.domain.fundamentals import FinancialStatements, ShareSplits
    from investinglab.domain.heartbeat import SourceStatus
    from investinglab.domain.incubation import (
        ForwardComparison,
        IncubationFacts,
        IncubationPolicy,
        IncubationVerdict,
        StatisticalEvidence,
    )
    from investinglab.domain.instruments import Instrument
    from investinglab.domain.issuer import Classification, Domicile, Filing, IssuerProfile
    from investinglab.domain.laboratory import Finalist, FrontierPoint, Laboratory, SearchLuck
    from investinglab.domain.market_reference import MarketCapRanking, MarketSnapshot
    from investinglab.domain.metrics import RiskMetrics
    from investinglab.domain.optimization import EfficientFrontier, OptimizationResult
    from investinglab.domain.parameter_space import ParameterPermutation
    from investinglab.domain.patterns import PricePatterns
    from investinglab.domain.planning import PlanResult
    from investinglab.domain.portfolio import Portfolio
    from investinglab.domain.portfolio_incubation import PortfolioIncubationVerdict
    from investinglab.domain.positioning import PositioningSeries
    from investinglab.domain.predictions import (
        DirectionForecast,
        PredictionRecord,
        Resolution,
        TrackRecord,
    )
    from investinglab.domain.quality import DataQualityReport
    from investinglab.domain.rate_series import RateSeries
    from investinglab.domain.retests import RetestCascade
    from investinglab.domain.robustness import StrategyRobustness
    from investinglab.domain.series import DataSource, PriceSeries, SeriesStats
    from investinglab.domain.simulation import SimulationResult
    from investinglab.domain.strategy import PermutationTest
    from investinglab.domain.strategy_book import HeldTogether, HoldoutRecord, StrategyBook
    from investinglab.domain.structure import PriceStructure
    from investinglab.domain.tape import TradeTape
    from investinglab.domain.technical import TechnicalIndicators
    from investinglab.domain.valuation import Valuation
    from investinglab.modules import ModuleInfo
    from investinglab.ports import (
        Job,
        Page,
        ProviderCapabilities,
        SearchFamily,
        Stored,
        StoredCall,
        StoredIncubation,
        StoredPortfolioIncubation,
        StoredSearch,
        StoredStrategy,
        Watch,
    )
    from investinglab.reporting.methodology import MethodNote
    from investinglab.services import BatchResult

__all__ = [
    "book_depth_out",
    "comparison_out",
    "copy_out",
    "direction_job_out",
    "direction_out",
    "economic_series_out",
    "flow_out",
    "fundamentals_out",
    "health_out",
    "incubation_job_out",
    "incubation_job_parameters",
    "incubation_list_out",
    "incubation_out",
    "incubation_verdict_out",
    "laboratory_searches_out",
    "laboratory_watches_out",
    "market_caps_out",
    "market_snapshot_out",
    "metrics_out",
    "module_out",
    "optimization_out",
    "plan_out",
    "portfolio_analytics_out",
    "portfolio_incubation_job_out",
    "portfolio_incubation_job_parameters",
    "portfolio_incubation_list_out",
    "portfolio_incubation_out",
    "portfolio_incubation_verdict_out",
    "portfolio_spec",
    "positioning_out",
    "prediction_history_out",
    "provider_out",
    "quality_out",
    "rates_out",
    "risk_free_out",
    "saved_portfolio_out",
    "saved_portfolio_page",
    "saved_strategies_out",
    "saved_strategy_out",
    "series_out",
    "simulation_out",
    "strategy_comparison_out",
    "tape_out",
    "technical_out",
    "track_record_out",
    "valuation_out",
    "venues_out",
    "watch_out",
]

ISSUE_EXAMPLES: Final = 10
"""Affected dates listed per data-quality issue."""
HISTOGRAM_BINS: Final = 40
"""Bins of the terminal-value histogram."""
BASE: Final = 100.0
"""Value of a rebased series at its first date."""


# ── Primitives ───────────────────────────────────────────────────────


def _time(stamp: pd.Timestamp | datetime | date) -> date | datetime:
    """A session date for midnight labels without timezone, the instant otherwise."""
    moment = pd.Timestamp(stamp)
    if moment.tzinfo is None and moment == moment.normalize():
        return moment.date()
    return moment.to_pydatetime()


def _points(series: pd.Series) -> list[Point]:
    return [
        Point(time=_time(stamp), value=finite(float(value)))
        for stamp, value in zip(pd.DatetimeIndex(series.index), series.to_numpy(), strict=True)
    ]


def _matrix(frame: pd.DataFrame) -> Matrix:
    return Matrix(
        labels=[str(label) for label in frame.columns],
        values=[[finite(float(value)) for value in row] for row in frame.to_numpy()],
    )


def _rebased(values: pd.Series) -> pd.Series:
    observed = values.dropna()
    first = float(observed.iloc[0])
    return observed * (BASE / first)


# ── Market data ──────────────────────────────────────────────────────


def instrument_out(instrument: Instrument) -> InstrumentOut:
    """An instrument's metadata."""
    exchange = instrument.exchange
    return InstrumentOut(
        symbol=instrument.symbol,
        name=instrument.name,
        asset_class=instrument.asset_class,
        currency=str(instrument.currency),
        exchange=(
            None
            if exchange is None
            else ExchangeOut(code=exchange.code, name=exchange.name, timezone=exchange.timezone)
        ),
    )


def _source_out(source: DataSource) -> SourceOut:
    return SourceOut(
        provider=source.provider, dataset=source.dataset, retrieved_at=source.retrieved_at
    )


def _stats_out(stats: SeriesStats) -> StatsOut:
    return StatsOut(
        n_observations=stats.n_observations,
        start=_time(stats.start),
        end=_time(stats.end),
        periods_per_year=stats.periods_per_year,
        mean_return=finite(stats.mean_return),
        std_return=finite(stats.std_return),
        total_return=finite(stats.total_return),
        annualized_return=finite(stats.annualized_return),
        annualized_volatility=finite(stats.annualized_volatility),
        max_drawdown=finite(stats.max_drawdown),
        skewness=finite(stats.skewness),
        excess_kurtosis=finite(stats.excess_kurtosis),
    )


def _bars(series: PriceSeries) -> list[BarOut]:
    frame = series.bars
    columns = {field: frame[field].to_numpy() for field in PriceField if field in frame.columns}
    bars: list[BarOut] = []
    for position, stamp in enumerate(pd.DatetimeIndex(frame.index)):
        values = {str(field): finite(float(column[position])) for field, column in columns.items()}
        bars.append(BarOut(time=_time(stamp), **values))  # type: ignore[arg-type]
    return bars


def economic_series_out(series: EconomicSeries) -> EconomicSeriesOut:
    """An economic series with each value's publication date."""
    frame = series.observations
    return EconomicSeriesOut(
        series_id=series.series_id,
        title=series.title,
        units=series.units,
        frequency=series.frequency,
        source=_source_out(series.source),
        has_revisions=series.has_revisions,
        observations=[
            EconomicObservationOut(
                time=pd.Timestamp(observed).date(),
                published_at=pd.Timestamp(published).date(),
                value=float(value),
            )
            for observed, published, value in zip(
                frame["observation_date"], frame["published_at"], frame["value"], strict=True
            )
        ],
    )


def flow_out(flow: FlowSeries) -> FlowOut:
    """The flow of each bar, with what follows from it and the totals."""
    table = flow.flow
    derived: dict[str, pd.Series] = {}
    if flow.has_aggressor_side:
        derived |= {
            "sell_volume": flow.sell_volume,
            "delta": flow.delta,
            "cvd": flow.cvd,
            "buy_ratio": flow.buy_ratio,
        }
    if FlowField.QUOTE_VOLUME in table.columns:
        derived["vwap"] = flow.vwap
    columns = {
        **{str(name): table[name].to_numpy() for name in table.columns},
        **{name: values.to_numpy() for name, values in derived.items()},
    }
    bars = [
        FlowBarOut(
            time=_time(stamp),
            **{name: finite(float(values[position])) for name, values in columns.items()},  # type: ignore[arg-type]
        )
        for position, stamp in enumerate(pd.DatetimeIndex(table.index))
    ]
    totals = table.sum()

    def total(field: FlowField) -> float | None:
        return finite(float(totals[field])) if field in totals.index else None

    volume = float(totals[FlowField.VOLUME])
    bought = total(FlowField.BUY_VOLUME)
    return FlowOut(
        instrument=instrument_out(flow.instrument),
        frequency=flow.frequency,
        source=_source_out(flow.source),
        has_aggressor_side=flow.has_aggressor_side,
        columns=[FlowField(name) for name in table.columns],
        summary=FlowSummaryOut(
            volume=volume,
            quote_volume=total(FlowField.QUOTE_VOLUME),
            trades=total(FlowField.TRADES),
            delta=None if bought is None else 2.0 * bought - volume,
            buy_ratio=None if bought is None or volume <= 0 else bought / volume,
        ),
        bars=bars,
    )


def rates_out(rates: RateSeries) -> RatesOut:
    """Settled rates with their annualised value and what a long position accumulated."""
    values = rates.rates
    annualized = rates.annualized()
    accumulated = rates.cashflow("long").cumsum()
    assert rates.interval is not None  # noqa: S101 - set when the series is built
    return RatesOut(
        instrument=instrument_out(rates.instrument),
        venue=rates.venue,
        kind=rates.kind,
        payer=rates.kind.payer,
        exchanged=rates.kind.is_exchanged,
        source=_source_out(rates.source),
        interval_hours=rates.interval / pd.Timedelta(hours=1),
        periods_per_year=rates.periods_per_year,
        summary=RatesSummaryOut(
            payments=len(values),
            mean_rate=finite(float(values.mean())),
            mean_annualized=finite(float(annualized.mean())),
            positive_share=finite(float((values > 0).mean())),
            accumulated_long=rates.accumulated("long"),
            accumulated_short=rates.accumulated("short"),
        ),
        rates=[
            RatePointOut(
                time=pd.Timestamp(stamp).to_pydatetime(),
                rate=float(rate),
                annualized=float(annual),
                accumulated_long=float(running),
            )
            for stamp, rate, annual, running in zip(
                pd.DatetimeIndex(values.index),
                values.to_numpy(),
                annualized.to_numpy(),
                accumulated.to_numpy(),
                strict=True,
            )
        ],
    )


def technical_out(indicators: TechnicalIndicators) -> TechnicalOut:
    """Every indicator with its parameters, its latest value and its values per bar."""
    values = indicators.values
    latest = indicators.latest()
    readings = {
        name: (r.family.value, r.zone, None if r.reading is None else r.reading.value, r.percentile)
        for name, r in indicators.readings().items()
    }
    return TechnicalOut(
        instrument=instrument_out(indicators.instrument),
        frequency=indicators.frequency,
        source=_source_out(indicators.source),
        indicators=[
            IndicatorOut(
                name=name,
                kind="oscillator" if indicators.threshold(name) else "level",
                parameters=dict(indicators.parameters[name]),
                threshold=indicators.threshold(name),
                latest=finite(latest[name]),
                values=_points(values[name]),
                family=readings[name][0],  # type: ignore[arg-type]
                zone=readings[name][1],
                reading=readings[name][2],  # type: ignore[arg-type]
                percentile=readings[name][3],
            )
            for name in indicators.names
        ],
        unavailable=[
            UnavailableIndicatorOut(name=name, missing=list(missing))  # type: ignore[arg-type]
            for name, missing in indicators.unavailable.items()
        ],
    )


def patterns_out(patterns: PricePatterns) -> PatternsOut:
    """Every pattern with how often and when it last fired, and each occurrence."""
    active = set(patterns.active())
    events = patterns.events()
    return PatternsOut(
        instrument=instrument_out(patterns.instrument),
        frequency=patterns.frequency,
        source=_source_out(patterns.source),
        patterns=[
            PatternOut(
                name=name,
                family=patterns.pattern(name).family.value,
                direction=patterns.pattern(name).direction.value,
                state=patterns.pattern(name).state,
                parameters=dict(patterns.parameters[name]),
                count=patterns.count(name),
                last=None if (last := patterns.last(name)) is None else _time(last),
                active=name in active,
            )
            for name in patterns.names
        ],
        events=[
            PatternEventOut(time=_time(time), name=str(name))
            for time, name in zip(events["time"], events["pattern"], strict=True)
        ],
        unavailable=[
            UnavailablePatternOut(name=name, missing=list(missing))  # type: ignore[arg-type]
            for name, missing in patterns.unavailable.items()
        ],
    )


def structure_out(structure: PriceStructure) -> StructureOut:
    """Levels, divergences and the Fibonacci swing, with the bars they come from."""
    swing = structure.fibonacci
    support, resistance = structure.nearest_support, structure.nearest_resistance
    return StructureOut(
        instrument=instrument_out(structure.instrument),
        frequency=structure.frequency,
        source=_source_out(structure.source),
        basis=structure.basis,
        last_at=None if structure.last_at is None else _time(structure.last_at),
        last_close=structure.last_close,
        levels=[
            StructureLevelOut(
                price=level.price,
                touches=level.touches,
                kind=level.kind,
                distance_pct=level.distance_pct,
                touched_at=[_time(t) for t in level.touched_at],
            )
            for level in structure.levels
        ],
        nearest_support=None if support is None else support.price,
        nearest_resistance=None if resistance is None else resistance.price,
        divergences=[
            DivergenceOut(
                kind=d.kind,
                first_at=_time(d.first_at),
                second_at=_time(d.second_at),
                confirmed_at=_time(d.confirmed_at),
                price_first=d.price_first,
                price_second=d.price_second,
                rsi_first=d.rsi_first,
                rsi_second=d.rsi_second,
            )
            for d in structure.divergences
        ],
        fibonacci=None
        if swing is None
        else SwingOut(
            high=swing.high,
            low=swing.low,
            high_at=_time(swing.high_at),
            low_at=_time(swing.low_at),
            rising=swing.rising,
            levels=[FibonacciLevelOut(ratio=r, price=p) for r, p in swing.levels],
            nearest=swing.nearest,
        ),
        parameters=dict(structure.parameters),
    )


def _frame_out(frame: FrameReading) -> FrameOut:
    panel, trend = frame.panel, frame.trend
    return FrameOut(
        frequency=frame.frequency,
        weight=frame.weight,
        bars=frame.bars,
        last_at=None if frame.last_at is None else _time(frame.last_at),
        derived=frame.derived,
        issue=None if frame.issue is None else frame.issue.value,
        score=frame.score,
        verdict=None if panel is None or panel.verdict is None else panel.verdict.value,
        bullish=0 if panel is None else panel.bullish,
        bearish=0 if panel is None else panel.bearish,
        neutral=0 if panel is None else panel.neutral,
        trend_score=None if panel is None else panel.trend_score,
        reversal_score=None if panel is None else panel.reversal_score,
        trend=None
        if trend is None
        else TrendOut(
            direction=trend.direction.value,
            sma_window=trend.sma_window,
            sma=trend.sma,
            price_vs_sma_pct=trend.price_vs_sma_pct,
            ema_window=trend.ema_window,
            ema_slope_pct=trend.ema_slope_pct,
        ),
        rules=[]
        if panel is None
        else [
            RuleOut(
                name=rule.name,
                style=rule.style.value,
                bias=rule.bias.value,
                values=dict(rule.values),
                parameters=dict(rule.parameters),
            )
            for rule in panel.rules
        ],
        skipped=[]
        if panel is None
        else [
            SkippedRuleOut(name=name, missing=list(missing))  # type: ignore[arg-type]
            for name, missing in panel.skipped.items()
        ],
    )


def confluence_out(confluence: TimeframeConfluence) -> ConfluenceOut:
    """Every frame with its panel and trend, and whether they agree."""
    summary = confluence.summary
    return ConfluenceOut(
        instrument=instrument_out(confluence.instrument),
        source=_source_out(confluence.source),
        verdict=summary.verdict.value,
        alignment=summary.alignment,
        agreement=summary.agreement,
        frames_read=summary.frames,
        min_bars=MIN_BARS,
        frames=[_frame_out(frame) for frame in confluence.frames],
    )


def card_out(card: AssetCard) -> CardOut:
    """Every pillar of the instrument's asset class, with its facts."""
    return CardOut(
        instrument=instrument_out(card.instrument),
        source=_source_out(card.source),
        as_of=card.as_of.to_pydatetime(),
        last_close=card.last_close,
        pillars=[
            PillarOut(
                pillar=reading.pillar,
                directional=reading.directional,
                score=reading.score,
                issue=reading.issue,
                facts=[
                    FactOut(key=fact.key, value=fact.value, unit=fact.unit)
                    for fact in reading.facts
                ],
            )
            for reading in card.pillars
        ],
        not_applicable=list(card.not_applicable),
    )


def series_out(series: PriceSeries) -> SeriesOut:
    """A series with its bars and statistics."""
    return SeriesOut(
        instrument=instrument_out(series.instrument),
        frequency=series.frequency,
        adjustment=series.adjustment,
        price_field=series.price_field,
        source=_source_out(series.source),
        stats=_stats_out(series.stats),
        bars=_bars(series),
    )


def metrics_out(metrics: RiskMetrics) -> MetricsOut:
    """Risk metrics."""
    return MetricsOut(
        start=_time(metrics.start),
        end=_time(metrics.end),
        periods=metrics.periods,
        periods_per_year=metrics.periods_per_year,
        total_return=finite(metrics.total_return),
        annualized_return=finite(metrics.annualized_return),
        annualized_volatility=finite(metrics.annualized_volatility),
        sharpe_ratio=finite(metrics.sharpe_ratio),
        sharpe_standard_error=finite(metrics.sharpe_standard_error),
        sortino_ratio=finite(metrics.sortino_ratio),
        calmar_ratio=finite(metrics.calmar_ratio),
        max_drawdown=finite(metrics.max_drawdown),
        best_period=finite(metrics.best_period),
        worst_period=finite(metrics.worst_period),
        positive_ratio=finite(metrics.positive_ratio),
        skewness=finite(metrics.skewness),
        excess_kurtosis=finite(metrics.excess_kurtosis),
        risk_free_rate=finite(metrics.risk_free_rate),
        risk_free_coverage=finite(metrics.risk_free_coverage),
        tail=[
            TailRiskOut(
                level=tail.level,
                method=str(tail.method),
                value_at_risk=finite(tail.value_at_risk),
                conditional_value_at_risk=finite(tail.conditional_value_at_risk),
            )
            for tail in metrics.tail
        ],
    )


def comparison_out(
    batch: BatchResult[PriceSeries],
    metrics: Mapping[str, RiskMetrics],
    correlation: pd.DataFrame | None,
) -> ComparisonOut:
    """Rebased performance, drawdowns, metrics and correlation of a batch."""
    return ComparisonOut(
        series=[
            CompareSeriesOut(
                instrument=instrument_out(series.instrument),
                performance=_points(_rebased(series.prices)),
                drawdown=_points(series.drawdown()),
                stats=_stats_out(series.stats),
                metrics=metrics_out(metrics[symbol]),
            )
            for symbol, series in batch.succeeded.items()
        ],
        correlation=None if correlation is None else _matrix(correlation),
        failed=[
            FailureOut(symbol=symbol, reason=failure.message)
            for symbol, failure in batch.failed.items()
        ],
    )


def quality_out(report: DataQualityReport) -> QualityOut:
    """A data-quality diagnosis."""
    return QualityOut(
        symbol=report.symbol,
        observations=report.observations,
        start=_time(report.start),
        end=_time(report.end),
        expected_sessions=report.expected_sessions,
        ok=report.ok,
        worst_severity=report.worst_severity,
        issues=[
            IssueOut(
                kind=issue.kind,
                severity=issue.severity,
                message=issue.message,
                count=len(issue.timestamps),
                examples=[_time(stamp) for stamp in issue.timestamps[:ISSUE_EXAMPLES]],
            )
            for issue in report.issues
        ],
    )


def _column_out(name: PositioningField, values: pd.Series) -> PositioningColumnOut:
    present = values.dropna()

    def at(position: int) -> float | None:
        return finite(float(present.iloc[position])) if len(present) else None

    return PositioningColumnOut(
        field=name,
        kind="amount" if name in AMOUNTS else "ratio",
        first=at(0),
        latest=at(-1),
        minimum=finite(float(present.min())) if len(present) else None,
        maximum=finite(float(present.max())) if len(present) else None,
        values=[finite(float(value)) for value in values.to_numpy()],
    )


def positioning_out(series: PositioningSeries) -> PositioningOut:
    """Snapshots by field, aligned on one list of instants, with their range."""
    snapshots = series.snapshots
    return PositioningOut(
        instrument=instrument_out(series.instrument),
        venue=series.venue,
        frequency=series.frequency,
        source=_source_out(series.source),
        value_currency=None if series.value_currency is None else str(series.value_currency),
        times=[stamp.to_pydatetime() for stamp in pd.DatetimeIndex(snapshots.index)],
        columns=[_column_out(name, snapshots[name.value]) for name in series.fields],
    )


def _values(series: pd.Series) -> list[float | None]:
    return [finite(float(value)) for value in series.to_numpy()]


def _last(series: pd.Series) -> float | None:
    present = series.dropna()
    return finite(float(present.iloc[-1])) if len(present) else None


def _band_out(depth: BookDepthSeries, band: float) -> BookBandOut:
    noted = DepthMeasure.NOTIONAL in depth.measures
    bid = depth.depth(BookSide.BID, band)
    ask = depth.depth(BookSide.ASK, band)
    imbalance = depth.imbalance(band)
    liquidity = depth.liquidity(band) if noted else None
    return BookBandOut(
        band=band,
        bid=_values(bid),
        ask=_values(ask),
        bid_notional=(
            _values(depth.depth(BookSide.BID, band, DepthMeasure.NOTIONAL)) if noted else None
        ),
        ask_notional=(
            _values(depth.depth(BookSide.ASK, band, DepthMeasure.NOTIONAL)) if noted else None
        ),
        imbalance=_values(imbalance),
        liquidity=None if liquidity is None else _values(liquidity),
        latest_bid=_last(bid),
        latest_ask=_last(ask),
        latest_imbalance=_last(imbalance),
        latest_liquidity=None if liquidity is None else _last(liquidity),
    )


def book_depth_out(depth: BookDepthSeries) -> BookDepthOut:
    """Depth by band, aligned on one list of instants, with the latest of each figure."""
    currency = depth.notional_currency
    return BookDepthOut(
        instrument=instrument_out(depth.instrument),
        venue=depth.venue,
        frequency=depth.frequency,
        source=_source_out(depth.source),
        notional_currency=None if currency is None else str(currency),
        times=[stamp.to_pydatetime() for stamp in pd.DatetimeIndex(depth.snapshots.index)],
        bands=[_band_out(depth, band) for band in depth.bands],
    )


def _prints_out(prints: pd.DataFrame) -> list[TapePrintOut]:
    """Prints of :meth:`TradeTape.prints`, in the order given."""
    rows = prints.to_dict("records")
    return [
        TapePrintOut(
            time=time.to_pydatetime(),
            buy=None if pd.isna(row["buy"]) else bool(row["buy"]),
            price=float(row["price"]),
            quantity=float(row["quantity"]),
            notional=float(row["notional"]),
            trades=int(row["trades"]),
        )
        for time, row in zip(pd.DatetimeIndex(prints.index), rows, strict=True)
    ]


def _tape_bars_out(table: pd.DataFrame) -> list[TapeBarOut]:
    """Rows of :meth:`TradeTape.bar_table`; the delta is null without the aggressor side."""
    rows = table.to_dict("records")
    return [
        TapeBarOut(
            time=time.to_pydatetime(),
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            volume=float(row["volume"]),
            trades=int(row["trades"]),
            delta=finite(2.0 * float(row["buy_volume"]) - float(row["volume"])),
            vwap=finite(float(row["vwap"])),
            sigma=finite(float(row["sigma"])),
        )
        for time, row in zip(pd.DatetimeIndex(table.index), rows, strict=True)
    ]


def _session_vwap_out(tape: TradeTape, anchor: VwapAnchor) -> SessionVwapOut:
    """The session VWAP after the tape's last trade, and how far that trade is from it."""
    running = tape.vwap(None if anchor == "tape" else Frequency(anchor))
    if running.empty:
        return SessionVwapOut(
            anchor=anchor,
            since=None,
            vwap=None,
            sigma=None,
            volume=0.0,
            last_price=None,
            distance=None,
        )
    last = running.iloc[-1]
    vwap, sigma = finite(float(last["vwap"])), finite(float(last["sigma"]))
    price = float(tape.trades["price"].iloc[-1])
    away = None if vwap is None or sigma is None or sigma <= 0 else (price - vwap) / sigma
    return SessionVwapOut(
        anchor=anchor,
        since=pd.Timestamp(last["since"]).to_pydatetime(),
        vwap=vwap,
        sigma=sigma,
        volume=float(last["volume"]),
        last_price=price,
        distance=finite(away),
    )


def tape_out(
    tape: TradeTape,
    *,
    frequency: TapeInterval,
    anchor: VwapAnchor,
    min_notional: float | None,
    percentile: float | None,
    recent: int,
) -> TapeOut:
    """A tape as bars with the session VWAP at each close, its large prints and the latest.

    Raises:
        DomainError: Unless exactly one of ``min_notional`` and ``percentile`` is given.
    """
    large = tape.large_trades(min_notional, percentile=percentile)
    session = None if anchor == "tape" else Frequency(anchor)
    return TapeOut(
        instrument=instrument_out(tape.instrument),
        source=_source_out(tape.source),
        start=tape.start.to_pydatetime(),
        end=tape.end.to_pydatetime(),
        frequency=frequency,
        has_aggressor_side=tape.has_aggressor_side,
        trades=len(tape),
        volume=float(tape.trades["quantity"].sum()),
        notional=float(tape.notional.sum()),
        bars=_tape_bars_out(tape.bar_table(Frequency(frequency), session)),
        vwap=_session_vwap_out(tape, anchor),
        large=LargeTradesOut(
            min_notional=finite(large.min_notional),
            percentile=large.percentile,
            consolidated=large.consolidated,
            count=large.count,
            notional=large.notional,
            share=finite(large.share),
            buy_notional=large.buy_notional,
            sell_notional=large.sell_notional,
            imbalance=finite(large.imbalance),
            prints=_prints_out(large.prints),
        ),
        recent=_prints_out(tape.prints().iloc[::-1].iloc[:recent]),
    )


def fundamentals_out(
    statements: FinancialStatements, known_on: date | None, splits: ShareSplits | None = None
) -> FundamentalsOut:
    """An issuer's statements by period, each with its figures, publication and ratios.

    With its splits, the earnings per share are in today's shares (ADR-0083).
    """
    values = statements.values.to_dict("index")
    ratios = statements.ratios(splits).to_dict("index")
    published = statements.published
    basis = statements.publication
    periods = [
        FiscalPeriodOut(
            end=end.date(),
            published=published.loc[end].date(),
            publication=Publication(basis.loc[end]),
            figures={LineItem(str(k)): finite(float(v)) for k, v in values[end].items()},
            ratios=RatiosOut(**{str(k): finite(float(v)) for k, v in ratios[end].items()}),
        )
        for end in statements.ends
    ]
    return FundamentalsOut(
        symbol=statements.symbol,
        currency=str(statements.currency),
        period=statements.period,
        source=_source_out(statements.source),
        known_on=known_on,
        items=list(statements.items),
        periods=periods,
        split_adjusted=splits is not None,
    )


def _multiples(row: Mapping[Hashable, object]) -> dict[str, float | None]:
    return {name: finite(float(cast("float", row[name]))) for name in MULTIPLES}


def _valuation_points(found: Valuation) -> list[ValuationPointOut]:
    rows = found.multiples.to_dict("index")
    rates = [None] * len(rows) if found.fx_rate is None else [float(r) for r in found.fx_rate]
    points = []
    for (moment, row), end, published, basis, close, rate in zip(
        rows.items(),
        found.period_end,
        found.published,
        found.publication,
        found.close,
        rates,
        strict=True,
    ):
        points.append(
            ValuationPointOut(
                day=pd.Timestamp(cast("pd.Timestamp", moment)).date(),
                close=float(close),
                period_end=None if pd.isna(end) else pd.Timestamp(end).date(),
                published=None if pd.isna(published) else pd.Timestamp(published).date(),
                publication=None if pd.isna(basis) else Publication(basis),
                fx_rate=rate,
                multiples=MultiplesOut(**_multiples(row)),
            )
        )
    return points


def _classification_out(found: Classification | None) -> ClassificationOut | None:
    if found is None:
        return None
    return ClassificationOut(scheme=found.scheme, code=found.code, name=found.name)


def _domicile_out(found: Domicile | None) -> DomicileOut | None:
    if found is None:
        return None
    return DomicileOut(country=found.country, region=found.region, city=found.city)


def _filing_out(filing: Filing) -> FilingOut:
    return FilingOut(
        form=filing.form,
        filed=filing.filed,
        accepted=filing.accepted,
        period=filing.period,
        accession=filing.accession,
        url=filing.url,
        description=filing.description,
        items=list(filing.items),
    )


def profile_out(profile: IssuerProfile) -> ProfileOut:
    """Who the issuer is, as its source says it today (ADR-0086)."""
    return ProfileOut(
        symbol=profile.symbol,
        name=profile.name,
        source=_source_out(profile.source),
        identifiers=dict(profile.identifiers),
        sector=_classification_out(profile.sector),
        industry=_classification_out(profile.industry),
        fiscal_year_end=None if profile.fiscal_year_end is None else str(profile.fiscal_year_end),
        incorporation=_domicile_out(profile.incorporation),
        domicile=_domicile_out(profile.domicile),
        filer_category=list(profile.filer_category),
        listings=[ListingOut(symbol=x.symbol, exchange=x.exchange) for x in profile.listings],
        former_names=[
            FormerNameOut(name=x.name, since=x.since, until=x.until) for x in profile.former_names
        ],
        filings=[_filing_out(filing) for filing in profile.filings],
    )


def valuation_out(found: Valuation, years: float) -> ValuationOut:
    """An issuer's valuation on each session, its splits and where the last one stands."""
    points = _valuation_points(found)
    # The window of the percentiles, to the hour: the same sessions they rank.
    start = pd.Timestamp(points[-1].day) - pd.Timedelta(days=years * DAYS_PER_YEAR)
    history = [point for point in points if pd.Timestamp(point.day) >= start]
    ratios = found.splits.ratios
    return ValuationOut(
        symbol=found.symbol,
        currency=str(found.currency),
        reporting_currency=str(found.reporting_currency or found.currency),
        conversion=None
        if found.fx_pair is None or found.fx_source is None
        else ConversionOut(pair=found.fx_pair.symbol, source=_source_out(found.fx_source)),
        shares_per_unit=found.shares_per_unit,
        period=found.period,
        years=years,
        source=_source_out(found.source),
        splits=[
            SplitOut(ex_day=day.date(), ratio=float(ratio))
            for day, ratio in zip(pd.DatetimeIndex(ratios.index), ratios, strict=True)
        ],
        latest=history[-1],
        percentiles=PercentilesOut(
            **{name: finite(found.percentile(name, years=years)) for name in MULTIPLES}
        ),
        history=history,
    )


def market_snapshot_out(snapshot: MarketSnapshot) -> MarketSnapshotOut:
    """A market's snapshot with what its largest assets and the rest hold."""
    return MarketSnapshotOut(
        asset_class=snapshot.asset_class,
        currency=str(snapshot.currency),
        as_of=snapshot.as_of,
        source=_source_out(snapshot.source),
        total_market_cap=snapshot.total_market_cap,
        total_volume_24h=finite(snapshot.total_volume_24h),
        market_cap_change_24h=finite(snapshot.market_cap_change_24h),
        assets=snapshot.assets,
        dominance=[
            MarketShareOut(symbol=item.symbol, share=item.share) for item in snapshot.dominance
        ],
        others=snapshot.others,
    )


def market_caps_out(ranking: MarketCapRanking) -> MarketCapsOut:
    """A market's ranking by capitalisation, asset by asset."""
    return MarketCapsOut(
        asset_class=ranking.asset_class,
        currency=str(ranking.currency),
        as_of=ranking.as_of,
        source=_source_out(ranking.source),
        assets=[
            RankedAssetOut(
                rank=asset.rank,
                id=asset.id,
                symbol=asset.symbol,
                name=asset.name,
                price=finite(asset.price),
                market_cap=finite(asset.market_cap),
                volume_24h=finite(asset.volume_24h),
                circulating_supply=finite(asset.circulating_supply),
                max_supply=finite(asset.max_supply),
                updated=asset.updated,
            )
            for asset in ranking.assets
        ],
    )


def venues_out(symbol: str, dataset: VenueDataset, venues: Iterable[str]) -> VenuesOut:
    """The venues that serve a dataset, in the order they are asked."""
    return VenuesOut(symbol=symbol, dataset=dataset, venues=list(venues))


def risk_free_out(currency: str, rates: pd.Series) -> RiskFreeOut:
    """Point-in-time risk-free rates."""
    return RiskFreeOut(currency=currency, rates=_points(rates))


# ── Portfolios ───────────────────────────────────────────────────────


def _contributions(table: pd.DataFrame) -> list[RiskContributionOut]:
    annualized = "annualized_contribution" in table.columns
    return [
        RiskContributionOut(
            symbol=str(symbol),
            weight=float(row["weight"]),
            marginal=finite(float(row["marginal"])),
            contribution=finite(float(row["contribution"])),
            share=finite(float(row["share"])),
            annualized_contribution=(
                finite(float(row["annualized_contribution"])) if annualized else None
            ),
        )
        for symbol, row in table.iterrows()
    ]


def _episodes(table: pd.DataFrame) -> list[DrawdownEpisodeOut]:
    return [
        DrawdownEpisodeOut(
            peak=_time(row["peak"]),
            trough=_time(row["trough"]),
            recovery=None if pd.isna(row["recovery"]) else _time(row["recovery"]),
            depth=float(row["depth"]),
            duration_periods=int(row["duration_periods"]),
        )
        for _, row in table.iterrows()
    ]


def portfolio_analytics_out(portfolio: Portfolio, metrics: RiskMetrics) -> PortfolioAnalyticsOut:
    """History, metrics, correlation and risk decomposition of a portfolio."""
    backtest = portfolio.backtest()
    return PortfolioAnalyticsOut(
        name=portfolio.name,
        base_currency=str(portfolio.base_currency),
        rebalance=str(portfolio.rebalance),
        frequency=portfolio.frequency,
        start=_time(backtest.start),
        end=_time(backtest.end),
        holdings=[
            HoldingOut(
                symbol=holding.symbol,
                name=holding.series.instrument.name,
                asset_class=holding.series.instrument.asset_class,
                currency=str(holding.series.currency),
                weight=holding.weight,
            )
            for holding in portfolio
        ],
        metrics=metrics_out(metrics),
        value=_points(_rebased(backtest.values)),
        drawdown=_points(backtest.drawdown()),
        drawdown_episodes=_episodes(backtest.drawdown_episodes()),
        correlation=_matrix(portfolio.correlation()),
        risk_contributions=_contributions(portfolio.risk_contributions()),
        effective_number_of_assets=portfolio.effective_number_of_assets,
        total_turnover=backtest.total_turnover,
    )


# ── Simulation, optimisation, plans ──────────────────────────────────


def _estimate(level: float, estimate: object) -> EstimateOut:
    return EstimateOut(
        level=level,
        value=finite(getattr(estimate, "value", None)),
        lower=finite(getattr(estimate, "lower", None)),
        upper=finite(getattr(estimate, "upper", None)),
        standard_error=finite(getattr(estimate, "standard_error", None)),
    )


def _histogram(values: np.ndarray) -> list[HistogramBinOut]:
    counts, edges = np.histogram(values[np.isfinite(values)], bins=HISTOGRAM_BINS)
    return [
        HistogramBinOut(lower=float(edges[i]), upper=float(edges[i + 1]), count=int(counts[i]))
        for i in range(len(counts))
    ]


def simulation_out(result: SimulationResult) -> SimulationOut:
    """Fan chart, terminal distribution and tail risk."""
    config = result.config
    fan = result.percentile_paths((1, 5, 25, 50, 75, 95, 99))
    calibration = result.calibration
    levels = config.confidence_levels
    return SimulationOut(
        model=config.model,
        n_paths=result.n_paths,
        horizon=result.horizon,
        periods_per_year=calibration.periods_per_year,
        initial_value=config.initial_value,
        start=_time(result.start),
        fan=[
            FanPointOut(period=period, **{str(k): float(v) for k, v in row.items()})
            for period, row in enumerate(fan.to_dict("records"))  # periods 0..horizon
        ],
        terminal_histogram=_histogram(result.terminal_values),
        expected_terminal_value=finite(result.expected_terminal_value),
        median_terminal_value=finite(result.median_terminal_value),
        probability_of_loss=finite(result.probability_of_loss),
        value_at_risk=[_estimate(level, result.value_at_risk(level)) for level in levels],
        conditional_value_at_risk=[
            _estimate(level, result.conditional_value_at_risk(level)) for level in levels
        ],
        drawdown_at_risk=[
            EstimateOut(
                level=level,
                value=finite(result.drawdown_at_risk(level)),
                lower=None,
                upper=None,
                standard_error=None,
            )
            for level in levels
        ],
        calibration=CalibrationOut(
            symbols=list(calibration.symbols),
            weights=[float(w) for w in calibration.weights],
            annual_expected_return=[
                finite(float(v)) for v in calibration.annual_expected_return.to_numpy()
            ],
            annual_volatility=[finite(float(v)) for v in calibration.annual_volatility.to_numpy()],
            observations=calibration.observations,
            periods_per_year=calibration.periods_per_year,
            shrinkage=finite(calibration.shrinkage),
        ),
    )


def _optimized(result: OptimizationResult) -> OptimizedOut:
    previous = result.previous_weights
    return OptimizedOut(
        weights=[
            WeightOut(
                symbol=str(symbol),
                weight=float(weight),
                previous_weight=float(previous.get(symbol, 0.0)),
            )
            for symbol, weight in result.weights.items()
        ],
        expected_return=finite(result.expected_return),
        volatility=finite(result.volatility),
        sharpe_ratio=finite(result.sharpe_ratio),
        effective_number_of_assets=finite(result.effective_number_of_assets),
        risk_contributions=_contributions(result.risk_contributions),
    )


def optimization_out(
    result: OptimizationResult, frontier: EfficientFrontier | None
) -> OptimizationOut:
    """The optimal weights and the efficient frontier around them."""
    symbols: Sequence[str] = result.estimates.symbols
    points = frontier.points if frontier is not None else pd.DataFrame()
    assets = frontier.assets if frontier is not None else pd.DataFrame()
    return OptimizationOut(
        objective=result.config.objective,
        observations=result.estimates.observations,
        shrinkage=finite(result.estimates.shrinkage),
        result=_optimized(result),
        frontier=[
            FrontierPointOut(
                expected_return=float(row["expected_return"]),
                volatility=float(row["volatility"]),
                sharpe_ratio=finite(float(row["sharpe_ratio"])),
                weights={symbol: float(row[symbol]) for symbol in symbols},
            )
            for _, row in points.iterrows()
        ],
        assets=[
            AssetPointOut(
                symbol=str(symbol),
                expected_return=finite(float(row["expected_return"])),
                volatility=finite(float(row["volatility"])),
            )
            for symbol, row in assets.iterrows()
        ],
        minimum_variance=None if frontier is None else _optimized(frontier.minimum_variance),
        maximum_sharpe=(
            None
            if frontier is None or frontier.maximum_sharpe is None
            else _optimized(frontier.maximum_sharpe)
        ),
    )


def plan_out(result: PlanResult, probability: float) -> PlanOut:
    """Odds of a savings plan, in today's money."""
    fan = result.percentile_paths((5, 25, 50, 75, 95))
    contributed = result.contributed()
    required = None if result.plan.goal is None else result.required_contribution(probability)
    return PlanOut(
        months=result.months,
        currency=result.currency,
        goal=result.plan.goal,
        fan=[
            PlanFanPointOut(
                month=month,
                contributed=float(contributed[month]),
                **{str(k): float(v) for k, v in row.items()},
            )
            for month, row in enumerate(fan.to_dict("records"))  # months 0..months
        ],
        median_terminal_wealth=finite(result.median_terminal_wealth),
        probability_of_success=finite(result.probability_of_success),
        expected_shortfall=finite(result.expected_shortfall),
        probability_of_ruin=finite(result.probability_of_ruin),
        required_contribution=finite(required),
        success_probability=probability,
    )


# ── Service metadata ─────────────────────────────────────────────────


def health_out(
    providers: Sequence[str],
    *,
    offline: bool,
    database: str = "not_configured",
    workers: int | None = None,
) -> HealthOut:
    """Health of the service."""
    return HealthOut.model_validate(
        {
            "status": "ok",
            "version": __version__,
            "core_version": core_version,
            "providers": list(providers),
            "offline": offline,
            "database": database,
            "workers": workers,
        }
    )


def source_status_out(status: SourceStatus) -> SourceStatusOut:
    """The status of a data source."""
    heartbeat = status.heartbeat
    return SourceStatusOut(
        provider=heartbeat.provider,
        checked_at=heartbeat.checked_at,
        ok=heartbeat.ok,
        latency_seconds=heartbeat.latency,
        latest_at=heartbeat.latest,
        error=heartbeat.error,
        last_ok_at=status.last_ok_at,
        failures=status.failures,
    )


def portfolio_spec(request: PortfolioIn) -> PortfolioSpec:
    """The definition to store for a portfolio request."""
    return PortfolioSpec(
        name=request.name,
        weights=tuple((holding.symbol, holding.weight) for holding in request.holdings),
        base_currency=request.base_currency,
        rebalance=request.rebalance.to_policy(),
        allow_short=request.allow_short,
        start=request.start,
        end=request.end,
        frequency=request.frequency,
    )


def saved_portfolio_out(record: Stored[PortfolioSpec]) -> SavedPortfolioOut:
    """A saved portfolio, with its definition in the shape the analyses take."""
    spec = record.value
    rebalance = RebalanceIn(kind=spec.rebalance.kind, band=spec.rebalance.band)
    if spec.rebalance.frequency is not None:
        rebalance = rebalance.model_copy(update={"frequency": spec.rebalance.frequency})
    return SavedPortfolioOut(
        id=record.id,
        version=record.version,
        created_at=record.created_at,
        updated_at=record.updated_at,
        portfolio=PortfolioIn(
            name=spec.name,
            holdings=[HoldingIn(symbol=symbol, weight=weight) for symbol, weight in spec.weights],
            base_currency=spec.base_currency,
            rebalance=rebalance,
            allow_short=spec.allow_short,
            start=spec.start,
            end=spec.end,
            frequency=spec.frequency,
        ),
    )


def saved_portfolio_page(page: Page[Stored[PortfolioSpec]]) -> SavedPortfolioPage:
    """A page of saved portfolios."""
    return SavedPortfolioPage(
        items=[saved_portfolio_out(record) for record in page.items],
        next_cursor=page.next_cursor,
    )


def provider_out(name: str, capabilities: ProviderCapabilities) -> ProviderOut:
    """What a provider serves."""
    return ProviderOut(
        name=name,
        datasets=sorted(capabilities.datasets),
        asset_classes=sorted(capabilities.asset_classes),
        frequencies=sorted(capabilities.frequencies, key=lambda frequency: frequency.rank),
        requires_api_key=capabilities.requires_api_key,
        max_history_days={
            frequency.value: limit.days for frequency, limit in capabilities.max_history.items()
        },
        rate_limits=[
            RateLimitOut(max_calls=limit.max_calls, period_seconds=limit.period_seconds)
            for limit in capabilities.rate_limits
        ],
        identifiers=capabilities.identifiers,
        rate_kinds=sorted(capabilities.rate_kinds),
        canary=None
        if capabilities.canary is None
        else CanaryOut(dataset=capabilities.canary.dataset, symbol=capabilities.canary.symbol),
    )


def module_out(module: ModuleInfo, language: str) -> ModuleOut:
    """A module of the master with its traceability."""
    return ModuleOut(
        slug=module.slug,
        block=module.block,
        title=module.title(language),
        summary=module.summary(language),
        complete=module.complete,
        requirements=[
            RequirementOut(
                id=requirement.id,
                title=requirement.title(language),
                status=requirement.status,
                code=list(requirement.code),
                tests=list(requirement.tests),
                note=requirement.note(language),
            )
            for requirement in module.requirements
        ],
    )


def method_note_out(note: MethodNote, language: str) -> MethodNoteOut:
    """A note of the methodology with the fields of the responses it explains."""
    lang = Language(language)
    return MethodNoteOut(
        key=note.key,
        area=note.area,
        area_title=AREA_TITLES[note.area][0 if lang is Language.ES else 1],
        title=note.text("title", lang),
        definition=note.text("definition", lang),
        method=note.text("method", lang),
        limits=note.text("limits", lang),
        references=list(note.references),
        decisions=[
            DecisionOut(number=number, document=decision_path(number)) for number in note.adrs
        ],
        figures=[figure for figure, key in FIGURES.items() if key == note.key],
    )


def _policy_out(policy: VerdictPolicy) -> PolicyOut:
    return PolicyOut(
        name=policy.name,  # type: ignore[arg-type]
        weights={str(c): w for c, w in policy.weights.items()},  # type: ignore[misc]
        robust_from=policy.robust_from,
        fragile_from=policy.fragile_from,
        permutation_alpha=policy.permutation_alpha,
        pbo_not_robust=policy.pbo_not_robust,
        pbo_overfit=policy.pbo_overfit,
    )


def _approval_out(item: Approval) -> ApprovalOut:
    low, high = item.edge_from, item.edge_to
    truth = "null" if item.null else "losing" if low is not None and math.isinf(low) else "edge"
    interval = item.interval()
    return ApprovalOut(
        policy=item.policy,  # type: ignore[arg-type]
        preset=item.preset,  # type: ignore[arg-type]
        procedure=item.procedure.value,
        bars=item.bars,
        truth=truth,  # type: ignore[arg-type]
        edge_from=None if low is None or math.isinf(low) else low,
        edge_to=None if high is None or math.isinf(high) else high,
        tested=item.tested,
        approved=item.approved,
        rate=finite(item.rate),
        low=None if interval is None else interval.low,
        high=None if interval is None else interval.high,
    )


def calibration_out() -> VerdictCalibrationOut:
    """How the verdict's policy was chosen, and what it and CryptoWorld's approve."""
    return VerdictCalibrationOut(
        worlds=CALIBRATION_WORLDS,
        tests=CALIBRATION_TESTS,
        limit=FALSE_POSITIVE_LIMIT,
        edge_worth_finding=EDGE_WORTH_FINDING,
        policies=[_policy_out(CALIBRATED), _policy_out(CRYPTOWORLD)],
        approvals=[_approval_out(item) for item in VERDICT_APPROVALS],
        truths=[
            WorldTruthOut(persistence=t.persistence, strategy=t.strategy, true_sharpe=t.true_sharpe)
            for t in TRUE_SHARPES
        ],
    )


# ── Background jobs ────────────────────────────────────────────────────────


def _problem_uri(code: str) -> str:
    """Documentation URI of an error code: the API's problem type, or its anchor in the guide."""
    known = {kind.value: kind for kind in ProblemType}
    return known[code].uri if code in known else f"{DOCS}#{code}"


def _job_fields(job: Job) -> dict[str, object]:
    error = job.error
    return {
        "id": job.id,
        "status": job.status,
        "progress": job.progress,
        "stage": job.stage,
        "cancel_requested": job.cancel_requested,
        "attempts": job.attempts,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "error": None
        if error is None
        else JobErrorOut(type=_problem_uri(error.code), title=error.title, detail=error.detail),
    }


def job_out(job: Job) -> JobOut:
    """A job without its parameters or result (listings)."""
    return JobOut(kind=job.kind, **_job_fields(job))  # type: ignore[arg-type]


def simulation_job_out(job: Job) -> SimulationJobOut:
    """A simulation job with what it was asked and, once succeeded, what it produced."""
    return SimulationJobOut(
        kind="simulation",
        parameters=SimulationIn.model_validate(job.parameters),
        result=None if job.result is None else SimulationOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


def job_page(page: Page[Job]) -> JobPage:
    """A page of jobs."""
    return JobPage(items=[job_out(job) for job in page.items], next_cursor=page.next_cursor)


def strategy_in(spec: StrategySpec) -> StrategyIn:
    """A strategy in its JSON form."""
    return StrategyIn.model_validate(spec.to_dict())


def classic_out(name: str, spec: StrategySpec) -> ClassicOut:
    """A classic strategy."""
    return ClassicOut(name=name, strategy=strategy_in(spec), definition_hash=spec.definition_hash)


def named_strategy_out(entry: NamedStrategy) -> NamedStrategyOut:
    """A strategy with a name: a classic or a published rule (ADR-0072)."""
    return NamedStrategyOut(
        name=entry.name,
        family=entry.family.value,
        origin=entry.origin,
        approximation=entry.approximation,
        classic=entry.classic,
        direction=entry.spec.direction.value,
        strategy=strategy_in(entry.spec),
        definition_hash=entry.spec.definition_hash,
    )


def strategy_check_out(spec: StrategySpec) -> StrategyCheckOut:
    """A strategy the grammar accepts, in its canonical form."""
    return StrategyCheckOut(
        strategy=strategy_in(spec),
        definition_hash=spec.definition_hash,
        indicators=[str(leg) for leg in spec.legs],
    )


def _parameters_out(parameters: Mapping[str, Parameter]) -> list[ParameterOut]:
    return [
        ParameterOut(
            name=name,
            default=parameter.default,
            low=parameter.low,
            high=parameter.high,
            integer=parameter.integer,
        )
        for name, parameter in parameters.items()
    ]


def grammar_out(
    indicators: Iterable[Indicator],
    patterns: Iterable[Pattern],
    *,
    max_conditions: int,
    min_negated_lookback: int,
    regime_adx_window: int,
) -> GrammarOut:
    """What a strategy can say: the indicators, the patterns and the grammar's limits."""
    return GrammarOut(
        indicators=[
            GrammarIndicatorOut(
                name=indicator.name,
                kind="level" if indicator.threshold is None else "oscillator",
                columns=sorted(column.value for column in indicator.columns),
                parameters=_parameters_out(indicator.parameters),
                threshold=None if indicator.threshold is None else list(indicator.threshold),
            )
            for indicator in indicators
        ],
        patterns=[
            GrammarPatternOut(
                name=pattern.name,
                family=pattern.family.value,
                direction=pattern.direction.value,
                columns=sorted(column.value for column in pattern.columns),
                parameters=_parameters_out(pattern.parameters),
                warmup=pattern.warmup,
                intraday=pattern.family.value == "session",
                generated=pattern.grammar,
            )
            for pattern in patterns
        ],
        max_conditions=max_conditions,
        min_negated_lookback=min_negated_lookback,
        regime_adx_window=regime_adx_window,
    )


def cost_profile_out(profile: CostProfile) -> CostProfileOut:
    """A market's costs, with what is assumed and what is left out."""
    tax = profile.tax
    return CostProfileOut(
        key=profile.key,
        name=profile.name,
        as_of=profile.as_of,
        product=profile.product.value,
        commission_bps=profile.commission_bps,
        minimum_commission=profile.minimum_commission,
        slippage_bps=profile.slippage_bps,
        borrow_bps=profile.borrow_bps,
        shortable=profile.shortable,
        tax=None if tax is None else tax.code,
        tax_bps=None if tax is None else tax.rate_on(profile.as_of),
        sources=list(profile.sources),
        assumed=list(profile.assumed),
        unmodelled=list(profile.unmodelled),
    )


def _market_out(market: MarketCosts) -> MarketOut:
    return MarketOut(
        profile=cost_profile_out(market.profile),
        commission_bps=market.costs.commission_bps,
        minimum_commission=market.costs.minimum_commission,
        slippage_bps=market.costs.slippage_bps,
        taxable=market.taxable,
        tax_presumed=market.tax_presumed,
    )


def _trade_out(trade: BacktestTrade) -> TradeOut:
    return TradeOut(
        side="long" if trade.side > 0 else "short",
        entry_time=_time(trade.entry_time),
        exit_time=_time(trade.exit_time),
        entry_fill=trade.entry_fill,
        exit_fill=trade.exit_fill,
        quantity=trade.quantity,
        notional=trade.notional,
        pnl=trade.pnl,
        trade_return=trade.return_,
        commission=trade.commission,
        tax=trade.tax,
        slippage=trade.slippage,
        carry=trade.carry,
        exit_reason=str(trade.exit_reason),
        bars=trade.bars,
    )


def _significance_out(found: SharpeSignificance, bars: int) -> SignificanceOut:
    interval = found.sharpe
    track = found.min_track_record
    return SignificanceOut(
        sharpe=None if interval is None else finite(interval.point),
        low=None if interval is None else finite(interval.low),
        high=None if interval is None else finite(interval.high),
        confidence=0.95 if interval is None else interval.confidence,
        excludes_zero=interval is not None and interval.excludes_zero,
        psr=finite(found.psr),
        min_track_record=int(track) if math.isfinite(track) else None,
        bars=bars,
    )


def _costs_out(result: BacktestResult) -> CostsOut:
    costs = result.costs
    return CostsOut(
        commission=costs.commission,
        tax=costs.tax,
        slippage=costs.slippage,
        funding=costs.funding,
        borrow=costs.borrow,
        total=costs.total,
    )


def _pair_out(pair: StrategyPair) -> StrategyPairOut:
    difference = pair.difference
    return StrategyPairOut(
        first=pair.first,
        second=pair.second,
        correlation=pair.correlation,
        difference=None
        if difference is None
        else SharpeDifferenceOut(
            point=difference.point,
            low=difference.low,
            high=difference.high,
            confidence=difference.confidence,
            standard_error=difference.standard_error,
            p_value=difference.p_value,
            observations=difference.observations,
            lags=difference.lags,
        ),
        adjusted_p=pair.adjusted_p,
        significant=pair.significant,
        better=pair.better,
    )


def strategy_comparison_out(comparison: StrategyComparison) -> StrategyComparisonOut:
    """Strategies on the same bars, each with its figures, and every pair compared."""
    strategies = []
    for result in comparison.results:
        spec = result.strategy
        if spec is None:
            msg = "the result of a strategy's backtest carries its strategy"
            raise ValueError(msg)
        strategies.append(
            ComparedStrategyOut(
                strategy=strategy_in(spec),
                name=_library_names().get(spec.definition_hash),
                definition_hash=spec.definition_hash,
                total_return=result.total_return,
                max_drawdown=finite(result.metrics().max_drawdown),
                exposure=result.exposure,
                trades=len(result.trades),
                significance=_significance_out(result.significance(), len(result.equity)),
                equity=_points(result.equity),
            )
        )
    first = comparison.results[0]
    diversifying = comparison.most_diversifying
    return StrategyComparisonOut(
        symbol=first.instrument.symbol,
        name=first.instrument.name,
        currency=str(first.instrument.currency),
        frequency=str(first.frequency),
        start=_time(first.equity.index[0]),
        end=_time(first.equity.index[-1]),
        bars=comparison.bars,
        level=comparison.level,
        strategies=strategies,
        pairs=[_pair_out(pair) for pair in comparison.pairs],
        leader=comparison.leader,
        most_diversifying=None if diversifying is None else comparison.pairs.index(diversifying),
        untested=comparison.untested,
        market=None if first.market is None else _market_out(first.market),
    )


def copy_out(result: CopyResult) -> CopyOut:
    """What copying a leader would have earned: the leader, the copy at each delay, the gap."""
    copy = result.delays[0].result
    equity = copy.equity
    instrument = copy.instrument
    delays = []
    for run in result.delays:
        metrics = run.result.metrics()
        delays.append(
            CopyDelayOut(
                delay=run.delay,
                total_return=run.result.total_return,
                sharpe=finite(metrics.sharpe_ratio),
                max_drawdown=metrics.max_drawdown,
                trades=len(run.result.trades),
                costs=run.result.costs.total,
            )
        )
    return CopyOut(
        symbol=instrument.symbol,
        name=instrument.name,
        currency=str(instrument.currency),
        frequency=str(copy.frequency),
        leader=result.log.leader,
        source=result.log.source,
        start=_time(equity.index[0]),
        end=_time(equity.index[-1]),
        log_trades=len(result.log.trades),
        median_lag_seconds=result.log.median_lag.total_seconds(),
        leader_return=result.leader_return,
        leader_trips=result.leader_trips,
        frictionless_return=result.frictionless.total_return,
        copy_return=result.copy_return,
        bars_cost=result.bars_cost,
        costs_cost=result.costs_cost,
        buy_and_hold=copy.buy_and_hold,
        unmatched_sales=result.unmatched_sales,
        outside=result.outside,
        uncopied=result.uncopied,
        off_range=result.off_range,
        delays=delays,
        costs=_costs_out(copy),
        market=None if copy.market is None else _market_out(copy.market),
        equity=_points(equity),
        copied=[_trade_out(trade) for trade in copy.trades],
    )


def backtest_out(result: BacktestResult) -> BacktestOut:
    """What trading a strategy did: its metrics, costs, market, equity and trades."""
    strategy = result.strategy
    if strategy is None:
        msg = "the result of a strategy's backtest carries its strategy"
        raise ValueError(msg)
    stats = result.statistics
    equity = result.equity
    instrument = result.instrument
    return BacktestOut(
        symbol=instrument.symbol,
        name=instrument.name,
        currency=str(instrument.currency),
        frequency=str(result.frequency),
        strategy=strategy_in(strategy),
        definition_hash=strategy.definition_hash,
        start=_time(equity.index[0]),
        end=_time(equity.index[-1]),
        ready_at=None if result.ready_at is None else _time(result.ready_at),
        initial_capital=result.config.initial_capital,
        final_equity=float(equity.iloc[-1]),
        total_return=result.total_return,
        buy_and_hold=result.buy_and_hold,
        exposure=result.exposure,
        turnover=result.turnover,
        metrics=metrics_out(result.metrics()),
        significance=_significance_out(result.significance(), len(equity)),
        statistics=TradeStatisticsOut(
            count=stats.count,
            win_rate=finite(stats.win_rate),
            average_win=finite(stats.average_win),
            average_loss=finite(stats.average_loss),
            profit_factor=finite(stats.profit_factor),
            average_bars=finite(stats.average_bars),
            best=finite(stats.best),
            worst=finite(stats.worst),
        ),
        costs=_costs_out(result),
        market=None if result.market is None else _market_out(result.market),
        equity=_points(equity),
        trades=[_trade_out(trade) for trade in result.trades],
        relative=_relative_out(result.relative()),
        years=[
            YearOut(
                year=int(row["year"]),
                strategy=float(row["strategy"]),
                held=float(row["benchmark"]),
                difference=float(row["difference"]),
                bars=int(row["bars"]),
                partial=bool(row["partial"]),
            )
            for _, row in result.years().iterrows()
        ],
        drawdowns=_episodes(result.drawdown_episodes()),
    )


def _relative_out(found: RelativePerformance | None) -> RelativeOut | None:
    if found is None:
        return None
    return RelativeOut(
        bars=found.bars,
        alpha=found.alpha,
        alpha_t=finite(found.alpha_t),
        alpha_p=finite(found.alpha_p),
        beta=finite(found.beta),
        correlation=finite(found.correlation),
        r_squared=finite(found.r_squared),
        active_return=found.active_return,
        tracking_error=found.tracking_error,
        information_ratio=finite(found.information_ratio),
        up_capture=finite(found.up_capture),
        down_capture=finite(found.down_capture),
        lags=found.lags,
    )


def backtest_job_out(job: Job) -> BacktestJobOut:
    """A backtest job with what it was asked and, once succeeded, what it did."""
    return BacktestJobOut(
        kind="backtest",
        parameters=BacktestIn.model_validate(job.parameters),
        result=None if job.result is None else BacktestOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


def _deflated_out(deflated: DeflatedSharpe | None) -> DeflatedOut | None:
    if deflated is None:
        return None
    return DeflatedOut(
        dsr=deflated.dsr,
        sharpe=deflated.sharpe,
        threshold=deflated.threshold,
        trials=deflated.trials,
        sampled=deflated.sampled,
    )


def robustness_out(found: StrategyRobustness, preset: str) -> RobustnessOut:
    """Every robustness control of a strategy, its figures and its verdict."""
    walk, bias = found.walk_forward, found.bias
    overfit, deflated, bootstrap = found.overfitting, found.deflated, found.bootstrap
    permutation = found.permutation
    return RobustnessOut(
        backtest=backtest_out(found.backtest),
        verdict=_verdict_out(found),
        trials=found.trials.value,
        overfitting=None
        if overfit is None
        else OverfittingOut(
            pbo=overfit.pbo,
            partitions=overfit.partitions,
            combinations=overfit.combinations,
            configurations=overfit.configurations,
        ),
        deflated=_deflated_out(deflated),
        walk_forward=WalkForwardOut(
            efficiency=walk.efficiency,
            in_sample_sharpe=walk.in_sample_sharpe,
            out_of_sample_sharpe=walk.out_of_sample_sharpe,
            folds=[
                FoldOut(
                    test_start=_time(fold.test_start),
                    test_end=_time(fold.test_end),
                    in_sample=fold.in_sample,
                    out_of_sample=fold.out_of_sample,
                )
                for fold in walk.folds
            ],
        ),
        bootstrap=None
        if bootstrap is None
        else BootstrapOut(
            simulations=bootstrap.simulations,
            profit_share=bootstrap.profit_share,
            return_p5=bootstrap.return_percentile(5),
            return_p50=bootstrap.return_percentile(50),
            return_p95=bootstrap.return_percentile(95),
            drawdown_p50=bootstrap.drawdown_percentile(50),
            drawdown_p95=bootstrap.drawdown_percentile(95),
        ),
        permutation=_permutation_out(permutation),
        bias=BiasOut(
            leaky=bias.leaky,
            checked=bias.lookahead.checked,
            leaks=len(bias.lookahead.leaks),
            unstable=bias.unstable,
            drift=[
                DriftOut(indicator=name, max_drift=drift.max_drift, unstable=drift.unstable)
                for name, drift in bias.drift.items()
            ],
        ),
        budget=BudgetOut(
            preset=preset,  # type: ignore[arg-type]
            neighbours=found.budget.neighbours,
            permutations=found.budget.permutations,
            simulations=found.budget.simulations,
            splits=found.budget.splits,
            seed=found.budget.seed,
        ),
    )


def robustness_job_out(job: Job) -> RobustnessJobOut:
    """A robustness job with what it was asked and, once succeeded, what it found."""
    return RobustnessJobOut(
        kind="robustness",
        parameters=RobustnessIn.model_validate(job.parameters),
        result=None if job.result is None else RobustnessOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


def laboratory_job_out(job: Job) -> LaboratoryJobOut:
    """A Laboratory job with what it was asked and, once succeeded, what it found."""
    return LaboratoryJobOut(
        kind="laboratory",
        parameters=LaboratoryIn.model_validate(job.parameters),
        result=None if job.result is None else LaboratoryOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


def retests_job_out(job: Job) -> RetestsJobOut:
    """A retest cascade's job with what it was asked and, once succeeded, what it found."""
    return RetestsJobOut(
        kind="retests",
        parameters=RetestsIn.model_validate(job.parameters),
        result=None if job.result is None else RetestsOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


def parameter_space_job_out(job: Job) -> ParameterSpaceJobOut:
    """A parameter space's job with what it was asked and, once succeeded, what it found."""
    return ParameterSpaceJobOut(
        kind="parameter_space",
        parameters=ParameterSpaceIn.model_validate(job.parameters),
        result=None if job.result is None else ParameterSpaceOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


def conviction_job_out(job: Job) -> ConvictionJobOut:
    """A conviction overlay's job with what it was asked and, once succeeded, what it found."""
    return ConvictionJobOut(
        kind="conviction",
        parameters=ConvictionIn.model_validate(job.parameters),
        result=None if job.result is None else ConvictionOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


type JobDetail = (
    SimulationJobOut
    | BacktestJobOut
    | RobustnessJobOut
    | RetestsJobOut
    | ParameterSpaceJobOut
    | ConvictionJobOut
    | LaboratoryJobOut
    | DirectionJobOut
    | IncubationJobOut
    | PortfolioIncubationJobOut
)


def job_detail_out(job: Job) -> JobDetail:
    """A job with its parameters and result, by its kind (a simulation's if unknown)."""
    by_kind: dict[str, Callable[[Job], JobDetail]] = {
        "backtest": backtest_job_out,
        "robustness": robustness_job_out,
        "retests": retests_job_out,
        "parameter_space": parameter_space_job_out,
        "conviction": conviction_job_out,
        "direction": direction_job_out,
        "laboratory": laboratory_job_out,
        "incubation": incubation_job_out,
        "portfolio_incubation": portfolio_incubation_job_out,
    }
    return by_kind.get(job.kind, simulation_job_out)(job)


# ── The retest cascade (ADR-0063) ───────────────────────────────────


def retests_out(found: RetestCascade) -> RetestsOut:
    """Every retest of a strategy, its figures and whether it survives them."""
    noise, starting, skipped = found.noise, found.starting_bar, found.skipped
    sensitivity, stability, regimes = found.sensitivity, found.stability, found.regimes
    return RetestsOut(
        backtest=backtest_out(found.backtest),
        survived=found.survived,
        checks=[
            RetestCheckOut(retest=retest.value, passed=passed)
            for retest, passed in found.checks.items()
        ],
        noise=None
        if noise is None
        else NoiseRetestOut(
            observed=noise.observed,
            sharpes=list(noise.sharpes),
            positive=noise.positive,
            mean=noise.mean,
            median=noise.median,
            p5=noise.p5,
            degradation=noise.degradation,
            amplitude=noise.amplitude,
            fraction=noise.fraction,
            threshold=PASS_SHARE,
        ),
        starting_bar=None
        if starting is None
        else StartingBarOut(
            starts=[
                LaterStartOut(offset=offset, sharpe=sharpe)
                for offset, sharpe in zip(starting.offsets, starting.sharpes, strict=True)
            ],
            positive=starting.positive,
            mean=starting.mean,
            deviation=starting.deviation,
            worst=starting.worst,
            threshold=PASS_SHARE,
        ),
        skipped=None
        if skipped is None
        else SkippedTradesOut(
            trades=skipped.trades,
            kept=skipped.kept,
            runs=len(skipped.totals),
            total=skipped.total,
            median=skipped.median,
            p5=skipped.p5,
            profitable=skipped.profitable,
            threshold=PASS_SHARE,
        ),
        sensitivity=None
        if sensitivity is None
        else ParameterSensitivityOut(
            observed=sensitivity.observed,
            sharpes=list(sensitivity.sharpes),
            rejected=sensitivity.rejected,
            positive=sensitivity.positive,
            mean=sensitivity.mean,
            deviation=sensitivity.deviation,
            p5=sensitivity.p5,
            degradation=sensitivity.degradation,
            threshold=NEIGHBOUR_PASS_SHARE,
        ),
        stability=None
        if stability is None
        else TemporalStabilityOut(
            profits=list(stability.profits),
            positive=stability.positive,
            concentration=stability.concentration,
            best=stability.best,
            worst=stability.worst,
            stable=stability.stable,
        ),
        regimes=None
        if regimes is None
        else VolatilityRegimesOut(
            current=regimes.current.value,
            calm_below=regimes.calm_below,
            turbulent_above=regimes.turbulent_above,
            switches=regimes.switches,
            by_regime=None
            if found.by_regime is None
            else [
                RegimeResultOut(
                    regime=part.regime.value,
                    bars=part.bars,
                    share=part.share,
                    mean=part.mean,
                    total=part.total,
                    sharpe=part.sharpe,
                )
                for part in found.by_regime
            ],
        ),
    )


# ── The parameter space: SPP (ADR-0064) ─────────────────────────────


def parameter_space_out(
    found: ParameterPermutation | None, strategy: StrategySpec | str
) -> ParameterSpaceOut:
    """A strategy's parameter space: each combination's Sharpe ratio and what they say.

    ``strategy`` is the one asked for, or its name. A strategy without a number to move has
    an empty space: no axes, no combinations.
    """
    if isinstance(strategy, str):
        strategy = STRATEGIES[strategy].spec
    if found is None:
        return ParameterSpaceOut(
            definition_hash=strategy.definition_hash,
            axes=[],
            size=0,
            truncated=False,
            combos=[],
            refused=0,
            untraded=0,
            observed=None,
            observed_gap=None,
            observed_percentile=None,
            spread=None,
        )
    grid, spread = found.grid, found.spread
    best = None if spread is None else grid.combos[found.accepted[spread.best_index]]
    return ParameterSpaceOut(
        definition_hash=strategy.definition_hash,
        axes=[
            ParameterAxisOut(
                name=axis.axis.name,
                low=axis.axis.low,
                high=axis.axis.high,
                integer=axis.axis.integer,
                value=axis.value,
                values=list(values),
                best=None if best is None else best[index],
            )
            for index, (axis, values) in enumerate(zip(found.axes, grid.values, strict=True))
        ],
        size=grid.size,
        truncated=grid.truncated,
        combos=[
            ParameterComboOut(values=list(grid.combos[position]), sharpe=sharpe)
            for position, sharpe in zip(found.accepted, found.sharpes, strict=True)
        ],
        refused=found.refused,
        untraded=sum(1 for sharpe in found.sharpes if sharpe is None),
        observed=found.observed,
        observed_gap=found.observed_gap,
        observed_percentile=found.observed_percentile,
        spread=None
        if spread is None
        else ParameterSpreadOut(
            median=spread.median,
            p25=spread.p25,
            p5=spread.p5,
            positive_share=spread.positive_share,
            best=spread.best,
            gap=spread.gap,
            optimism=spread.optimism,
        ),
    )


# ── Conviction sizing (ADR-0065, ADR-0066) ──────────────────────────


def conviction_out(found: ConvictionOverlay, config: ConvictionConfig) -> ConvictionOut:
    """A strategy sized by its meta-model's conviction, and what led there.

    ``config`` is the overlay's: its barriers and floor are published with the result.
    """
    labels, model, sizes = found.labels, found.model, found.sizes
    barriers = config.barriers
    labelled = None
    if labels is not None:
        count = len(labels)
        labelled = BarrierLabelsOut(
            labelled=count,
            targets=labels.count(Outcome.TARGET),
            stops=labels.count(Outcome.STOP),
            timeouts=labels.count(Outcome.TIME),
            warming=labels.warming,
            flat=labels.flat,
            unresolved=labels.unresolved,
            right=meta_labels(labels, found.hurdle).hit_rate,
            held=float(labels.held.mean()) if count else None,
            profit_mult=barriers.profit_mult,
            stop_mult=barriers.stop_mult,
            horizon=barriers.horizon,
            vol_window=barriers.vol_window,
        )
    meta = None
    if model is not None:
        evaluation = model.evaluation
        meta = MetaModelOut(
            events=model.events,
            features=list(model.features),
            refusal=None if model.refusal is None else model.refusal.value,
            train=model.train,
            evaluation=None
            if evaluation is None
            else MetaEvaluationOut(
                trades=int(evaluation.hits.size),
                selected=evaluation.selected,
                taken_share=evaluation.taken_share,
                accuracy=evaluation.accuracy,
                baseline=evaluation.baseline,
                precision=evaluation.precision,
                edge=evaluation.edge,
                p_value=evaluation.p_value,
                usable=evaluation.usable,
                min_edge=evaluation.config.min_edge,
                alpha=evaluation.config.alpha,
                min_taken=evaluation.config.min_taken,
            ),
        )
    return ConvictionOut(
        definition_hash=found.strategy.definition_hash,
        applied=found.applied,
        refusal=None if found.refusal is None else found.refusal.value,
        signals=found.signals,
        hurdle=found.hurdle,
        floor=config.floor,
        labels=labelled,
        model=meta,
        sizes=[]
        if sizes is None
        else [
            ConvictionSizeOut(time=_time(stamp), fraction=float(fraction))
            for stamp, fraction in zip(pd.DatetimeIndex(sizes.index), sizes.to_numpy(), strict=True)
        ],
        taken=found.taken,
        flat=None if found.flat is None else backtest_out(found.flat),
        sized=None if found.sized is None else backtest_out(found.sized),
        sharpe_flat=found.sharpe_flat,
        sharpe_sized=found.sharpe_sized,
        improves=found.improves,
    )


# ── The direction model (ADR-0069) ───────────────────────────────────


def _hit_rate_out(assessment: Assessment) -> HitRateOut:
    interval = assessment.edge.accuracy
    return HitRateOut(
        observations=assessment.observations,
        accuracy=assessment.accuracy,
        low=interval.low,
        high=interval.high,
        baseline=assessment.baseline,
        up_rate=assessment.up_rate,
        significant=assessment.edge.significant,
        precision_up=assessment.precision_up,
        recall_up=assessment.recall_up,
        f1_up=assessment.f1_up,
    )


def _persistence_out(assessment: Assessment) -> PersistenceOut | None:
    challenge = assessment.persistence
    accuracy = assessment.naive_accuracy
    if challenge is None or challenge.test is None or accuracy is None:
        return None
    test = challenge.test
    return PersistenceOut(
        accuracy=accuracy,
        observations=test.observations,
        model_only=test.b_only,
        persistence_only=test.a_only,
        p_value=test.p_value,
        beats=challenge.replaces,
    )


def _conformal_out(assessment: Assessment, threshold: Threshold) -> ConformalOut:
    holdout, adaptive = assessment.holdout, assessment.adaptive
    return ConformalOut(
        alpha=threshold.alpha,
        calibration=threshold.calibration,
        min_probability=threshold.min_probability,
        degenerate=threshold.degenerate,
        holdout=None
        if holdout is None
        else ConformalCoverageOut(
            observations=holdout.observations,
            covered=holdout.covered,
            both=holdout.both,
            empty=holdout.empty,
            mean_size=holdout.mean_size,
        ),
        adaptive_observations=None if adaptive is None else adaptive.observations,
        adaptive_error=None if adaptive is None else adaptive.error,
    )


def _assessment_out(assessment: Assessment) -> DirectionAssessmentOut:
    platt, threshold = assessment.platt, assessment.threshold
    return DirectionAssessmentOut(
        verdict=assessment.verdict.value,
        hit_rate=_hit_rate_out(assessment),
        persistence=_persistence_out(assessment),
        calibration=ProbabilityCalibrationOut(
            auc=assessment.auc,
            brier=finite(assessment.brier),
            nested=assessment.brier_nested,
            slope=None if platt is None else finite(platt.slope),
            intercept=None if platt is None else finite(platt.intercept),
        ),
        conformal=None if threshold is None else _conformal_out(assessment, threshold),
    )


def _walk_out(walk: WalkForward) -> DirectionWalkOut:
    leakage = walk.leakage
    return DirectionWalkOut(
        folds=list(walk.fold_accuracy),
        splits=leakage.splits,
        usable=leakage.usable,
        gap=leakage.gap,
        embargo_bars=leakage.embargo_bars,
        removed=leakage.removed,
    )


def direction_out(
    found: DirectionForecast, kept: tuple[StoredCall, bool] | None = None
) -> DirectionOut:
    """The direction model on a symbol: its call on the last bar and what it is worth.

    If the record kept the call, also where it is and when it falls due.
    """
    model = found.model
    chosen = model.prediction_set
    return DirectionOut(
        symbol=found.symbol,
        frequency=found.frequency,
        horizon=model.horizon,
        first=_time(found.first),
        last=_time(found.last),
        bars=found.bars,
        rows=model.rows,
        adjusted=found.adjusted,
        volume=found.volume,
        features=list(model.features),
        refusal=None if model.refusal is None else model.refusal.value,
        call=None if model.call is None else model.call.value,
        probability=model.probability,
        raw_probability=model.raw_probability,
        rule=None if model.rule is None else model.rule.value,
        prediction_set=None if chosen is None else PredictionSetOut(up=chosen.up, down=chosen.down),
        assessment=None if model.assessment is None else _assessment_out(model.assessment),
        walk_forward=None if model.walk is None else _walk_out(model.walk),
        importance=[
            FeatureImportanceOut(
                features=list(group.columns),
                importance=group.importance,
                std_error=finite(group.std_error),
                p_value=finite(group.p_value),
                significant=group.significant,
            )
            for group in model.importance
        ],
        drivers=[
            DirectionDriverOut(feature=driver.feature, contribution=driver.contribution)
            for driver in model.drivers
        ],
        kept=None
        if kept is None
        else KeptCallOut(id=kept[0].id, due=kept[0].record.due, new=kept[1]),
    )


def direction_job_out(job: Job) -> DirectionJobOut:
    """A direction job with what it was asked and, once succeeded, what the model said."""
    return DirectionJobOut(
        kind="direction",
        parameters=DirectionIn.model_validate(job.parameters),
        result=None if job.result is None else DirectionOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


def _outcome_out(record: PredictionRecord, resolution: Resolution) -> PredictionOutcomeOut:
    target = resolution.target
    return PredictionOutcomeOut(
        status=resolution.status.value,
        target=None if target is None else _time(target),
        start=resolution.start,
        end=resolution.end,
        change=None if (change := resolution.change) is None else finite(change),
        up=resolution.up,
        revised=resolution.revised,
        hit=hit(record, resolution),
        covered=covered(record, resolution),
    )


def _call_out(stored: StoredCall, resolution: Resolution) -> PredictionCallOut:
    record = stored.record
    chosen = record.prediction_set
    return PredictionCallOut(
        id=stored.id,
        symbol=record.symbol,
        frequency=record.frequency,
        horizon=record.horizon,
        model=record.model,
        bar=_time(record.bar),
        close=record.close,
        call=record.call.value,
        probability=record.probability,
        verdict=record.verdict.value,
        promised=record.promised,
        prediction_set=None if chosen is None else PredictionSetOut(up=chosen.up, down=chosen.down),
        alpha=record.alpha,
        made_at=record.made_at,
        recorded_at=stored.recorded_at,
        due=record.due,
        outcome=_outcome_out(record, resolution),
    )


def prediction_history_out(
    entries: Sequence[tuple[StoredCall, Resolution]], limit: int
) -> PredictionHistoryOut:
    """The latest ``limit`` calls of a history kept oldest first, newest first."""
    latest = list(reversed(entries))[:limit]
    return PredictionHistoryOut(
        total=len(entries), calls=[_call_out(stored, outcome) for stored, outcome in latest]
    )


def _live_hits_out(found: Shortfall) -> LiveHitsOut:
    interval = found.interval
    return LiveHitsOut(
        calls=found.trials,
        hits=found.successes,
        rate=found.rate,
        low=interval.low,
        high=interval.high,
        promised=found.expected,
        gap=found.gap,
        p_value=found.p_value,
    )


def track_record_out(found: TrackRecord, symbol: str | None) -> TrackRecordOut:
    """What the live calls are worth, with the levels that judge their drift."""
    coverage = found.coverage
    return TrackRecordOut(
        symbol=symbol,
        recorded=found.recorded,
        pending=found.pending,
        resolved=found.resolved,
        gaps=found.gaps,
        lost=found.lost,
        revised=found.revised,
        decided=found.decided,
        abstained=found.abstained,
        hits=None if found.hits is None else _live_hits_out(found.hits),
        coverage=None
        if coverage is None
        else LiveCoverageOut(
            calls=coverage.trials,
            covered=coverage.successes,
            rate=coverage.rate,
            low=coverage.interval.low,
            high=coverage.interval.high,
            promised=coverage.expected,
            gap=coverage.gap,
            p_value=coverage.p_value,
        ),
        drift=found.drift.value,
        undercovers=found.undercovers,
        min_calls=MIN_CALLS,
        watch_level=WATCH_LEVEL,
        drift_level=DRIFT_LEVEL,
        by_verdict=[
            VerdictHitsOut(verdict=verdict.value, hits=_live_hits_out(hits))
            for verdict, hits in found.by_verdict
        ],
        by_symbol=[
            SymbolHitsOut(symbol=name, hits=_live_hits_out(hits)) for name, hits in found.by_symbol
        ],
        windows=[
            TrackWindowOut(first=window.first, last=window.last, hits=_live_hits_out(window.result))
            for window in found.windows
        ],
        skill=None if found.skill is None else _live_skill_out(found.skill),
        reliability=[
            ReliabilityBandOut(
                low=band.low,
                high=band.high,
                calls=band.calls,
                mean_probability=band.mean_probability,
                frequency=band.frequency.point,
                frequency_low=band.frequency.low,
                frequency_high=band.frequency.high,
            )
            for band in found.reliability
        ],
        followed=None if found.followed is None else _followed_out(found.followed),
    )


def _live_skill_out(found: BrierSkill) -> LiveSkillOut:
    return LiveSkillOut(
        calls=found.calls,
        brier=found.brier,
        reference=found.reference,
        skill=finite(found.skill),
        mean_difference=found.test.mean,
        statistic=finite(found.test.statistic),
        p_value=finite(found.test.p_value),
    )


def _followed_out(found: FollowedCalls) -> FollowedCallsOut:
    return FollowedCallsOut(
        calls=found.calls,
        followed=found.followed.mean,
        followed_statistic=finite(found.followed.statistic),
        followed_p_value=finite(found.followed.p_value),
        held=found.held,
        excess=found.excess.mean,
        excess_statistic=finite(found.excess.statistic),
        excess_p_value=finite(found.excess.p_value),
        break_even=finite(found.break_even),
    )


def _verdict_out(found: StrategyRobustness) -> VerdictOut:
    verdict = found.verdict
    return VerdictOut(
        score=verdict.score,
        verdict=verdict.verdict.value,
        weaknesses=[f.value for f in verdict.weaknesses],
        strengths=[f.value for f in verdict.strengths],
        components={c.value: v for c, v in verdict.components.items()},
        policy=verdict.policy.name,  # type: ignore[arg-type]
        weights={c.value: w for c, w in verdict.policy.weights.items()},
        robust_from=verdict.policy.robust_from,
        fragile_from=verdict.policy.fragile_from,
    )


def _gated_out(finalist: Finalist) -> GatedOut:
    holdout = finalist.holdout
    return GatedOut(
        strategy=strategy_in(finalist.strategy),
        definition_hash=finalist.strategy.definition_hash,
        fitness=finite(finalist.fitness.value),
        standing=finalist.standing.value,
        verdict=_verdict_out(finalist.robustness),
        deflated=_deflated_out(finalist.robustness.deflated),
        near_miss=_near_miss_out(finalist.near_miss),
        permutation=_permutation_out(finalist.robustness.permutation),
        holdout=HoldoutOut(
            sharpe=finite(finalist.holdout_sharpe),
            total_return=holdout.total_return,
            max_drawdown=finite(holdout.metrics().max_drawdown),
            trades=len(holdout.trades),
        ),
    )


def _permutation_out(permutation: PermutationTest) -> PermutationOut:
    return PermutationOut(
        observed=permutation.observed,
        p_value=permutation.p_value,
        permutations=permutation.permutations,
        untraded=permutation.untraded,
        percentile=permutation.percentile,
        rivals=permutation.rivals,
        null=sorted(permutation.permuted),
    )


def _near_miss_out(miss: NearMiss | None) -> NearMissOut | None:
    if miss is None:
        return None
    return NearMissOut(
        obstacle=miss.obstacle.value,
        observed=miss.observed,
        required=miss.required,
        gap=miss.gap,
        gap_ratio=miss.gap_ratio,
    )


def _frontier_out(point: FrontierPoint, gated: set[str]) -> ParetoPointOut:
    key = point.strategy.definition_hash
    return ParetoPointOut(
        strategy=strategy_in(point.strategy),
        definition_hash=key,
        fitness=point.fitness,
        out_of_sample=point.out_of_sample,
        max_drawdown=point.max_drawdown,
        overfit_gap=point.overfit_gap,
        gated=key in gated,
    )


def _holdout_record_out(record: HoldoutRecord) -> HoldoutRecordOut:
    return HoldoutRecordOut(
        total_return=record.total_return,
        max_drawdown=record.max_drawdown,
        significance=_significance_out(record.significance, record.bars),
    )


def _held_out(held: HeldTogether | None) -> HeldTogetherOut | None:
    if held is None:
        return None
    return HeldTogetherOut(
        weights=list(held.weights),
        holdout=_holdout_record_out(held.holdout),
        effective_bets=held.effective_bets,
        diversification=finite(held.diversification),
    )


def _book_out(book: StrategyBook) -> BookOut:
    return BookOut(
        members=[
            BookMemberOut(
                definition_hash=member.strategy.definition_hash,
                fitness=finite(member.fitness.value),
                holdout=_holdout_record_out(record),
            )
            for member, record in zip(book.members, book.alone, strict=True)
        ],
        variants=[
            BookVariantOut(
                definition_hash=variant.finalist.strategy.definition_hash,
                of=variant.of.strategy.definition_hash,
                correlation=variant.correlation,
            )
            for variant in book.variants
        ],
        threshold=book.threshold,
        unmeasured=book.unmeasured,
        correlation=[list(row) for row in book.correlation],
        equal=_held_out(book.equal),
        hrp=_held_out(book.hrp),
    )


def _luck_out(luck: SearchLuck) -> LuckOut:
    return LuckOut(
        variance=luck.dispersion.variance,
        sampled=luck.dispersion.sampled,
        expected=luck.expected,
        alone=luck.alone,
        curve=[LuckPointOut(trials=n, expected=value) for n, value in luck.curve],
    )


HALL_OF_FAME_SHOWN: Final = 10
"""The best strategies of the search a Laboratory's answer lists."""


def laboratory_out(lab: Laboratory, preset: str) -> LaboratoryOut:
    """What the Laboratory tried, how each generation went and what passed its gate."""
    instrument = lab.instrument
    search = lab.config.search
    gated = {finalist.strategy.definition_hash for finalist in lab.gated}
    return LaboratoryOut(
        symbol=instrument.symbol,
        name=instrument.name,
        currency=str(instrument.currency),
        frequency=str(lab.frequency),
        start=_time(lab.start),
        end=_time(lab.end),
        holdout_start=_time(lab.holdout_start),
        preset=preset,  # type: ignore[arg-type]
        direction=search.direction.value,  # type: ignore[arg-type]
        seed=search.seed,
        tried=lab.tried,
        prior_tried=lab.prior_tried,
        deflated_by=lab.deflated_by,
        refused=lab.refused,
        sampled=lab.sampled,
        luck=_luck_out(lab.luck),
        generations=[
            GenerationOut(
                round=round_,
                index=generation.index,
                best=finite(generation.best),
                mean=finite(generation.mean),
                diversity=generation.diversity,
                evaluations=generation.evaluations,
                hypermutation=generation.hypermutation,
            )
            for round_, evolution in enumerate(lab.evolutions)
            for generation in evolution.history
        ],
        gated=[_gated_out(finalist) for finalist in lab.gated],
        hall_of_fame=[
            ScoredOut(
                strategy=strategy_in(scored.spec),
                definition_hash=scored.hash,
                fitness=scored.fitness,
            )
            for scored in lab.hall_of_fame[:HALL_OF_FAME_SHOWN]
        ],
        frontier=[_frontier_out(point, gated) for point in lab.frontier],
        book=_book_out(lab.book),
    )


def search_out(stored: StoredSearch) -> SearchOut:
    """A search as the registry keeps it (ADR-0076)."""
    search = stored.search
    return SearchOut(
        id=stored.id,
        recorded_at=stored.recorded_at,
        symbol=search.symbol,
        frequency=str(search.frequency),
        start=_time(search.start),
        end=_time(search.end),
        holdout_start=_time(search.holdout_start),
        preset=search.preset,
        seed=search.seed,
        direction=search.direction.value,
        tried=search.tried,
        prior_tried=search.prior_tried,
        refused=search.refused,
        gated=search.gated,
        finalists=list(search.finalists),
    )


def laboratory_searches_out(
    families: Sequence[SearchFamily], searches: Sequence[StoredSearch]
) -> LaboratorySearchesOut:
    """The markets searched, with the trials their next search is deflated by."""
    return LaboratorySearchesOut(
        families=[
            SearchFamilyOut(
                symbol=family.symbol,
                frequency=str(family.frequency),
                searches=family.searches,
                tried=family.tried,
                last=family.last,
            )
            for family in families
        ],
        searches=[search_out(stored) for stored in searches],
    )


def saved_strategy_out(stored: StoredStrategy) -> SavedStrategyOut:
    """A strategy a search kept, with what it was judged on (ADR-0087)."""
    kept = stored.kept
    return SavedStrategyOut(
        search_id=stored.search_id,
        recorded_at=stored.recorded_at,
        symbol=stored.symbol,
        frequency=str(stored.frequency),
        holdout_start=_time(stored.holdout_start),
        end=_time(stored.end),
        rank=stored.rank,
        strategy=strategy_in(kept.strategy),
        definition_hash=kept.definition_hash,
        standing="validated" if kept.standing is Standing.VALIDATED else "candidate",
        fitness=kept.fitness,
        score=kept.score,
        holdout_sharpe=kept.holdout_sharpe,
        holdout_return=kept.holdout_return,
        holdout_trades=kept.holdout_trades,
    )


def saved_strategies_out(found: Sequence[StoredStrategy]) -> SavedStrategiesOut:
    """The strategies the searches kept: newest search first, each from its best."""
    return SavedStrategiesOut(strategies=[saved_strategy_out(stored) for stored in found])


def dossier_out(
    search: StoredSearch,
    strategy: StoredStrategy,
    dossier: StrategyDossier,
    incubations: Sequence[StoredIncubation],
) -> DossierOut:
    """A saved strategy's dossier with its search and its incubations (ADR-0088)."""
    curve = dossier.curve
    market = curve.market
    return DossierOut(
        strategy=saved_strategy_out(strategy),
        search=search_out(search),
        currency=str(curve.instrument.currency),
        profile=None if market is None else market.profile.key,
        initial_capital=curve.config.initial_capital,
        reproduced=dossier.reproduced,
        evidence=dossier.evidence.value,
        confidence=FORWARD_CONFIDENCE,
        periods=[_dossier_period_out(period) for period in dossier.periods],
        equity=_points(curve.equity),
        incubations=[incubation_out(stored) for stored in incubations],
    )


def _dossier_period_out(period: DossierPeriod) -> DossierPeriodOut:
    needed = period.bars_needed
    return DossierPeriodOut(
        stretch=period.stretch.value,
        start=_time(period.start),
        end=_time(period.end),
        bars=period.bars,
        trades=period.trades,
        total_return=period.total_return,
        buy_and_hold=period.buy_and_hold,
        sharpe=None if period.sharpe is None else finite(period.sharpe),
        max_drawdown=period.max_drawdown,
        psr=period.psr,
        bars_needed=None if needed is None or not math.isfinite(needed) else math.ceil(needed),
    )


def _sessions(series: pd.Series) -> list[Point]:
    """A series on session dates (midnight UTC) as points labelled with their date."""
    return _points(series.set_axis(pd.DatetimeIndex(series.index).tz_localize(None)))


def _portfolio_record_out(record: SessionRecord) -> PortfolioRecordOut:
    return PortfolioRecordOut(
        total_return=record.total_return,
        max_drawdown=record.max_drawdown,
        significance=_significance_out(record.significance, record.sessions),
    )


def _portfolio_held_out(portfolio: ChampionPortfolio, held: HeldAcross) -> PortfolioHeldOut:
    return PortfolioHeldOut(
        weights=list(held.weights),
        in_sample=_portfolio_record_out(held.in_sample),
        forward=None if held.forward is None else _portfolio_record_out(held.forward),
        effective_bets=held.effective_bets,
        diversification=finite(held.diversification),
        curve=_sessions(portfolio.curve(held)),
    )


def _correlations(matrix: tuple[tuple[float | None, ...], ...]) -> list[list[float | None]]:
    return [[finite(value) for value in row] for row in matrix]


def champion_portfolio_out(
    strategies: Sequence[StoredStrategy], portfolio: ChampionPortfolio, *, champions: bool
) -> ChampionPortfolioOut:
    """Saved strategies of several markets held together (ADR-0089)."""
    return ChampionPortfolioOut(
        champions=champions,
        members=[
            PortfolioMemberOut(
                strategy=saved_strategy_out(strategy),
                currency=currency,
                reproduced=dossier.reproduced,
                search_end=_time(dossier.search_end),
                in_sample=_portfolio_record_out(record.in_sample),
                forward=None if record.forward is None else _portfolio_record_out(record.forward),
                values=_sessions(portfolio.values[position]),
            )
            for position, (strategy, dossier, record, currency) in enumerate(
                zip(
                    strategies,
                    portfolio.members,
                    portfolio.alone,
                    portfolio.currencies,
                    strict=True,
                )
            )
        ],
        sessions=portfolio.sessions,
        forward_sessions=portfolio.forward_sessions,
        formed=portfolio.formed.date(),
        periods_per_year=portfolio.periods_per_year,
        threshold=portfolio.threshold,
        correlation=_correlations(portfolio.correlation),
        forward_correlation=_correlations(portfolio.forward_correlation),
        average_correlation=finite(portfolio.average_correlation),
        same_source=[
            SameSourceOut(first=pair.first, second=pair.second, correlation=pair.correlation)
            for pair in portfolio.same_source
        ],
        equal=_portfolio_held_out(portfolio, portfolio.equal),
        hrp=None if portfolio.hrp is None else _portfolio_held_out(portfolio, portfolio.hrp),
        held="hrp" if portfolio.held is portfolio.hrp else "equal",
        evidence=portfolio.evidence.value,
        confidence=FORWARD_CONFIDENCE,
    )


def watch_out(watch: Watch) -> WatchOut:
    """A watched market with what it is searched with every night (ADR-0077)."""
    search = WatchIn.model_validate(
        {**watch.parameters, "symbol": watch.symbol, "frequency": watch.frequency}
    )
    return WatchOut(
        id=watch.id,
        symbol=watch.symbol,
        frequency=watch.frequency,
        preset=search.preset,
        direction=search.direction,
        profile=search.profile,
        taxable=search.taxable,
        commission_bps=search.commission_bps,
        minimum_commission=search.minimum_commission,
        slippage_bps=search.slippage_bps,
        initial_capital=search.initial_capital,
        created_at=watch.created_at,
        updated_at=watch.updated_at,
        next_night=watch.next_night,
        last_night=watch.last_night,
        last_job=watch.last_job,
        nights=watch.nights,
        skipped=watch.skipped,
    )


def laboratory_watches_out(watches: Sequence[Watch], nightly_at: time) -> LaboratoryWatchesOut:
    """The watched markets and the time of their nights."""
    return LaboratoryWatchesOut(
        nightly_at=nightly_at, watches=[watch_out(watch) for watch in watches]
    )


# ── Incubation (ADR-0074, ADR-0075) ─────────────────────────────────


@cache
def _library_names() -> Mapping[str, str]:
    """The name of each strategy of the library, by its definition's hash (the first one)."""
    names: dict[str, str] = {}
    for name, entry in STRATEGIES.items():
        names.setdefault(entry.spec.definition_hash, name)
    return names


def incubation_out(stored: StoredIncubation) -> IncubationOut:
    """A strategy as it was fixed, with its name when it is one of the library."""
    plan, policy = stored.plan, stored.plan.policy
    definition_hash = plan.strategy.definition_hash
    return IncubationOut(
        id=stored.id,
        symbol=plan.symbol,
        frequency=plan.frequency,
        strategy=strategy_in(plan.strategy),
        definition_hash=definition_hash,
        name=_library_names().get(definition_hash),
        profile=plan.profile,
        taxable=plan.taxable,
        commission_bps=plan.commission_bps,
        minimum_commission=plan.minimum_commission,
        slippage_bps=plan.slippage_bps,
        initial_capital=plan.initial_capital,
        policy=_incubation_policy_out(policy),
        fixed_at=stored.fixed_at,
    )


def _incubation_policy_out(policy: IncubationPolicy) -> IncubationPolicyOut:
    return IncubationPolicyOut(
        min_days=policy.min_days,
        min_trades=policy.min_trades,
        require_profitable=policy.require_profitable,
        min_psr=policy.min_psr,
        benchmark_sharpe=policy.benchmark_sharpe,
        decay_min_trades=policy.decay.min_trades,
        max_drawdown=policy.decay.max_drawdown,
        max_loss=policy.decay.max_loss,
    )


def incubation_list_out(found: Sequence[StoredIncubation]) -> IncubationListOut:
    """Every incubation of the owner, in the order the store gives them."""
    return IncubationListOut(incubations=[incubation_out(stored) for stored in found])


def incubation_job_parameters(stored: StoredIncubation) -> dict[str, Any]:
    """What a verdict job keeps as its parameters: the incubation as it was fixed."""
    return IncubationJobParameters(incubation=incubation_out(stored)).model_dump(mode="json")


def incubation_verdict_out(
    incubation: IncubationOut, verdict: IncubationVerdict, judged_at: datetime
) -> IncubationVerdictOut:
    """Each requirement of the gate, met or not, with what is still missing for it."""
    facts, evidence = verdict.facts, verdict.statistical
    return IncubationVerdictOut(
        incubation=incubation,
        judged_at=judged_at,
        last_bar=None if facts.last_bar is None else _time(facts.last_bar),
        incubated=verdict.incubated,
        checks=[
            IncubationCheckOut(check=check.value, met=met) for check, met in verdict.checks.items()
        ],
        missing=[check.value for check in verdict.missing],
        days_running=facts.days_running,
        trades=facts.trades,
        realized_pnl=facts.realized_pnl,
        currency=facts.currency,
        decayed_at=None if facts.decayed_at is None else _time(facts.decayed_at),
        days_remaining=verdict.days_remaining,
        trades_remaining=verdict.trades_remaining,
        statistical=_evidence_out(evidence),
        promise=_promise_out(verdict.comparison),
        relative=None if verdict.comparison is None else _relative_out(verdict.comparison.relative),
    )


def _promise_out(
    comparison: ForwardComparison | None,
    *,
    when: Callable[[pd.Timestamp], date | datetime] = _time,
) -> IncubationPromiseOut | None:
    if comparison is None or comparison.promise is None:
        return None
    if comparison.backtest_start is None or comparison.backtest_end is None:
        return None
    found = comparison.promise
    return IncubationPromiseOut(
        backtest_start=when(comparison.backtest_start),
        backtest_end=when(comparison.backtest_end),
        backtest_sharpe=found.earlier,
        forward_sharpe=found.later,
        low=found.low,
        high=found.high,
        z=found.z,
        p_below=found.p_below,
        below=found.below(),
        retention=finite(found.retention),
        confidence=found.confidence,
        backtest_observations=found.earlier_observations,
        forward_observations=found.later_observations,
    )


def _evidence_out(evidence: StatisticalEvidence) -> IncubationEvidenceOut:
    return IncubationEvidenceOut(
        passes=evidence.passes,
        psr=finite(evidence.psr),
        observations=evidence.observations,
        short=evidence.short,
        min_psr=evidence.min_psr,
        benchmark_sharpe=evidence.benchmark_sharpe,
        min_track_record=evidence.min_track_record,
        days_remaining=evidence.days_remaining,
        beyond_horizon=evidence.beyond_horizon,
        family=evidence.family,
        required_psr=evidence.required_psr,
    )


def incubation_job_out(job: Job) -> IncubationJobOut:
    """A verdict job with the incubation it judges and, once succeeded, its verdict."""
    return IncubationJobOut(
        kind="incubation",
        parameters=IncubationJobParameters.model_validate(job.parameters),
        result=None if job.result is None else IncubationVerdictOut.model_validate(job.result),
        **_job_fields(job),  # type: ignore[arg-type]
    )


# ── Portfolio incubation (ADR-0090) ─────────────────────────────────


def portfolio_incubation_out(stored: StoredPortfolioIncubation) -> PortfolioIncubationOut:
    """A portfolio as it was fixed, each member with its name when it is one of the library."""
    plan = stored.plan
    return PortfolioIncubationOut(
        id=stored.id,
        definition_hash=plan.definition_hash,
        members=[
            IncubatedMemberOut(
                symbol=member.symbol,
                frequency=member.frequency,
                strategy=strategy_in(member.strategy),
                definition_hash=member.strategy.definition_hash,
                name=_library_names().get(member.strategy.definition_hash),
                weight=member.weight,
                profile=member.profile,
                taxable=member.taxable,
                commission_bps=member.commission_bps,
                minimum_commission=member.minimum_commission,
                slippage_bps=member.slippage_bps,
            )
            for member in plan.members
        ],
        initial_capital=plan.initial_capital,
        policy=_incubation_policy_out(plan.policy),
        fixed_at=stored.fixed_at,
    )


def portfolio_incubation_list_out(
    found: Sequence[StoredPortfolioIncubation],
) -> PortfolioIncubationListOut:
    """Every portfolio of the owner, in the order the store gives them."""
    return PortfolioIncubationListOut(
        portfolios=[portfolio_incubation_out(stored) for stored in found]
    )


def portfolio_incubation_job_parameters(
    stored: StoredPortfolioIncubation, family: int
) -> dict[str, Any]:
    """What a verdict job keeps: the portfolio as it was fixed and the family it is among."""
    parameters = PortfolioIncubationJobParameters(
        portfolio=portfolio_incubation_out(stored), family=family
    )
    return parameters.model_dump(mode="json")


def _grown(facts: IncubationFacts) -> float | None:
    """The change of a value from its capital, from its daily log returns."""
    if not facts.daily_returns:
        return None
    return math.expm1(math.fsum(facts.daily_returns))


def _member_record_out(
    symbol: str, weight: float, facts: IncubationFacts
) -> IncubatedMemberRecordOut:
    return IncubatedMemberRecordOut(
        symbol=symbol,
        weight=weight,
        trades=facts.trades,
        realized_pnl=facts.realized_pnl,
        total_return=_grown(facts),
        observations=len(facts.daily_returns),
        currency=facts.currency,
        decayed_at=None if facts.decayed_at is None else _time(facts.decayed_at),
        last_bar=None if facts.last_bar is None else _time(facts.last_bar),
    )


def _session(stamp: pd.Timestamp) -> date:
    """A shared session, labelled at its midnight in UTC (or its last instant), as its date."""
    moment = pd.Timestamp(stamp)
    if moment.tzinfo is not None:
        moment = moment.tz_convert("UTC")
    return moment.date()


def portfolio_incubation_verdict_out(
    portfolio: PortfolioIncubationOut, found: PortfolioIncubationVerdict, judged_at: datetime
) -> PortfolioIncubationVerdictOut:
    """Each requirement of the gate on the portfolio, and what each member did alone."""
    verdict = found.verdict
    facts = verdict.facts
    return PortfolioIncubationVerdictOut(
        portfolio=portfolio,
        judged_at=judged_at,
        last_session=None if facts.last_bar is None else _session(facts.last_bar),
        incubated=verdict.incubated,
        checks=[
            IncubationCheckOut(check=check.value, met=met) for check, met in verdict.checks.items()
        ],
        missing=[check.value for check in verdict.missing],
        days_running=facts.days_running,
        sessions=found.sessions,
        periods_per_year=found.periods_per_year,
        total_return=_grown(facts),
        trades=facts.trades,
        realized_pnl=facts.realized_pnl,
        currency=facts.currency,
        decayed_at=None if facts.decayed_at is None else _session(facts.decayed_at),
        days_remaining=verdict.days_remaining,
        trades_remaining=verdict.trades_remaining,
        statistical=_evidence_out(verdict.statistical),
        promise=_promise_out(verdict.comparison, when=_session),
        relative=None if verdict.comparison is None else _relative_out(verdict.comparison.relative),
        value=[
            IncubatedValueOut(session=_session(session), value=float(value))
            for session, value in zip(found.value.index, found.value.to_numpy(), strict=True)
        ],
        members=[
            _member_record_out(member.symbol, member.weight, record)
            for member, record in zip(portfolio.members, found.members, strict=True)
        ],
    )


def portfolio_incubation_job_out(job: Job) -> PortfolioIncubationJobOut:
    """A verdict job with the portfolio it judges and, once succeeded, its verdict."""
    result = job.result
    return PortfolioIncubationJobOut(
        kind="portfolio_incubation",
        parameters=PortfolioIncubationJobParameters.model_validate(job.parameters),
        result=None if result is None else PortfolioIncubationVerdictOut.model_validate(result),
        **_job_fields(job),  # type: ignore[arg-type]
    )
