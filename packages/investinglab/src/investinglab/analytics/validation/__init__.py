"""Whether a backtest's figures can be believed: uncertainty, significance and leakage (ADR-0052).

:mod:`~investinglab.analytics.validation.significance` gives a Sharpe ratio and a hit rate
their uncertainty (intervals, the probabilistic Sharpe ratio, the minimum track record) and
tests them (against a baseline, paired, many at once);
:mod:`~investinglab.analytics.validation.purging` splits a series for out-of-sample tests
without the leak of overlapping labels;
:mod:`~investinglab.analytics.validation.robustness` says whether a selected strategy
survives the search that found it (the deflated Sharpe ratio, the probability of backtest
overfitting, combinatorial paths, a bootstrap of its trades).
"""

from investinglab.analytics.validation.purging import (
    DEFAULT_EMBARGO,
    LeakageReport,
    Split,
    gap,
    leakage_report,
    purged_splits,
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

__all__ = [
    "DEFAULT_EMBARGO",
    "EULER_MASCHERONI",
    "MIN_OBSERVATIONS",
    "DeflatedSharpe",
    "EdgeTest",
    "EffectiveTrials",
    "Interval",
    "LeakageReport",
    "McNemarTest",
    "MultipleTests",
    "Overfitting",
    "PathDistribution",
    "SharpeMoments",
    "Split",
    "TradeBootstrap",
    "benjamini_hochberg",
    "bootstrap_trades",
    "combinatorial_paths",
    "deflated_sharpe_ratio",
    "edge_test",
    "effective_trials",
    "expected_max_sharpe",
    "expected_max_sharpe_curve",
    "gap",
    "leakage_report",
    "mcnemar",
    "min_track_record_length",
    "probabilistic_sharpe_ratio",
    "probability_of_backtest_overfitting",
    "purged_splits",
    "sharpe_confidence_interval",
    "sharpe_moments",
    "sharpe_standard_error",
    "wilson_interval",
]
