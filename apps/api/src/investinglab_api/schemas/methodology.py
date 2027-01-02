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
from investinglab_api.schemas.robustness import ComponentCode, Preset

__all__ = [
    "FIGURES",
    "NOT_FIGURES",
    "ApprovalOut",
    "DecisionOut",
    "MethodNoteOut",
    "NotAFigure",
    "PolicyOut",
    "VerdictCalibrationOut",
    "WorldTruthOut",
]

type PolicyName = Literal["calibrated", "cryptoworld"]
type Truth = Literal["null", "losing", "edge"]


class DecisionOut(ApiModel):
    """An architecture decision (ADR) behind a figure."""

    number: int
    document: str = Field(description="Where it is written, from the repository's root.")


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
    decisions: list[DecisionOut] = Field(description="The architecture decisions behind it.")
    figures: list[str] = Field(
        description="Fields of the API's responses it explains, as `Schema.field`."
    )


class PolicyOut(ApiModel):
    """How the verdict weighs its controls, and from which score each verdict is given."""

    name: PolicyName
    weights: dict[ComponentCode, float] = Field(description="Weight of each control (sum 1).")
    robust_from: int = Field(description="The lowest score that is robust.")
    fragile_from: int = Field(description="The lowest score that is fragile; below, overfit.")
    permutation_alpha: float = Field(
        description="The permutation's p-value from which it adds nothing to the score."
    )
    pbo_not_robust: float = Field(description="A PBO above it keeps a strategy below robust.")
    pbo_overfit: float = Field(description="A PBO above it keeps a strategy below fragile.")


class ApprovalOut(ApiModel):
    """How often a policy called robust the tests of one kind of the calibration set."""

    policy: PolicyName
    preset: Preset
    procedure: Literal["each", "best"]
    bars: int = Field(description="Bars of the worlds.")
    truth: Truth = Field(
        description="`null`: null worlds; `losing`: strategies that lose in a world with "
        "memory; `edge`: a band of true Sharpe ratio."
    )
    edge_from: float | None = Field(description="Lowest true Sharpe ratio of the band.")
    edge_to: float | None = Field(description="Highest true Sharpe ratio, excluded; null: none.")
    tested: int
    approved: int
    rate: float | None = Field(description="Share called robust.")
    low: float | None = Field(description="Lower end of the rate's 95 % Wilson interval.")
    high: float | None = Field(description="Upper end of the rate's 95 % Wilson interval.")


class WorldTruthOut(ApiModel):
    """A strategy's true Sharpe ratio in a world with memory."""

    persistence: float = Field(description="Above zero, momentum; below, reversion.")
    strategy: str
    true_sharpe: float | None


