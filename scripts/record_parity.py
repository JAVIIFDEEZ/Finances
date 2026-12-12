"""Record CryptoWorld's indicators and patterns as parity fixtures (``just record-parity``).

The parity tests check that InvestingLab's indicators (``analytics/technical``) and price
patterns (``analytics/patterns``) give what CryptoWorld gives, so that a strategy keeps its
meaning when it moves platform. This script runs CryptoWorld's own code, never a copy of
it, on real recorded candles, with two parameter sets each (the lower end of the search
range and the middle):

* every indicator of ``strategy_spec``'s registry, on the daily Binance cassette
  ``binance/btc_usdt_1d_2025``;
* every pattern of ``price_patterns.PATTERNS``, on those daily candles and on the hourly
  ``binance/btc_usdt_1h_2026_10`` (the session patterns need intraday bars);
* the candles that only its screen had (``detect_candle_patterns``), on both. The screen
  only looks at the last five bars, so it is run on a window of five ending at each bar;
* its price structure (``price_structure``: support and resistance levels and RSI
  divergences) and the Fibonacci levels of its confluence card, on both. They describe the
  series as of its last bar, so they are run on many cuts of it;
* its signals dashboard (``calculate_signals_dashboard``: eleven rules and their net) and
  the trend of its confluence card (``classify_trend``), on cuts of both as well;
* its backtest engine (``backtest_execution.simulate``) on the daily candles, in scenarios
  that together use every rule it has: costs, barriers, exit by time, shorts, funding and
  every sizing. The inputs it is given (signals, ATR, funding, conviction) are recorded too,
  so that the test feeds InvestingLab's engine exactly the same;
* its strategy grammar (``strategy_spec``): the classic strategies (``seed_specs``) and
  random ones from its own generator (``random_spec``, long, short and both ways), with
  their definition hashes and the signals its compiler (``compile_sides``) gives on both
  cassettes;
* its significance tests (``significance``: the Sharpe ratio's interval, the probabilistic
  Sharpe ratio and the minimum track record on real and SYNTHETIC returns; Wilson, the edge
  test, Benjamini-Hochberg and McNemar) and its purged walk-forward (``purged_cv``);
* its robustness of a selection (``backtest_robustness``: the expected maximum Sharpe, the
  effective number of trials, the deflated Sharpe ratio, PBO, combinatorial paths and the
  bootstrap of trades) on real block returns and SYNTHETIC families of trials;
* its bias detectors (``backtest_bias``: look-ahead and recursive instability) on SYNTHETIC
  closes, with causal and leaky signals and window and recursive indicators, and its verdict
  (``backtest_report``) on a SYNTHETIC grid of diagnostics;
* the neighbours its robustness suite draws around a strategy (``jitter_params``), three of
  each of the strategies above;
* its generator (``random_spec``, ``mirror_spec``, ``catalog_version``) and its genetic
  search (``strategy_generator``: chains of mutations and crossovers of the strategies above,
  and whole searches with a SYNTHETIC fitness read off each strategy's hash);
* the fitness its search ranks by (``strategy_evaluation.evaluate_fitness``) of each of the
  strategies above on the daily candles, with every term of it, and its trade targets
  (``generation_power.fitness_trade_targets``);
* its multi-objective search (``strategy_nsga``: the Pareto fronts and crowding distances of
  SYNTHETIC sets of objectives, and whole searches with SYNTHETIC objectives read off each
  strategy's hash and off its structure);
* its decorrelated book of finalists (``decorrelate_finalists``) on SYNTHETIC families of
  returns: sources, noisy clones of them (some inverted), a flat one, a short one and one
  that starts later, with three thresholds;
* its retest cascade (``retest_cascade``: noise, starting bar, skipped trades, parameter
  sensitivity, temporal stability and volatility regimes) on the daily candles, run by run,
  for some of the strategies above, and its parts on SYNTHETIC trades, returns and closes;
* its System Parameter Permutation (``system_parameter_permutation``: the grid of each
  classic strategy's parameter space and the median of its Sharpe ratios) on the daily
  candles, combination by combination;
* its triple barrier and meta-labelling (``labeling``: the realized volatility, the labels of
  every bar and of a random draw of them as entries, their uniqueness and meta-labels) on
  both cassettes, and its bet size on a grid of probabilities;
* its meta-model (``meta_model`` and the features of ``meta_sizing``) on both cassettes:
  the features, and a model trained on every bar and on every other bar as entries, with
  two barriers, with its forest's probabilities on the trades it did not see;
* its conformal prediction sets (``conformal``: the nonconformity scores, the threshold, the
  sets, their coverage and the adaptive level) on SYNTHETIC probabilities and outcomes: a
  model with some skill, one with quantized probabilities (exact ties), a skilled one, one
  whose skill turns after the calibration, and calibrations too short or too small for the
  level asked;
* its importance of groups of features (``feature_importance``: the correlations, the
  groups, the accuracy lost when each is shuffled in each stretch and their aggregate) on
  SYNTHETIC features and a fixed linear rule as the model, so that no library's model
  decides it;
* its incubation gate (``incubation``: the daily returns of an equity curve, the statistical
  evidence of a daily equity and the verdict on a grid of facts and policies) on SYNTHETIC
  curves and returns, and the decay rule of its paper accounts (``paper_trading``) on a grid
  of figures.

It needs CryptoWorld's pinned versions, in a throwaway environment that never touches the
project's (they are not dependencies of InvestingLab)::

    uv run just record-parity ../CryptoWorld

(the recipe runs this script with ``uv run --no-project --python 3.12`` and the pinned
packages it needs: ``ta``, ``pandas``, ``numpy``, ``scipy``, ``optuna`` and
``scikit-learn``).

The outputs, ``tests/fixtures/parity/cryptoworld_indicators.json``,
``cryptoworld_patterns.json``, ``cryptoworld_structure.json``, ``cryptoworld_signals.json``,
``cryptoworld_backtest.json``, ``cryptoworld_strategies.json``,
``cryptoworld_validation.json``, ``cryptoworld_robustness.json``,
``cryptoworld_verdict.json``, ``cryptoworld_neighbours.json``,
``cryptoworld_generator.json``, ``cryptoworld_fitness.json``, ``cryptoworld_pareto.json``,
``cryptoworld_book.json``, ``cryptoworld_retests.json``, ``cryptoworld_spp.json``,
``cryptoworld_labeling.json``, ``cryptoworld_meta.json``, ``cryptoworld_conformal.json``,
``cryptoworld_importance.json``, ``cryptoworld_direction.json``,
``cryptoworld_predictions.json`` and ``cryptoworld_incubation.json``, are committed and never
edited by hand.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import math
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "packages/investinglab/tests/fixtures"
CANDLES = "binance/btc_usdt_1d_2025"
HOURLY = "binance/btc_usdt_1h_2026_10"
OUTPUT = FIXTURES / "parity" / "cryptoworld_indicators.json"
PATTERNS_OUTPUT = FIXTURES / "parity" / "cryptoworld_patterns.json"
STRUCTURE_OUTPUT = FIXTURES / "parity" / "cryptoworld_structure.json"
LEVEL_CUTS = 20
"""Bars between two cuts of a series for the levels (support, resistance, Fibonacci)."""
DIVERGENCE_CUTS = 3
"""Bars between two cuts for the divergences (they only look at the last pivots)."""
FIRST_CUT = 60
SIGNALS_OUTPUT = FIXTURES / "parity" / "cryptoworld_signals.json"
PANEL_CUTS = 6
"""Bars between two cuts of a series for the signals dashboard and the trend."""
FIRST_PANEL_CUT = 50
"""The dashboard's longest window: from here every one of its rules has a value."""
FIRST_TREND_CUT = 20
SCREEN = (
    "Inverted Hammer",
    "Morning Star",
    "Evening Star",
    "Three White Soldiers",
    "Three Black Crows",
)
"""The screen's candles that the strategy grammar does not have."""
SCREEN_WINDOW = 5
BACKTEST_OUTPUT = FIXTURES / "parity" / "cryptoworld_backtest.json"
BACKTEST_SEED = 20261124
"""Seed of the random signals of the backtest scenarios (recorded with them: never regenerated)."""
LONG_RATE = 0.06
"""Share of the bars the random long side opens on, and closes on."""
SHORT_RATE = 0.05
"""...and the random short side."""
STRATEGIES_OUTPUT = FIXTURES / "parity" / "cryptoworld_strategies.json"
STRATEGY_SEED = 20261125
"""Seed of CryptoWorld's generator for the random strategies (recorded with them)."""
RANDOM_STRATEGIES = 60
"""Random strategies drawn by CryptoWorld's generator, its direction drawn too (``auto``)."""
VALIDATION_OUTPUT = FIXTURES / "parity" / "cryptoworld_validation.json"
VALIDATION_SEED = 20261129
"""Seed of the SYNTHETIC returns and hits of the significance cases (recorded with them)."""
CRASH_SHARE = 0.05
"""Bars of the negatively skewed SYNTHETIC returns that crash."""
AGREEMENT = 0.8
"""Rows on which the second SYNTHETIC classifier answers like the first."""
ROBUSTNESS_OUTPUT = FIXTURES / "parity" / "cryptoworld_robustness.json"
ROBUSTNESS_SEED = 20261130
"""Seed of the SYNTHETIC families of trials (recorded with them: never regenerated)."""
VERDICT_OUTPUT = FIXTURES / "parity" / "cryptoworld_verdict.json"
VERDICT_SEED = 20261201
"""Seed of the SYNTHETIC closes and diagnostics the bias detectors and the verdict read."""
VERDICT_CASES = 240
VERDICTS = {"ROBUSTA": "robust", "FRÁGIL": "fragile", "SOBREAJUSTADA": "overfit"}
FINDINGS = {  # CryptoWorld's sentence, by how it starts -> InvestingLab's Finding
    "se ha detectado fuga": "lookahead",
    "la probabilidad de sobreajuste (PBO) es alta": "high_pbo",
    "baja probabilidad de sobreajuste": "low_pbo",
    "el Deflated Sharpe es bajo": "low_dsr",
    "Deflated Sharpe sólido": "solid_dsr",
    "la eficiencia walk-forward es baja": "low_walk_forward",
    "buena consistencia walk-forward": "consistent_walk_forward",
    "el test de permutación no es significativo": "not_significant",
    "edge estadísticamente significativo": "significant",
    "Monte Carlo estima solo": "unlikely_profit",
    "el indicador presenta inestabilidad recursiva": "recursive_instability",
}
COMPONENTS = {"monte_carlo": "bootstrap"}  # CryptoWorld's name -> InvestingLab's, if other
NEIGHBOURS_OUTPUT = FIXTURES / "parity" / "cryptoworld_neighbours.json"
NEIGHBOUR_SEED = 20261202
"""Seed of the first strategy's neighbours; each strategy adds its position."""
NEIGHBOURS = 3
GENERATOR_OUTPUT = FIXTURES / "parity" / "cryptoworld_generator.json"
GENERATOR_SEED = 20261205
"""Seed of the generator's draws; each strategy and each case adds its own offset."""
MUTATIONS = 4
"""Mutations in a row of each strategy, in each mode."""
DRAWN = 12
"""Random strategies drawn in each fixed direction."""
FITNESS_OUTPUT = FIXTURES / "parity" / "cryptoworld_fitness.json"
FITNESS_SPLITS = (3, 4)
"""Cuts of the walk-forward the fitness is recorded with (CryptoWorld's presets)."""
PARSIMONY = 0.03
"""What each condition beyond three costs (CryptoWorld's presets)."""
FITNESS_TERMS = (
    "fitness",
    "mean_oos_sharpe",
    "mean_is_sharpe",
    "overfit_gap",
    "n_trades",
    "turnover",
    "complexity",
)
EVOLUTIONS = (
    {"population_size": 20, "generations": 4, "seed": 7},
    {
        "population_size": 24,
        "generations": 5,
        "seed": 11,
        "islands": 2,
        "migration_every": 2,
        "stagnation_patience": 1,
        "direction": "auto",
    },
    {"population_size": 18, "generations": 4, "seed": 13, "direction": "short"},
    {
        "population_size": 18,
        "generations": 4,
        "seed": 17,
        "direction": "both",
        "islands": 3,
        "migration_every": 1,
        "migration_k": 1,
        "random_injection": 0,
    },
)
"""Genetic searches run with a SYNTHETIC fitness (a number read off each strategy's hash)."""
PARETO_OUTPUT = FIXTURES / "parity" / "cryptoworld_pareto.json"
PARETO_SEED = 20261209
"""Seed of the SYNTHETIC sets of objectives the fronts are recorded on (recorded with them)."""
PARETO_SETS: tuple[dict[str, int], ...] = (
    {"points": 40, "objectives": 2, "levels": 0},
    {"points": 40, "objectives": 3, "levels": 5},
    {"points": 30, "objectives": 2, "levels": 3},
    {"points": 12, "objectives": 4, "levels": 0},
)
"""SYNTHETIC sets of objectives: uniform, or drawn from a few ``levels`` so that they tie."""
PARETO_SEARCHES: tuple[dict[str, Any], ...] = (
    {"config": {"population_size": 20, "generations": 4, "seed": 7}, "objectives": "hash2"},
    {
        "config": {
            "population_size": 24,
            "generations": 5,
            "seed": 11,
            "crossover_rate": 0.9,
            "mutation_rate": 0.6,
        },
        "objectives": "hash3",
    },
    {
        "config": {"population_size": 16, "generations": 6, "seed": 19, "seed_fraction": 0.5},
        "objectives": "coarse",
    },
    {"config": {"population_size": 24, "generations": 8, "seed": 1}, "objectives": "structure"},
)
"""Multi-objective searches run with SYNTHETIC objectives (see :func:`synthetic_objectives`)."""
BOOK_OUTPUT = FIXTURES / "parity" / "cryptoworld_book.json"
BOOK_SEED = 20261210
"""Seed of the SYNTHETIC families of returns of the book (recorded with them)."""
BOOK_FAMILIES = 3
BOOK_BARS = 120
BOOK_NOISE = (0.002, 0.006, 0.01, 0.014, 0.02, 0.004)
"""Noise added to each clone of a source: from a near copy to barely related."""
BOOK_THRESHOLDS = (0.5, 0.7, 0.9)
"""Thresholds each family is run with (0.7 is CryptoWorld's)."""
RETESTS_OUTPUT = FIXTURES / "parity" / "cryptoworld_retests.json"
RETESTS_SEED = 20261211
"""Seed of the SYNTHETIC trades, returns and closes of the retests (recorded with them)."""
RETEST_STRATEGIES = (0, 1, 3, 4, 6, 15, 18)
"""Strategies of the strategies fixture whose cascade is run whole: long, short and both ways,
with and without barriers and sizing, none negating an indicator in its warm-up."""
SKIPPED_CASES: tuple[dict[str, Any], ...] = (
    {"trades": 4},
    {"trades": 5},
    {"trades": 13},
    {"trades": 30, "skip_pct": 0.3, "n_runs": 50, "seed": 7},
    {"trades": 9, "skip_pct": 0.9, "seed": 3},
    {"trades": 40, "skip_pct": 0.0, "n_runs": 20},
    {"trades": 25, "skip_pct": 0.25, "n_runs": 120, "seed": 11},
)
STABILITY_CASES: tuple[dict[str, Any], ...] = (
    {"bars": 29},
    {"bars": 30, "drift": 0.002},
    {"bars": 100, "drift": 0.0005},
    {"bars": 396, "drift": -0.003},
    {"bars": 250, "drift": 0.0, "spike": 60},
    {"bars": 80, "drift": 0.001, "n_buckets": 4},
)
REGIME_CASES: tuple[dict[str, Any], ...] = (
    {"bars": 24},
    {"bars": 26},
    {"bars": 300},
    {"bars": 400, "vol_window": 10, "hysteresis": 0.0},
    {"bars": 200, "vol_window": 30, "calm_quantile": 0.2, "turbulent_quantile": 0.9},
)
SPP_OUTPUT = FIXTURES / "parity" / "cryptoworld_spp.json"
SPP_STRATEGIES = (
    "rsi_reversal",
    "macd_crossover",
    "bollinger_bounce",
    "sma_crossover",
    "ema_trend",
)
"""CryptoWorld's classic strategies with a parameter space (``STRATEGIES``), in its order."""
SPP_GRIDS = ((4, 120), (5, 20), (3, 250))
"""Points per parameter and most combinations: its robustness suite's, a grid subsampled, and
its function's own default cap."""
SPP_COSTS = (10.0, 5.0)
"""Commission and slippage in basis points: its robustness suite's."""
LABELING_OUTPUT = FIXTURES / "parity" / "cryptoworld_labeling.json"
LABELING_SEED = 20261210
"""Seed of the entries drawn at random (recorded with them: never regenerated)."""
LABELING_WINDOWS = (20, 60)
"""Windows of the realized volatility: the barriers' default and the meta-model's long one."""
LABELING_BARRIERS = ((2.0, 1.0, 10, 20), (1.0, 1.0, 5, 20), (3.0, 1.5, 20, 60))
"""Profit and stop multiples, horizon and volatility window: its defaults, symmetric barriers
and wide ones."""
LABEL_FIELDS = ("t0", "t1", "label", "entry_price", "exit_price", "ret", "sigma", "upper", "lower")
"""What each of its labels says, stored by column (``bars_held`` is ``t1 - t0``)."""
LABELING_ENTRIES = 4
"""One in this many bars drawn as an entry, besides every bar."""
BET_SIZES = ((1.0, 0.5), (0.5, 0.5), (1.0, 0.6), (0.25, 0.0))
"""Largest fraction and floor of conviction of the bet sizes."""
META_OUTPUT = FIXTURES / "parity" / "cryptoworld_meta.json"
META_BARRIERS = ((2.0, 1.0, 10, 20), (1.0, 1.0, 5, 20))
"""Barriers of the meta-model's trades: its defaults and symmetric ones."""
META_STRIDES = (1, 2)
"""Every bar as an entry, and every other one."""
CONFORMAL_OUTPUT = FIXTURES / "parity" / "cryptoworld_conformal.json"
CONFORMAL_SEED = 20261211
"""Seed of the SYNTHETIC probabilities and outcomes (recorded with them: never regenerated)."""
CONFORMAL_CASES = (
    (200, 200, 0.10, 0.15, 0.15, None),
    (200, 200, 0.05, 0.15, 0.15, None),
    (120, 300, 0.20, 0.05, 0.05, None),
    (200, 200, 0.10, 0.15, 0.15, 0.05),
    (200, 200, 0.10, 0.35, 0.35, None),
    (200, 300, 0.10, 0.15, -0.10, None),
    (50, 100, 0.01, 0.15, 0.15, None),
    (20, 50, 0.10, 0.15, 0.15, None),
)
"""Calibration and later observations, error rate, skill before and after the calibration and
step of the probabilities: a model with some skill at three rates, quantized, a skilled one
(its threshold is below one half: empty sets), one whose skill turns, a quantile outside a
small sample and a calibration too short."""
IMPORTANCE_OUTPUT = FIXTURES / "parity" / "cryptoworld_importance.json"
DIRECTION_OUTPUT = FIXTURES / "parity" / "cryptoworld_direction.json"
DIRECTION_HORIZONS = (5, 1)
"""CryptoWorld's default horizon, and the next bar."""
PREDICTIONS_OUTPUT = FIXTURES / "parity" / "cryptoworld_predictions.json"
PREDICTION_CALLS = 30
"""Bars called per series and horizon, spread over the series (the last ones cannot resolve)."""
PREDICTION_MOMENTS = (0.0, 0.5, 1.0, 1.5)
"""When each call is made, in bars after the bar called opens: at its open, half way through
it (CryptoWorld calls the bar in progress), at its close and half way through the next."""
IMPORTANCE_SEED = 20261212
"""Seed of the SYNTHETIC features (recorded with them: never regenerated)."""
IMPORTANCE_ROWS = 400
IMPORTANCE_FOLDS = 4
IMPORTANCE_THRESHOLDS = (0.7, 0.5)
IMPORTANCE_NAMES = ("a", "a_close", "a_loose", "b", "noise_gaps", "constant", "minus_b", "c")
"""Its features: a signal, a near copy and a loose one, a second signal, noise with gaps, a
constant, the second signal inverted, and a third signal."""
IMPORTANCE_WEIGHTS = (1.0, 0.0, 0.0, 0.5, 0.0, 0.0, 0.0, -0.3)
"""The model: up when the weighted sum of the features (gaps as zero) is positive."""
IMPORTANCE_BRIDGE_ROWS = 40
"""Two uncorrelated columns and their sum, which correlates 1/sqrt(2) (above 0.7) with each."""
IMPORTANCE_BRIDGE_ORDERS = ((0, 1, 2), (0, 2, 1))
"""The bridge last, after the two groups it links, and between them."""
INCUBATION_OUTPUT = FIXTURES / "parity" / "cryptoworld_incubation.json"
INCUBATION_SEED = 20261213
"""Seed of the SYNTHETIC curves and returns (recorded with them: never regenerated)."""
INCUBATION_RETURNS = (
    ("short", 10, 0.002, 0.01, False),
    ("flat", 30, 0.0, 0.0, False),
    ("noise", 60, 0.0, 0.01, False),
    ("edge", 90, 0.004, 0.01, False),
    ("some_edge", 60, 0.0015, 0.01, False),
    ("faint_edge", 30, 0.0002, 0.01, False),
    ("halfway", 45, 0.001, 0.01, False),
    ("near", 30, 0.0015, 0.01, False),
    ("losing", 60, -0.002, 0.01, False),
    ("fat_tails", 120, 0.002, 0.01, True),
)
"""Daily returns: name, count, mean, deviation and whether the shocks have fat tails (a
Student t with three degrees of freedom). Too few, constant, noise, a clear edge, one that
passes at the edge of the probability, one whose runway is beyond the horizon, two whose runway
is within it, a losing one and fat tails."""
INCUBATION_POLICIES: tuple[dict[str, float | bool], ...] = (
    {},
    {"require_profitable": True},
    {"reject_decayed": False, "require_statistical": False},
    {"min_psr": 0.9, "benchmark_sharpe": 0.5},
)
"""CryptoWorld's defaults, and the switches and thresholds it allows."""
INCUBATION_DAYS = (10.0, 14.0, 30.5)
INCUBATION_TRADES = (3, 5, 12)
INCUBATION_PNL = (-5.0, 0.0, 12.5)
DECAY_TRADES = (4, 5, 6)
DECAY_DRAWDOWNS = (0.0, 19.99, 20.0, 35.0)
DECAY_RETURNS = (5.0, -9.99, -10.0, -15.0)
"""Figures of a paper account, in CryptoWorld's percents."""
SIGNIFICANT = 15
"""Significant digits kept: well below any tolerance of the tests, half the file size."""


