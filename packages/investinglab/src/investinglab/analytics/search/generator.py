"""Random strategies, their mirror and the space they are drawn from (ADR-0059).

CryptoWorld's generator, checked against its own output: the same seed draws the same
strategies on both platforms, so that a search can be repeated on either and its trials
counted the same way.

* :func:`random_spec` draws a legal strategy: one to three conditions per block, of the
  five kinds (thresholds 28 %, crosses 20 %, comparisons 20 %, slopes 12 %, patterns 20 %),
  15 % of those that allow it negated, optional barriers, sizing and regime filter. Each
  number is drawn within its **search range**
  (:class:`~investinglab.analytics.technical.catalogue.Parameter`), which bounds what the
  generator explores, not what a strategy may say.
* :func:`in_search_space` says whether a strategy lies within those ranges: what the
  genetic search keeps (:mod:`~investinglab.analytics.search.genetic`).
* :func:`mirror` turns a strategy's logic around (``RSI < 30`` becomes ``RSI > 70``), and
  :func:`seeds` uses it to point the classics at the side a search explores. A mirror is a
  starting point, never the short side of a strategy: a reversal upwards is not a reversal
  downwards, and the search judges a seed like any other strategy.
* :func:`catalogue_version` fingerprints the search space: two runs with the same seed are
  comparable only over the same catalogue.

The draws follow CryptoWorld's order, call for call (``draw_*`` return the JSON form, which
the genetic operators edit in place).
"""

from __future__ import annotations

import copy
import hashlib
import json
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final

from investinglab.analytics.backtest import SizingMode
from investinglab.analytics.patterns import MIRRORS, PATTERNS
from investinglab.analytics.search.classics import CLASSICS
from investinglab.analytics.search.grammar import (
    MAX_CONDITIONS,
    MIN_NEGATED_LOOKBACK,
    Combine,
    ConditionKind,
    Operator,
    PatternCondition,
    StrategyDirection,
    StrategySpec,
    Threshold,
)
from investinglab.analytics.search.neighbours import (
    PATTERN_LOOKBACK_RANGE,
    REGIME_ADX_RANGE,
    RISK_RANGES,
    SIZING_FRACTION_RANGE,
    SIZING_RISK_PCT_RANGE,
)
from investinglab.analytics.technical import CATALOGUE

if TYPE_CHECKING:
    from collections.abc import Mapping

    import numpy as np

    from investinglab.analytics.search.grammar import Condition, Leg
    from investinglab.analytics.technical.catalogue import Parameter

__all__ = [
    "AUTO_DIRECTIONS",
    "GRAMMAR_PATTERNS",
    "K_OF_N_FROM",
    "LEVELS",
    "NEGATABLE",
    "OPERATORS",
    "OSCILLATORS",
    "SLOPE_BARS_RANGE",
    "UNDIRECTED",
    "SearchDirection",
    "catalogue_version",
    "draw_block",
    "draw_condition",
    "draw_direction",
    "draw_pattern",
    "draw_regime",
    "draw_risk",
    "draw_sizing",
    "in_search_space",
    "mirror",
    "mirror_data",
    "negatable",
    "random_spec",
    "sample_parameters",
    "seeds",
]

type Data = dict[str, Any]


class SearchDirection(StrEnum):
    """Which side of the market a search explores."""

    LONG = "long"
    SHORT = "short"
    BOTH = "both"
    AUTO = "auto"
    """Every side: each strategy's direction is drawn, and evolves like any other gene."""


AUTO_DIRECTIONS: Final[Mapping[StrategyDirection, float]] = MappingProxyType(
    {StrategyDirection.LONG: 0.375, StrategyDirection.SHORT: 0.375, StrategyDirection.BOTH: 0.25}
)
"""How :attr:`SearchDirection.AUTO` draws a direction.

Long and short weigh the same: the generator has no view on where the market goes. Both ways
weighs less, since it has twice the blocks, twice the freedom to fit the same history: it is
the family most easily overfit, and must earn its place on fitness, not in the draw.
"""

SLOPE_BARS_RANGE: Final = (2, 10)
"""Bars a slope looks back over (CryptoWorld's search range)."""

OSCILLATORS: Final = tuple(name for name, entry in CATALOGUE.items() if entry.threshold)
LEVELS: Final = tuple(name for name, entry in CATALOGUE.items() if entry.threshold is None)
GRAMMAR_PATTERNS: Final = tuple(name for name, entry in PATTERNS.items() if entry.grammar)
"""The patterns the grammar draws from (the screen's own candles are not in it)."""

