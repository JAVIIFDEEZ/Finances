"""Whether a backtest's figures can be believed: uncertainty, significance and leakage (ADR-0052).

:mod:`~investinglab.analytics.validation.significance` gives a Sharpe ratio and a hit rate
their uncertainty (intervals, the probabilistic Sharpe ratio, the minimum track record) and
tests them (against a baseline, paired, many at once);
:mod:`~investinglab.analytics.validation.purging` splits a series for out-of-sample tests
without the leak of overlapping labels;
:mod:`~investinglab.analytics.validation.robustness` says whether a selected strategy
survives the search that found it (the deflated Sharpe ratio, the probability of backtest
overfitting, combinatorial paths, a bootstrap of its trades);
:mod:`~investinglab.analytics.validation.bias` checks that its signals did not read the future
and its indicators do not depend on where the history starts;
:mod:`~investinglab.analytics.validation.null_worlds` builds worlds without edge, to measure how
often a procedure approves there (ADR-0056), and worlds with an edge of known sign, to measure
how often it approves what does have one (ADR-0058);
:mod:`~investinglab.analytics.validation.verdict` weighs it all into a score and a verdict
(ADR-0054);
:mod:`~investinglab.analytics.validation.retests` retests a result: its trades missed at
random, its profit in equal periods, its volatility regimes and the noise of its prices
(ADR-0063);
:mod:`~investinglab.analytics.validation.parameter_space` sets the best point of a parameter
space against its median (SPP, ADR-0064).
"""

from investinglab.analytics.validation.bias import (
    DEFAULT_DRIFT_THRESHOLD,
    Lookahead,
    RecursiveDrift,
    detect_lookahead,
    recursive_drift,
)
from investinglab.analytics.validation.null_worlds import (
    DEFAULT_BLOCK,
    DEFAULT_MEAN_BLOCK,
    DEFAULT_MEMORY,
    NullWorld,
    edge_returns,
    null_returns,
)
from investinglab.analytics.validation.parameter_space import (
    GRID_POINTS,
    MAX_COMBOS,
    GridAxis,
    ParameterGrid,
    ParameterSpread,
    Subsample,
    parameter_grid,
    parameter_spread,
)
from investinglab.analytics.validation.purging import (
    DEFAULT_EMBARGO,
    LeakageReport,
    Split,
    gap,
    leakage_report,
    purged_splits,
)
from investinglab.analytics.validation.retests import (
    BUCKETS,
    CALM_QUANTILE,
    HYSTERESIS,
    MIN_SKIPPED_TRADES,
    NOISE_FRACTION,
    SKIP_RUNS,
    SKIP_SHARE,
    TURBULENT_QUANTILE,
    VOLATILITY_WINDOW,
    Regime,
    RegimePerformance,
    SkippedTrades,
    TemporalStability,
    VolatilityRegimes,
    noise_amplitude,
    noisy_bars,
    regime_performance,
    skipped_trades,
    temporal_stability,
    volatility_regimes,
)
from investinglab.analytics.validation.robustness import (
    EULER_MASCHERONI,
    DeflatedSharpe,
    EffectiveTrials,
    Overfitting,
    PathDistribution,
    TradeBootstrap,
    bootstrap_trades,
    combinatorial_paths,
    deflated_sharpe_ratio,
    effective_trials,
    expected_max_sharpe,
    expected_max_sharpe_curve,
    probability_of_backtest_overfitting,
)
from investinglab.analytics.validation.significance import (
    MIN_OBSERVATIONS,
    EdgeTest,
    Interval,
    McNemarTest,
    MultipleTests,
    SharpeMoments,
    benjamini_hochberg,
    edge_test,
    mcnemar,
    min_track_record_length,
    probabilistic_sharpe_ratio,
    sharpe_confidence_interval,
    sharpe_moments,
    sharpe_standard_error,
    wilson_interval,
)
from investinglab.analytics.validation.verdict import (
    CALIBRATED,
    CRYPTOWORLD,
    DEFAULT_POLICY,
    FRAGILE_FROM,
    PERMUTATION_ALPHA,
    ROBUST_FROM,
    WEIGHTS,
    Component,
    Diagnostics,
    Finding,
    RobustnessVerdict,
    Verdict,
    VerdictPolicy,
    WalkForwardEfficiency,
    robustness_verdict,
)

__all__ = [
    "BUCKETS",
    "CALIBRATED",
    "CALM_QUANTILE",
    "CRYPTOWORLD",
    "DEFAULT_BLOCK",
    "DEFAULT_DRIFT_THRESHOLD",
    "DEFAULT_EMBARGO",
    "DEFAULT_MEAN_BLOCK",
    "DEFAULT_MEMORY",
    "DEFAULT_POLICY",
    "EULER_MASCHERONI",
    "FRAGILE_FROM",
    "GRID_POINTS",
    "HYSTERESIS",
    "MAX_COMBOS",
    "MIN_OBSERVATIONS",
    "MIN_SKIPPED_TRADES",
    "NOISE_FRACTION",
    "PERMUTATION_ALPHA",
    "ROBUST_FROM",
    "SKIP_RUNS",
    "SKIP_SHARE",
    "TURBULENT_QUANTILE",
    "VOLATILITY_WINDOW",
    "WEIGHTS",
    "Component",
    "DeflatedSharpe",
    "Diagnostics",
    "EdgeTest",
    "EffectiveTrials",
    "Finding",
    "GridAxis",
    "Interval",
    "LeakageReport",
    "Lookahead",
    "McNemarTest",
    "MultipleTests",
    "NullWorld",
    "Overfitting",
    "ParameterGrid",
    "ParameterSpread",
    "PathDistribution",
    "RecursiveDrift",
    "Regime",
    "RegimePerformance",
    "RobustnessVerdict",
    "SharpeMoments",
    "SkippedTrades",
    "Split",
    "Subsample",
    "TemporalStability",
    "TradeBootstrap",
    "Verdict",
    "VerdictPolicy",
    "VolatilityRegimes",
    "WalkForwardEfficiency",
    "benjamini_hochberg",
    "bootstrap_trades",
    "combinatorial_paths",
    "deflated_sharpe_ratio",
    "detect_lookahead",
    "edge_returns",
    "edge_test",
    "effective_trials",
    "expected_max_sharpe",
    "expected_max_sharpe_curve",
    "gap",
    "leakage_report",
    "mcnemar",
    "min_track_record_length",
    "noise_amplitude",
    "noisy_bars",
    "null_returns",
    "parameter_grid",
    "parameter_spread",
    "probabilistic_sharpe_ratio",
    "probability_of_backtest_overfitting",
    "purged_splits",
    "recursive_drift",
    "regime_performance",
    "robustness_verdict",
    "sharpe_confidence_interval",
    "sharpe_moments",
    "sharpe_standard_error",
    "skipped_trades",
    "temporal_stability",
    "volatility_regimes",
    "wilson_interval",
]
