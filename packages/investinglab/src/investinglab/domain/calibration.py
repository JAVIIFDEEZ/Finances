"""The calibration of the robustness verdict: its policy chosen on tests whose truth is known.

The verdict weighs five controls into a score (ADR-0054). Which weights, and from which score
it says *robust*, is chosen here (ADR-0058) on a calibration set of SYNTHETIC tests:

* in **null worlds** (ADR-0056) nothing can be found: every *robust* is a false positive;
* in **worlds with memory** each strategy has a true Sharpe ratio, measured on long paths of
  the same world: an edge worth finding when it is at least :data:`EDGE_WORTH_FINDING`.

Half of the worlds choose the policy (:attr:`Half.FIT`, even indices) and the other half
measure it (:attr:`Half.CHECK`): the published rates are not the ones it was chosen on. Each
budget, procedure and length is a group in which the false positive rate must stay at or
below 5 % beyond doubt.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.validation.calibration import (
    FALSE_POSITIVE_LIMIT,
    CalibratedPolicy,
    DiagnosticArrays,
    Rate,
    calibrate,
)
from investinglab.domain.errors import DomainError
from investinglab.domain.null_worlds import Procedure

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from numpy.typing import NDArray

    from investinglab.analytics.validation import Diagnostics, Interval, VerdictPolicy

__all__ = [
    "EDGE_BINS",
    "EDGE_WORTH_FINDING",
    "MEMORY",
    "Approval",
    "CalibrationCase",
    "Half",
    "WorldTruth",
    "approvals",
    "calibrate_verdict",
    "truths",
]

MEMORY: Final = "memory"
"""The world of a case with memory (the others are named after their null world)."""
EDGE_WORTH_FINDING: Final = 1.0
"""The annualised true Sharpe ratio from which a strategy has an edge worth finding."""
EDGE_BINS: Final = (
    (-math.inf, 0.0),
    (0.5, 1.0),
    (1.0, 1.5),
    (1.5, 2.0),
    (2.0, 3.0),
    (3.0, math.inf),
)
"""The bands of true Sharpe ratio the approvals are published by (the first, strategies that
lose: approving them is a false positive too)."""


class Half(StrEnum):
    """Which half of the worlds a case belongs to."""

    FIT = "fit"
    """The worlds the policy is chosen on (even indices)."""
    CHECK = "check"
    """The worlds it is measured on (odd indices)."""


@dataclass(frozen=True, slots=True)
class CalibrationCase:
    """One robustness test of the calibration set, and the truth it should have found.

    Attributes:
        world: The null world it was built as, or :data:`MEMORY`.
        persistence: The memory of the world (``0`` in a null world).
        bars: Bars of the world.
        index: Which world of its kind.
        preset: The robustness budget (``fast``, ``balanced``, ``thorough``).
        procedure: Each strategy on its own, or the best of the search.
        strategy: The strategy tested.
        true_sharpe: Its true annualised Sharpe ratio in that world; ``None`` in a null
            world, where there is nothing to find by construction.
        diagnostics: What each control measured.
    """

    world: str
    persistence: float
    bars: int
    index: int
    preset: str
    procedure: Procedure
    strategy: str
    true_sharpe: float | None
    diagnostics: Diagnostics

    @property
    def half(self) -> Half:
        """The half of the worlds it belongs to."""
        return Half.FIT if self.index % 2 == 0 else Half.CHECK

    @property
    def null(self) -> bool:
        """Whether it is in a null world, where there is nothing to find."""
        return self.true_sharpe is None

    def worth_finding(self, edge: float = EDGE_WORTH_FINDING) -> bool:
        """Whether it has an edge worth finding."""
        return self.true_sharpe is not None and self.true_sharpe >= edge

    @property
    def group(self) -> tuple[str, Procedure, int]:
        """The budget, procedure and length its false positive rate is held within."""
        return (self.preset, self.procedure, self.bars)


@dataclass(frozen=True, slots=True)
class Approval:
    """How often a policy called *robust* the tests of one kind.

    Attributes:
        policy: The policy's name.
        preset: The robustness budget.
        procedure: Each strategy on its own, or the best of the search.
        bars: Bars of the worlds.
        edge_from: ``None`` for the tests in null worlds; otherwise the lowest true Sharpe
            ratio of the band.
        edge_to: The band's highest true Sharpe ratio, excluded (``inf``: no top).
        tested: Tests.
        approved: Tests called *robust*.
    """

    policy: str
    preset: str
    procedure: Procedure
    bars: int
    edge_from: float | None
    edge_to: float | None
    tested: int
    approved: int

    @property
    def null(self) -> bool:
        """Whether it counts the tests in null worlds."""
        return self.edge_from is None

    @property
    def rate(self) -> float:
        """The share approved (``NaN`` without tests)."""
        return Rate(self.tested, self.approved).rate

    def interval(self, confidence: float = 0.95) -> Interval | None:
        """The share with its Wilson interval (``None`` without tests)."""
        return Rate(self.tested, self.approved).interval(confidence)


def _masks(
    cases: Sequence[CalibrationCase], edge: float
) -> tuple[DiagnosticArrays, NDArray[np.bool_], NDArray[np.bool_]]:
    arrays = DiagnosticArrays.of([case.diagnostics for case in cases])
    null = np.array([case.null for case in cases], dtype=np.bool_)
    worth = np.array([case.worth_finding(edge) for case in cases], dtype=np.bool_)
    return arrays, null, worth


def calibrate_verdict(
    cases: Sequence[CalibrationCase],
    *,
    edge: float = EDGE_WORTH_FINDING,
    limit: float = FALSE_POSITIVE_LIMIT,
    step: float = 0.05,
) -> CalibratedPolicy:
    """The policy chosen on the half of the worlds kept for it (:attr:`Half.FIT`).

    Args:
        cases: The calibration set.
        edge: The true Sharpe ratio from which an edge is worth finding.
        limit: The most the verdict may approve without edge, beyond doubt, in each budget,
            procedure and length.
        step: Step of the weight grid.

    Raises:
        DomainError: A set without null tests or edges, or no policy within the limit.
    """
    fit = [case for case in cases if case.half is Half.FIT]
    arrays, null, worth = _masks(fit, edge)
    keys = sorted({case.group for case in fit})
    groups = [np.array([case.group == key for case in fit], dtype=np.bool_) for key in keys]
    try:
        return calibrate(arrays, null=null, edge=worth, groups=groups, limit=limit, step=step)
    except ValueError as error:
        raise DomainError(f"No calibrated policy: {error}") from error


def approvals(
    cases: Iterable[CalibrationCase],
    policies: Sequence[VerdictPolicy],
    *,
    half: Half | None = Half.CHECK,
    bins: Sequence[tuple[float, float]] = EDGE_BINS,
) -> tuple[Approval, ...]:
    """How often each policy approves, by budget, procedure, length and truth.

    The truth is a null world, or a band of true Sharpe ratio in the worlds with memory.

    Args:
        cases: The calibration set.
        policies: The policies to measure.
        half: The half of the worlds to measure on (``None``: all of them).
        bins: The bands of true Sharpe ratio.
    """
    chosen = [case for case in cases if half is None or case.half is half]
    arrays = DiagnosticArrays.of([case.diagnostics for case in chosen])
    found: list[Approval] = []
    for policy in policies:
        robust = arrays.robust(policy)
        counts: dict[tuple[str, Procedure, int, float | None, float | None], list[int]] = (
            defaultdict(lambda: [0, 0])
        )
        for case, approved in zip(chosen, robust, strict=True):
            sharpe = case.true_sharpe
            bands: list[tuple[float | None, float | None]] = (
                [(None, None)]
                if sharpe is None
                else [(low, high) for low, high in bins if low <= sharpe < high]
            )
            for low, high in bands:
                tally = counts[(*case.group, low, high)]
                tally[0] += 1
                tally[1] += int(approved)
        found += [
            Approval(
                policy=policy.name,
                preset=preset,
                procedure=procedure,
                bars=bars,
                edge_from=low,
                edge_to=high,
                tested=tested,
                approved=approved,
            )
            for (preset, procedure, bars, low, high), (tested, approved) in counts.items()
        ]
    return tuple(sorted(found, key=_order))


_PRESETS: Final = ("fast", "balanced", "thorough")


def _order(item: Approval) -> tuple[str, int, int, int, bool, float]:
    rank = _PRESETS.index(item.preset) if item.preset in _PRESETS else len(_PRESETS)
    return (
        item.policy,
        item.bars,
        rank,
        list(Procedure).index(item.procedure),
        item.edge_from is not None,
        -math.inf if item.edge_from is None else item.edge_from,
    )


@dataclass(frozen=True, slots=True)
class WorldTruth:
    """A strategy's true Sharpe ratio in a world with memory.

    Attributes:
        persistence: The memory of the world (momentum above zero, reversion below).
        strategy: The strategy.
        true_sharpe: Its annualised Sharpe ratio there in the long run (``None``: it never
            traded).
    """

    persistence: float
    strategy: str
    true_sharpe: float | None


def truths(cases: Iterable[CalibrationCase]) -> tuple[WorldTruth, ...]:
    """The true Sharpe ratio of each strategy in each world with memory of the set."""
    found = {
        (case.persistence, case.strategy): case.true_sharpe
        for case in cases
        if case.world == MEMORY
    }
    return tuple(
        WorldTruth(persistence=p, strategy=name, true_sharpe=sharpe)
        for (p, name), sharpe in sorted(found.items(), key=lambda item: (-item[0][0], item[0][1]))
    )