NEGATABLE: Final = (
    ConditionKind.THRESHOLD,
    ConditionKind.COMPARE,
    ConditionKind.SLOPE,
    ConditionKind.PATTERN,
)
"""Kinds of condition with an informative "off" (a cross is an event: not crossing is the
rule, and a negated cross would be a condition true almost always)."""

UNDIRECTED: Final = frozenset({"ADX", "ATR_PCT", "VOLRATIO"})
"""Oscillators that measure strength, not a side: ``ADX > 25`` mirrored is ``ADX > 25``."""

OPERATORS: Final[Mapping[ConditionKind, tuple[str, str]]] = MappingProxyType(
    {
        ConditionKind.THRESHOLD: (Operator.GT.value, Operator.LT.value),
        ConditionKind.CROSS: (Operator.CROSS_ABOVE.value, Operator.CROSS_BELOW.value),
        ConditionKind.COMPARE: (Operator.ABOVE.value, Operator.BELOW.value),
        ConditionKind.SLOPE: (Operator.RISING.value, Operator.FALLING.value),
    }
)
"""The two operators of each kind of condition that has one (a pattern has none)."""
_ROLLS: Final = (0.28, 0.48, 0.68, 0.80)
"""Where a draw stops being a threshold, a cross, a comparison and a slope (then a pattern)."""
K_OF_N_FROM: Final = 3
"""Conditions a block needs for "k of n": with two, it is an ``OR`` or an ``AND``."""
_NEGATED: Final = 0.15
_K_OF_N: Final = 0.2
_RISK_ROLLS: Final = (0.35, 0.55, 0.72, 0.85)
"""Where a draw of barriers stops being none, a stop, a trailing stop and a stop in ATRs."""
_TARGET: Final = 0.6
_BY_TIME: Final = 0.3
_TARGET_SPREAD: Final = (1.2, 2.5)
"""The triple barrier's target, in multiples of its stop."""
_SIZING_ROLLS: Final = (0.5, 0.8)
_NO_REGIME: Final = 0.65
_TOLERANCE: Final = 1e-9


# ── Drawing: the JSON form, in CryptoWorld's order ─────────────────


def sample_parameters(declared: Mapping[str, Parameter], rng: np.random.Generator) -> Data:
    """A value for each parameter within its search range: whole, or real to two decimals."""
    values: Data = {}
    for name, parameter in declared.items():
        if parameter.integer:
            values[name] = int(rng.integers(int(parameter.low), int(parameter.high) + 1))
        else:
            values[name] = round(float(rng.uniform(parameter.low, parameter.high)), 2)
    return values


def _leg(name: str, rng: np.random.Generator) -> Data:
    return {"indicator": name, "params": sample_parameters(CATALOGUE[name].parameters, rng)}


def _threshold(rng: np.random.Generator) -> Data:
    name = str(rng.choice(OSCILLATORS))
    entry = CATALOGUE[name]
    assert entry.threshold is not None  # noqa: S101 - an oscillator by construction
    low, high = entry.threshold
    return {
        "type": str(ConditionKind.THRESHOLD),
        **_leg(name, rng),
        "op": str(rng.choice(OPERATORS[ConditionKind.THRESHOLD])),
        "threshold": round(float(rng.uniform(low, high)), 2),
    }


def _two_levels(kind: ConditionKind, rng: np.random.Generator) -> Data:
    a = str(rng.choice(LEVELS))
    b = str(rng.choice([name for name in LEVELS if name != a]))
    return {
        "type": str(kind),
        "a": _leg(a, rng),
        "b": _leg(b, rng),
        "op": str(rng.choice(OPERATORS[kind])),
    }


def _slope(rng: np.random.Generator) -> Data:
    name = str(rng.choice(tuple(CATALOGUE)))
    low, high = SLOPE_BARS_RANGE
    return {
        "type": str(ConditionKind.SLOPE),
        **_leg(name, rng),
        "op": str(rng.choice(OPERATORS[ConditionKind.SLOPE])),
        "bars": int(rng.integers(low, high + 1)),
    }


def draw_pattern(rng: np.random.Generator) -> Data:
    """A pattern condition: an event, with a window for it to hold (1 to 8 bars).

    Without the window, two patterns joined with ``AND`` would almost never hold on the same
    bar, and the search would discard the family as barren rather than as bad.
    """
    name = str(rng.choice(GRAMMAR_PATTERNS))
    low, high = PATTERN_LOOKBACK_RANGE
    return {
        "type": str(ConditionKind.PATTERN),
        "pattern": name,
        "params": sample_parameters(PATTERNS[name].parameters, rng),
        "lookback": int(rng.integers(low, high + 1)),
    }


