"""A strategy's whole parameter space, not its best point: System Parameter Permutation (ADR-0064).

CryptoWorld's ``system_parameter_permutation`` (Dave Walton's SPP), checked against its own
output. An optimiser returns the best of what it tried, and that maximum carries the luck of
the sample; the **median** over the whole parameter space does not, since nobody picked it
for being good. The gap between the best and the median measures how much of the result
came from having hit the parameter: an edge does about as well across the neighbourhood and
the gap is small; an overfit strategy lives on a narrow peak and the gap is large.

* :func:`parameter_grid`: ``points`` evenly spaced values of each parameter (whole ones
  rounded and without repeats) and every combination of them, or a sample of them when
  there are more than ``max_combos``, drawn without building the product: a strategy of
  the grammar can have millions of combinations.
* :func:`parameter_spread`: what the Sharpe ratios of the combinations say (median,
  quartile, 5th percentile, share positive, the best and the gap to it).

Three differences from CryptoWorld, on purpose:

* **The sample of a large space is drawn at random** (with a seed): distinct combinations,
  each of the grid as likely. CryptoWorld's regular stride through the product
  (:attr:`Subsample.REGULAR`, kept for the parity) moves the deeper parameters in lockstep:
  with ten parameters of four values and 120 combinations, the third, fifth, seventh and
  ninth are always equal. Its median is then that of a diagonal of the space, not of the
  space.
* **A combination that did not trade** has no Sharpe ratio: it counts among the combinations
  and is not positive, but it is no zero in the median. CryptoWorld counts it as a zero.
* **Where the best is zero**, the share of it that is optimism is undefined (``None``), where
  CryptoWorld publishes a zero.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = [
    "GRID_POINTS",
    "MAX_COMBOS",
    "GridAxis",
    "ParameterGrid",
    "ParameterSpread",
    "Subsample",
    "parameter_grid",
    "parameter_spread",
]

GRID_POINTS: Final = 4
"""Values of each parameter, from the low end of its range to the high one."""
MAX_COMBOS: Final = 120
"""Most combinations backtested (CryptoWorld's robustness suite): past a point, more of them
add no precision to a median."""
_FLAT: Final = 1e-9


class Subsample(StrEnum):
    """How the combinations of a space larger than the cap are chosen."""

    RANDOM = "random"
    """Distinct combinations drawn at random, each of the grid as likely (the default)."""
    REGULAR = "regular"
    """CryptoWorld's: the one at ``int(i * size / max_combos)`` of the product, for each
    ``i``. It moves the deeper parameters in lockstep."""


@dataclass(frozen=True, slots=True)
class GridAxis:
    """One parameter of the space: its range and whether it is a whole number.

    Raises:
        ValueError: A range that is not finite or whose low end is above the high one.
    """

    name: str
    low: float
    high: float
    integer: bool = False

    def __post_init__(self) -> None:
        if not (math.isfinite(self.low) and math.isfinite(self.high)) or self.low > self.high:
            raise ValueError(f"{self.name}: the range [{self.low}, {self.high}] is not a range")

    def values(self, points: int) -> tuple[float, ...]:
        """``points`` evenly spaced values; whole ones rounded, sorted and without repeats."""
        spaced = np.linspace(self.low, self.high, points)
        if self.integer:
            return tuple(sorted({round(float(v)) for v in spaced}))
        return tuple(float(v) for v in spaced)


@dataclass(frozen=True, slots=True)
class ParameterGrid:
    """The combinations of a parameter space that are backtested.

    Attributes:
        axes: The parameters, in the order of each combination's values.
        values: The values of each parameter.
        combos: Each combination, as the value of each parameter.
        size: Combinations of the whole space.
    """

    axes: tuple[GridAxis, ...]
    values: tuple[tuple[float, ...], ...]
    combos: tuple[tuple[float, ...], ...]
    size: int

    @property
    def truncated(self) -> bool:
        """Whether the space had more combinations than were kept."""
        return len(self.combos) < self.size


def _combo(values: Sequence[Sequence[float]], position: int) -> tuple[float, ...]:
    """The combination at ``position`` of the product, the last parameter changing fastest."""
    found: list[float] = []
    for axis in reversed(values):
        position, digit = divmod(position, len(axis))
        found.append(axis[digit])
    return tuple(reversed(found))


def _drawn(values: Sequence[Sequence[float]], count: int, seed: int) -> list[tuple[int, ...]]:
    """``count`` distinct combinations at random, as the index of each value.

    A value of each parameter is drawn at a time, so no position in a huge product is needed;
    they come back in the product's order.
    """
    rng = np.random.default_rng(seed)
    found: set[tuple[int, ...]] = set()
    while len(found) < count:
        found.add(tuple(int(rng.integers(len(axis))) for axis in values))
    return sorted(found)


def parameter_grid(
    axes: Sequence[GridAxis],
    points: int = GRID_POINTS,
    max_combos: int = MAX_COMBOS,
    *,
    subsample: Subsample | str = Subsample.RANDOM,
    seed: int = 42,
) -> ParameterGrid:
    """The grid of SPP: ``points`` values of each parameter, every combination of them.

    With more combinations than ``max_combos``, ``max_combos`` of them: drawn at random
    (distinct, each as likely, in the product's order), or CryptoWorld's regular stride
    (see :class:`Subsample`).

    Args:
        axes: The parameters, at least one.
        points: Values of each, at least two.
        max_combos: Most combinations kept, at least one.
        subsample: How they are chosen when the space has more.
        seed: Seed of the random draw: the same seed, the same combinations.

    Raises:
        ValueError: No parameters, fewer than two points or fewer than one combination, or
            another way to subsample.
    """
    if not axes:
        raise ValueError("a parameter space needs at least one parameter")
    if points < 2:  # noqa: PLR2004 - a grid needs both ends
        raise ValueError(f"a grid needs at least two points per parameter, got {points}")
    if max_combos < 1:
        raise ValueError(f"max_combos must be at least one, got {max_combos}")
    way = Subsample(subsample)
    values = tuple(axis.values(points) for axis in axes)
    size = math.prod(len(v) for v in values)
    if size <= max_combos:
        combos = tuple(_combo(values, position) for position in range(size))
    elif way is Subsample.REGULAR:
        step = size / max_combos
        combos = tuple(_combo(values, int(i * step)) for i in range(max_combos))
    else:
        combos = tuple(
            tuple(axis[digit] for axis, digit in zip(values, digits, strict=True))
            for digits in _drawn(values, max_combos, seed)
        )
    return ParameterGrid(axes=tuple(axes), values=values, combos=combos, size=size)


@dataclass(frozen=True, slots=True)
class ParameterSpread:
    """What the Sharpe ratios of a parameter space say.

    Attributes:
        sharpes: Annualised Sharpe ratio of each combination; ``None`` where it did not trade.
        best_index: Position of the best combination (the first, on a tie).
    """

    sharpes: tuple[float | None, ...]
    best_index: int

    @property
    def _measured(self) -> np.ndarray:
        return np.array([s for s in self.sharpes if s is not None], dtype=np.float64)

    @property
    def combos(self) -> int:
        """Combinations, those that did not trade included."""
        return len(self.sharpes)

    @property
    def untraded(self) -> int:
        """Combinations that never traded: they have no Sharpe ratio."""
        return sum(1 for s in self.sharpes if s is None)

    @property
    def best(self) -> float:
        """Sharpe ratio of the best combination: what an optimiser would report."""
        best = self.sharpes[self.best_index]
        assert best is not None  # noqa: S101 - parameter_spread picks a measured one
        return best

    @property
    def median(self) -> float:
        """Median Sharpe ratio: the estimate nobody picked for being good."""
        return float(np.median(self._measured))

    @property
    def p25(self) -> float:
        """Lower quartile of the Sharpe ratios."""
        return float(np.percentile(self._measured, 25))

    @property
    def p5(self) -> float:
        """5th percentile of the Sharpe ratios."""
        return float(np.percentile(self._measured, 5))

    @property
    def positive_share(self) -> float:
        """Share of the combinations with a positive Sharpe ratio (an untraded one is not)."""
        return float((self._measured > 0).sum() / self.combos)

    @property
    def gap(self) -> float:
        """The best less the median: what hitting the parameter adds, not the edge."""
        return self.best - self.median

    @property
    def optimism(self) -> float | None:
        """The gap as a share of the best's size; ``None`` if the best is zero."""
        return None if abs(self.best) <= _FLAT else self.gap / abs(self.best)


def parameter_spread(sharpes: Sequence[float | None]) -> ParameterSpread | None:
    """What the Sharpe ratios of the combinations of a parameter space say.

    Args:
        sharpes: Annualised Sharpe ratio of each combination, in the grid's order; ``None``
            for one that never traded.

    Returns:
        The spread, or ``None`` with fewer than two measured: one value has no median to
        set against.

    Raises:
        ValueError: A Sharpe ratio that is not finite.
    """
    found = tuple(None if s is None else float(s) for s in sharpes)
    measured = [(i, s) for i, s in enumerate(found) if s is not None]
    if any(not math.isfinite(s) for _, s in measured):
        raise ValueError("every Sharpe ratio must be finite (None where it did not trade)")
    if len(measured) < 2:  # noqa: PLR2004 - a median needs company
        return None
    best_index = max(measured, key=lambda pair: (pair[1], -pair[0]))[0]
    return ParameterSpread(sharpes=found, best_index=best_index)