class VerdictCalibrationOut(ApiModel):
    """How the verdict's policy was chosen, and what it and CryptoWorld's approve (ADR-0058)."""

    worlds: int = Field(description="SYNTHETIC worlds of the calibration set.")
    tests: int = Field(description="Robustness tests of the calibration set.")
    limit: float = Field(description="The most the verdict may approve without edge.")
    edge_worth_finding: float = Field(
        description="The true Sharpe ratio from which an edge is worth finding."
    )
    policies: list[PolicyOut] = Field(description="The calibrated policy, then CryptoWorld's.")
    approvals: list[ApprovalOut] = Field(
        description="Measured on the half of the worlds the policy was not chosen on."
    )
    truths: list[WorldTruthOut]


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
        "RelativeOut.bars": "backtest_relative",
        "RelativeOut.alpha": "backtest_alpha",
        "RelativeOut.alpha_t": "backtest_alpha",
        "RelativeOut.alpha_p": "backtest_alpha",
        "RelativeOut.lags": "backtest_alpha",
        "RelativeOut.beta": "backtest_relative",
        "RelativeOut.correlation": "backtest_relative",
        "RelativeOut.r_squared": "backtest_relative",
        "RelativeOut.active_return": "backtest_active",
        "RelativeOut.tracking_error": "backtest_active",
        "RelativeOut.information_ratio": "backtest_active",
        "RelativeOut.up_capture": "backtest_capture",
        "RelativeOut.down_capture": "backtest_capture",
        "YearOut": "backtest_years",
        # ── Copying a leader ──
        "CopyOut.leader_return": "copy_leader",
        "CopyOut.leader_trips": "copy_leader",
        "CopyOut.frictionless_return": "copy_gap",
        "CopyOut.copy_return": "copy_gap",
        "CopyOut.bars_cost": "copy_gap",
        "CopyOut.costs_cost": "copy_gap",
        "CopyOut.buy_and_hold": "buy_and_hold",
        "CopyOut.log_trades": "copy_coverage",
        "CopyOut.median_lag_seconds": "copy_coverage",
        "CopyOut.unmatched_sales": "copy_coverage",
        "CopyOut.outside": "copy_coverage",
        "CopyOut.uncopied": "copy_coverage",
        "CopyOut.off_range": "copy_coverage",
        "CopyDelayOut.total_return": "copy_gap",
        "CopyDelayOut.trades": "copy_gap",
        "CopyDelayOut.sharpe": "sharpe",
        "CopyDelayOut.max_drawdown": "drawdown",
        "CopyDelayOut.costs": "costs",
        # ── Strategy comparison ──
        "ComparedStrategyOut.total_return": "equity",
        "ComparedStrategyOut.max_drawdown": "drawdown",
        "ComparedStrategyOut.exposure": "exposure",
        "ComparedStrategyOut.trades": "trade_statistics",
        "StrategyComparisonOut.bars": "strategy_comparison",
        "StrategyComparisonOut.untested": "strategy_comparison",
        "StrategyComparisonOut.level": "holm_correction",
        "StrategyPairOut.correlation": "strategy_comparison",
        "StrategyPairOut.adjusted_p": "holm_correction",
        "SharpeDifferenceOut": "sharpe_difference",
        # ── Laboratory ──
        "GatedOut.fitness": "laboratory_fitness",
        "GenerationOut.best": "laboratory_fitness",
        "GenerationOut.mean": "laboratory_fitness",
        "ScoredOut.fitness": "laboratory_fitness",
        "LaboratoryOut.tried": "laboratory_trials",
        "LaboratoryOut.prior_tried": "laboratory_trials",
        "LaboratoryOut.deflated_by": "laboratory_trials",
        "SearchOut.tried": "laboratory_trials",
        "SearchOut.prior_tried": "laboratory_trials",
        "SearchOut.refused": "laboratory_trials",
        "SearchOut.gated": "laboratory_trials",
        "SearchFamilyOut.searches": "laboratory_trials",
        "SearchFamilyOut.tried": "laboratory_trials",
        "SavedStrategyOut.fitness": "laboratory_fitness",
        "SavedStrategyOut.score": "robustness_score",
        "SavedStrategyOut.holdout_sharpe": "laboratory_holdout",
        "SavedStrategyOut.holdout_return": "laboratory_holdout",
        "SavedStrategyOut.holdout_trades": "laboratory_holdout",
        "DossierPeriodOut.bars": "strategy_dossier",
        "DossierPeriodOut.trades": "strategy_dossier",
        "DossierPeriodOut.total_return": "strategy_dossier",
        "DossierPeriodOut.sharpe": "strategy_dossier",
        "DossierPeriodOut.buy_and_hold": "buy_and_hold",
        "DossierPeriodOut.max_drawdown": "drawdown",
        "DossierPeriodOut.psr": "probabilistic_sharpe",
        "DossierPeriodOut.bars_needed": "min_track_record",
        "DossierOut.confidence": "forward_evidence",
        "PortfolioRecordOut.total_return": "champion_portfolio",
        "PortfolioRecordOut.max_drawdown": "drawdown",
        "PortfolioHeldOut.weights": "champion_portfolio",
        "PortfolioHeldOut.effective_bets": "effective_assets",
        "PortfolioHeldOut.diversification": "diversification_ratio",
        "SameSourceOut.correlation": "champion_portfolio",
        "ChampionPortfolioOut.sessions": "champion_portfolio",
        "ChampionPortfolioOut.forward_sessions": "champion_portfolio",
        "ChampionPortfolioOut.periods_per_year": "champion_portfolio",
        "ChampionPortfolioOut.threshold": "champion_portfolio",
        "ChampionPortfolioOut.average_correlation": "champion_portfolio",
        "ChampionPortfolioOut.confidence": "forward_evidence",
        "LaboratoryOut.refused": "laboratory_trials",
        "LaboratoryOut.sampled": "laboratory_trials",
        "GenerationOut.diversity": "laboratory_trials",
        "GenerationOut.evaluations": "laboratory_trials",
        "HoldoutOut": "laboratory_holdout",
        "LuckOut": "laboratory_luck",
        "LuckPointOut": "laboratory_luck",
        "ParetoPointOut": "laboratory_frontier",
        "NearMissOut": "laboratory_near_miss",
        "BookMemberOut.fitness": "laboratory_fitness",
        "BookVariantOut.correlation": "laboratory_book",
        "BookOut.threshold": "laboratory_book",
        "BookOut.unmeasured": "laboratory_book",
        "HeldTogetherOut.weights": "laboratory_book_holdings",
        "HeldTogetherOut.effective_bets": "effective_assets",
        "HeldTogetherOut.diversification": "diversification_ratio",
        "HoldoutRecordOut": "laboratory_book_holdings",
        # ── Robustness ──
        "VerdictOut": "robustness_score",
        "PolicyOut": "robustness_score",
        "VerdictCalibrationOut.limit": "verdict_calibration",
        "VerdictCalibrationOut.edge_worth_finding": "verdict_calibration",
        "ApprovalOut.tested": "verdict_calibration",
        "ApprovalOut.approved": "verdict_calibration",
        "ApprovalOut.rate": "verdict_calibration",
        "ApprovalOut.low": "verdict_calibration",
        "ApprovalOut.high": "verdict_calibration",
        "WorldTruthOut.true_sharpe": "verdict_calibration",
        "OverfittingOut": "pbo",
        "DeflatedOut": "deflated_sharpe",
        "WalkForwardOut": "walk_forward",
        "FoldOut": "walk_forward",
        "BootstrapOut": "trade_bootstrap",
        "PermutationOut": "permutation",
        "PermutationOut.percentile": "permutation_null",
        "PermutationOut.null": "permutation_null",
        "BiasOut": "lookahead",
        "DriftOut": "recursive_drift",
        "NoiseRetestOut": "retest_noise",
        "StartingBarOut": "retest_starting_bar",
        "LaterStartOut.sharpe": "retest_starting_bar",
        "SkippedTradesOut": "retest_skipped_trades",
        "ParameterSensitivityOut": "retest_sensitivity",
        "TemporalStabilityOut": "retest_stability",
        "VolatilityRegimesOut": "volatility_regimes",
        "RegimeResultOut": "volatility_regimes",
        "ParameterSpaceOut.size": "parameter_space",
        "ParameterSpaceOut.refused": "parameter_space",
        "ParameterSpaceOut.untraded": "parameter_space",
        "ParameterSpaceOut.observed": "parameter_space",
        "ParameterSpaceOut.observed_gap": "parameter_space_gap",
        "ParameterSpaceOut.observed_percentile": "parameter_space_gap",
        "ParameterAxisOut.best": "parameter_space",
        "ParameterComboOut.sharpe": "parameter_space",
        "ParameterSpreadOut.median": "parameter_space",
        "ParameterSpreadOut.p25": "parameter_space",
        "ParameterSpreadOut.p5": "parameter_space",
        "ParameterSpreadOut.positive_share": "parameter_space",
        "ParameterSpreadOut.best": "parameter_space",
        "ParameterSpreadOut.gap": "parameter_space_gap",
        "ParameterSpreadOut.optimism": "parameter_space_gap",
        "BarrierLabelsOut.labelled": "triple_barrier",
        "BarrierLabelsOut.targets": "triple_barrier",
        "BarrierLabelsOut.stops": "triple_barrier",
        "BarrierLabelsOut.timeouts": "triple_barrier",
        "BarrierLabelsOut.warming": "triple_barrier",
        "BarrierLabelsOut.flat": "triple_barrier",
        "BarrierLabelsOut.unresolved": "triple_barrier",
        "BarrierLabelsOut.right": "triple_barrier",
        "BarrierLabelsOut.held": "triple_barrier",
        "MetaModelOut.events": "meta_model",
        "MetaModelOut.train": "meta_model",
        "MetaEvaluationOut": "meta_model",
        "ConvictionOut.signals": "meta_model",
        "ConvictionOut.hurdle": "triple_barrier",
        "ConvictionOut.floor": "conviction_sizing",
        "ConvictionOut.taken": "conviction_sizing",
        "ConvictionOut.sharpe_flat": "conviction_sizing",
        "ConvictionOut.sharpe_sized": "conviction_sizing",
        "ConvictionSizeOut.fraction": "conviction_sizing",
        "IncubationVerdictOut.days_running": "incubation_gate",
        "IncubationVerdictOut.trades": "incubation_gate",
        "IncubationVerdictOut.realized_pnl": "incubation_gate",
        "IncubationVerdictOut.days_remaining": "incubation_gate",
        "IncubationVerdictOut.trades_remaining": "incubation_gate",
        "IncubationEvidenceOut.psr": "incubation_evidence",
        "PortfolioIncubationVerdictOut.days_running": "portfolio_incubation",
        "PortfolioIncubationVerdictOut.sessions": "portfolio_incubation",
        "PortfolioIncubationVerdictOut.periods_per_year": "portfolio_incubation",
        "PortfolioIncubationVerdictOut.total_return": "portfolio_incubation",
        "PortfolioIncubationVerdictOut.trades": "portfolio_incubation",
        "PortfolioIncubationVerdictOut.realized_pnl": "portfolio_incubation",
        "PortfolioIncubationVerdictOut.days_remaining": "incubation_gate",
        "PortfolioIncubationVerdictOut.trades_remaining": "incubation_gate",
        "IncubatedValueOut.value": "portfolio_incubation",
        "IncubatedMemberRecordOut.trades": "portfolio_incubation",
        "IncubatedMemberRecordOut.realized_pnl": "portfolio_incubation",
        "IncubatedMemberRecordOut.total_return": "portfolio_incubation",
        "IncubatedMemberRecordOut.observations": "portfolio_incubation",
        "IncubationEvidenceOut.observations": "incubation_evidence",
        "IncubationEvidenceOut.min_track_record": "incubation_evidence",
        "IncubationEvidenceOut.days_remaining": "incubation_evidence",
        "IncubationEvidenceOut.family": "incubation_family",
        "IncubationPromiseOut": "incubation_promise",
        "PortfolioIncubationJobParameters.family": "incubation_family",
        "IncubationEvidenceOut.required_psr": "incubation_family",
        # ── Prediction ──
        "DirectionOut.bars": "direction_model",
        "DirectionOut.rows": "direction_model",
        "DirectionOut.probability": "direction_calibration",
        "DirectionOut.raw_probability": "direction_calibration",
        "DirectionWalkOut": "direction_model",
        "HitRateOut": "direction_hit_rate",
        "PersistenceOut": "direction_persistence",
        "ProbabilityCalibrationOut": "direction_calibration",
        "ConformalOut": "conformal_sets",
        "ConformalCoverageOut": "conformal_sets",
        "FeatureImportanceOut": "feature_importance",
        "DirectionDriverOut": "feature_importance",
        "PredictionCallOut.probability": "direction_calibration",
        "PredictionCallOut.promised": "direction_hit_rate",
        "PredictionOutcomeOut.change": "live_hit_rate",
        "LiveHitsOut": "live_hit_rate",
        "LiveSkillOut": "live_skill",
        "ReliabilityBandOut": "live_reliability",
        "FollowedCallsOut": "live_follow",
        "LiveCoverageOut": "live_coverage",
        "TrackRecordOut.recorded": "live_hit_rate",
        "TrackRecordOut.pending": "live_hit_rate",
        "TrackRecordOut.resolved": "live_hit_rate",
        "TrackRecordOut.gaps": "live_hit_rate",
        "TrackRecordOut.lost": "live_hit_rate",
        "TrackRecordOut.revised": "live_hit_rate",
        "TrackRecordOut.decided": "live_hit_rate",
        "TrackRecordOut.abstained": "live_hit_rate",
        "TrackRecordOut.min_calls": "live_hit_rate",
        "TrackRecordOut.watch_level": "live_hit_rate",
        "TrackRecordOut.drift_level": "live_hit_rate",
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
        "TapeBarOut.delta": "order_flow",
        "TapeBarOut.vwap": "session_vwap",
        "TapeBarOut.sigma": "session_vwap",
        "SessionVwapOut.vwap": "session_vwap",
        "SessionVwapOut.sigma": "session_vwap",
        "SessionVwapOut.distance": "session_vwap",
        "LargeTradesOut.min_notional": "large_trades",
        "LargeTradesOut.count": "large_trades",
        "LargeTradesOut.notional": "large_trades",
        "LargeTradesOut.share": "large_trades",
        "LargeTradesOut.buy_notional": "large_trades",
        "LargeTradesOut.sell_notional": "large_trades",
        "LargeTradesOut.imbalance": "large_trades",
        "TapePrintOut": "large_trades",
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
        "RatiosOut.gross_margin": "margins",
        "RatiosOut.operating_margin": "margins",
        "RatiosOut.net_margin": "margins",
        "RatiosOut.roe": "returns_on_capital",
        "RatiosOut.roa": "returns_on_capital",
        "RatiosOut.asset_turnover": "returns_on_capital",
        "RatiosOut.equity_multiplier": "returns_on_capital",
        "RatiosOut.debt_to_equity": "leverage",
        "RatiosOut.net_debt_to_ebitda": "leverage",
        "RatiosOut.interest_coverage": "leverage",
        "RatiosOut.current_ratio": "cash_and_liquidity",
        "RatiosOut.effective_tax_rate": "cash_and_liquidity",
        "RatiosOut.free_cash_flow_margin": "cash_and_liquidity",
        "RatiosOut.cash_conversion": "cash_and_liquidity",
        "RatiosOut.payout": "cash_and_liquidity",
        "RatiosOut.earnings_per_share": "earnings_per_share",
        "RatiosOut.revenue_growth": "fundamental_growth",
        "RatiosOut.net_income_growth": "fundamental_growth",
        "RatiosOut.eps_growth": "fundamental_growth",
        "MultiplesOut.market_cap": "market_cap_and_ev",
        "MultiplesOut.enterprise_value": "market_cap_and_ev",
        "MultiplesOut.price_to_earnings": "valuation_multiples",
        "MultiplesOut.price_to_book": "valuation_multiples",
        "MultiplesOut.price_to_sales": "valuation_multiples",
        "MultiplesOut.ev_to_ebitda": "valuation_multiples",
        "MultiplesOut.ev_to_sales": "valuation_multiples",
        "MultiplesOut.earnings_yield": "valuation_yields",
        "MultiplesOut.free_cash_flow_yield": "valuation_yields",
        "MultiplesOut.dividend_yield": "valuation_yields",
        "MultiplesOut.shareholder_yield": "valuation_yields",
        "PercentilesOut": "valuation_percentile",
        "SplitOut.ratio": "share_splits",
        "ValuationPointOut.fx_rate": "valuation_currency",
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
        "ValuationPointOut.close": "observed",
        "ValuationOut.years": "input",
        "ValuationOut.shares_per_unit": "input",
        "WatchOut.commission_bps": "input",
        "WatchOut.minimum_commission": "input",
        "WatchOut.slippage_bps": "input",
        "WatchOut.initial_capital": "input",
        "WatchOut.nights": "service",
        "WatchOut.skipped": "service",
        "EconomicObservationOut": "observed",
        "FlowBarOut.volume": "observed",
        "FlowBarOut.quote_volume": "observed",
        "FlowBarOut.trades": "observed",
        "FlowBarOut.buy_volume": "observed",
        "FlowBarOut.sell_volume": "observed",
        "FlowSummaryOut.volume": "observed",
        "TapeBarOut.open": "observed",
        "TapeBarOut.high": "observed",
        "TapeBarOut.low": "observed",
        "TapeBarOut.close": "observed",
        "TapeBarOut.volume": "observed",
        "TapeBarOut.trades": "observed",
        "SessionVwapOut.volume": "observed",
        "SessionVwapOut.last_price": "observed",
        "LargeTradesOut.percentile": "input",
        "TapeOut.trades": "observed",
        "TapeOut.volume": "observed",
        "TapeOut.notional": "observed",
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
        "CopyIn": "input",
        "LeaderTradeIn": "input",
        "CopyDelayOut.delay": "input",
        "CompareStrategiesIn": "input",
        "SavedStrategyOut.rank": "identifier",
        "DossierOut.initial_capital": "input",
        "SameSourceOut.first": "identifier",
        "SameSourceOut.second": "identifier",
        "StrategyPairOut.first": "identifier",
        "StrategyPairOut.second": "identifier",
        "StrategyPairOut.better": "identifier",
        "StrategyComparisonOut.leader": "identifier",
        "StrategyComparisonOut.most_diversifying": "identifier",
        "RobustnessIn": "input",
        "RetestsIn": "input",
        "LaterStartOut.offset": "input",
        "ParameterSpaceIn": "input",
        "ParameterAxisOut.low": "input",
        "ParameterAxisOut.high": "input",
        "ParameterAxisOut.value": "input",
        "ParameterAxisOut.values": "input",
        "ParameterComboOut.values": "input",
        "ConvictionIn": "input",
        "IncubationIn": "input",
        "IncubationPolicyIn": "input",
        "IncubationOut": "input",
        "IncubationPolicyOut": "input",
        "IncubationEvidenceOut.min_psr": "input",
        "IncubationEvidenceOut.benchmark_sharpe": "input",
        "PortfolioIncubationIn": "input",
        "IncubatedMemberIn": "input",
        "PortfolioIncubationOut": "input",
        "IncubatedMemberOut": "input",
        "IncubatedMemberRecordOut.weight": "input",
        "BarrierLabelsOut.profit_mult": "input",
        "BarrierLabelsOut.stop_mult": "input",
        "BarrierLabelsOut.horizon": "input",
        "BarrierLabelsOut.vol_window": "input",
        "DirectionIn": "input",
        "DirectionOut.horizon": "input",
        "PredictionCallOut.horizon": "input",
        "PredictionCallOut.alpha": "input",
        "PredictionCallOut.close": "observed",
        "PredictionOutcomeOut.start": "observed",
        "PredictionOutcomeOut.end": "observed",
        "PredictionHistoryOut.total": "service",
        "SimulationIn": "input",
        "HoldingIn": "input",
        "BlockIn": "input",
        "LaboratoryIn": "input",
        "LaboratoryOut.seed": "input",
        "SearchOut.seed": "input",
        "GenerationOut.round": "identifier",
        "GenerationOut.index": "identifier",
        "ParameterOut": "input",
        "GrammarPatternOut.warmup": "input",
        "GrammarOut": "input",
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
        "DecisionOut": "identifier",
        "VerdictCalibrationOut.worlds": "input",
        "VerdictCalibrationOut.tests": "input",
        "ApprovalOut.bars": "input",
        "ApprovalOut.edge_from": "input",
        "ApprovalOut.edge_to": "input",
        "WorldTruthOut.persistence": "input",
        "Problem": "service",
        "JobOut": "service",
        "SimulationJobOut": "service",
        "BacktestJobOut": "service",
        "RobustnessJobOut": "service",
        "RetestsJobOut": "service",
        "ParameterSpaceJobOut": "service",
        "ConvictionJobOut": "service",
        "DirectionJobOut": "service",
        "LaboratoryJobOut": "service",
        "IncubationJobOut": "service",
        "PortfolioIncubationJobOut": "service",
        "HealthOut": "service",
        "SourceStatusOut": "service",
        "RateLimitOut": "service",
        "SavedPortfolioOut": "service",
    }
)
"""Numeric fields of the responses that are not figures, and why."""