def negatable(condition: Mapping[str, Any]) -> bool:
    """Whether a condition (in its JSON form) has an informative "off" to negate."""
    if condition["type"] not in NEGATABLE:
        return False
    if condition["type"] == ConditionKind.PATTERN:
        return int(condition.get("lookback", 1)) >= MIN_NEGATED_LOOKBACK
    return True


def draw_condition(rng: np.random.Generator) -> Data:
    """A legal condition of any kind, negated 15 % of the time where that says something."""
    roll = rng.random()
    if roll < _ROLLS[0]:
        condition = _threshold(rng)
    elif roll < _ROLLS[1]:
        condition = _two_levels(ConditionKind.CROSS, rng)
    elif roll < _ROLLS[2]:
        condition = _two_levels(ConditionKind.COMPARE, rng)
    elif roll < _ROLLS[3]:
        condition = _slope(rng)
    else:
        condition = draw_pattern(rng)
    if rng.random() < _NEGATED and negatable(condition):
        condition["negate"] = True
    return condition


def draw_block(rng: np.random.Generator) -> Data:
    """A block of one to three conditions, joined with ``AND``, ``OR`` or "k of n".

    "k of n" is drawn only with three conditions or more: with two, it is an ``OR`` or an
    ``AND`` written another way, and the same strategy would hash two ways.
    """
    n = int(rng.integers(1, MAX_CONDITIONS + 1))
    conditions = [draw_condition(rng) for _ in range(n)]
    if n >= K_OF_N_FROM and rng.random() < _K_OF_N:
        return {
            "combine": str(Combine.K_OF_N),
            "k": int(rng.integers(2, n)),
            "conditions": conditions,
        }
    return {
        "combine": str(rng.choice((Combine.AND.value, Combine.OR.value))),
        "conditions": conditions,
    }


def _uniform(rng: np.random.Generator, name: str, digits: int) -> float:
    low, high = RISK_RANGES[name]
    return round(float(rng.uniform(low, high)), digits)


def _bars(rng: np.random.Generator) -> int:
    low, high = RISK_RANGES["max_bars"]
    return int(rng.integers(int(low), int(high) + 1))


def draw_risk(rng: np.random.Generator) -> Data | None:
    """Barriers, or ``None`` (35 % of the time).

    A stop (with a target 60 % of the time), a trailing stop, a stop in ATRs, or the triple
    barrier; any but the last with an exit by time 30 % of the time.
    """
    roll = rng.random()
    none, stop, trailing, atr = _RISK_ROLLS
    if roll < none:
        return None
    risk: Data = {}
    if roll < stop:
        risk["stop_loss_pct"] = _uniform(rng, "stop_loss_pct", 3)
        if rng.random() < _TARGET:
            risk["take_profit_pct"] = _uniform(rng, "take_profit_pct", 3)
    elif roll < trailing:
        risk["trailing_stop_pct"] = _uniform(rng, "trailing_stop_pct", 3)
    elif roll < atr:
        risk["atr_stop_mult"] = _uniform(rng, "atr_stop_mult", 2)
    else:  # the triple barrier: a target wider than the stop, and a horizon
        multiple = _uniform(rng, "atr_stop_mult", 2)
        low, high = RISK_RANGES["atr_target_mult"]
        risk["atr_stop_mult"] = multiple
        target = multiple * rng.uniform(*_TARGET_SPREAD)
        risk["atr_target_mult"] = round(float(min(high, max(low, target))), 2)
        risk["max_bars"] = _bars(rng)
        return risk
    if rng.random() < _BY_TIME:
        risk["max_bars"] = _bars(rng)
    return risk


def draw_sizing(rng: np.random.Generator) -> Data | None:
    """A sizing, or ``None`` for all the equity (half the time).

    A fraction of the equity 30 % of the time, a risk per trade 20 %.
    """
    roll = rng.random()
    none, fraction = _SIZING_ROLLS
    if roll < none:
        return None
    if roll < fraction:
        low, high = SIZING_FRACTION_RANGE
        return {"mode": "fraction", "fraction": round(float(rng.uniform(low, high)), 3)}
    low, high = SIZING_RISK_PCT_RANGE
    return {"mode": "risk", "risk_pct": round(float(rng.uniform(low, high)), 4)}


