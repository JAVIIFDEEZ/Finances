"""The neighbours of a strategy: its parameters nudged, its structure kept (ADR-0055).

CryptoWorld's ``jitter_params``, checked against its own output: every number of a strategy
moves by up to a tenth of its search range, at random, and nothing else changes. The windows
and settings of its indicators and patterns, a pattern's lookback, its barriers, its sizing
and its regime's ADX move; its conditions, operators, thresholds and slopes do not, since
changing them would make it another strategy, not a neighbour.

What neighbours measure is **parameter sensitivity**: whether the result depends on having
hit the exact parameter. A strategy with an edge does about as well next door; an overfit one
lives on a narrow peak. They are *not* the trials of a search: near copies have nearly the
same Sharpe ratio, so a deflated Sharpe over them is optimistic by construction. Pass the
search's own trials when there are any.

The draws follow CryptoWorld's order (blocks, then conditions, then each parameter as the
catalogue lists it; barriers stops first and the exit by time last), so that the same seed
gives the same neighbours on both platforms. One difference: a negated pattern keeps the
lookback its negation needs (:data:`MIN_NEGATED_LOOKBACK`), which CryptoWorld's own rule asks
for and its jitter forgets; the draw is made all the same, so the next ones do not move.
"""

from __future__ import annotations

import copy
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final

from investinglab.analytics.patterns import PATTERNS
from investinglab.analytics.search.grammar import MIN_NEGATED_LOOKBACK, StrategySpec
from investinglab.analytics.technical import CATALOGUE

if TYPE_CHECKING:
    from collections.abc import Mapping

    import numpy as np

    from investinglab.analytics.technical.catalogue import Parameter

__all__ = [
    "JITTER",
    "PATTERN_LOOKBACK_RANGE",
    "REGIME_ADX_RANGE",
    "RISK_RANGES",
    "SIZING_FRACTION_RANGE",
    "SIZING_RISK_PCT_RANGE",
    "jittered",
    "neighbour",
]

JITTER: Final = 0.1
"""How far a parameter moves: up to this share of its search range, either way."""

RISK_RANGES: Final[Mapping[str, tuple[float, float]]] = MappingProxyType(
    {  # in the order CryptoWorld draws them: the stops, their multiples, the exit by time
        "stop_loss_pct": (0.02, 0.15),
        "take_profit_pct": (0.03, 0.30),
        "trailing_stop_pct": (0.03, 0.20),
        "atr_stop_mult": (1.5, 4.0),
        "atr_target_mult": (1.5, 6.0),
        "max_bars": (5, 60),
    }
)
"""Search range of each barrier (CryptoWorld's)."""

SIZING_FRACTION_RANGE: Final = (0.25, 1.0)
SIZING_RISK_PCT_RANGE: Final = (0.01, 0.05)
REGIME_ADX_RANGE: Final = (15.0, 35.0)
PATTERN_LOOKBACK_RANGE: Final = (1, 8)
_SEPARATION: Final = 0.05
"""How far a real parameter moves to keep two legs apart: half the jitter."""


def _moved(rng: np.random.Generator, value: float, low: float, high: float) -> float:
    """``value`` plus a uniform draw within a tenth of the range, kept inside it."""
    span = (high - low) * JITTER
    return float(min(high, max(low, value + rng.uniform(-span, span))))


def _parameter(rng: np.random.Generator, parameter: Parameter, value: float) -> float:
    """An indicator's parameter moved: a whole step for a window, a real one otherwise."""
    low, high = parameter.low, parameter.high
    if parameter.integer:
        step = max(1, round((high - low) * JITTER))
        return int(min(high, max(low, int(value) + int(rng.integers(-step, step + 1)))))
    span = (high - low) * JITTER
    return round(float(min(high, max(low, float(value) + float(rng.uniform(-span, span))))), 2)


def _leg(rng: np.random.Generator, leg: dict[str, Any]) -> None:
    declared = CATALOGUE[leg["indicator"]].parameters
    for name, value in leg.get("params", {}).items():
        leg["params"][name] = _parameter(rng, declared[name], value)


