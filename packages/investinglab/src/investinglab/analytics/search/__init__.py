"""Strategies as data and their signals: CryptoWorld's strategy grammar (ADR-0050).

:mod:`~investinglab.analytics.search.grammar` says what a strategy is
(:class:`StrategySpec`), :mod:`~investinglab.analytics.search.compiler` turns one into the
signals of the backtest engine, :data:`CLASSICS` holds the classic strategies written in
it and :mod:`~investinglab.analytics.search.library` the published rules beyond them
(:data:`STRATEGIES`, ADR-0072). :mod:`~investinglab.analytics.search.generator` draws random
strategies and mirrors them,
:mod:`~investinglab.analytics.search.genetic` searches the grammar with a genetic algorithm
(ADR-0059), given a fitness, and :mod:`~investinglab.analytics.search.pareto` for the Pareto
frontier of several objectives (NSGA-II), :mod:`~investinglab.analytics.search.fitness` is the
score the Laboratory gives it (ADR-0060), and :mod:`~investinglab.analytics.search.book` keeps
the finalists whose returns are not the same source.
"""

from investinglab.analytics.search.book import (
    CORRELATION_THRESHOLD,
    MIN_OVERLAP,
    Book,
    Variant,
    correlations,
    decorrelated_book,
)
from investinglab.analytics.search.classics import CLASSICS
from investinglab.analytics.search.compiler import Sides, compile_sides
from investinglab.analytics.search.fitness import Fitness, complexity, fitness, trade_targets
from investinglab.analytics.search.generator import (
    SLOPE_BARS_RANGE,
    SearchDirection,
    catalogue_version,
    in_search_space,
    mirror,
    random_spec,
    seeds,
)
from investinglab.analytics.search.genetic import (
    Evolution,
    Generation,
    GeneticConfig,
    Scored,
    crossover,
    evolve,
    mutate,
)
from investinglab.analytics.search.grammar import (
    MAX_CONDITIONS,
    MIN_NEGATED_LOOKBACK,
    REGIME_ADX_WINDOW,
    Block,
    Combine,
    Compare,
    Condition,
    ConditionKind,
    Cross,
    Leg,
    Operator,
    PatternCondition,
    Regime,
    Slope,
    StrategyDirection,
    StrategySpec,
    Threshold,
)
from investinglab.analytics.search.library import (
    LIBRARY,
    STRATEGIES,
    Family,
    NamedStrategy,
    named_strategy,
)
from investinglab.analytics.search.neighbours import (
    JITTER,
    PATTERN_LOOKBACK_RANGE,
    REGIME_ADX_RANGE,
    RISK_RANGES,
    SIZING_FRACTION_RANGE,
    SIZING_RISK_PCT_RANGE,
    jittered,
    neighbour,
)
from investinglab.analytics.search.pareto import (
    ParetoConfig,
    ParetoGeneration,
    ParetoSearch,
    Ranked,
    crowding_distance,
    dominates,
    evolve_pareto,
    non_dominated_fronts,
    pareto_front,
)

__all__ = [
    "CLASSICS",
    "CORRELATION_THRESHOLD",
    "JITTER",
    "LIBRARY",
    "MAX_CONDITIONS",
    "MIN_NEGATED_LOOKBACK",
    "MIN_OVERLAP",
    "PATTERN_LOOKBACK_RANGE",
    "REGIME_ADX_RANGE",
    "REGIME_ADX_WINDOW",
    "RISK_RANGES",
    "SIZING_FRACTION_RANGE",
    "SIZING_RISK_PCT_RANGE",
    "SLOPE_BARS_RANGE",
    "STRATEGIES",
    "Block",
    "Book",
    "Combine",
    "Compare",
    "Condition",
    "ConditionKind",
    "Cross",
    "Evolution",
    "Family",
    "Fitness",
    "Generation",
    "GeneticConfig",
    "Leg",
    "NamedStrategy",
    "Operator",
    "ParetoConfig",
    "ParetoGeneration",
    "ParetoSearch",
    "PatternCondition",
    "Ranked",
    "Regime",
    "Scored",
    "SearchDirection",
    "Sides",
    "Slope",
    "StrategyDirection",
    "StrategySpec",
    "Threshold",
    "Variant",
    "catalogue_version",
    "compile_sides",
    "complexity",
    "correlations",
    "crossover",
    "crowding_distance",
    "decorrelated_book",
    "dominates",
    "evolve",
    "evolve_pareto",
    "fitness",
    "in_search_space",
    "jittered",
    "mirror",
    "mutate",
    "named_strategy",
    "neighbour",
    "non_dominated_fronts",
    "pareto_front",
    "random_spec",
    "seeds",
    "trade_targets",
]
