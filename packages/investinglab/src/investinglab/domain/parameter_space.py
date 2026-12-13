"""The whole parameter space of a strategy of the grammar, backtested: SPP (ADR-0064).

CryptoWorld's ``system_parameter_permutation`` runs on its five classic strategies, each with
the ranges it declares. A strategy of the grammar declares none, so its space is the one the
Laboratory searches (:func:`parameter_axes`): every number the generator draws, within the
range it draws it from.

* The parameters of each indicator it reads, within the catalogue's range. Two readings with
  the same parameters move together: they are one indicator read twice (the line and the
  signal of a MACD, the two Bollinger bands, the same RSI to enter and to leave), or two the
  strategy chose alike.
* Each oscillator's threshold, each slope's bars and each pattern's parameters and window
  (a negated pattern keeps the window its negation needs).
* Its barriers, its sizing and its regime's ADX.

:func:`parameter_permutation` backtests the grid of that space
(:func:`~investinglab.analytics.validation.parameter_grid`) with the same market as the
strategy and sets the median Sharpe ratio against the best and against the strategy's own:
how much of its result came from having hit the parameters. A combination the grammar or the
backtest refuses (the same leg twice in a cross...) is no strategy: it is counted apart and
nowhere else. One that never traded has no Sharpe ratio: it counts, and is not positive.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

import numpy as np

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.analytics.patterns import PATTERNS
from investinglab.analytics.search import (
    MIN_NEGATED_LOOKBACK,
    PATTERN_LOOKBACK_RANGE,
    REGIME_ADX_RANGE,
    RISK_RANGES,
    SIZING_FRACTION_RANGE,
    SIZING_RISK_PCT_RANGE,
    SLOPE_BARS_RANGE,
    StrategySpec,
)
from investinglab.analytics.technical import CATALOGUE
from investinglab.analytics.validation import (
    GRID_POINTS,
    MAX_COMBOS,
    GridAxis,
    ParameterGrid,
    ParameterSpread,
    Subsample,
    parameter_grid,
    parameter_spread,
)
from investinglab.domain.strategy import backtest_strategy

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    import pandas as pd

    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.costs import MarketCosts
    from investinglab.domain.series import PriceSeries

__all__ = [
    "ParameterPermutation",
    "SpecAxis",
    "parameter_axes",
    "parameter_permutation",
    "with_values",
]

type JsonPath = tuple[str | int, ...]
"""Where a number is written in a strategy's JSON form (:meth:`StrategySpec.to_dict`)."""

_BLOCKS: Final = ("entry", "exit", "short_entry", "short_exit")
_WHOLE: Final = frozenset({"max_bars"})


@dataclass(frozen=True, slots=True)
class SpecAxis:
    """A number of a strategy: the range it is searched over and where it is written.

    Attributes:
        axis: Its name (``entry.0.RSI.window``, ``risk.stop_loss_pct``...), range and
            whether it is a whole number.
        value: Its value in the strategy.
        paths: Where it is written in the strategy's JSON form: more than one where two
            readings share it.
    """

    axis: GridAxis
    value: float
    paths: tuple[JsonPath, ...]


class _Space:
    """The axes of a strategy as they are found, readings with the same parameters together."""

    def __init__(self) -> None:
        self.axes: list[SpecAxis] = []
        self._readings: dict[tuple[Any, ...], list[int]] = {}

    def add(
        self, name: str, low: float, high: float, value: float, path: JsonPath, *, whole: bool
    ) -> None:
        self.axes.append(SpecAxis(GridAxis(name, low, high, whole), float(value), (path,)))

    def leg(self, prefix: str, leg: Mapping[str, Any], path: JsonPath) -> None:
        params = leg.get("params") or {}
        if not params:
            return
        declared = CATALOGUE[leg["indicator"]].parameters
        key = tuple(
            (n, params[n], declared[n].low, declared[n].high, declared[n].integer) for n in params
        )
        shared = self._readings.get(key)
        if shared is not None:  # the same reading: its axes get one more place
            for position, name in zip(shared, params, strict=True):
                found = self.axes[position]
                paths = (*found.paths, (*path, "params", name))
                self.axes[position] = SpecAxis(found.axis, found.value, paths)
            return
        self._readings[key] = list(range(len(self.axes), len(self.axes) + len(params)))
        for name, value in params.items():
            p = declared[name]
            label = f"{prefix}.{leg['indicator']}.{name}"
            self.add(label, p.low, p.high, value, (*path, "params", name), whole=p.integer)


