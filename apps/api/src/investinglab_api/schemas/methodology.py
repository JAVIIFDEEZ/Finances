"""How each figure of the API is computed, and which note explains each field (ADR-0057).

Every numeric field of a response is either a **figure** the platform computes, linked here to
its note of :data:`investinglab.reporting.methodology.METHODOLOGY`, or declared as something
else in :data:`NOT_FIGURES`: a value as its source gives it, an input echoed back, a number
that names something, the service's own state or a point of a series. A test walks every
response of the API and fails on a numeric field that is in neither, or in both, and on an
entry that names no field.

Entries are ``Schema.field`` or a bare ``Schema`` for all of its numeric fields.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final, Literal

from pydantic import Field

from investinglab.reporting.methodology import Area
from investinglab_api.schemas.common import ApiModel

__all__ = ["FIGURES", "NOT_FIGURES", "MethodNoteOut", "NotAFigure"]


class MethodNoteOut(ApiModel):
    """How one figure (or a family read together) is computed."""

    key: str = Field(description="Stable identifier, the anchor the figures link to.")
    area: Area
    area_title: str
    title: str
    definition: str = Field(description="What it is and how to read it.")
    method: str = Field(description="How it is computed.")
    limits: str = Field(description="What it does not say.")
    references: list[str]
    adrs: list[int] = Field(description="Architecture decisions behind it (ADR numbers).")
    figures: list[str] = Field(
        description="Fields of the API's responses it explains, as `Schema.field`."
    )


FIGURES: Final = MappingProxyType(
    {
        # ── Performance and risk of a series or a portfolio ──
        "StatsOut.n_observations": "returns",
        "StatsOut.mean_return": "returns",
        "StatsOut.periods_per_year": "annualisation",
        "StatsOut.std_return": "volatility",
        "StatsOut.total_return": "total_return",
        "StatsOut.annualized_return": "annualized_return",
        "StatsOut.annualized_volatility": "volatility",
        "StatsOut.max_drawdown": "drawdown",
        "StatsOut.skewness": "moments",
        "StatsOut.excess_kurtosis": "moments",
        "MetricsOut.periods": "returns",
        "MetricsOut.best_period": "returns",
        "MetricsOut.worst_period": "returns",
        "MetricsOut.positive_ratio": "returns",
        "MetricsOut.periods_per_year": "annualisation",
        "MetricsOut.total_return": "total_return",
        "MetricsOut.annualized_return": "annualized_return",
        "MetricsOut.annualized_volatility": "volatility",
        "MetricsOut.skewness": "moments",
        "MetricsOut.excess_kurtosis": "moments",
        "MetricsOut.max_drawdown": "drawdown",
        "MetricsOut.sharpe_ratio": "sharpe",
        "MetricsOut.sharpe_standard_error": "sharpe_standard_error",
        "MetricsOut.sortino_ratio": "sortino",
        "MetricsOut.calmar_ratio": "calmar",
        "MetricsOut.risk_free_rate": "risk_free",
        "MetricsOut.risk_free_coverage": "risk_free",
        "TailRiskOut": "value_at_risk",
        "DrawdownEpisodeOut": "drawdown",
        "PortfolioAnalyticsOut.effective_number_of_assets": "effective_assets",
        "PortfolioAnalyticsOut.total_turnover": "turnover",
        "RiskContributionOut": "risk_contributions",
        # ── Backtests ──
        "SignificanceOut.sharpe": "sharpe_interval",
        "SignificanceOut.low": "sharpe_interval",
        "SignificanceOut.high": "sharpe_interval",
        "SignificanceOut.confidence": "sharpe_interval",
        "SignificanceOut.bars": "sharpe_interval",
        "SignificanceOut.psr": "probabilistic_sharpe",
        "SignificanceOut.min_track_record": "min_track_record",
        "BacktestOut.final_equity": "equity",
        "BacktestOut.total_return": "equity",
        "BacktestOut.buy_and_hold": "buy_and_hold",
        "BacktestOut.exposure": "exposure",
        "BacktestOut.turnover": "turnover",
        "TradeOut.entry_fill": "execution",
        "TradeOut.exit_fill": "execution",
        "TradeOut.quantity": "execution",
        "TradeOut.notional": "execution",
        "TradeOut.bars": "execution",
        "TradeOut.pnl": "equity",
        "TradeOut.trade_return": "equity",
        "TradeOut.commission": "costs",
        "TradeOut.tax": "costs",
        "TradeOut.slippage": "costs",
        "TradeOut.carry": "costs",
        "TradeStatisticsOut": "trade_statistics",
        "CostsOut": "costs",
        "CostProfileOut": "costs",
        "MarketOut": "costs",
        # ── Robustness ──
        "VerdictOut": "robustness_score",
        "OverfittingOut": "pbo",
        "DeflatedOut": "deflated_sharpe",
        "WalkForwardOut": "walk_forward",
        "FoldOut": "walk_forward",
        "BootstrapOut": "trade_bootstrap",
        "PermutationOut": "permutation",
        "BiasOut": "lookahead",
        "DriftOut": "recursive_drift",
        # ── Simulation and planning ──
        "SimulationOut.periods_per_year": "annualisation",
        "SimulationOut.expected_terminal_value": "monte_carlo",
        "SimulationOut.median_terminal_value": "monte_carlo",
        "SimulationOut.probability_of_loss": "monte_carlo",
        "FanPointOut": "monte_carlo",
        "HistogramBinOut": "monte_carlo",
        "CalibrationOut.weights": "monte_carlo",
        "CalibrationOut.observations": "monte_carlo",
        "CalibrationOut.periods_per_year": "annualisation",
        "CalibrationOut.shrinkage": "covariance",
        "EstimateOut": "simulated_risk",
        "PlanOut.median_terminal_wealth": "planning",
        "PlanOut.probability_of_success": "planning",
        "PlanOut.expected_shortfall": "planning",
        "PlanOut.probability_of_ruin": "planning",
        "PlanOut.required_contribution": "planning",
        "PlanOut.success_probability": "planning",
        "PlanFanPointOut": "planning",
        # ── Optimisation ──
        "OptimizedOut.expected_return": "optimization",
        "OptimizedOut.volatility": "optimization",
        "OptimizedOut.sharpe_ratio": "optimization",
        "OptimizedOut.effective_number_of_assets": "effective_assets",
        "FrontierPointOut": "optimization",
        "AssetPointOut": "optimization",
        "WeightOut": "optimization",
        "OptimizationOut.observations": "optimization",
        "OptimizationOut.shrinkage": "covariance",
        # ── Market ──
        "FlowBarOut.delta": "order_flow",
        "FlowBarOut.cvd": "order_flow",
        "FlowBarOut.buy_ratio": "order_flow",
        "FlowBarOut.vwap": "order_flow",
        "FlowSummaryOut.delta": "order_flow",
        "FlowSummaryOut.buy_ratio": "order_flow",
        "RatePointOut.annualized": "funding",
        "RatePointOut.accumulated_long": "funding",
        "RatesSummaryOut": "funding",
        "RatesOut.periods_per_year": "funding",
        "BookBandOut.latest_imbalance": "book_depth",
        "BookBandOut.latest_liquidity": "book_depth",
        # ── Technical analysis ──
        "IndicatorOut": "indicators",
        "PatternOut": "patterns",
        "StructureLevelOut": "structure",
        "DivergenceOut": "structure",
        "FibonacciLevelOut": "structure",
        "SwingOut": "structure",
        "StructureOut.nearest_support": "structure",
        "StructureOut.nearest_resistance": "structure",
        "TrendOut": "trend",
        "FrameOut.score": "signal_panel",
        "FrameOut.bullish": "signal_panel",
        "FrameOut.bearish": "signal_panel",
        "FrameOut.neutral": "signal_panel",
        "FrameOut.trend_score": "signal_panel",
        "FrameOut.reversal_score": "signal_panel",
        "FrameOut.weight": "confluence",
        "FrameOut.bars": "confluence",
        "ConfluenceOut": "confluence",
        "PillarOut": "confluence",
        # ── Data ──
        "QualityOut": "data_quality",
        "IssueOut": "data_quality",
    }
)
"""Each figure of a response (``Schema.field`` or ``Schema``) and the key of its note."""

type NotAFigure = Literal["observed", "input", "identifier", "service", "series"]
"""Why a numeric field has no note: a value as its source gives it, an input echoed back (a
job's request, a strategy's definition), a number that names something, the service's own
state, or a point of a series (the series that holds it is the figure)."""

NOT_FIGURES: Final[MappingProxyType[str, NotAFigure]] = MappingProxyType(
    {
        "BarOut": "observed",
        "EconomicObservationOut": "observed",
        "FlowBarOut.volume": "observed",
        "FlowBarOut.quote_volume": "observed",
        "FlowBarOut.trades": "observed",
        "FlowBarOut.buy_volume": "observed",
        "FlowBarOut.sell_volume": "observed",
        "FlowSummaryOut.volume": "observed",
        "FlowSummaryOut.quote_volume": "observed",
        "FlowSummaryOut.trades": "observed",
        "RatePointOut.rate": "observed",
        "RatesOut.interval_hours": "observed",
        "PositioningColumnOut": "observed",
        "BookBandOut.band": "observed",
        "BookBandOut.latest_bid": "observed",
        "BookBandOut.latest_ask": "observed",
        "MarketShareOut": "observed",
        "MarketSnapshotOut": "observed",
        "RankedAssetOut": "observed",
        "StructureOut.last_close": "observed",
        "CardOut.last_close": "observed",
        "Point": "series",
        "BacktestOut.initial_capital": "input",
        "BacktestIn": "input",
        "RobustnessIn": "input",
        "SimulationIn": "input",
        "HoldingIn": "input",
        "BlockIn": "input",
        "PatternIn": "input",
        "RegimeIn": "input",
        "RiskIn": "input",
        "SlopeIn": "input",
        "ThresholdIn": "input",
        "BudgetOut": "input",
        "SimulationOut.n_paths": "input",
        "SimulationOut.horizon": "input",
        "SimulationOut.initial_value": "input",
        "PlanOut.months": "input",
        "PlanOut.goal": "input",
        "HoldingOut": "input",
        "ValidationOut": "input",
        "MethodNoteOut": "identifier",
        "Problem": "service",
        "JobOut": "service",
        "SimulationJobOut": "service",
        "BacktestJobOut": "service",
        "RobustnessJobOut": "service",
        "HealthOut": "service",
        "SourceStatusOut": "service",
        "RateLimitOut": "service",
        "SavedPortfolioOut": "service",
    }
)
"""Numeric fields of the responses that are not figures, and why."""