def _candles(name: str = CANDLES) -> Any:  # noqa: ANN401 - a DataFrame of CryptoWorld's environment
    """Open, high, low, close and volume of the recorded klines, oldest first."""
    import pandas as pd  # noqa: PLC0415 - only available in the throwaway environment

    cassette = json.loads((FIXTURES / "cassettes" / f"{name}.json").read_text("utf-8"))
    rows = [row for exchange in cassette["exchanges"] for row in exchange["json"]]
    frame = pd.DataFrame(
        {
            "open_time": [int(row[0]) for row in rows],
            "open": [float(row[1]) for row in rows],
            "high": [float(row[2]) for row in rows],
            "low": [float(row[3]) for row in rows],
            "close": [float(row[4]) for row in rows],
            "volume": [float(row[5]) for row in rows],
        }
    )
    return frame.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def _parameter_sets(spec: dict[str, tuple[str, float, float]]) -> list[dict[str, float]]:
    """The lower end of every range and the middle (rounded as CryptoWorld samples them)."""
    low = {name: (int(lo) if kind == "int" else float(lo)) for name, (kind, lo, _) in spec.items()}
    middle = {
        name: ((int(lo) + int(hi)) // 2 if kind == "int" else round((lo + hi) / 2, 3))
        for name, (kind, lo, hi) in spec.items()
    }
    return [low] if low == middle else [low, middle]


def _number(value: float) -> float | None:
    return None if math.isnan(value) or math.isinf(value) else float(f"{value:.{SIGNIFICANT}g}")


def _commit(path: Path) -> str:
    done = subprocess.run(  # noqa: S603 - fixed git command on the given checkout
        ["git", "-C", str(path), "rev-parse", "--short=12", "HEAD"],  # noqa: S607 - git on PATH
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout.strip() or "unknown"


def _patterns(name: str) -> dict[str, Any]:
    """What CryptoWorld's pattern detectors flag on one cassette's candles."""
    patterns = importlib.import_module("core.domain.services.price_patterns")
    screen = importlib.import_module("core.domain.services.technical_analysis_service")
    candles = _candles(name)
    frame = candles.assign(timestamp=candles["open_time"])  # its session patterns read it
    grammar = []
    for pattern, entry in patterns.PATTERNS.items():
        for params in _parameter_sets(entry.get("params", {})):
            flags = patterns.detect(frame.copy(), pattern, params)
            hits = [int(i) for i, flag in enumerate(flags) if flag]
            grammar.append({"name": pattern, "params": params, "hits": hits})
    found: dict[str, list[int]] = {candle: [] for candle in SCREEN}
    for end in range(SCREEN_WINDOW - 1, len(frame)):
        window = frame.iloc[end - SCREEN_WINDOW + 1 : end + 1].reset_index(drop=True)
        for hit in screen.detect_candle_patterns(window):
            if hit["index"] == -1 and hit["name"] in found:
                found[hit["name"]].append(end)
    return {
        "candles": name,
        "open_times": [int(t) for t in candles["open_time"]],
        "grammar": grammar,
        # The screen says nothing about the first bars: it needs five to look at.
        "screen": [
            {"name": candle, "from": SCREEN_WINDOW - 1, "hits": hits}
            for candle, hits in found.items()
        ],
    }


def _structure(name: str) -> dict[str, Any]:
    """CryptoWorld's levels, divergences and Fibonacci levels on cuts of one cassette."""
    ta = importlib.import_module("ta")  # only in the throwaway environment
    structure = importlib.import_module("core.domain.services.price_structure")
    confluence = importlib.import_module("core.domain.services.confluence_service")
    candles = _candles(name)
    high, low, close = (candles[c].to_numpy(dtype=float) for c in ("high", "low", "close"))
    rsi = ta.momentum.RSIIndicator(candles["close"], window=14).rsi().to_numpy(dtype=float)
    levels, divergences, fibonacci = [], [], []
    for end in range(FIRST_CUT, len(candles) + 1, LEVEL_CUTS):
        for params in ({}, {"k": 5, "tolerance_pct": 1.0, "max_levels": 6}):
            found = structure.support_resistance(high[:end], low[:end], close[:end], **params)
            levels.append({"end": end, "params": params, "levels": found})
        for lookback in (180, 60):
            swing = confluence.calculate_fibonacci_levels(candles.iloc[:end], lookback=lookback)
            fibonacci.append({"end": end, "lookback": lookback, **swing})
    for end in range(FIRST_CUT, len(candles) + 1, DIVERGENCE_CUTS):
        found = structure.detect_divergences(close[:end], rsi[:end], lookback=80)
        divergences.append(
            {
                "end": end,
                "divergences": [{k: v for k, v in d.items() if k != "detail"} for d in found],
            }
        )
    return {
        "candles": name,
        "open_times": [int(t) for t in candles["open_time"]],
        "levels": levels,
        "divergences": divergences,
        "fibonacci": fibonacci,
    }


def _signals(name: str) -> dict[str, Any]:
    """CryptoWorld's signals dashboard and trend classification on cuts of one cassette."""
    dashboard = importlib.import_module("core.domain.services.technical_analysis_service")
    card = importlib.import_module("core.domain.services.confluence_service")
    candles = _candles(name)

    def upto(end: int) -> Any:  # noqa: ANN401 - a pandas DataFrame
        return candles.iloc[:end].reset_index(drop=True)

    panels = []
    for end in range(FIRST_PANEL_CUT, len(candles) + 1, PANEL_CUTS):
        found = dashboard.calculate_signals_dashboard(upto(end))
        panels.append({"end": end, "rules": found["indicators"], "summary": found["summary"]})
    trends = [
        {"end": end, **card.classify_trend(upto(end))}
        for end in range(FIRST_TREND_CUT, len(candles) + 1, PANEL_CUTS)
    ]
    return {
        "candles": name,
        "open_times": [int(t) for t in candles["open_time"]],
        "panels": panels,
        "trends": trends,
    }


def _backtest_inputs(candles: Any) -> dict[str, list[float]]:  # noqa: ANN401 - a DataFrame
    """The signals, ATR, funding and conviction the scenarios use, as plain lists."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    ta = importlib.import_module("ta")
    close = candles["close"]
    fast, slow = close.rolling(10).mean(), close.rolling(30).mean()
    above = (fast > slow).astype(int)
    cross = above.diff().fillna(0)
    rng = np.random.default_rng(BACKTEST_SEED)
    draws = rng.random(len(candles))
    longs = np.where(draws < LONG_RATE, 1, np.where(draws > 1 - LONG_RATE, -1, 0))
    draws = rng.random(len(candles))
    shorts = np.where(draws < SHORT_RATE, 1, np.where(draws > 1 - SHORT_RATE, -1, 0))
    atr = ta.volatility.AverageTrueRange(
        candles["high"], candles["low"], close, window=14
    ).average_true_range()
    days = np.arange(len(candles))
    funding = 0.0003 * np.sin(days / 9.0) + 0.0001  # synthetic: positive and negative
    conviction = np.round(0.2 + 0.8 * rng.random(len(candles)), 4)
    return {
        "trend": [int(v) for v in cross],
        "random_longs": [int(v) for v in longs],
        "random_shorts": [int(v) for v in shorts],
        "atr": [_number(float(v)) or 0.0 for v in atr],
        "funding": [float(f"{v:.{SIGNIFICANT}g}") for v in funding],
        "conviction": [float(v) for v in conviction],
    }


BACKTEST_SCENARIOS: tuple[dict[str, Any], ...] = (
    {"name": "trend_without_costs", "signals": "trend"},
    {"name": "trend_with_costs", "signals": "trend", "costs": [10.0, 5.0]},
    {"name": "trend_at_the_close", "signals": "trend", "costs": [10.0, 5.0], "next_bar": False},
    {
        "name": "random_with_stops",
        "signals": "random_longs",
        "costs": [10.0, 5.0],
        "risk": {"stop_loss_pct": 0.05, "take_profit_pct": 0.1, "trailing_stop_pct": 0.03},
    },
    {
        "name": "random_triple_barrier",
        "signals": "random_longs",
        "costs": [7.5, 2.5],
        "risk": {"max_bars": 7, "atr_stop_mult": 2.0, "atr_target_mult": 3.0},
        "atr": True,
    },
    {
        "name": "long_short_with_funding",
        "signals": "random_longs",
        "shorts": "random_shorts",
        "costs": [10.0, 5.0],
        "risk": {"stop_loss_pct": 0.08, "take_profit_pct": 0.12, "trailing_stop_pct": 0.05},
        "funding": True,
    },
    {
        "name": "shorts_in_atrs",
        "signals": None,
        "shorts": "random_shorts",
        "costs": [4.0, 2.0],
        "risk": {"atr_stop_mult": 1.5, "atr_target_mult": 2.5, "max_bars": 10},
        "atr": True,
        "funding": True,
    },
    {
        "name": "half_the_equity",
        "signals": "trend",
        "costs": [10.0, 5.0],
        "sizing": {"mode": "fraction", "fraction": 0.5},
    },
    {
        "name": "sized_by_risk",
        "signals": "random_longs",
        "costs": [10.0, 5.0],
        "risk": {"stop_loss_pct": 0.05},
        "sizing": {"mode": "risk", "risk_pct": 0.02},
    },
    {
        "name": "sized_by_conviction",
        "signals": "random_longs",
        "costs": [10.0, 5.0],
        "risk": {"take_profit_pct": 0.08},
        "sizing": {"mode": "conviction", "fraction": 0.3},
        "conviction": True,
    },
)
"""Each scenario names the inputs it uses; together they take every path of the engine."""


def _backtests(name: str) -> dict[str, Any]:
    """CryptoWorld's ``simulate`` in every scenario, on one cassette's candles."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    engine = importlib.import_module("core.domain.services.backtest_execution")
    candles = _candles(name)
    inputs = _backtest_inputs(candles)
    zeros = [0] * len(candles)
    runs = []
    for scenario in BACKTEST_SCENARIOS:
        longs = inputs[scenario["signals"]] if scenario["signals"] else zeros
        shorts = scenario.get("shorts")
        commission, slippage = scenario.get("costs", [0.0, 0.0])
        sizing = dict(scenario.get("sizing", {}))
        if scenario.get("conviction"):
            # Through CryptoWorld's own translation: a signal's size, at the bar it fills.
            meta = importlib.import_module("core.domain.services.meta_sizing")
            sizes = {
                bar: inputs["conviction"][bar] for bar, value in enumerate(longs) if value == 1
            }
            sizing["conviction"] = meta.conviction_sizing(sizes, sizing["fraction"]).conviction
        result = engine.simulate(
            candles["close"].to_numpy(),
            candles["high"].to_numpy(),
            candles["low"].to_numpy(),
            np.asarray(longs),
            initial_capital=10_000.0,
            costs=engine.CostModel(commission_bps=commission, slippage_bps=slippage),
            risk=engine.RiskModel(**scenario["risk"]) if "risk" in scenario else None,
            sizing=engine.SizingModel(**sizing) if sizing else None,
            atr=np.asarray(inputs["atr"]) if scenario.get("atr") else None,
            open_=candles["open"].to_numpy(),
            fill_next_bar=scenario.get("next_bar", True),
            funding=np.asarray(inputs["funding"]) if scenario.get("funding") else None,
            short_signals=np.asarray(inputs[shorts]) if shorts else None,
        )
        runs.append(
            {
                **scenario,
                "trades": result["trades"],
                "equity": [_number(v) for v in result["equity_curve"]],
                "final_capital": _number(result["final_capital"]),
                "commission": _number(result["total_commission"]),
                "funding_paid": _number(result["total_funding"]),
                "in_market_bars": result["in_market_bars"],
            }
        )
    return {
        "candles": name,
        "open_times": [int(t) for t in candles["open_time"]],
        "inputs": inputs,
        "scenarios": runs,
    }


def _events(values: Any) -> dict[str, list[int]]:  # noqa: ANN401 - an array of signals
    """The bars a side opens and closes at (its signals are 0 everywhere else)."""
    return {
        "opens": [int(i) for i, v in enumerate(values) if v == 1],
        "closes": [int(i) for i, v in enumerate(values) if v == -1],
    }


def _strategies() -> dict[str, Any]:
    """CryptoWorld's classic and random strategies: hashes and signals on both cassettes."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    grammar = importlib.import_module("core.domain.services.strategy_spec")
    rng = np.random.default_rng(STRATEGY_SEED)
    drawn = [grammar.random_spec(rng, "auto") for _ in range(RANDOM_STRATEGIES)]
    specs = [("classic", spec) for spec in grammar.seed_specs()]
    specs += [("random", spec) for spec in drawn]
    frames = {}
    for name in (CANDLES, HOURLY):
        candles = _candles(name)
        frames[name] = candles.assign(timestamp=candles["open_time"])  # for its sessions
    cases = []
    for origin, spec in specs:
        assert grammar.validate_spec(spec), spec  # noqa: S101 - its own generator's output
        signals = {}
        for name, frame in frames.items():
            sides = grammar.compile_sides(frame.copy(), spec)
            signals[name] = {
                "long": _events(sides.long),
                "short": None if sides.short is None else _events(sides.short),
            }
        cases.append(
            {
                "origin": origin,
                "spec": spec,
                "hash": grammar.spec_hash(spec),
                "signals": signals,
            }
        )
    return {
        "series": {name: [int(t) for t in frame["open_time"]] for name, frame in frames.items()},
        "strategies": cases,
    }


def _return_cases(rng: Any) -> list[tuple[str, list[float]]]:  # noqa: ANN401 - a Generator
    """Returns to measure: real ones (cuts of the cassettes) and SYNTHETIC ones of each shape."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    cases: list[tuple[str, list[float]]] = []
    for name in (CANDLES, HOURLY):
        close = _candles(name)["close"].to_numpy(dtype=float)
        returns = close[1:] / close[:-1] - 1.0
        cases.extend(
            (f"{name}[-{cut}:]", [float(r) for r in returns[-cut:]])
            for cut in (5, 60, 250, len(returns))
        )
    normal = rng.normal(0.0008, 0.02, 500)
    crashes = rng.random(500) < CRASH_SHARE
    skewed = np.where(crashes, -0.08, 0.004) + rng.normal(0.0, 0.005, 500)
    fat = rng.standard_t(3, 750) * 0.01 + 0.0005
    cases += [
        ("synthetic_normal", [float(v) for v in normal]),
        ("synthetic_negative_skew", [float(v) for v in skewed]),
        ("synthetic_fat_tails", [float(v) for v in fat]),
        ("synthetic_losing", [float(v) for v in normal - 0.002]),
        ("constant", [0.001] * 50),
        ("too_short", [0.01, -0.02, 0.03]),
    ]
    return cases


def _validation() -> dict[str, Any]:
    """CryptoWorld's significance tests and purged walk-forward on recorded inputs."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    significance = importlib.import_module("core.domain.services.significance")
    purged = importlib.import_module("core.domain.services.purged_cv")
    rng = np.random.default_rng(VALIDATION_SEED)
    sharpe = []
    for name, returns in _return_cases(rng):
        for ppy, benchmark in ((365.0, 0.0), (252.0, 1.0)):
            found = significance.annotate(returns, ppy=ppy, benchmark_sharpe=benchmark)
            sharpe.append(
                {
                    "name": name,
                    "returns": returns,
                    "ppy": ppy,
                    "benchmark": benchmark,
                    "standard_error": significance.sharpe_standard_error(returns),
                    "interval": found["confidence_interval"],
                    "psr": found["probabilistic_sharpe"],
                }
            )
    proportions = [(0, 10), (3, 10), (5, 10), (10, 10), (260, 500), (520, 1000), (1, 3), (0, 0)]
    wilson = [
        {"successes": k, "n": n, **significance.wilson_interval(k, n)} for k, n in proportions
    ]
    edges = [
        {"correct": k, "n": n, "baseline": b, **significance.edge_significance(k, n, b)}
        for k, n, b in ((290, 500, 0.5), (270, 500, 0.5), (560, 1000, 0.52), (0, 0, 0.5))
    ]
    families = [
        [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, 0.212, 0.216],
        [float(p) for p in rng.uniform(0.0, 1.0, 20)],
        [0.5, 0.9],
        [],
    ]
    multiple = [{"p_values": f, **significance.benjamini_hochberg(f)} for f in families]
    pairs = []
    for share_a, share_b, n in ((0.55, 0.6, 400), (0.5, 0.5, 200), (0.7, 0.68, 300)):
        a = rng.random(n) < share_a
        b = np.where(rng.random(n) < AGREEMENT, a, rng.random(n) < share_b)
        found = significance.mcnemar_paired(a, b)
        pairs.append({"a": [bool(v) for v in a], "b": [bool(v) for v in b], **found})
    same = [True, False, True]
    pairs.append({"a": same, "b": same, **significance.mcnemar_paired(same, same)})
    splits = []
    for n, k, horizon, embargo in (
        (500, 5, 5, 0.01),
        (2000, 4, 0, 0.0),
        (1000, 6, 10, 0.02),
        (300, 3, 60, 0.05),
        (90, 8, 3, 0.01),
    ):
        folds = purged.purged_walk_forward(n, k, horizon, embargo)
        splits.append(
            {
                "n": n,
                "splits": k,
                "horizon": horizon,
                "embargo": embargo,
                "folds": [
                    {"train_end": int(tr[-1]) + 1, "test": [int(te[0]), int(te[-1]) + 1]}
                    for tr, te in folds
                ],
                "report": purged.leakage_report(n, k, horizon, embargo),
            }
        )
    return {
        "seed": VALIDATION_SEED,
        "sharpe": sharpe,
        "wilson": wilson,
        "edges": edges,
        "benjamini_hochberg": multiple,
        "mcnemar": pairs,
        "purged": splits,
    }


def _trial_family(rng: Any, bars: int, edges: list[float]) -> list[list[float]]:  # noqa: ANN401
    """SYNTHETIC trials: one return series per drift, around a shared market factor."""
    market = rng.normal(0.0, 0.01, bars)
    return [[float(v) for v in market * 0.5 + rng.normal(edge, 0.01, bars)] for edge in edges]


def _robustness() -> dict[str, Any]:
    """CryptoWorld's robustness diagnostics on real blocks and SYNTHETIC trial families."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    robust = importlib.import_module("core.domain.services.backtest_robustness")
    rng = np.random.default_rng(ROBUSTNESS_SEED)
    maxima = [
        {"variance": v, "trials": n, "value": robust.expected_max_sharpe(v, n)}
        for v in (0.0, 0.0004, 0.01)
        for n in (0, 1, 2, 10, 100, 3000)
    ]
    curves = [
        {"variance": v, "trials": n, **robust.expected_max_sharpe_curve(v, n, observed)}
        for v, n, observed in ((0.0004, 1000, 0.05), (0.01, 50, None))
    ]
    base = rng.normal(0.0, 0.01, 400)
    clusters = [
        [float(v) for v in base + rng.normal(0.0, scale, 400)]
        for scale in (0.001, 0.002, 0.003, 0.02, 0.03)
    ]
    clusters += [[0.0] * 400, [float(v) for v in rng.normal(0.0, 0.01, 400)]]
    effective = [
        {"threshold": t, **robust.effective_number_of_trials(clusters, threshold=t)}
        for t in (0.9, 0.5, 0.99)
    ]
    family = _trial_family(rng, 500, [0.0] * 30 + [0.0015])
    family.append([0.0] * 500)  # a trial that never traded
    deflated = [
        {"trials": n, "selected": i, **robust.deflated_sharpe_ratio(family[i], family, n)}
        for i, n in ((30, None), (30, 3000), (0, None))
    ]
    matrices = {
        "noise": np.column_stack(_trial_family(rng, 600, [0.0] * 12)),
        "edge": np.column_stack(_trial_family(rng, 600, [0.0] * 11 + [0.004])),
    }
    overfitting = [  # each matrix once, under its name: the fixture stays small
        {
            "name": name,
            "partitions": s,
            **robust.probability_of_backtest_overfitting(matrix, n_partitions=s),
        }
        for name, matrix in matrices.items()
        for s in (10, 6)
    ]
    close = _candles(CANDLES)["close"].to_numpy(dtype=float)
    returns = close[1:] / close[:-1] - 1.0
    blocks = [[float(v) for v in b] for b in np.array_split(returns, 8)]
    paths = [
        {
            "k": k,
            "max_paths": cap,
            **robust.combinatorial_paths(blocks, k=k, ppy=365.0, max_paths=cap),
        }
        for k, cap in ((2, 200), (3, 200), (4, 10))
    ]
    pnls = [float(v) for v in rng.normal(0.8, 4.0, 60)]  # SYNTHETIC trade results, percent
    bootstrap = {"pnls": pnls, **robust.monte_carlo_simulation(pnls, 10_000.0, 500, 42)}
    return {
        "seed": ROBUSTNESS_SEED,
        "expected_max_sharpe": maxima,
        "curves": curves,
        "effective_trials": {"trials": clusters, "cases": effective},
        "deflated": {"trials": family, "cases": deflated},
        "overfitting": {
            "matrices": {name: m.tolist() for name, m in matrices.items()},
            "cases": overfitting,
        },
        "paths": {"blocks": blocks, "cases": paths},
        "bootstrap": bootstrap,
    }


def _finding(sentence: str) -> str:
    """InvestingLab's code for one of CryptoWorld's sentences (it must have one)."""
    for start, code in FINDINGS.items():
        if sentence.startswith(start):
            return code
    raise ValueError(f"CryptoWorld says something new: {sentence!r}")


def _bias(rng: Any) -> dict[str, Any]:  # noqa: ANN401 - a Generator
    """CryptoWorld's look-ahead and recursive-instability detectors on SYNTHETIC closes."""
    import pandas as pd  # noqa: PLC0415 - only available in the throwaway environment

    bias = importlib.import_module("core.domain.services.backtest_bias")
    closes = [float(v) for v in 100.0 * (1 + rng.normal(0.0005, 0.02, 260)).cumprod()]
    frame = pd.DataFrame({"close": closes})
    signals = {  # one causal, two that read later bars
        "above_sma": lambda d: (d["close"] > d["close"].rolling(10).mean()).astype(float),
        "next_close": lambda d: (d["close"].shift(-1) > d["close"]).astype(float),
        "centred_sma": lambda d: (d["close"] > d["close"].rolling(9, center=True).mean()).astype(
            float
        ),
    }
    lookahead = [
        {
            "signal": name,
            "bars": bars,
            "sample": sample,
            "warmup": warmup,
            "seed": seed,
            **bias.detect_lookahead_bias(
                frame.iloc[:bars], fn, sample_size=sample, warmup=warmup, seed=seed
            ),
        }
        for name, fn in signals.items()
        for bars, sample, warmup, seed in ((260, 40, 20, 42), (260, 25, 50, 7), (50, 40, 20, 42))
    ]
    indicators = {
        "sma": lambda d: d["close"].rolling(10).mean(),
        "ema": lambda d: d["close"].ewm(span=10, adjust=False).mean(),
        "wilder": lambda d: d["close"].ewm(alpha=1 / 14, adjust=False).mean(),
    }
    drift = [
        {
            "indicator": name,
            "warmup": warmup,
            "window": window,
            **bias.detect_recursive_instability(
                frame, fn, offsets=(30, 60, 90, 200), eval_window=window, warmup=warmup
            ),
        }
        for name, fn in indicators.items()
        for warmup, window in ((30, 40), (5, 40), (2, 20))
    ]
    return {"closes": closes, "lookahead": lookahead, "recursive": drift}


def _diagnostics(rng: Any) -> dict[str, Any]:  # noqa: ANN401 - a Generator
    """A SYNTHETIC set of diagnostics, each control measured or not, edges included."""

    def maybe(values: list[float], low: float, high: float) -> float | None:
        roll = rng.uniform()
        if roll < 0.15:  # noqa: PLR2004 - a share of the cases
            return None
        if roll < 0.35:  # noqa: PLR2004 - a share of the cases: the thresholds themselves
            return float(rng.choice(values))
        return float(rng.uniform(low, high))

    def walk() -> dict[str, float]:
        if rng.uniform() < 0.2:  # noqa: PLR2004 - a share of the cases
            return {}
        return {
            "efficiency": float(rng.uniform(-0.5, 1.5)),
            "mean_oos_sharpe": float(rng.uniform(-1.0, 2.0)),
        }

    return {
        "pbo": {"pbo": maybe([0.3, 0.5, 0.7], 0.0, 1.0)},
        "deflated_sharpe": {"dsr": maybe([0.5, 0.7], 0.0, 1.0)},
        "walk_forward_rolling": walk(),
        "walk_forward_anchored": walk(),
        "monte_carlo": {"prob_profit_pct": maybe([50.0], 0.0, 100.0)},
        "permutation": {"p_value": maybe([0.05, 0.1], 0.0, 0.4)},
        "lookahead": {"is_leaky": bool(rng.uniform() < 0.1)},  # noqa: PLR2004 - a share
        "recursive_instability": {"is_unstable": bool(rng.uniform() < 0.1)},  # noqa: PLR2004
    }


def _verdicts(rng: Any) -> list[dict[str, Any]]:  # noqa: ANN401 - a Generator
    """CryptoWorld's score and verdict of SYNTHETIC diagnostics, its words as our codes."""
    report = importlib.import_module("core.domain.services.backtest_report")
    cases = [_diagnostics(rng) for _ in range(VERDICT_CASES)]
    cases.append({})  # nothing measured
    found = []
    for diagnostics in cases:
        verdict = report.build_robustness_report(diagnostics)
        found.append(
            {
                "diagnostics": diagnostics,
                "score": verdict["robustness_score"],
                "verdict": VERDICTS[verdict["verdict"]],
                "weaknesses": [_finding(r) for r in verdict["reasons"]],
                "strengths": [_finding(s) for s in verdict["strengths"]],
                "components": {
                    COMPONENTS.get(k, k): v for k, v in verdict["component_scores"].items()
                },
            }
        )
    return found


def _verdict() -> dict[str, Any]:
    """CryptoWorld's bias detectors and verdict, on SYNTHETIC inputs."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    rng = np.random.default_rng(VERDICT_SEED)
    return {"seed": VERDICT_SEED, **_bias(rng), "verdicts": _verdicts(rng)}


def _neighbours() -> dict[str, Any]:
    """CryptoWorld's neighbours of each strategy of the strategies fixture."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    spec = importlib.import_module("core.domain.services.strategy_spec")
    strategies = json.loads(STRATEGIES_OUTPUT.read_text(encoding="utf-8"))["strategies"]
    cases = []
    for position, strategy in enumerate(strategies):
        rng = np.random.default_rng(NEIGHBOUR_SEED + position)
        drawn = [spec.jitter_params(strategy["spec"], rng) for _ in range(NEIGHBOURS)]
        cases.append({"strategy": position, "seed": NEIGHBOUR_SEED + position, "neighbours": drawn})
    return {"cases": cases}


def synthetic_fitness(definition_hash: str) -> float:
    """A SYNTHETIC fitness: the first eight hexadecimal digits of the hash, read as [0, 1).

    It says nothing about a strategy; it only gives both platforms the same number for the
    same strategy, so that their genetic searches can be compared step by step.
    """
    return int(definition_hash[:8], 16) / 16**8


def synthetic_objectives(kind: str, definition_hash: str, spec: dict[str, Any]) -> list[float]:
    """SYNTHETIC objectives of a strategy, the same on both platforms; they say nothing of it.

    ``hash2`` and ``hash3`` read two and three numbers in [0, 1) off the SHA-256 of the
    definition hash, ``coarse`` two of four levels (so that strategies tie), and
    ``structure`` the conditions of its entry against those of its exit (CryptoWorld's own
    test of the search).
    """
    if kind == "structure":
        return [
            float(len(spec["entry"]["conditions"])),
            -float(len(spec["exit"]["conditions"])),
        ]
    digest = hashlib.sha256(definition_hash.encode("ascii")).hexdigest()
    digits = [int(digest[8 * k : 8 * k + 8], 16) for k in range(3)]
    if kind == "coarse":
        return [float(digits[0] % 4), float(digits[1] % 4)]
    count = {"hash2": 2, "hash3": 3}[kind]
    return [d / 16**8 for d in digits[:count]]


def _same_direction(strategies: list[Any], position: int, direction: str, grammar: Any) -> int:  # noqa: ANN401
    """The next strategy after ``position`` that trades in ``direction`` (in a ring)."""
    for step in range(1, len(strategies)):
        other = (position + step) % len(strategies)
        if grammar.spec_direction(strategies[other]) == direction:
            return other
    return position


def _generator() -> dict[str, Any]:
    """CryptoWorld's generator: draws, mirrors, seeds, mutations, crossovers and searches."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    grammar = importlib.import_module("core.domain.services.strategy_spec")
    genetic = importlib.import_module("core.domain.services.strategy_generator")
    strategies = [
        case["spec"]
        for case in json.loads(STRATEGIES_OUTPUT.read_text(encoding="utf-8"))["strategies"]
    ]
    mutations: list[dict[str, Any]] = []
    for position, spec in enumerate(strategies):
        for auto, mode in enumerate((grammar.spec_direction(spec), "auto")):
            seed = GENERATOR_SEED + 2 * position + auto
            rng = np.random.default_rng(seed)
            chain, current = [], spec
            for _ in range(MUTATIONS):
                current = genetic.mutate(current, rng, mode)
                chain.append(current)
            mutations.append({"strategy": position, "mode": mode, "seed": seed, "chain": chain})
    crossovers: list[dict[str, Any]] = []
    for position, spec in enumerate(strategies):
        direction = grammar.spec_direction(spec)
        for partner in (
            (position * 7 + 3) % len(strategies),
            _same_direction(strategies, position, direction, grammar),
        ):
            seed = GENERATOR_SEED + 1000 + 2 * position + len(crossovers) % 2
            rng = np.random.default_rng(seed)
            children = [genetic.crossover(spec, strategies[partner], rng) for _ in range(2)]
            crossovers.append({"a": position, "b": partner, "seed": seed, "children": children})
    drawn = {}
    for offset, mode in enumerate(grammar.DIRECTIONS):
        rng = np.random.default_rng(GENERATOR_SEED + 2000 + offset)
        drawn[mode] = [grammar.random_spec(rng, mode) for _ in range(DRAWN)]

    def fitness(spec: dict[str, Any]) -> float:
        return synthetic_fitness(grammar.spec_hash(spec))

    evolutions = []
    for config in EVOLUTIONS:
        found = genetic.evolve(fitness, genetic.GAConfig(**config))
        evolutions.append(
            {
                "config": config,
                "population": [[p["hash"], p["fitness"]] for p in found["population"]],
                "hall_of_fame": [[p["hash"], p["fitness"]] for p in found["hall_of_fame"]],
                "history": found["history"],
                "evaluations": found["evaluations"],
                "islands": found["islands"],
            }
        )
    return {
        "catalogue_version": grammar.catalog_version(),
        "mirrors": [grammar.mirror_spec(spec) for spec in strategies],
        "seeds": {mode: genetic._directional_seeds(mode) for mode in grammar.DIRECTION_MODES},  # noqa: SLF001
        "drawn": {"seed": GENERATOR_SEED + 2000, "strategies": drawn},
        "mutations": mutations,
        "crossovers": crossovers,
        "evolutions": evolutions,
    }


def _pareto() -> dict[str, Any]:
    """CryptoWorld's NSGA-II: fronts and crowding of SYNTHETIC sets, and whole searches."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    grammar = importlib.import_module("core.domain.services.strategy_spec")
    nsga = importlib.import_module("core.domain.services.strategy_nsga")
    rng = np.random.default_rng(PARETO_SEED)
    sets = []
    for shape in PARETO_SETS:
        size = (shape["points"], shape["objectives"])
        drawn = (
            rng.integers(0, shape["levels"], size=size).astype(float)
            if shape["levels"]
            else rng.random(size)
        )
        points = [tuple(float(v) for v in row) for row in drawn]
        fronts = nsga.fast_non_dominated_sort(points)
        crowding = []
        for front in fronts:
            distance = nsga.crowding_distance(front, points)
            crowding.append([_number(distance[i]) for i in front])
        sets.append(
            {
                **shape,
                "values": [list(row) for row in points],
                "fronts": fronts,
                "crowding": crowding,
            }
        )
    searches = []
    for case in PARETO_SEARCHES:
        kind = case["objectives"]
        tops: list[list[str]] = []

        def score(spec: dict[str, Any], kind: str = kind) -> tuple[float, ...]:
            return tuple(synthetic_objectives(kind, grammar.spec_hash(spec), spec))

        def telemetry(snapshot: dict[str, Any], tops: list[list[str]] = tops) -> None:
            tops.append([member["hash"] for member in snapshot["top"]])

        found = nsga.evolve_nsga(score, nsga.NSGAConfig(**case["config"]), telemetry)
        searches.append(
            {
                **case,
                "frontier": [
                    [p["hash"], [_number(v) for v in score(p["spec"])]] for p in found["pareto"]
                ],
                "history": found["history"],
                "tops": tops,
                "evaluations": found["evaluations"],
            }
        )
    return {"seed": PARETO_SEED, "sets": sets, "searches": searches}


def _book_family(rng: Any, family: int) -> dict[str, Any]:  # noqa: ANN401 - numpy's Generator
    """SYNTHETIC returns: three sources, noisy clones (some inverted), flat, short and late.

    Rounded to eight significant digits, so that both platforms read the very same numbers.
    """
    sources = [rng.normal(0, 0.01, BOOK_BARS) for _ in range(3)]
    series = list(sources)
    for k, noise in enumerate(BOOK_NOISE):
        sign = -1.0 if (k + family) % 4 == 0 else 1.0
        series.append(sign * sources[k % 3] + rng.normal(0, noise, BOOK_BARS))
    series.append(sources[0] * 0.0)  # it never traded
    series.append(sources[0][:15])  # too short to compare
    series.append(sources[1][:-30] + rng.normal(0, 0.003, BOOK_BARS - 30))  # fewer bars
    scores = [round(float(score), 3) for score in rng.normal(1.0, 0.5, len(series))]
    if family == 1:
        scores[4] = scores[1]  # a tie keeps its order
    return {
        "series": [[float(f"{v:.8g}") for v in s] for s in series],
        "scores": scores,
    }


def _book() -> dict[str, Any]:
    """CryptoWorld's decorrelated book of SYNTHETIC families of returns."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    strategies = importlib.import_module("core.application.use_cases.generate_strategies")
    rng = np.random.default_rng(BOOK_SEED)
    families = []
    for family in range(BOOK_FAMILIES):
        drawn = _book_family(rng, family)
        series = [np.asarray(s, dtype=float) for s in drawn["series"]]
        runs = []
        for threshold in BOOK_THRESHOLDS:
            passed = [
                {"spec_hash": str(i), "description": str(i), "fitness": score}
                for i, score in enumerate(drawn["scores"])
            ]
            kept, dropped = strategies.decorrelate_finalists(
                passed, lambda f, series=series: series[int(f["spec_hash"])], threshold
            )
            runs.append(
                {
                    "threshold": threshold,
                    "kept": [int(f["spec_hash"]) for f in kept],
                    "dropped": [
                        [
                            int(d["spec_hash"]),
                            int(d["correlated_with"]["kept_hash"]),
                            d["correlated_with"]["corr"],
                        ]
                        for d in dropped
                    ],
                    "variants": [[int(v["spec_hash"]) for v in f["variants"]] for f in kept],
                }
            )
        families.append({**drawn, "runs": runs})
    return {"seed": BOOK_SEED, "families": families}


def _calls(evaluation: Any) -> tuple[list[dict[str, Any]], Any]:  # noqa: ANN401 - modules
    """Log every backtest the retests run: its bars, Sharpe ratio, trades and prices.

    The retests backtest through ``strategy_evaluation._segment_backtest``; wrapping it records
    what each run gave (its trades are the very ones its own code made), so that the test can
    compare run by run, and the prices it was given (the sums of the noisy bars).
    """
    metrics = importlib.import_module("core.domain.services.backtest_metrics")
    spec = importlib.import_module("core.domain.services.strategy_spec")
    original = evaluation._segment_backtest  # noqa: SLF001 - CryptoWorld's own backtest
    log: list[dict[str, Any]] = []

    def logged(df: Any, strategy: dict[str, Any], costs: Any) -> Any:  # noqa: ANN401
        found = original(df, strategy, costs)
        trades = found["trades"]
        log.append(
            {
                "bars": len(df),
                "hash": spec.spec_hash(strategy),
                "sharpe": float(metrics.sharpe_ratio(found["bar_returns"], 365.0)),
                "trades": len(trades),
                "end_of_data": bool(trades) and trades[-1]["exit_reason"] == "end_of_data",
                "sums": [float(df[c].sum()) for c in ("open", "high", "low", "close")],
            }
        )
        return found

    evaluation._segment_backtest = logged  # noqa: SLF001
    return log, original


def _synthetic_retest_inputs(rng: Any) -> dict[str, Any]:  # noqa: ANN401 - numpy's Generator
    """SYNTHETIC trades, returns and closes, rounded so both platforms read the same numbers."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    trades = [
        [round(float(v), 2) for v in rng.normal(0.4, 4.0, case["trades"])] for case in SKIPPED_CASES
    ]
    returns = []
    for case in STABILITY_CASES:
        values = rng.normal(case.get("drift", 0.0), 0.01, case["bars"])
        if "spike" in case:
            values[case["spike"]] = 0.5  # one bar makes the profit
        returns.append([float(f"{v:.10g}") for v in values])
    closes = []
    for case in REGIME_CASES:
        calm, wild = rng.normal(0, 0.005, case["bars"]), rng.normal(0, 0.04, case["bars"])
        regime = (np.arange(case["bars"]) // 37) % 3  # calm, normal and wild stretches
        steps = np.where(regime == 0, calm, np.where(regime == 1, (calm + wild) / 2, wild))
        closes.append([float(f"{v:.10g}") for v in 100.0 * np.exp(np.cumsum(steps))])
    return {"trades": trades, "returns": returns, "closes": closes}


def _retests() -> dict[str, Any]:
    """CryptoWorld's retests: whole cascades on the daily candles, and their SYNTHETIC parts."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    evaluation: Any = importlib.import_module("core.domain.services.strategy_evaluation")
    regime = importlib.import_module("core.domain.services.regime")
    rng = np.random.default_rng(RETESTS_SEED)
    inputs = _synthetic_retest_inputs(rng)
    skipped = [
        {
            **case,
            "pnls": pnls,
            "result": evaluation.skip_trades_test(
                [{"pnl_pct": v} for v in pnls],
                **{k: case[k] for k in ("skip_pct", "n_runs", "seed") if k in case},
            ),
        }
        for case, pnls in zip(SKIPPED_CASES, inputs["trades"], strict=True)
    ]
    stability = [
        {
            **case,
            "returns": values,
            "result": regime.temporal_stability(values, case.get("n_buckets", 10)),
        }
        for case, values in zip(STABILITY_CASES, inputs["returns"], strict=True)
    ]
    regimes = []
    for case, close in zip(REGIME_CASES, inputs["closes"], strict=True):
        settings = {k: v for k, v in case.items() if k != "bars"}
        found = regime.detect_regimes(close, regime.RegimeConfig(**settings))
        regimes.append({**case, "closes": close, "result": found})
    strategies = json.loads(STRATEGIES_OUTPUT.read_text(encoding="utf-8"))["strategies"]
    candles = _candles()
    frame = candles.assign(timestamp=candles["open_time"])
    cascades = []
    for position in RETEST_STRATEGIES:
        spec = strategies[position]["spec"]
        log, original = _calls(evaluation)
        try:
            noise = evaluation.noise_test(frame.copy(), spec)
            noise_calls = log[:]
            log.clear()
            starting = evaluation.starting_bar_test(frame.copy(), spec)
            starting_calls = log[:]
            log.clear()
            sensitivity = evaluation.parameter_sensitivity(frame.copy(), spec)
            sensitivity_calls = log[:]
        finally:
            evaluation._segment_backtest = original  # noqa: SLF001
        full = original(frame.copy(), spec, None)
        cascade = evaluation.retest_cascade(frame.copy(), spec)
        labels = regime.detect_regimes(frame["close"].to_numpy(dtype=float))["labels"]
        cascades.append(
            {
                "strategy": position,
                "noise": noise,
                "noise_calls": noise_calls,
                "starting_bar": starting,
                "starting_calls": starting_calls,
                "skip_trades": cascade["skip_trades"],
                "pnls": [t["pnl_pct"] for t in full["trades"]],
                "parameter_sensitivity": sensitivity,
                "sensitivity_calls": sensitivity_calls,
                "temporal_stability": cascade["temporal_stability"],
                "by_regime": cascade["by_regime"],
                "bar_returns": [float(r) for r in full["bar_returns"]],
                "labels": labels,
                "checks": cascade["checks"],
                "survived": cascade["survived"],
            }
        )
    return {
        "seed": RETESTS_SEED,
        "candles": CANDLES,
        "skipped": skipped,
        "stability": stability,
        "regimes": regimes,
        "cascades": cascades,
    }


def _spp() -> dict[str, Any]:
    """CryptoWorld's SPP of each classic strategy on the daily candles, combination by combination.

    Its ``system_parameter_permutation`` backtests through ``run_backtest_full``; wrapping it
    records the parameters of each combination in the order of its grid and what each gave.
    """
    robustness: Any = importlib.import_module("core.domain.services.backtest_robustness")
    execution = importlib.import_module("core.domain.services.backtest_execution")
    metrics = importlib.import_module("core.domain.services.backtest_metrics")
    analysis = importlib.import_module("core.domain.services.technical_analysis_service")
    original = robustness.run_backtest_full
    log: list[dict[str, Any]] = []

    def logged(df: Any, strategy: str, **settings: Any) -> Any:  # noqa: ANN401
        found = original(df, strategy, **settings)
        trades = found["trades"]
        log.append(
            {
                "params": found["params"],
                "sharpe": float(metrics.sharpe_ratio(found["bar_returns"], 365.0)),
                "trades": len(trades),
                "end_of_data": bool(trades) and trades[-1]["exit_reason"] == "end_of_data",
            }
        )
        return found

    candles = _candles()
    frame = candles.assign(timestamp=candles["open_time"])
    commission, slippage = SPP_COSTS
    costs = execution.CostModel(commission_bps=commission, slippage_bps=slippage)
    cases = []
    robustness.run_backtest_full = logged
    try:
        for name in SPP_STRATEGIES:
            for points, cap in SPP_GRIDS:
                log.clear()
                result = robustness.system_parameter_permutation(
                    frame.copy(), name, grid_points=points, costs=costs, max_combos=cap
                )
                cases.append(
                    {
                        "strategy": name,
                        "space": analysis.strategy_param_space(name),
                        "points": points,
                        "max_combos": cap,
                        "calls": log[:],
                        "result": result,
                    }
                )
    finally:
        robustness.run_backtest_full = original
    return {"candles": CANDLES, "costs": list(SPP_COSTS), "cases": cases}


def _labeling(name: str, rng: Any) -> dict[str, Any]:  # noqa: ANN401 - numpy's Generator
    """CryptoWorld's volatility, triple barrier, uniqueness and meta-labels on some candles.

    Every bar is an entry once, and a sorted draw of them (some warming up, some near the end)
    another time.
    """
    labeling: Any = importlib.import_module("core.domain.services.labeling")
    candles = _candles(name)
    closes = candles["close"].to_numpy(dtype=float)
    size = len(candles)
    drawn = sorted(int(i) for i in rng.choice(size, size // LABELING_ENTRIES, replace=False))
    cases = []
    for profit, stop, horizon, window in LABELING_BARRIERS:
        config = labeling.BarrierConfig(profit, stop, horizon, window)
        for entries in (None, drawn):
            found = labeling.triple_barrier_labels(candles, entries, config)
            labels = found["labels"]
            meta = labeling.meta_label(labels)
            cases.append(
                {
                    "barriers": [profit, stop, horizon, window],
                    "entries": entries,
                    "labels": {key: [label[key] for label in labels] for key in LABEL_FIELDS},
                    "counts": found["counts"],
                    "uniqueness": [float(w) for w in labeling.average_uniqueness(labels, size)],
                    "meta": {key: meta[key] for key in ("y", "hit_rate")},
                }
            )
    return {
        "candles": name,
        "volatility": [
            {
                "window": window,
                "values": [_number(v) for v in labeling.realized_volatility(closes, window)],
            }
            for window in LABELING_WINDOWS
        ],
        "cases": cases,
    }


def _bet_sizes() -> list[dict[str, Any]]:
    """CryptoWorld's bet size of a grid of probabilities, for each fraction and floor."""
    labeling: Any = importlib.import_module("core.domain.services.labeling")
    probabilities = [round(0.05 * step, 2) for step in range(21)]
    return [
        {
            "max_fraction": fraction,
            "floor": floor,
            "probabilities": probabilities,
            "sizes": [labeling.bet_size(p, fraction, floor) for p in probabilities],
        }
        for fraction, floor in BET_SIZES
    ]


def _conformal() -> dict[str, Any]:
    """CryptoWorld's conformal sets on SYNTHETIC probabilities and outcomes, and its defaults."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    conformal: Any = importlib.import_module("core.domain.services.conformal")
    rng = np.random.default_rng(CONFORMAL_SEED)

    def draw(size: int, skill: float, step: float | None) -> tuple[list[float], list[int]]:
        labels = rng.integers(0, 2, size=size)
        noise = rng.normal(0.0, 0.15, size=size)
        probabilities = np.clip(0.5 + skill * (2 * labels - 1) + noise, 0.01, 0.99)
        if step is not None:
            probabilities = np.round(probabilities / step) * step
        return [float(p) for p in probabilities], [int(y) for y in labels]

    grid = [round(0.05 * step, 2) for step in range(21)]
    cases = []
    for calibration, later, alpha, skill, after, step in CONFORMAL_CASES:
        calibration_p, calibration_y = draw(calibration, skill, step)
        later_p, later_y = draw(later, after, step)
        scores = conformal.nonconformity(calibration_p, calibration_y)
        threshold = conformal.calibrate(scores, alpha=alpha)
        q_hat = threshold.get("q_hat")
        probabilities = [*grid, *sorted(set(later_p))[:20]]
        cases.append(
            {
                "alpha": alpha,
                "calibration": {"probabilities": calibration_p, "labels": calibration_y},
                "later": {"probabilities": later_p, "labels": later_y},
                "scores": [float(s) for s in scores],
                "threshold": {k: v for k, v in threshold.items() if k != "note"},
                "set_probabilities": probabilities,
                "sets": None
                if q_hat is None
                else [
                    {k: v for k, v in conformal.prediction_set(p, q_hat).items() if k != "note"}
                    for p in probabilities
                ],
                "coverage": None
                if q_hat is None
                else {
                    k: v
                    for k, v in conformal.coverage(later_p, later_y, q_hat).items()
                    if k != "note"
                },
                "adaptive": {
                    k: v
                    for k, v in conformal.AdaptiveConformal(alpha=alpha)
                    .run(later_p, later_y, scores)
                    .items()
                    if k != "note"
                },
            }
        )
    return {
        "defaults": {
            "alpha": conformal.DEFAULT_ALPHA,
            "gamma": conformal.DEFAULT_GAMMA,
            "min_calibration": conformal.MIN_CALIBRATION,
        },
        "cases": cases,
    }


def _incubation_curves(rng: Any) -> list[dict[str, Any]]:  # noqa: ANN401 - a Generator
    """SYNTHETIC equity curves, some with missing days, a repeated instant or a zero.

    Snapshots every quarter of an hour with three days missing and one instant twice, hourly
    ones, hourly ones that touch zero, and a single snapshot.
    """
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    start = 1_767_225_600_000  # 2026-01-01T00:00:00Z
    quarter, hour, day = 900_000, 3_600_000, 86_400_000

    def walk(count: int, scale: float) -> list[float]:
        shocks = rng.normal(0.0, scale, count)
        return [float(v) for v in 10_000.0 * np.exp(np.cumsum(shocks))]

    quarters = [start + i * quarter for i in range(40 * 96) if (i // 96) not in (5, 6, 17)]
    quarters.insert(500, quarters[500])  # the same instant twice: the later one counts
    hours = [start + 3 * day + i * hour for i in range(20 * 24)]
    touching = walk(10 * 24, 0.01)
    touching[100] = 0.0
    return [
        {"name": "quarters", "times": quarters, "equities": walk(len(quarters), 0.002)},
        {"name": "hours", "times": hours, "equities": walk(len(hours), 0.004)},
        {"name": "zero", "times": hours[: len(touching)], "equities": touching},
        {"name": "single", "times": [start], "equities": [10_000.0]},
    ]


def _incubation() -> dict[str, Any]:
    """CryptoWorld's incubation gate and paper decay rule on SYNTHETIC curves and figures."""
    import itertools  # noqa: PLC0415

    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    incubation: Any = importlib.import_module("core.domain.services.incubation")
    paper: Any = importlib.import_module("core.application.use_cases.paper_trading")
    rng = np.random.default_rng(INCUBATION_SEED)
    curves = []
    for curve in _incubation_curves(rng):
        found = incubation.daily_returns_from_curve(curve["times"], curve["equities"])
        curves.append({**curve, "daily_returns": [float(r) for r in found]})
    returns = {}
    for name, count, mean, deviation, fat in INCUBATION_RETURNS:
        shocks = rng.standard_t(3, count) / np.sqrt(3.0) if fat else rng.normal(0.0, 1.0, count)
        returns[name] = [float(mean + deviation * shock) for shock in shocks]
    policies = [incubation.IncubationPolicy(**changes) for changes in INCUBATION_POLICIES]
    evidence = [
        {
            "returns": name,
            "policy": index,
            **{
                k: v
                for k, v in incubation.statistical_evidence(values, policy).items()
                if k != "note"
            },
        }
        for name, values in returns.items()
        for index, policy in enumerate(policies)
    ]
    verdicts = []
    grid = itertools.product(
        INCUBATION_DAYS,
        INCUBATION_TRADES,
        INCUBATION_PNL,
        (False, True),
        ("short", "edge", "noise"),
    )
    for days, trades, pnl, decayed, name in grid:
        facts = incubation.IncubationFacts(
            days_running=days,
            trades_count=trades,
            realized_pnl=pnl,
            decayed=decayed,
            daily_returns=tuple(returns[name]),
        )
        for index, policy in enumerate(policies):
            verdict = incubation.evaluate(facts, policy)
            verdicts.append(
                {
                    "days": days,
                    "trades": trades,
                    "pnl": pnl,
                    "decayed": decayed,
                    "returns": name,
                    "policy": index,
                    **{k: verdict[k] for k in ("incubated", "checks", "missing")},
                    **{
                        k: verdict[k]
                        for k in ("days_remaining", "trades_remaining", "days_required")
                    },
                    "passes": verdict["statistical"]["passes"],
                }
            )
    decay = []
    for trades, drawdown, total, already in itertools.product(
        DECAY_TRADES, DECAY_DRAWDOWNS, DECAY_RETURNS, (False, True)
    ):
        account = types.SimpleNamespace(
            decayed=already,
            decayed_at=None,
            trades_count=trades,
            drawdown_pct=drawdown,
            total_return_pct=total,
        )
        changed = paper._check_decay(account, None)  # noqa: SLF001 - its own rule
        decay.append(
            {
                "trades": trades,
                "drawdown_pct": drawdown,
                "total_return_pct": total,
                "already": already,
                "changed": bool(changed),
                "decayed": bool(account.decayed),
            }
        )
    defaults = incubation.IncubationPolicy()
    return {
        "constants": {
            "min_daily_observations": incubation.MIN_DAILY_OBSERVATIONS,
            "runway_horizon_days": incubation.RUNWAY_HORIZON_DAYS,
            "decay_min_trades": paper._DECAY_MIN_TRADES,  # noqa: SLF001 - its own thresholds
            "decay_max_drawdown": paper._DECAY_MAX_DRAWDOWN,  # noqa: SLF001
            "decay_max_loss": paper._DECAY_MAX_LOSS,  # noqa: SLF001
        },
        "defaults": {
            "min_days": defaults.min_days,
            "min_trades": defaults.min_trades,
            "require_profitable": defaults.require_profitable,
            "reject_decayed": defaults.reject_decayed,
            "require_statistical": defaults.require_statistical,
            "min_psr": defaults.min_psr,
            "benchmark_sharpe": defaults.benchmark_sharpe,
        },
        "policies": list(INCUBATION_POLICIES),
        "curves": curves,
        "returns": returns,
        "evidence": evidence,
        "verdicts": verdicts,
        "decay": decay,
    }


def _importance() -> dict[str, Any]:
    """CryptoWorld's importance of groups of SYNTHETIC features, with a fixed linear rule."""
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    importance: Any = importlib.import_module("core.domain.services.feature_importance")
    rng = np.random.default_rng(IMPORTANCE_SEED)
    n = IMPORTANCE_ROWS
    a, b, c = rng.normal(size=n), rng.normal(size=n), rng.normal(size=n)
    noise = rng.normal(size=n)
    noise[rng.random(n) < 0.1] = np.nan  # noqa: PLR2004 - a tenth missing
    columns = (
        a,
        a + rng.normal(0, 0.3, n),
        a + rng.normal(0, 1.2, n),
        b,
        noise,
        np.ones(n),
        -b + rng.normal(0, 0.2, n),
        c,
    )
    rows = np.column_stack(columns)
    targets = (a + 0.5 * b - 0.3 * c + rng.normal(0, 0.8, n) > 0).astype(int)
    weights = np.array(IMPORTANCE_WEIGHTS)
    first = np.tile([1.0, -1.0], IMPORTANCE_BRIDGE_ROWS // 2)
    second = np.repeat([1.0, -1.0], 2)[np.arange(IMPORTANCE_BRIDGE_ROWS) % 4]
    bridge = np.column_stack([first, second, first + second])

    class Rule:
        def predict(self, x: Any) -> Any:  # noqa: ANN401 - CryptoWorld's arrays
            return (np.nan_to_num(x) @ weights > 0).astype(int)

    folds = np.array_split(np.arange(n), IMPORTANCE_FOLDS)
    names = list(IMPORTANCE_NAMES)
    cases = []
    for threshold in IMPORTANCE_THRESHOLDS:
        clusters = importance.cluster_columns(rows, threshold=threshold)
        drops = [
            importance.permutation_drops(Rule(), rows[f], targets[f], clusters).tolist()
            for f in folds
        ]
        cases.append(
            {
                "threshold": threshold,
                "clusters": clusters,
                "drops": drops,
                "importance": importance.aggregate_clusters(names, clusters, drops),
                "one_stretch": importance.aggregate_clusters(names, clusters, drops[:1]),
                "same_stretches": importance.aggregate_clusters(
                    names, clusters, [drops[0], drops[0]]
                ),
            }
        )
    return {
        "defaults": {
            "threshold": importance.CLUSTER_THRESHOLD,
            "permutations": importance.DEFAULT_PERMUTATIONS,
            "fdr": importance.DEFAULT_FDR,
        },
        "names": names,
        "weights": list(IMPORTANCE_WEIGHTS),
        "rows": [[None if math.isnan(v) else v for v in row] for row in rows.tolist()],
        "targets": targets.tolist(),
        "folds": [[int(i) for i in f] for f in folds],
        "correlations": importance._pairwise_abs_corr(rows).tolist(),  # noqa: SLF001
        "single_column": importance.cluster_columns(rows[:, :1]),
        "bridge_rows": bridge.tolist(),
        "bridges": [
            {"order": list(order), "clusters": importance.cluster_columns(bridge[:, order])}
            for order in IMPORTANCE_BRIDGE_ORDERS
        ],
        "cases": cases,
    }


def _direction(name: str) -> dict[str, Any]:
    """CryptoWorld's direction model on some candles, with what its models answered.

    scikit-learn changed how weights enter a forest's bootstrap in 1.9, so a newer one grows
    other trees from the same seed. What its ensemble answered on each test stretch and on the
    last bar, what its forest answered for the local drivers and the drops of its importance
    are recorded, and the test judges everything around them from these.
    """
    from sklearn.ensemble import (  # noqa: PLC0415 - only available in the throwaway environment
        RandomForestClassifier,
        VotingClassifier,
    )

    service: Any = importlib.import_module("core.domain.services.technical_analysis_service")
    importance: Any = importlib.import_module("core.domain.services.feature_importance")
    candles = _candles(name)
    features = service._build_prediction_features(candles)  # noqa: SLF001 - its own features
    voting = VotingClassifier.__dict__["predict_proba"]
    forest = RandomForestClassifier.predict_proba
    drops = importance.permutation_drops
    inside = [0]
    """Depth inside a call already recorded: what the ensemble asks its members is not."""
    cases = []
    for horizon in DIRECTION_HORIZONS:
        models: list[Any] = []
        answers: list[list[float]] = []
        trees: list[list[float]] = []
        dropped: list[list[float]] = []

        def answer(
            model: Any,  # noqa: ANN401 - scikit-learn's
            rows: Any,  # noqa: ANN401
            models: list[Any] = models,
            answers: list[list[float]] = answers,
        ) -> Any:  # noqa: ANN401
            inside[0] += 1
            try:
                found = voting.__get__(model, type(model))(rows)
            finally:
                inside[0] -= 1
            # Each model's first answer: kept by reference, as an id is reused once collected.
            if inside[0] == 0 and not any(seen is model for seen in models):
                models.append(model)
                answers.append([float(p) for p in found[:, 1]])
            return found

        def grow(model: Any, rows: Any, trees: list[list[float]] = trees) -> Any:  # noqa: ANN401
            found = forest(model, rows)
            if inside[0] == 0:
                trees.append([float(p) for p in found[:, 1]])
            return found

        def shuffle(*args: Any, dropped: list[list[float]] = dropped, **kwargs: Any) -> Any:  # noqa: ANN401
            inside[0] += 1
            try:
                found = drops(*args, **kwargs)
            finally:
                inside[0] -= 1
            dropped.append([float(v) for v in found])
            return found

        VotingClassifier.predict_proba = answer
        RandomForestClassifier.predict_proba = grow
        importance.permutation_drops = shuffle
        try:
            result = service.predict_price_direction(candles.copy(), horizon=horizon)
        finally:
            VotingClassifier.predict_proba = voting
            RandomForestClassifier.predict_proba = forest
            importance.permutation_drops = drops
        cases.append(
            {
                "horizon": horizon,
                "test_probabilities": answers[:-1],
                "last_probability": answers[-1][0],
                "drops": dropped,
                "forest": trees,
                "result": {key: value for key, value in result.items() if key != "elapsed_ms"},
            }
        )
    return {
        "candles": name,
        "features": {column: [_number(v) for v in features[column]] for column in features},
        "cases": cases,
    }


def _predictions(name: str) -> dict[str, Any]:
    """Where CryptoWorld resolves calls on some candles: the close its own ``_price_at`` takes.

    A call is resolved at the moment it was made plus ``horizon`` times its interval in
    minutes (``_INTERVAL_MINUTES``), on the first candle that opens at or after it.
    """
    import pandas as pd  # noqa: PLC0415 - only available in the throwaway environment

    track: Any = importlib.import_module("core.application.use_cases.track_predictions")
    candles = _candles(name)
    opens = [int(t) for t in candles["open_time"]]
    step = opens[1] - opens[0]
    interval = {3_600_000: "1h", 86_400_000: "1d"}[step]
    minutes = int(track._INTERVAL_MINUTES[interval])  # noqa: SLF001 - its own table
    frame = pd.DataFrame({"timestamp": candles["open_time"], "close": candles["close"]})
    called = sorted(
        {round(i * (len(opens) - 1) / (PREDICTION_CALLS - 1)) for i in range(PREDICTION_CALLS)}
    )
    cases = []
    for horizon in DIRECTION_HORIZONS:
        for position in called:
            for moment in PREDICTION_MOMENTS:
                made = opens[position] + round(moment * step)
                due = made + minutes * max(1, horizon) * 60_000
                when = pd.Timestamp(due, unit="ms", tz="UTC").to_pydatetime()
                price = track._price_at(frame, when)  # noqa: SLF001 - its own resolution
                cases.append(
                    {
                        "horizon": horizon,
                        "called": position,
                        "moment": moment,
                        "made": made,
                        "due": due,
                        "close": None if price is None else float(price),
                    }
                )
    return {"candles": name, "interval": interval, "minutes": minutes, "cases": cases}


def _monitoring() -> dict[str, Any]:
    """The fixed gaps and sample of CryptoWorld's drift monitor."""
    track: Any = importlib.import_module("core.application.use_cases.track_predictions")
    monitor = track.PredictionMonitoringUseCase
    return {
        "watch_gap": float(monitor._WATCH_GAP),  # noqa: SLF001 - its own thresholds
        "drift_gap": float(monitor._DRIFT_GAP),  # noqa: SLF001
        "min_resolved": int(monitor._MIN_RESOLVED),  # noqa: SLF001
    }


def _meta(name: str) -> dict[str, Any]:
    """CryptoWorld's market features and meta-model on some candles.

    Its forest's probabilities on the test trades are recorded: scikit-learn changed how
    weights enter a forest's bootstrap in 1.9, so a newer one grows other trees from the same
    seed, and the test judges everything around them from these.
    """
    labeling: Any = importlib.import_module("core.domain.services.labeling")
    meta_model: Any = importlib.import_module("core.domain.services.meta_model")
    meta_sizing: Any = importlib.import_module("core.domain.services.meta_sizing")
    candles = _candles(name)
    features = meta_sizing.market_features(candles)
    config = meta_model.MetaModelConfig()
    cases = []
    for barriers in META_BARRIERS:
        for stride in META_STRIDES:
            entries = list(range(0, len(candles), stride))
            found = labeling.triple_barrier_labels(
                candles, entries, labeling.BarrierConfig(*barriers)
            )
            labels = found["labels"]
            meta = labeling.meta_label(labels)
            trained = meta_model.train_meta_model(features, labels, config=config)
            rows, keep = meta_model._prepare(features, labels)  # noqa: SLF001 - its own rows
            probabilities = None
            if "model" in trained:
                split = int(len(keep) * (1.0 - config.test_fraction))
                probabilities = [
                    float(p) for p in trained["model"].predict_proba(rows[split:])[:, 1]
                ]
            cases.append(
                {
                    "barriers": list(barriers),
                    "stride": stride,
                    "t0": [label["t0"] for label in labels],
                    "t1": [label["t1"] for label in labels],
                    "y": meta["y"],
                    "weights": meta["sample_weights"],
                    "result": {
                        key: value
                        for key, value in trained.items()
                        if key not in ("model", "feature_names")
                    },
                    "probabilities": probabilities,
                }
            )
    return {
        "candles": name,
        "features": {column: [_number(v) for v in features[column]] for column in features.columns},
        "cases": cases,
    }


def _fitness() -> dict[str, Any]:
    """CryptoWorld's fitness of each strategy of the strategies fixture, on the daily candles."""
    evaluation = importlib.import_module("core.domain.services.strategy_evaluation")
    power = importlib.import_module("core.domain.services.generation_power")
    strategies = [
        case["spec"]
        for case in json.loads(STRATEGIES_OUTPUT.read_text(encoding="utf-8"))["strategies"]
    ]
    candles = _candles()
    frame = candles.assign(timestamp=candles["open_time"])
    cases = []
    for splits in FITNESS_SPLITS:
        least, target = power.fitness_trade_targets(splits)
        for position, spec in enumerate(strategies):
            found = evaluation.evaluate_fitness(
                frame.copy(),
                spec,
                n_splits=splits,
                ppy=365.0,
                min_trades=least,
                target_trades=target,
                parsimony=PARSIMONY,
            )
            terms = {term: found[term] for term in FITNESS_TERMS}
            cases.append({"strategy": position, "splits": splits, **terms})
    return {
        "candles": CANDLES,
        "parsimony": PARSIMONY,
        "targets": {str(s): list(power.fitness_trade_targets(s)) for s in range(1, 7)},
        "cases": cases,
    }


def _write_robustness_checks(fixture: dict[str, Any]) -> None:
    """Write the verdict's and the neighbours' fixtures, with the commit and versions."""
    verdict = {
        "purpose": "CryptoWorld's bias detectors and robustness verdict, for parity.",
        "source": [
            "core.domain.services.backtest_bias",
            "core.domain.services.backtest_report",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        **_verdict(),
    }
    VERDICT_OUTPUT.write_text(json.dumps(verdict, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(verdict['verdicts'])} verdicts and bias checks -> {VERDICT_OUTPUT}")  # noqa: T201
    neighbours = {
        "purpose": "CryptoWorld's neighbours of each strategy, for parity.",
        "source": "core.domain.services.strategy_spec.jitter_params",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "strategies": STRATEGIES_OUTPUT.name,
        **_neighbours(),
    }
    NEIGHBOURS_OUTPUT.write_text(json.dumps(neighbours, separators=(",", ":")) + "\n", "utf-8")
    drawn = sum(len(c["neighbours"]) for c in neighbours["cases"])
    print(f"{drawn} neighbours of {len(neighbours['cases'])} strategies -> {NEIGHBOURS_OUTPUT}")  # noqa: T201
    generator = {
        "purpose": "CryptoWorld's strategy generator and genetic search, for parity.",
        "source": [
            "core.domain.services.strategy_spec.random_spec",
            "core.domain.services.strategy_spec.mirror_spec",
            "core.domain.services.strategy_spec.catalog_version",
            "core.domain.services.strategy_generator",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "strategies": STRATEGIES_OUTPUT.name,
        "seed": GENERATOR_SEED,
        **_generator(),
    }
    GENERATOR_OUTPUT.write_text(json.dumps(generator, separators=(",", ":")) + "\n", "utf-8")
    steps = sum(len(case["chain"]) for case in generator["mutations"])
    print(f"{steps} mutations and {len(generator['evolutions'])} searches -> {GENERATOR_OUTPUT}")  # noqa: T201
    fitness = {
        "purpose": "CryptoWorld's fitness of a strategy and its trade targets, for parity.",
        "source": [
            "core.domain.services.strategy_evaluation.evaluate_fitness",
            "core.domain.services.generation_power.fitness_trade_targets",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "strategies": STRATEGIES_OUTPUT.name,
        **_fitness(),
    }
    FITNESS_OUTPUT.write_text(json.dumps(fitness, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(fitness['cases'])} fitness cases -> {FITNESS_OUTPUT}")  # noqa: T201
    pareto = {
        "purpose": "CryptoWorld's multi-objective search (NSGA-II), for parity.",
        "source": "core.domain.services.strategy_nsga",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        **_pareto(),
    }
    PARETO_OUTPUT.write_text(json.dumps(pareto, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(pareto['searches'])} Pareto searches -> {PARETO_OUTPUT}")  # noqa: T201
    book = {
        "purpose": "CryptoWorld's decorrelated book of finalists, for parity.",
        "source": "core.application.use_cases.generate_strategies.decorrelate_finalists",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        **_book(),
    }
    BOOK_OUTPUT.write_text(json.dumps(book, separators=(",", ":")) + "\n", "utf-8")
    runs = sum(len(family["runs"]) for family in book["families"])
    print(f"{runs} decorrelated books -> {BOOK_OUTPUT}")  # noqa: T201
    retests = {
        "purpose": "CryptoWorld's retest cascade, run by run, and its parts, for parity.",
        "source": [
            "core.domain.services.strategy_evaluation.retest_cascade",
            "core.domain.services.regime",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        **_retests(),
    }
    RETESTS_OUTPUT.write_text(json.dumps(retests, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(retests['cascades'])} retest cascades -> {RETESTS_OUTPUT}")  # noqa: T201
    spp = {
        "purpose": "CryptoWorld's System Parameter Permutation, combination by combination.",
        "source": "core.domain.services.backtest_robustness.system_parameter_permutation",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        **_spp(),
    }
    SPP_OUTPUT.write_text(json.dumps(spp, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(spp['cases'])} parameter permutations -> {SPP_OUTPUT}")  # noqa: T201
    import numpy as np  # noqa: PLC0415 - only available in the throwaway environment

    rng = np.random.default_rng(LABELING_SEED)
    labeling = {
        "purpose": "CryptoWorld's triple barrier and meta-labelling, for parity.",
        "source": "core.domain.services.labeling",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "seed": LABELING_SEED,
        "series": [_labeling(CANDLES, rng), _labeling(HOURLY, rng)],
        "bet_sizes": _bet_sizes(),
    }
    LABELING_OUTPUT.write_text(json.dumps(labeling, separators=(",", ":")) + "\n", "utf-8")
    entries = sum(len(c["labels"]["t0"]) for s in labeling["series"] for c in s["cases"])
    print(f"{entries} labelled entries -> {LABELING_OUTPUT}")  # noqa: T201
    meta = {
        "purpose": "CryptoWorld's market features and meta-model, for parity.",
        "source": [
            "core.domain.services.meta_sizing.market_features",
            "core.domain.services.meta_model.train_meta_model",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": {
            **fixture["versions"],
            "scikit-learn": importlib.metadata.version("scikit-learn"),
        },
        "series": [_meta(CANDLES), _meta(HOURLY)],
    }
    META_OUTPUT.write_text(json.dumps(meta, separators=(",", ":")) + "\n", "utf-8")
    trained = sum(c["probabilities"] is not None for s in meta["series"] for c in s["cases"])
    print(f"{trained} meta-models -> {META_OUTPUT}")  # noqa: T201
    conformal = {
        "purpose": "CryptoWorld's conformal prediction sets on SYNTHETIC data, for parity.",
        "source": "core.domain.services.conformal",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "seed": CONFORMAL_SEED,
        **_conformal(),
    }
    CONFORMAL_OUTPUT.write_text(json.dumps(conformal, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(conformal['cases'])} conformal cases -> {CONFORMAL_OUTPUT}")  # noqa: T201
    found = {
        "purpose": "CryptoWorld's importance of groups of SYNTHETIC features, for parity.",
        "source": "core.domain.services.feature_importance",
        "cryptoworld": fixture["cryptoworld"],
        "versions": {**fixture["versions"], "scipy": importlib.metadata.version("scipy")},
        "seed": IMPORTANCE_SEED,
        **_importance(),
    }
    IMPORTANCE_OUTPUT.write_text(json.dumps(found, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(found['cases'])} importance cases -> {IMPORTANCE_OUTPUT}")  # noqa: T201
    direction = {
        "purpose": "CryptoWorld's direction model and what its models answered, for parity.",
        "source": [
            "core.domain.services.technical_analysis_service.predict_price_direction",
            "core.domain.services.technical_analysis_service._build_prediction_features",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": {
            **fixture["versions"],
            "scipy": importlib.metadata.version("scipy"),
            "scikit-learn": importlib.metadata.version("scikit-learn"),
        },
        "series": [_direction(CANDLES), _direction(HOURLY)],
    }
    DIRECTION_OUTPUT.write_text(json.dumps(direction, separators=(",", ":")) + "\n", "utf-8")
    cases = sum(len(s["cases"]) for s in direction["series"])
    print(f"{cases} direction models -> {DIRECTION_OUTPUT}")  # noqa: T201
    _write_predictions(fixture)


def _write_predictions(fixture: dict[str, Any]) -> None:
    """Write where CryptoWorld resolves its calls, with the commit and versions."""
    predictions = {
        "purpose": "Where CryptoWorld resolves its calls, and its drift gaps, for parity.",
        "source": [
            "core.application.use_cases.track_predictions._price_at",
            "core.application.use_cases.track_predictions._INTERVAL_MINUTES",
            "core.application.use_cases.track_predictions.PredictionMonitoringUseCase",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "monitoring": _monitoring(),
        "series": [_predictions(CANDLES), _predictions(HOURLY)],
    }
    PREDICTIONS_OUTPUT.write_text(json.dumps(predictions, separators=(",", ":")) + "\n", "utf-8")
    cases = sum(len(s["cases"]) for s in predictions["series"])
    print(f"{cases} resolutions -> {PREDICTIONS_OUTPUT}")  # noqa: T201


def main(source: Path) -> int:
    """Evaluate CryptoWorld's indicators, patterns, structure and signals: the fixtures."""
    sys.path.insert(0, str(source))
    spec = importlib.import_module("core.domain.services.strategy_spec")
    registry: dict[str, dict[str, Any]] = spec._ALL  # noqa: SLF001 - CryptoWorld's registry
    candles = _candles()
    indicators = []
    for name, entry in registry.items():
        for params in _parameter_sets(entry.get("params", {})):
            values = entry["compute"](candles.copy(), params)
            indicators.append(
                {"name": name, "params": params, "values": [_number(v) for v in values]}
            )
    fixture = {
        "purpose": "Values of CryptoWorld's strategy indicators, for the parity tests.",
        "source": "core.domain.services.strategy_spec._ALL",
        "cryptoworld": f"JAVIIFDEEZ/CryptoWorld@{_commit(source)}",
        "versions": {
            package: importlib.metadata.version(package) for package in ("ta", "pandas", "numpy")
        },
        "candles": CANDLES,
        "open_times": [int(t) for t in candles["open_time"]],
        "indicators": indicators,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(fixture, indent=None, separators=(",", ":")) + "\n", "utf-8")
    print(f"{len(indicators)} indicator series over {len(candles)} candles -> {OUTPUT}")  # noqa: T201
    series = [_patterns(CANDLES), _patterns(HOURLY)]
    patterns = {
        "purpose": "Bars CryptoWorld's price patterns flag, for the parity tests.",
        "source": [
            "core.domain.services.price_patterns.PATTERNS",
            "core.domain.services.technical_analysis_service.detect_candle_patterns",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "series": series,
    }
    PATTERNS_OUTPUT.write_text(json.dumps(patterns, separators=(",", ":")) + "\n", "utf-8")
    cases = sum(len(entry["grammar"]) + len(entry["screen"]) for entry in series)
    print(f"{cases} pattern cases over {len(series)} series -> {PATTERNS_OUTPUT}")  # noqa: T201
    shapes = [_structure(CANDLES), _structure(HOURLY)]
    structure = {
        "purpose": "CryptoWorld's price structure as of many cuts, for the parity tests.",
        "source": [
            "core.domain.services.price_structure.support_resistance",
            "core.domain.services.price_structure.detect_divergences",
            "core.domain.services.confluence_service.calculate_fibonacci_levels",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "series": shapes,
    }
    STRUCTURE_OUTPUT.write_text(json.dumps(structure, separators=(",", ":")) + "\n", "utf-8")
    cuts = sum(len(s["levels"]) + len(s["divergences"]) + len(s["fibonacci"]) for s in shapes)
    print(f"{cuts} structure cases over {len(shapes)} series -> {STRUCTURE_OUTPUT}")  # noqa: T201
    read = [_signals(CANDLES), _signals(HOURLY)]
    signals = {
        "purpose": "CryptoWorld's signals dashboard and trend as of many cuts, for parity.",
        "source": [
            "core.domain.services.technical_analysis_service.calculate_signals_dashboard",
            "core.domain.services.confluence_service.classify_trend",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "series": read,
    }
    SIGNALS_OUTPUT.write_text(json.dumps(signals, separators=(",", ":")) + "\n", "utf-8")
    cuts = sum(len(s["panels"]) + len(s["trends"]) for s in read)
    print(f"{cuts} signal cases over {len(read)} series -> {SIGNALS_OUTPUT}")  # noqa: T201
    simulated = _backtests(CANDLES)
    backtest = {
        "purpose": "CryptoWorld's backtest engine in every scenario, for the parity tests.",
        "source": "core.domain.services.backtest_execution.simulate",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "seed": BACKTEST_SEED,
        **simulated,
    }
    BACKTEST_OUTPUT.write_text(json.dumps(backtest, separators=(",", ":")) + "\n", "utf-8")
    trades = sum(len(run["trades"]) for run in simulated["scenarios"])
    print(f"{trades} trades in {len(simulated['scenarios'])} scenarios -> {BACKTEST_OUTPUT}")  # noqa: T201
    compiled = _strategies()
    strategies = {
        "purpose": "CryptoWorld's strategies, their hashes and their signals, for parity.",
        "source": [
            "core.domain.services.strategy_spec.seed_specs",
            "core.domain.services.strategy_spec.random_spec",
            "core.domain.services.strategy_spec.spec_hash",
            "core.domain.services.strategy_spec.compile_sides",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        "seed": STRATEGY_SEED,
        **compiled,
    }
    STRATEGIES_OUTPUT.write_text(json.dumps(strategies, separators=(",", ":")) + "\n", "utf-8")
    count = len(compiled["strategies"])
    print(f"{count} strategies over {len(compiled['series'])} series -> {STRATEGIES_OUTPUT}")  # noqa: T201
    checks = _validation()
    validation = {
        "purpose": "CryptoWorld's significance tests and purged splits, for parity.",
        "source": [
            "core.domain.services.significance",
            "core.domain.services.purged_cv",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        **checks,
    }
    VALIDATION_OUTPUT.write_text(json.dumps(validation, separators=(",", ":")) + "\n", "utf-8")
    summary = f"{len(checks['sharpe'])} Sharpe cases and {len(checks['purged'])} splits"
    print(f"{summary} -> {VALIDATION_OUTPUT}")  # noqa: T201
    robustness = {
        "purpose": "CryptoWorld's robustness of a selection, for the parity tests.",
        "source": "core.domain.services.backtest_robustness",
        "cryptoworld": fixture["cryptoworld"],
        "versions": fixture["versions"],
        **_robustness(),
    }
    ROBUSTNESS_OUTPUT.write_text(json.dumps(robustness, separators=(",", ":")) + "\n", "utf-8")
    print(f"robustness diagnostics -> {ROBUSTNESS_OUTPUT}")  # noqa: T201
    _write_robustness_checks(fixture)
    _write_incubation(fixture)
    return 0


def _write_incubation(fixture: dict[str, Any]) -> None:
    """Write CryptoWorld's incubation gate and decay rule, with the commit and versions."""
    incubated = {
        "purpose": "CryptoWorld's incubation gate and paper decay rule, for parity.",
        "source": [
            "core.domain.services.incubation",
            "core.application.use_cases.paper_trading._check_decay",
        ],
        "cryptoworld": fixture["cryptoworld"],
        "versions": {**fixture["versions"], "scipy": importlib.metadata.version("scipy")},
        "seed": INCUBATION_SEED,
        **_incubation(),
    }
    INCUBATION_OUTPUT.write_text(json.dumps(incubated, separators=(",", ":")) + "\n", "utf-8")
    cases = len(incubated["verdicts"]) + len(incubated["evidence"]) + len(incubated["decay"])
    print(f"{cases} incubation cases -> {INCUBATION_OUTPUT}")  # noqa: T201


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="CryptoWorld's backend/src folder")
    sys.exit(main(parser.parse_args().source.resolve()))