def _condition(space: _Space, prefix: str, condition: Mapping[str, Any], path: JsonPath) -> None:
    kind = condition["type"]
    if kind == "pattern":
        declared = PATTERNS[condition["pattern"]].parameters
        for name, value in (condition.get("params") or {}).items():
            p = declared[name]
            label = f"{prefix}.{condition['pattern']}.{name}"
            space.add(label, p.low, p.high, value, (*path, "params", name), whole=p.integer)
        low, high = PATTERN_LOOKBACK_RANGE
        if condition.get("negate"):
            low = max(low, MIN_NEGATED_LOOKBACK)
        lookback = condition.get("lookback", 1)
        space.add(f"{prefix}.lookback", low, high, lookback, (*path, "lookback"), whole=True)
        return
    if kind in {"cross", "compare"}:
        space.leg(f"{prefix}.a", condition["a"], (*path, "a"))
        space.leg(f"{prefix}.b", condition["b"], (*path, "b"))
        return
    space.leg(prefix, condition, path)
    if kind == "threshold":
        threshold = CATALOGUE[condition["indicator"]].threshold
        assert threshold is not None  # noqa: S101 - the grammar thresholds oscillators only
        bottom, top = threshold  # real, where the windows and bars are whole
        value = condition["threshold"]
        space.add(f"{prefix}.threshold", bottom, top, value, (*path, "threshold"), whole=False)
    else:  # a slope
        low, high = SLOPE_BARS_RANGE
        space.add(f"{prefix}.bars", low, high, condition["bars"], (*path, "bars"), whole=True)


def parameter_axes(spec: StrategySpec) -> tuple[SpecAxis, ...]:
    """Every number of ``spec`` the Laboratory searches, with its range (see the module).

    In the strategy's order: its blocks and their conditions, each indicator's parameters as
    the catalogue lists them, then its barriers (the stops first, the exit by time last), its
    sizing and its regime.
    """
    data = spec.to_dict()
    space = _Space()
    for block in _BLOCKS:
        if block not in data:
            continue
        for index, condition in enumerate(data[block]["conditions"]):
            _condition(space, f"{block}.{index}", condition, (block, "conditions", index))
    for name, (low, high) in RISK_RANGES.items():
        if name in data.get("risk", {}):
            value = data["risk"][name]
            space.add(f"risk.{name}", low, high, value, ("risk", name), whole=name in _WHOLE)
    sizing = data.get("sizing")
    if sizing is not None:
        field = "fraction" if sizing["mode"] == "fraction" else "risk_pct"
        low, high = SIZING_FRACTION_RANGE if field == "fraction" else SIZING_RISK_PCT_RANGE
        space.add(f"sizing.{field}", low, high, sizing[field], ("sizing", field), whole=False)
    if "regime" in data:
        low, high = REGIME_ADX_RANGE
        value = data["regime"]["adx_min"]
        space.add("regime.adx_min", low, high, value, ("regime", "adx_min"), whole=False)
    return tuple(space.axes)


def with_values(
    spec: StrategySpec, axes: Sequence[SpecAxis], values: Sequence[float]
) -> StrategySpec:
    """``spec`` with each axis set to its value, everything else as it was.

    Raises:
        ValueError: As many values as axes are needed, and the grammar must accept the
            result (a cross of a leg with itself, a value outside a parameter's domain...).
    """
    if len(values) != len(axes):
        raise ValueError(f"{len(axes)} axes need as many values, got {len(values)}")
    data = copy.deepcopy(spec.to_dict())
    for found, value in zip(axes, values, strict=True):
        number: float = round(value) if found.axis.integer else float(value)
        for path in found.paths:
            target: Any = data
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = number
    return StrategySpec.from_dict(data)


