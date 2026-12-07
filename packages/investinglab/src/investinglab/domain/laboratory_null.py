"""How often the Laboratory approves a strategy where there is nothing to find (ADR-0061).

The Laboratory (ADR-0060) searches hundreds of strategies and puts the best through the
robustness verdict. A search that long finds something in any history, so its gate has to be
measured where the truth is known: on **null worlds** (ADR-0056), SYNTHETIC series without
edge by construction. Every strategy its gate calls *robust* there is a false positive.

A **run** is the whole Laboratory on one null world: search, gate and holdout. What is
measured is the share of runs with **at least one** strategy approved by the gate (robust in
the search), the experiment of the plan (CryptoWorld's of 6 August 2026), and apart from it
the share with one *validated* on the holdout too.

* **The worlds** are random walks and stationary bootstraps of the demeaned returns of a real
  series, three times its length (:data:`LENGTH`): a block permutation cannot outlast its
  series. Each preset runs on the same worlds.
* **Each run searches with its own seed** (the preset's plus the world's index): the rate is
  that of the Laboratory, not of one first population.
* **Without costs.** Costs only take away from a strategy that trades, so the rate measured
  without them is the higher one.

:func:`laboratory_fingerprint` says what a measurement was taken with (the presets, the
verdict's policy and the search space); a measurement of other settings says nothing of
these.
"""

from __future__ import annotations

import hashlib
import zlib
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.search import catalogue_version
from investinglab.analytics.validation import DEFAULT_POLICY, NullWorld
from investinglab.analytics.validation.calibration import Rate
from investinglab.domain.errors import DomainError
from investinglab.domain.laboratory import LABORATORY_PRESETS, Standing, laboratory
from investinglab.domain.null_worlds import FALSE_POSITIVE_LIMIT, null_series

if TYPE_CHECKING:
    from collections.abc import Iterable

    from investinglab.domain.series import PriceSeries

__all__ = [
    "LENGTH",
    "NULL_SEED",
    "WORLDS",
    "LaboratoryFalsePositives",
    "NullRun",
    "laboratory_false_positives",
    "laboratory_fingerprint",
    "null_run",
]

NULL_SEED: Final = 20261207
"""Seed of the null worlds the Laboratory is measured on."""
LENGTH: Final = 3
"""How many times the real series' length each null world is (three years of daily bars)."""
WORLDS: Final = (NullWorld.RANDOM_WALK, NullWorld.BOOTSTRAP)
"""The kinds of null world that can outlast their series."""


@dataclass(frozen=True, slots=True)
class NullRun:
    """One run of the Laboratory on a null world: what it tried and what its gate approved.

    Attributes:
        world: How the world was built.
        index: Which world of its kind.
        bars: Bars of the world, holdout included.
        preset: The Laboratory's preset.
        tried: Strategies backtested (the *N*).
        refused: Strategies the backtest refused.
        rounds: Rounds of the search.
        gated: Candidates the gate tested.
        robust: Candidates the gate called robust: false positives, every one.
        validated: Of those, the ones that also earned on the holdout.
        best_score: The highest verdict score of the gate (``None``: nothing was gated).
        best_p: The lowest p-value of the permutation of the selection (``None``: none).
    """

    world: NullWorld
    index: int
    bars: int
    preset: str
    tried: int
    refused: int
    rounds: int
    gated: int
    robust: int
    validated: int
    best_score: int | None
    best_p: float | None

    @property
    def approved(self) -> bool:
        """Whether the gate approved anything: a run with a false positive."""
        return self.robust > 0


def _world(series: PriceSeries, world: NullWorld, index: int, seed: int) -> PriceSeries:
    rng = np.random.default_rng([seed, zlib.crc32(str(world).encode()), index])
    return null_series(series, world, rng=rng, length=len(series.bars) * LENGTH)


