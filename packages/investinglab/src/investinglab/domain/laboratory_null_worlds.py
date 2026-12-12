"""How often the whole Laboratory approves a strategy where there is nothing to find (ADR-0060).

The verdict's false positive rate (:mod:`investinglab.domain.null_worlds`) is measured on the
strategies it is given. The Laboratory chooses its own: it searches hundreds of them, puts the
best through the verdict and keeps the robust. Its error is the error of the whole procedure,
and only running the whole procedure on worlds without edge measures it.

The unit is the **run**, as in CryptoWorld's experiment of 6 August: a run on a null world is a
false positive when the gate calls any strategy robust, because there was nothing to find.
The holdout is reported apart (a *validated* strategy is a robust one that also earned on the
holdout): it is a second defence, and a run it rescues is still a run whose gate was wrong.

The worlds are SYNTHETIC by construction (:func:`~investinglab.domain.null_worlds.null_series`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.analytics.validation import NullWorld, wilson_interval
from investinglab.domain.errors import DomainError
from investinglab.domain.laboratory import Standing, laboratory
from investinglab.domain.null_worlds import FALSE_POSITIVE_LIMIT, null_series

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from investinglab.analytics.validation import Interval
    from investinglab.domain.laboratory import LaboratoryConfig
    from investinglab.domain.series import PriceSeries

__all__ = [
    "LaboratoryFalsePositives",
    "LaboratoryRun",
    "laboratory_null_run",
]


@dataclass(frozen=True, slots=True)
class LaboratoryRun:
    """One Laboratory on one null world.

    Attributes:
        world: How the world was built.
        tried: Strategies the search backtested (its *N*).
        gated: Candidates the gate tested.
        robust: Candidates the gate called robust: false positives, every one.
        validated: Robust candidates that also earned on the holdout.
    """

    world: NullWorld
    tried: int
    gated: int
    robust: int
    validated: int

    @property
    def false_positive(self) -> bool:
        """Whether the gate called anything robust."""
        return self.robust > 0


def laboratory_null_run(
    series: PriceSeries,
    kind: NullWorld | str,
    *,
    config: LaboratoryConfig,
    seed: int | Sequence[int],
    costs: CostModel = NO_COSTS,
) -> LaboratoryRun:
    """Build a null world of ``series`` and run the Laboratory on it.

    Args:
        series: The real series the world is built from.
        kind: How the world is built.
        config: The Laboratory's settings (a preset).
        seed: Seed of the world.
        costs: What each order costs: none by default, the kindest world for a strategy.

    Raises:
        DomainError: As :func:`null_series` and :func:`laboratory`.
    """
    world = NullWorld(kind)
    found = laboratory(
        null_series(series, world, rng=np.random.default_rng(seed)), config=config, costs=costs
    )
    standings = [f.standing for f in found.gated]
    return LaboratoryRun(
        world=world,
        tried=found.tried,
        gated=len(found.gated),
        robust=sum(s is not Standing.REJECTED for s in standings),
        validated=sum(s is Standing.VALIDATED for s in standings),
    )


@dataclass(frozen=True, slots=True)
class LaboratoryFalsePositives:
    """How often the Laboratory approved something on worlds without edge.

    Attributes:
        preset: The name of the settings it ran with.
        runs: Each run.
    """

    preset: str
    runs: tuple[LaboratoryRun, ...]

    @classmethod
    def of(cls, preset: str, runs: Iterable[LaboratoryRun]) -> LaboratoryFalsePositives:
        """The measure of ``runs``.

        Raises:
            DomainError: No run.
        """
        found = tuple(runs)
        if not found:
            raise DomainError("Measure at least one run of the Laboratory")
        return cls(preset=preset, runs=found)

    @property
    def flagged(self) -> int:
        """Runs whose gate called at least one strategy robust."""
        return sum(r.false_positive for r in self.runs)

    @property
    def validated(self) -> int:
        """Runs with at least one strategy the holdout also confirmed."""
        return sum(r.validated > 0 for r in self.runs)

    @property
    def rate(self) -> float:
        """Share of the runs with a false positive (``NaN`` without runs)."""
        return self.flagged / len(self.runs) if self.runs else math.nan

    def interval(self, confidence: float = 0.95) -> Interval | None:
        """The rate with its Wilson interval."""
        return wilson_interval(self.flagged, len(self.runs), confidence=confidence)

    def validated_interval(self, confidence: float = 0.95) -> Interval | None:
        """The share of runs with a validated strategy, with its Wilson interval."""
        return wilson_interval(self.validated, len(self.runs), confidence=confidence)

    def exceeds(self, limit: float = FALSE_POSITIVE_LIMIT) -> bool:
        """Whether the rate is above ``limit`` beyond doubt: its whole interval is."""
        found = self.interval()
        return found is not None and found.low > limit

    def below(self, limit: float = FALSE_POSITIVE_LIMIT) -> bool:
        """Whether the rate is below ``limit`` beyond doubt: its whole interval is."""
        found = self.interval()
        return found is not None and found.high < limit