def _separate(a: dict[str, Any], b: dict[str, Any]) -> None:
    """Move the second leg one step off the first if the jitter made them equal."""
    if a["indicator"] != b["indicator"] or a.get("params") != b.get("params"):
        return
    declared = CATALOGUE[b["indicator"]].parameters
    for name, value in b.get("params", {}).items():
        low, high = declared[name].low, declared[name].high
        if declared[name].integer:
            b["params"][name] = int(value + 1) if value + 1 <= high else int(value - 1)
        else:
            step = round((high - low) * _SEPARATION, 2)
            b["params"][name] = (
                round(value + step, 2) if value + step <= high else round(value - step, 2)
            )
        break


def _pattern(rng: np.random.Generator, condition: dict[str, Any], *, negations: bool) -> None:
    declared = PATTERNS[condition["pattern"]].parameters
    for name, value in condition.get("params", {}).items():
        parameter = declared[name]
        moved = _moved(rng, value, parameter.low, parameter.high)
        condition["params"][name] = round(moved) if parameter.integer else round(moved, 2)
    low, high = PATTERN_LOOKBACK_RANGE
    if negations and condition.get("negate"):  # CryptoWorld's jitter forgets its own rule
        low = max(low, MIN_NEGATED_LOOKBACK)
    lookback = int(condition.get("lookback", 1)) + int(rng.integers(-1, 2))
    condition["lookback"] = int(min(high, max(low, lookback)))


def _barriers(rng: np.random.Generator, data: dict[str, Any]) -> None:
    risk = data.get("risk")
    if risk:
        for name in [n for n in RISK_RANGES if n in risk]:
            moved = _moved(rng, risk[name], *RISK_RANGES[name])
            risk[name] = round(moved) if name == "max_bars" else round(moved, 3)
    sizing = data.get("sizing")
    if sizing and sizing.get("mode") == "fraction":
        sizing["fraction"] = round(_moved(rng, sizing["fraction"], *SIZING_FRACTION_RANGE), 3)
    elif sizing and sizing.get("mode") == "risk":
        sizing["risk_pct"] = round(_moved(rng, sizing["risk_pct"], *SIZING_RISK_PCT_RANGE), 4)
    if data.get("regime"):
        data["regime"]["adx_min"] = round(
            _moved(rng, data["regime"]["adx_min"], *REGIME_ADX_RANGE), 1
        )


def neighbour(spec: StrategySpec, rng: np.random.Generator) -> StrategySpec:
    """A neighbour of ``spec``: each of its numbers moved by up to a tenth of its range.

    Args:
        spec: The strategy.
        rng: The generator the draws come from: the same seed, the same neighbours.
    """
    return StrategySpec.from_dict(jittered(spec.to_dict(), rng))


def jittered(
    data: Mapping[str, Any], rng: np.random.Generator, *, negations: bool = True
) -> dict[str, Any]:
    """:func:`neighbour` on a strategy's JSON form.

    Args:
        data: The strategy, as :meth:`StrategySpec.to_dict` writes it.
        rng: The generator the draws come from.
        negations: Keep the lookback a negated pattern needs. Without it, the lookback moves
            as CryptoWorld's jitter moves it, and may break the negation's rule: the genetic
            search then discards the mutation, as CryptoWorld's does.
    """
    out = copy.deepcopy(dict(data))
    for name in ("entry", "exit", "short_entry", "short_exit"):
        if not isinstance(out.get(name), dict):
            continue
        for condition in out[name]["conditions"]:
            if condition["type"] == "pattern":
                _pattern(rng, condition, negations=negations)
            elif condition["type"] in {"threshold", "slope"}:
                _leg(rng, condition)
            else:  # cross and compare: two legs
                _leg(rng, condition["a"])
                _leg(rng, condition["b"])
                _separate(condition["a"], condition["b"])
    _barriers(rng, out)
    return out