def null_run(
    series: PriceSeries,
    world: NullWorld | str,
    index: int,
    preset: str,
    *,
    seed: int = NULL_SEED,
) -> NullRun:
    """The ``index``-th null world of ``world`` built from ``series``, and the Laboratory on it.

    The world is the same for every preset; the search's seed is the preset's plus ``index``.

    Raises:
        DomainError: An unknown preset, a kind of world that cannot outlast its series, or
            as :func:`~investinglab.domain.laboratory.laboratory`.
    """
    kind = NullWorld(world)
    if kind not in WORLDS:
        raise DomainError(f"A {kind} keeps the length of its series: measure on {WORLDS}")
    if preset not in LABORATORY_PRESETS:
        raise DomainError(f"Unknown preset {preset!r}: {sorted(LABORATORY_PRESETS)}")
    config = LABORATORY_PRESETS[preset]
    config = replace(config, search=replace(config.search, seed=config.search.seed + index))
    found = _world(series, kind, index, seed)
    lab = laboratory(found, config=config)
    p_values = [
        f.robustness.diagnostics.p_value
        for f in lab.gated
        if f.robustness.diagnostics.p_value is not None
    ]
    return NullRun(
        world=kind,
        index=index,
        bars=len(found.bars),
        preset=preset,
        tried=lab.tried,
        refused=lab.refused,
        rounds=len(lab.evolutions),
        gated=len(lab.gated),
        robust=sum(f.robust for f in lab.gated),
        validated=sum(f.standing is Standing.VALIDATED for f in lab.gated),
        best_score=max((f.robustness.verdict.score for f in lab.gated), default=None),
        best_p=min(p_values, default=None),
    )


@dataclass(frozen=True, slots=True)
class LaboratoryFalsePositives:
    """How often a preset approved something on null worlds.

    Attributes:
        preset: The Laboratory's preset.
        world: The kind of world (``None``: all of them together).
        bars: Bars of each world.
        runs: Runs, one per world.
        approved: Runs whose gate approved at least one strategy.
        validated: Runs with at least one strategy validated on the holdout too.
    """

    preset: str
    world: NullWorld | None
    bars: int
    runs: int
    approved: int
    validated: int

    @property
    def approvals(self) -> Rate:
        """Runs with a strategy approved, out of the runs."""
        return Rate(tested=self.runs, approved=self.approved)

    @property
    def validations(self) -> Rate:
        """Runs with a strategy validated on the holdout, out of the runs."""
        return Rate(tested=self.runs, approved=self.validated)

    def within(self, limit: float = FALSE_POSITIVE_LIMIT) -> bool:
        """Whether the share of runs approved is at or below ``limit`` beyond doubt.

        The whole Wilson interval must be: with few runs, not even none approved shows it.
        """
        found = self.approvals.interval()
        return found is not None and found.high <= limit

    def exceeds(self, limit: float = FALSE_POSITIVE_LIMIT) -> bool:
        """Whether the share of runs approved is above ``limit`` beyond doubt."""
        found = self.approvals.interval()
        return found is not None and found.low > limit


def laboratory_false_positives(
    runs: Iterable[NullRun], *, by_world: bool = False
) -> tuple[LaboratoryFalsePositives, ...]:
    """The runs counted by preset and length, and by kind of world with ``by_world``.

    In the order of :data:`~investinglab.domain.laboratory.LABORATORY_PRESETS`, then of the
    kinds of world.
    """
    groups: dict[tuple[str, NullWorld | None, int], list[NullRun]] = defaultdict(list)
    for run in runs:
        groups[run.preset, run.world if by_world else None, run.bars].append(run)
    presets = list(LABORATORY_PRESETS)
    worlds = list(NullWorld)

    def order(key: tuple[str, NullWorld | None, int]) -> tuple[int, int, int]:
        preset, world, bars = key
        rank = presets.index(preset) if preset in presets else len(presets)
        return rank, -1 if world is None else worlds.index(world), bars

    return tuple(
        LaboratoryFalsePositives(
            preset=preset,
            world=world,
            bars=bars,
            runs=len(found),
            approved=sum(run.approved for run in found),
            validated=sum(run.validated > 0 for run in found),
        )
        for (preset, world, bars), found in sorted(groups.items(), key=lambda kv: order(kv[0]))
    )


def laboratory_fingerprint() -> str:
    """What the Laboratory is measured with: its presets, the verdict and the search space.

    The first twelve hex digits of a SHA-256 over the presets' settings, the verdict's
    default policy, the version of the search space and the worlds' seed and length. A
    recorded measurement holds only while this is the code's.
    """
    settings = [
        *(f"{name}={config!r}" for name, config in LABORATORY_PRESETS.items()),
        f"policy={DEFAULT_POLICY!r}",
        f"catalogue={catalogue_version()}",
        f"worlds={NULL_SEED}x{LENGTH}:{','.join(map(str, WORLDS))}",
    ]
    return hashlib.sha256("\n".join(settings).encode()).hexdigest()[:12]