def draw_regime(rng: np.random.Generator) -> Data | None:
    """A minimum ADX to enter (35 % of the time), or ``None``."""
    if rng.random() < _NO_REGIME:
        return None
    low, high = REGIME_ADX_RANGE
    return {"adx_min": round(float(rng.uniform(low, high)), 1)}


def draw_direction(
    rng: np.random.Generator, search: SearchDirection | str = SearchDirection.LONG
) -> StrategyDirection:
    """The direction of a new strategy: the search's, or drawn if it explores every side."""
    search = SearchDirection(search)
    if search is not SearchDirection.AUTO:
        return StrategyDirection(search.value)
    roll = float(rng.random())
    cumulative = 0.0
    for direction, weight in AUTO_DIRECTIONS.items():
        cumulative += weight
        if roll < cumulative:
            return direction
    return StrategyDirection.BOTH


def random_spec(
    rng: np.random.Generator, search: SearchDirection | str = SearchDirection.LONG
) -> StrategySpec:
    """A random legal strategy, CryptoWorld's ``random_spec``.

    Args:
        rng: Where the draws come from: the same seed, the same strategies.
        search: The side the search explores; :attr:`SearchDirection.AUTO` draws it. A strategy
            that trades both ways gets two sides drawn apart, not one and its mirror.
    """
    direction = draw_direction(rng, search)
    data: Data = {"entry": draw_block(rng), "exit": draw_block(rng)}
    if direction is not StrategyDirection.LONG:
        data["direction"] = str(direction)
    if direction is StrategyDirection.BOTH:
        data["short_entry"] = draw_block(rng)
        data["short_exit"] = draw_block(rng)
    for name, draw in (("risk", draw_risk), ("sizing", draw_sizing), ("regime", draw_regime)):
        found = draw(rng)
        if found:
            data[name] = found
    return StrategySpec.from_dict(data)


# ── The search space ───────────────────────────────────────────────


def _within(value: float, low: float, high: float, *, tolerance: float = 0.0) -> bool:
    return low - tolerance <= value <= high + tolerance


def _parameters_within(
    declared: Mapping[str, Parameter], values: Mapping[str, float], *, tolerance: float
) -> bool:
    return all(
        _within(values[name], p.low, p.high, tolerance=tolerance) for name, p in declared.items()
    )


def _leg_within(leg: Leg) -> bool:
    return _parameters_within(leg.entry.parameters, leg.params, tolerance=0.0)


def _condition_within(condition: Condition) -> bool:
    if isinstance(condition, PatternCondition):
        return (
            condition.entry.grammar
            and _parameters_within(
                condition.entry.parameters, condition.params, tolerance=_TOLERANCE
            )
            and _within(condition.lookback, *PATTERN_LOOKBACK_RANGE)
        )
    if not all(_leg_within(leg) for leg in condition.legs):
        return False
    if isinstance(condition, Threshold):
        assert condition.leg.entry.threshold is not None  # noqa: S101 - an oscillator's
        return _within(condition.threshold, *condition.leg.entry.threshold, tolerance=_TOLERANCE)
    bars = getattr(condition, "bars", None)
    return bars is None or _within(bars, *SLOPE_BARS_RANGE)


def in_search_space(spec: StrategySpec) -> bool:
    """Whether every number of ``spec`` lies within its search range.

    CryptoWorld's ``validate_spec``: parameters, thresholds, slopes, windows, barriers,
    sizing and regime. The grammar takes any value in a parameter's domain; the search keeps
    to the ranges it draws from, so that what it finds is what it was asked to explore.
    """
    if not all(_condition_within(c) for c in spec.conditions):
        return False
    if spec.risk is not None:
        for name, (low, high) in RISK_RANGES.items():
            value = getattr(spec.risk, name)
            if value is not None and not _within(value, low, high, tolerance=_TOLERANCE):
                return False
    if spec.sizing is not None:
        if spec.sizing.mode is SizingMode.FRACTION:
            value, (low, high) = spec.sizing.fraction, SIZING_FRACTION_RANGE
        else:
            value, (low, high) = spec.sizing.risk_pct, SIZING_RISK_PCT_RANGE
        if not _within(value, low, high, tolerance=_TOLERANCE):
            return False
    return spec.regime is None or _within(
        spec.regime.adx_min, *REGIME_ADX_RANGE, tolerance=_TOLERANCE
    )


