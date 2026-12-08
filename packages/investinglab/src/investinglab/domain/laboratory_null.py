"""How often the Laboratory validates a strategy where there is nothing to find (ADR-0061).

The Laboratory (ADR-0060) searches hundreds of strategies, puts the best through the
robustness verdict and confirms the robust ones on the holdout. A search that long finds
something in any history, so the whole of it has to be measured where the truth is known:
on SYNTHETIC worlds built from a real series.

* **Worlds without edge** (ADR-0056): random walks and stationary bootstraps of the demeaned
  returns. A strategy the Laboratory validates there is a false positive. What is measured
  is the share of runs with **at least one**: the experiment of the plan (CryptoWorld's of 6
  August 2026). The share with a candidate robust in the search, what that experiment
  counted, is kept apart: the gate alone is not what decides.
* **Worlds with an edge:** strong momentum (:data:`PERSISTENCE`, the nightly's). What is
  measured there is how often the Laboratory validates something: a gate that never does
  is no gate.

A **run** is the whole Laboratory on one world: search, gate and holdout. Each world is
three times its series long (:data:`LENGTH`): a block permutation cannot outlast its series.
Each preset runs on the same worlds, each run searching with its own seed (the preset's plus
the world's index): the rate is that of the Laboratory, not of one first population. There
are no costs: they only take away from a strategy that trades, so the rate without them is
the higher one.

:func:`laboratory_fingerprint` says what a measurement was taken with (the presets, the
verdict's policy, the search space and the worlds); a measurement of other settings says
nothing of these.
"""

from __future__ import annotations

import hashlib
import zlib
from collections import defaultdict
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.search import catalogue_version
from investinglab.analytics.validation import DEFAULT_POLICY, NullWorld
from investinglab.analytics.validation.calibration import Rate
from investinglab.domain.errors import DomainError
from investinglab.domain.laboratory import LABORATORY_PRESETS, Standing, laboratory
from investinglab.domain.null_worlds import FALSE_POSITIVE_LIMIT, edge_series, null_series

if TYPE_CHECKING:
    from collections.abc import Iterable

    from investinglab.domain.series import PriceSeries

__all__ = [
    "LENGTH",
    "NULL_SEED",
    "PERSISTENCE",
    "LaboratoryRate",
    "LaboratoryRun",
    "LaboratoryWorld",
    "laboratory_fingerprint",
    "laboratory_rates",
    "laboratory_run",
]

NULL_SEED: Final = 20261207
"""Seed of the worlds the Laboratory is measured on."""
LENGTH: Final = 3
"""How many times the real series' length each world is (three years of daily bars)."""
PERSISTENCE: Final = 0.8
"""How much of the recent mean return carries over in a momentum world: the nightly's strong
momentum (ADR-0056)."""


class LaboratoryWorld(StrEnum):
    """The kinds of world the Laboratory is measured on: two without edge, one with."""

    RANDOM_WALK = NullWorld.RANDOM_WALK.value
    """The returns drawn again, one by one: no memory at all."""
    BOOTSTRAP = NullWorld.BOOTSTRAP.value
    """Blocks of the returns drawn again: their clusters of volatility, no drift."""
    MOMENTUM = "momentum"
    """Returns that follow their recent mean (:data:`PERSISTENCE`): an edge to find."""

    @property
    def edge(self) -> bool:
        """Whether the world has an edge to find."""
        return self is LaboratoryWorld.MOMENTUM


@dataclass(frozen=True, slots=True)
class LaboratoryRun:
    """One run of the Laboratory on a SYNTHETIC world: what it tried and what it validated.

    Attributes:
        world: How the world was built.
        index: Which world of its kind.
        bars: Bars of the world, holdout included.
        preset: The Laboratory's preset.
        tried: Strategies backtested (the *N*).
        refused: Strategies the backtest refused.
        rounds: Rounds of the search.
        gated: Candidates the gate tested.
        robust: Candidates the gate called robust in the search.
        validated: Of those, the ones the holdout's test confirmed.
        best_score: The highest verdict score of the gate (``None``: nothing was gated).
        best_p: The lowest p-value of the permutation of the selection (``None``: none).
        holdout_p: The lowest p-value of the holdout's test (``None``: nothing was robust,
            or none of it traded the holdout).
    """

    world: LaboratoryWorld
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
    holdout_p: float | None

    @property
    def found(self) -> bool:
        """Whether it validated a strategy: without edge, a run with a false positive."""
        return self.validated > 0


def _world(series: PriceSeries, world: LaboratoryWorld, index: int, seed: int) -> PriceSeries:
    rng = np.random.default_rng([seed, zlib.crc32(str(world).encode()), index])
    length = len(series.bars) * LENGTH
    if world.edge:
        return edge_series(series, persistence=PERSISTENCE, rng=rng, length=length)
    return null_series(series, NullWorld(world), rng=rng, length=length)


