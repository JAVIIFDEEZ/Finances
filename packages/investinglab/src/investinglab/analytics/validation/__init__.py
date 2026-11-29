"""Whether a backtest's figures can be believed: uncertainty, significance and leakage (ADR-0052).

:mod:`~investinglab.analytics.validation.significance` gives a Sharpe ratio and a hit rate
their uncertainty (intervals, the probabilistic Sharpe ratio, the minimum track record) and
tests them (against a baseline, paired, many at once);
:mod:`~investinglab.analytics.validation.purging` splits a series for out-of-sample tests
without the leak of overlapping labels. The robustness of a selection (deflated Sharpe,
the probability of backtest overfitting, combinatorial paths) joins them next.
"""

from investinglab.analytics.validation.purging import (
    DEFAULT_EMBARGO,
    LeakageReport,
    Split,
    gap,
    leakage_report,
    purged_splits,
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
    "MIN_OBSERVATIONS",
    "EdgeTest",
    "Interval",
    "LeakageReport",
    "McNemarTest",
    "MultipleTests",
    "SharpeMoments",
    "Split",
    "benjamini_hochberg",
    "edge_test",
    "gap",
    "leakage_report",
    "mcnemar",
    "min_track_record_length",
    "probabilistic_sharpe_ratio",
    "purged_splits",
    "sharpe_confidence_interval",
    "sharpe_moments",
    "sharpe_standard_error",
    "wilson_interval",
]