def catalogue_version() -> str:
    """A fingerprint of the search space, CryptoWorld's ``catalog_version``.

    Its indicators and patterns with their ranges, and the grammar's operators and limits:
    the same seed over another catalogue draws other strategies, so a run records the
    version it ran over, and two runs compare only if theirs are equal.
    """

    def ranges(declared: Mapping[str, Parameter]) -> dict[str, list[Any]]:
        return {
            name: (
                ["int", int(p.low), int(p.high)]
                if p.integer
                else ["float", float(p.low), float(p.high)]
            )
            for name, p in declared.items()
        }

    blocks = {
        name: {
            "params": ranges(entry.parameters),
            "threshold": list(entry.threshold) if entry.threshold else None,
        }
        for name, entry in sorted(CATALOGUE.items())
    }
    patterns = {name: ranges(PATTERNS[name].parameters) for name in sorted(GRAMMAR_PATTERNS)}
    payload = {
        "blocks": blocks,
        "patterns": patterns,
        "ops": {
            **{str(kind): [str(op) for op in ops] for kind, ops in OPERATORS.items()},
            "slope_bars": list(SLOPE_BARS_RANGE),
            "combines": [str(combine) for combine in Combine],
            "pattern_lookback": list(PATTERN_LOOKBACK_RANGE),
            "negatable": [str(kind) for kind in NEGATABLE],
            "min_negatable_lookback": MIN_NEGATED_LOOKBACK,
        },
        "max_conditions": MAX_CONDITIONS,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return f"{len(CATALOGUE)}b{len(GRAMMAR_PATTERNS)}p-{digest[:12]}"


# ── The mirror and the seeds ───────────────────────────────────────


def _mirrored(condition: Mapping[str, Any]) -> Data:
    """The opposite condition: the same indicators and parameters, the other side."""
    out = copy.deepcopy(dict(condition))
    kind = ConditionKind(out["type"])
    if kind is ConditionKind.PATTERN:
        out["pattern"] = MIRRORS.get(out["pattern"], out["pattern"])  # neutral ones stay
    elif kind is ConditionKind.THRESHOLD:
        threshold = CATALOGUE[out["indicator"]].threshold
        if out["indicator"] not in UNDIRECTED and threshold is not None:
            low, high = threshold  # the same point, measured from the other end
            out["threshold"] = round(float(low + high - out["threshold"]), 2)
            out["op"] = _flipped(kind, out["op"])
    elif kind is not ConditionKind.SLOPE or out["indicator"] not in UNDIRECTED:
        out["op"] = _flipped(kind, out["op"])
    return out


def _flipped(kind: ConditionKind, op: str) -> str:
    first, second = OPERATORS[kind]
    return second if op == first else first


def mirror_data(data: Mapping[str, Any]) -> Data:
    """:func:`mirror` on the JSON form."""
    out = copy.deepcopy(dict(data))
    for name in ("entry", "exit", "short_entry", "short_exit"):
        if isinstance(data.get(name), dict):
            out[name]["conditions"] = [_mirrored(c) for c in data[name]["conditions"]]
    return out


def mirror(spec: StrategySpec) -> StrategySpec:
    """The opposite logic, with the same structure: CryptoWorld's ``mirror_spec``.

    A threshold reflects within its oscillator's range (``RSI < 30`` over 15-85 becomes
    ``RSI > 70``), a cross, a comparison and a slope turn their operator, and a pattern
    becomes its mirror (:data:`~investinglab.analytics.patterns.MIRRORS`). What has no
    opposite stays: the neutral patterns (a doji, a CRT) and the oscillators of strength
    (:data:`UNDIRECTED`). The direction, barriers, sizing and regime do not change.
    """
    return StrategySpec.from_dict(mirror_data(spec.to_dict()))


def seeds(search: SearchDirection | str = SearchDirection.LONG) -> tuple[StrategySpec, ...]:
    """The classics, pointed at the side a search explores (CryptoWorld's seeds).

    The classics are long. A search for shorts starts from their mirrors; one for both ways
    from each classic with its mirror as the short side; one over every side from the
    classics as they are, and lets mutation take them elsewhere.
    """
    search = SearchDirection(search)
    classics = [spec.to_dict() for spec in CLASSICS.values()]
    if search is SearchDirection.SHORT:
        found = [{**mirror_data(s), "direction": str(StrategyDirection.SHORT)} for s in classics]
    elif search is SearchDirection.BOTH:
        found = []
        for classic in classics:
            mirrored = mirror_data(classic)
            found.append(
                {
                    **copy.deepcopy(classic),
                    "direction": str(StrategyDirection.BOTH),
                    "short_entry": mirrored["entry"],
                    "short_exit": mirrored["exit"],
                }
            )
    else:
        found = classics
    return tuple(StrategySpec.from_dict(data) for data in found)