@dataclass(frozen=True, slots=True)
class ParameterPermutation:
    """A strategy's parameter space, backtested combination by combination (ADR-0064).

    Attributes:
        axes: The numbers that move, with their ranges.
        grid: The combinations backtested.
        accepted: Position in the grid of each combination that is a strategy.
        strategies: Each of those strategies.
        sharpes: Annualised Sharpe ratio of each; ``None`` where it never traded.
        observed: The strategy's own, as it was given.
        spread: What the Sharpe ratios say; ``None`` with fewer than two measured.
    """

    axes: tuple[SpecAxis, ...]
    grid: ParameterGrid
    accepted: tuple[int, ...]
    strategies: tuple[StrategySpec, ...]
    sharpes: tuple[float | None, ...]
    observed: float | None
    spread: ParameterSpread | None

    @property
    def refused(self) -> int:
        """Combinations the grammar or the backtest refused: no strategy, counted apart."""
        return len(self.grid.combos) - len(self.accepted)

    @property
    def best(self) -> StrategySpec | None:
        """The combination with the best Sharpe ratio: what an optimiser would keep."""
        return None if self.spread is None else self.strategies[self.spread.best_index]

    @property
    def observed_gap(self) -> float | None:
        """The strategy's own Sharpe ratio less the median: what its parameters add."""
        if self.observed is None or self.spread is None:
            return None
        return self.observed - self.spread.median

    @property
    def observed_percentile(self) -> float | None:
        """Share of the measured combinations below the strategy: where it stands."""
        measured = np.array([s for s in self.sharpes if s is not None], dtype=np.float64)
        if self.observed is None or measured.size == 0:
            return None
        return float((measured < self.observed).mean())


def _sharpe(result: BacktestResult) -> float | None:
    found = result.significance().sharpe
    return None if found is None else found.point


def parameter_permutation(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    axes: Sequence[SpecAxis] | None = None,
    points: int = GRID_POINTS,
    max_combos: int = MAX_COMBOS,
    subsample: Subsample | str = Subsample.RANDOM,
    seed: int = 42,
    progress: Callable[[float], None] | None = None,
) -> ParameterPermutation | None:
    """Backtest the grid of ``strategy``'s parameter space: SPP (ADR-0064).

    Each combination is backtested as the strategy is, with the same costs, capital,
    funding, borrow and first bar to trade; the median of their Sharpe ratios is the
    estimate nobody picked for being good.

    Args:
        series: The prices.
        strategy: The strategy.
        costs: The costs of every backtest.
        initial_capital: Capital of every backtest.
        funding: A perpetual's funding rates, as :func:`backtest_strategy` takes them.
        borrow: The borrow rates of a short.
        trade_from: The first bar to trade (the bars before only warm the indicators).
        axes: The numbers that move; those of :func:`parameter_axes` if ``None``.
        points: Values of each number, from the low end of its range to the high one.
        max_combos: Most combinations backtested.
        subsample: How they are chosen from a larger grid: at random, or CryptoWorld's
            regular stride (:class:`~investinglab.analytics.validation.Subsample`).
        seed: Seed of the random draw.
        progress: Called with the share of the combinations done.

    Returns:
        The permutation, or ``None`` if the strategy has no number to move.

    Raises:
        DomainError: As :func:`backtest_strategy`, for the strategy as it was given.
        ValueError: Fewer than two points or fewer than one combination.
    """
    found = parameter_axes(strategy) if axes is None else tuple(axes)
    if not found:
        return None

    def run(spec: StrategySpec) -> float | None:
        return _sharpe(
            backtest_strategy(
                series,
                spec,
                costs=costs,
                initial_capital=initial_capital,
                funding=funding,
                borrow=borrow,
                trade_from=trade_from,
            )
        )

    observed = run(strategy)
    grid = parameter_grid(
        [a.axis for a in found], points, max_combos, subsample=subsample, seed=seed
    )
    accepted: list[int] = []
    strategies: list[StrategySpec] = []
    sharpes: list[float | None] = []
    for position, combo in enumerate(grid.combos):
        try:
            spec = with_values(strategy, found, combo)
            sharpe = run(spec)
        except ValueError:  # the grammar's or the backtest's (a DomainError): no strategy
            pass
        else:
            accepted.append(position)
            strategies.append(spec)
            sharpes.append(sharpe)
        if progress is not None:
            progress((position + 1) / len(grid.combos))
    return ParameterPermutation(
        axes=found,
        grid=grid,
        accepted=tuple(accepted),
        strategies=tuple(strategies),
        sharpes=tuple(sharpes),
        observed=observed,
        spread=parameter_spread(sharpes),
    )