def laboratory_run(
    series: PriceSeries,
    world: LaboratoryWorld | str,
    index: int,
    preset: str,
    *,
    seed: int = NULL_SEED,
) -> LaboratoryRun:
    """The ``index``-th world of ``world`` built from ``series``, and the Laboratory on it.

    The world is the same for every preset; the search's seed is the preset's plus ``index``.

    Raises:
        DomainError: An unknown kind of world or preset, or as
            :func:`~investinglab.domain.laboratory.laboratory`.
    """
    try:
        kind = LaboratoryWorld(world)
    except ValueError:
        kinds = [str(w) for w in LaboratoryWorld]
        raise DomainError(f"The Laboratory is measured on {kinds}, not {str(world)!r}") from None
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
    holdout = [
        f.confirmation.test.p_value
        for f in lab.gated
        if f.confirmation is not None and f.confirmation.test.p_value is not None
    ]
    return LaboratoryRun(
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
        holdout_p=min(holdout, default=None),
    )


@dataclass(frozen=True, slots=True)
class LaboratoryRate:
    """How often a preset validated something on a kind of world.

    Without edge, every run that validated a strategy is a run with a false positive; with
    one, it is what the Laboratory finds.

    Attributes:
        preset: The Laboratory's preset.
        world: The kind of world (``None``: every world without edge together).
        bars: Bars of each world.
        runs: Runs, one per world.
        robust: Runs with a candidate robust in the search (what the experiment of 6 August
            counted).
        validated: Runs with a strategy validated: robust, and confirmed on the holdout.
    """

    preset: str
    world: LaboratoryWorld | None
    bars: int
    runs: int
    robust: int
    validated: int

    @property
    def edge(self) -> bool:
        """Whether its worlds have an edge to find."""
        return self.world is not None and self.world.edge

    @property
    def candidates(self) -> Rate:
        """Runs with a candidate robust in the search, out of the runs."""
        return Rate(tested=self.runs, approved=self.robust)

    @property
    def validations(self) -> Rate:
        """Runs with a strategy validated, out of the runs."""
        return Rate(tested=self.runs, approved=self.validated)

    def within(self, limit: float = FALSE_POSITIVE_LIMIT) -> bool:
        """Whether the share of runs validated is at or below ``limit`` beyond doubt.

        The whole Wilson interval must be: with few runs, not even none validated shows it.
        """
        found = self.validations.interval()
        return found is not None and found.high <= limit

    def exceeds(self, limit: float = FALSE_POSITIVE_LIMIT) -> bool:
        """Whether the share of runs validated is above ``limit`` beyond doubt."""
        found = self.validations.interval()
        return found is not None and found.low > limit


def laboratory_rates(
    runs: Iterable[LaboratoryRun], *, by_world: bool = False
) -> tuple[LaboratoryRate, ...]:
    """The runs counted by preset, kind of world and length.

    The worlds without edge are counted together, or each kind apart with ``by_world``; the
    worlds with an edge always apart. In the order of
    :data:`~investinglab.domain.laboratory.LABORATORY_PRESETS`, then of the kinds of world
    (those without edge together first).
    """
    groups: dict[tuple[str, LaboratoryWorld | None, int], list[LaboratoryRun]] = defaultdict(list)
    for run in runs:
        world = run.world if by_world or run.world.edge else None
        groups[run.preset, world, run.bars].append(run)
    presets = list(LABORATORY_PRESETS)
    worlds = list(LaboratoryWorld)

    def order(key: tuple[str, LaboratoryWorld | None, int]) -> tuple[int, int, int]:
        preset, world, bars = key
        rank = presets.index(preset) if preset in presets else len(presets)
        return rank, -1 if world is None else worlds.index(world), bars

    return tuple(
        LaboratoryRate(
            preset=preset,
            world=world,
            bars=bars,
            runs=len(found),
            robust=sum(run.robust > 0 for run in found),
            validated=sum(run.found for run in found),
        )
        for (preset, world, bars), found in sorted(groups.items(), key=lambda kv: order(kv[0]))
    )


def laboratory_fingerprint() -> str:
    """What the Laboratory is measured with: its presets, the verdict, the space, the worlds.

    The first twelve hex digits of a SHA-256 over the presets' settings, the verdict's
    default policy, the version of the search space and the worlds' kinds, seed, length and
    persistence. A recorded measurement holds only while this is the code's.
    """
    settings = [
        *(f"{name}={config!r}" for name, config in LABORATORY_PRESETS.items()),
        f"policy={DEFAULT_POLICY!r}",
        f"catalogue={catalogue_version()}",
        f"worlds={NULL_SEED}x{LENGTH}:{','.join(map(str, LaboratoryWorld))}",
        f"momentum={PERSISTENCE}",
    ]
    return hashlib.sha256("\n".join(settings).encode()).hexdigest()[:12]
