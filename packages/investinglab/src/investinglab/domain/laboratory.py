"""The Laboratory: search the grammar for strategies, and test what the search found (ADR-0060).

CryptoWorld's ``generate_strategies`` on InvestingLab's pieces, in five steps:

1. **The history is cut in two.** The last ``holdout`` of it (a fifth by default) is never
   seen by the search or by its tests. The finalists trade it once, at the end, to report
   how they did on bars nobody chose them on.
2. **The search** (:func:`~investinglab.analytics.search.evolve`) ranks strategies by their
   fitness on the rest (:func:`strategy_fitness`): out of sample, net of costs, and charged
   for overfitting, too few trades, turnover and complexity.
3. **Every strategy it backtests is a trial.** Their number is the *N* of the deflated Sharpe
   ratio. A uniform sample of them (a reservoir) gives the spread of the trials and the
   PBO's matrix: a sample of the best would understate the spread. A strategy the backtest
   refuses (a sizing by risk without a stop, a column the series lacks) has no score and is
   not a trial, because nothing was measured.
4. **The gate** is the robustness verdict (:func:`strategy_robustness`) with the search's
   trials and its *N*. The rivals of the selection are the sample of the trials and the hall
   of fame: every strategy the search chose among, as far as a uniform sample shows them
   (ADR-0061). The best few alone would understate the luck of the choice. The candidates go
   through it in order of fitness, until enough are robust or the attempts run out. A round
   that falls short starts the search again with another seed, and the fitness already
   computed is kept.
5. **The holdout confirms** (ADR-0061). The gate's p-values come from the bars the search
   chose on, and no rival set measures the luck of a search that adapts to them: on worlds
   without edge, the gate alone approved something in many runs. So the robust candidates
   trade the holdout, which neither the search nor the gate saw, against shuffles of its
   bars alone (those before keep their order, so the choice is the same in each), all of
   them at once: each shuffle scores the best of them. A candidate whose Sharpe ratio there
   beats the shuffles at the level fixed beforehand (1 %) is *validated*; one robust in the
   search but not confirmed is a *candidate*. With returns that carry no edge, a run
   validates something by luck at most as often as the level says.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.analytics.search import GeneticConfig, Scored, SearchDirection, evolve
from investinglab.analytics.search.fitness import Fitness, complexity, fitness, trade_targets
from investinglab.analytics.validation import Verdict
from investinglab.domain.costs import MarketCosts
from investinglab.domain.errors import DomainError
from investinglab.domain.robustness import (
    Folds,
    RobustnessBudget,
    StrategyRobustness,
    WalkForward,
    strategy_robustness,
    walk_forward,
)
from investinglab.domain.strategy import (
    PermutationTest,
    Readings,
    Shuffles,
    backtest_strategy,
    permutation_test,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import pandas as pd

    from investinglab.analytics.search import Evolution, Generation, StrategySpec
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.instruments import Instrument
    from investinglab.domain.series import PriceSeries
    from investinglab.domain.time import Frequency

__all__ = [
    "HOLDOUT",
    "HOLDOUT_LEVEL",
    "HOLDOUT_PERMUTATIONS",
    "LABORATORY_PRESETS",
    "MIN_BARS",
    "MIN_HOLDOUT",
    "Confirmation",
    "Finalist",
    "Laboratory",
    "LaboratoryConfig",
    "SearchRecord",
    "Standing",
    "StrategyFitness",
    "family_symbol",
    "laboratory",
    "strategy_fitness",
]

HOLDOUT: Final = 0.2
"""Share of the history kept from the search, its most recent bars."""
MIN_BARS: Final = 300
"""Fewest bars of a history the Laboratory searches (CryptoWorld's)."""
MIN_HOLDOUT: Final = 30
"""Fewest bars of the holdout."""
HOLDOUT_LEVEL: Final = 0.01
"""The p-value the holdout's test asks of a robust candidate to validate it (ADR-0061)."""
HOLDOUT_PERMUTATIONS: Final = 199
"""Shuffles of the holdout: with 199, a p-value of 1 % lets one of them score as much."""
RESTART_SEED: Final = 1009
"""How far apart the seeds of two rounds of the search are (CryptoWorld's)."""
_HASH: Final = re.compile(r"[0-9a-f]{12}")


@dataclass(frozen=True, slots=True)
class StrategyFitness:
    """A strategy's score in the search, and what it was computed from.

    Attributes:
        strategy: The strategy.
        fitness: Its score and every term of it (``None`` if the backtest refused it).
        backtest: Its backtest on the whole history searched (``None`` if refused).
        walk_forward: Its walk-forward, the strategy fixed (``None`` if refused).
        refused: Why the backtest refused it, if it did.
    """

    strategy: StrategySpec
    fitness: Fitness | None
    backtest: BacktestResult | None = field(repr=False)
    walk_forward: WalkForward | None = field(repr=False)
    refused: str | None = None

    @property
    def value(self) -> float:
        """The score; ``NaN`` without one (refused, or no out-of-sample Sharpe ratio)."""
        return math.nan if self.fitness is None else self.fitness.value


def strategy_fitness(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    splits: int = 4,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    parsimony: float = 0.0,
    folds: Folds | None = None,
    readings: Readings | None = None,
) -> StrategyFitness:
    """The score a search ranks ``strategy`` by on ``series`` (CryptoWorld's fitness).

    Its walk-forward of ``splits`` cuts gives the out-of-sample and in-sample Sharpe
    ratios; its backtest of the whole history, the trades and the turnover. The trade
    targets follow the cuts (:func:`~investinglab.analytics.search.fitness.trade_targets`).
    Nothing of it is in-sample return.

    Args:
        series: The history searched.
        strategy: The strategy.
        splits: Cuts of the walk-forward.
        costs: As :func:`backtest_strategy`.
        initial_capital: As :func:`backtest_strategy`.
        funding: As :func:`backtest_strategy`.
        borrow: As :func:`backtest_strategy`.
        parsimony: What each condition beyond three costs.
        folds: The cuts of the walk-forward, shared by the strategies of a search
            (:class:`~investinglab.domain.robustness.Folds`).
        readings: What the strategies of a search read from ``series``, shared by them
            (:class:`~investinglab.domain.strategy.Readings`).

    Returns:
        Its score, or why the backtest refused it: a strategy it cannot run has no score,
        and is not refused by raising, so that a search can go on past it.
    """
    try:
        result = backtest_strategy(
            series,
            strategy,
            costs=costs,
            initial_capital=initial_capital,
            funding=funding,
            borrow=borrow,
            readings=readings,
        )
        walk = walk_forward(
            series,
            strategy,
            splits=splits,
            costs=costs,
            initial_capital=initial_capital,
            funding=funding,
            borrow=borrow,
            folds=folds,
        )
    except DomainError as error:
        return StrategyFitness(
            strategy=strategy, fitness=None, backtest=None, walk_forward=None, refused=str(error)
        )
    least, target = trade_targets(splits)
    score = fitness(
        out_of_sample=walk.out_of_sample_sharpe,
        in_sample=walk.in_sample_sharpe,
        trades=len(result.trades),
        turnover=result.turnover,
        complexity=complexity(strategy),
        min_trades=least,
        target_trades=target,
        parsimony=parsimony,
    )
    return StrategyFitness(strategy=strategy, fitness=score, backtest=result, walk_forward=walk)


@dataclass(frozen=True, slots=True)
class LaboratoryConfig:
    """How much the Laboratory searches and tests (CryptoWorld's ``GenerationConfig``).

    Attributes:
        search: The genetic search, its direction and its seed.
        budget: What each control of the gate computes; its ``splits`` are also the
            fitness's walk-forward.
        holdout: Share of the history kept from the search (its most recent bars).
        parsimony: What each condition beyond three costs in the fitness.
        finalists: Robust strategies to find before stopping.
        attempts: Candidates each round may put through the gate.
        restarts: Rounds of the search, each with a fresh seed, while finalists are missing.
        trials: Trials kept in the uniform sample of the search (the PBO's and the deflated
            Sharpe's); the *N* counts all of them.
        holdout_level: The p-value the holdout's test asks of a robust candidate.
        holdout_permutations: Shuffles of the holdout.
    """

    search: GeneticConfig = field(default_factory=GeneticConfig)
    budget: RobustnessBudget = field(default_factory=RobustnessBudget)
    holdout: float = HOLDOUT
    parsimony: float = 0.03
    finalists: int = 5
    attempts: int = 12
    restarts: int = 1
    trials: int = 300
    holdout_level: float = HOLDOUT_LEVEL
    holdout_permutations: int = HOLDOUT_PERMUTATIONS

    def __post_init__(self) -> None:
        """Refuse settings out of range.

        Raises:
            DomainError: A holdout outside ``(0, 0.5]``, a negative parsimony, fewer than
                one finalist, attempt or round, or two trials, or a holdout's level outside
                ``(0, 1)`` or too low for its shuffles to reach.
        """
        if not 0.0 < self.holdout <= 0.5:  # noqa: PLR2004 - at most half of the history
            raise DomainError(f"The holdout must be in (0, 0.5], got {self.holdout}")
        if self.parsimony < 0:
            raise DomainError(f"The parsimony must be non-negative, got {self.parsimony}")
        if min(self.finalists, self.attempts, self.restarts) < 1 or self.trials < 2:  # noqa: PLR2004
            raise DomainError(
                "The Laboratory needs at least one finalist, attempt and round, and two trials"
            )
        if not 0.0 < self.holdout_level < 1.0:
            raise DomainError(f"The holdout's level must be in (0, 1), got {self.holdout_level}")
        if self.holdout_permutations < 1 or 1 / (self.holdout_permutations + 1) > (
            self.holdout_level
        ):
            raise DomainError(
                f"No p-value of {self.holdout_permutations} shuffles of the holdout reaches "
                f"{self.holdout_level}"
            )


LABORATORY_PRESETS: Final[Mapping[str, LaboratoryConfig]] = MappingProxyType(
    {
        "fast": LaboratoryConfig(
            search=GeneticConfig(
                population_size=24,
                generations=8,
                elitism=3,
                random_injection=2,
                stagnation_patience=3,
            ),
            budget=RobustnessBudget(neighbours=8, permutations=40, simulations=200, splits=3),
            finalists=3,
            attempts=6,
        ),
        "balanced": LaboratoryConfig(
            search=GeneticConfig(
                population_size=40,
                generations=15,
                elitism=4,
                random_injection=2,
                islands=2,
                migration_every=4,
                stagnation_patience=4,
            ),
            budget=RobustnessBudget(neighbours=12, permutations=120, simulations=400, splits=4),
            restarts=2,
        ),
        "thorough": LaboratoryConfig(
            search=GeneticConfig(
                population_size=60,
                generations=25,
                elitism=6,
                random_injection=3,
                islands=3,
                migration_every=4,
                stagnation_patience=4,
                hall_of_fame_size=24,
            ),
            budget=RobustnessBudget(neighbours=16, permutations=250, simulations=800, splits=4),
            finalists=6,
            attempts=18,
            restarts=3,
        ),
    }
)
"""CryptoWorld's presets of the search and the gate: ``balanced`` by default."""


class Standing(StrEnum):
    """What the gate and the holdout say of a candidate."""

    VALIDATED = "validated"
    """Robust, and the holdout confirmed it: it beat the holdout's shuffles beyond luck."""
    CANDIDATE = "candidate"
    """Robust in the search; the holdout has not confirmed it (luck explains what it earned
    there, it lost, or it never traded)."""
    REJECTED = "rejected"
    """Not robust."""


@dataclass(frozen=True, slots=True)
class Confirmation:
    """The holdout's test of a robust candidate (ADR-0061).

    Attributes:
        test: Its Sharpe ratio on the holdout against, on each shuffle of the holdout's bars,
            the best of every robust candidate of the run (its ``rivals`` are the others).
        level: The p-value it has to reach.
    """

    test: PermutationTest
    level: float

    @property
    def confirmed(self) -> bool:
        """Whether its p-value reaches the level (none if it never traded the holdout)."""
        return self.test.p_value is not None and self.test.p_value <= self.level


@dataclass(frozen=True, slots=True)
class Finalist:
    """A candidate the gate tested, and how it did on the holdout.

    Attributes:
        fitness: Its score in the search.
        robustness: Every robustness control, with the search's trials, and the verdict.
        holdout: Its backtest on the holdout, its indicators warmed on the bars before.
        confirmation: The holdout's test, if the gate called it robust.
    """

    fitness: StrategyFitness
    robustness: StrategyRobustness = field(repr=False)
    holdout: BacktestResult = field(repr=False)
    confirmation: Confirmation | None = field(default=None, repr=False)

    @property
    def strategy(self) -> StrategySpec:
        """The strategy."""
        return self.fitness.strategy

    @property
    def robust(self) -> bool:
        """Whether the verdict says robust."""
        return self.robustness.verdict.verdict is Verdict.ROBUST

    @property
    def holdout_sharpe(self) -> float | None:
        """Annualised Sharpe ratio on the holdout (``None``: it never traded there)."""
        found = self.holdout.significance().sharpe
        return None if found is None or not self.holdout.trades else found.point

    @property
    def standing(self) -> Standing:
        """Validated, candidate or rejected (CryptoWorld's status, with the rejected apart).

        CryptoWorld validated a robust strategy that earned on the holdout; a positive Sharpe
        ratio there is a coin's toss where nothing is to be found, so here the holdout's
        test has to confirm it (ADR-0061).
        """
        if not self.robust:
            return Standing.REJECTED
        confirmed = self.confirmation is not None and self.confirmation.confirmed
        return Standing.VALIDATED if confirmed else Standing.CANDIDATE


@dataclass(frozen=True, slots=True)
class Laboratory:
    """What the Laboratory searched, how many strategies it tried and what passed the gate.

    Attributes:
        instrument: What it searched.
        frequency: The frequency of its bars.
        start: The first bar searched.
        end: The last bar of the holdout.
        holdout_start: The first bar of the holdout.
        evolutions: Each round of the search.
        gated: Every candidate the gate tested, in the order it tested them.
        tried: Strategies this search backtested.
        refused: Strategies the backtest refused (not trials).
        sampled: Trials in the uniform sample the PBO and the deflated Sharpe read.
        config: The settings.
        prior_tried: Strategies the earlier searches of the same market had tried (from the
            registry of searches, ADR-0076): the gate deflates by them too.
    """

    instrument: Instrument
    frequency: Frequency
    start: pd.Timestamp
    end: pd.Timestamp
    holdout_start: pd.Timestamp
    evolutions: tuple[Evolution, ...] = field(repr=False)
    gated: tuple[Finalist, ...]
    tried: int
    refused: int
    sampled: int
    config: LaboratoryConfig
    prior_tried: int = 0

    @property
    def deflated_by(self) -> int:
        """The *N* of the deflated Sharpe ratio: this search's trials and the earlier ones."""
        return self.tried + self.prior_tried

    @property
    def finalists(self) -> tuple[Finalist, ...]:
        """The robust strategies, best fitness first."""
        robust = [f for f in self.gated if f.robust]
        robust.sort(key=lambda f: f.fitness.value, reverse=True)
        return tuple(robust[: self.config.finalists])

    @property
    def hall_of_fame(self) -> tuple[Scored, ...]:
        """The best distinct strategies of every round, best first."""
        return _hall_of_fame(self.evolutions)


def family_symbol(symbol: str) -> str:
    """The symbol a market's searches are counted under: as written, trimmed, in capitals.

    ``btc/usdt`` and ``BTC/USDT`` are one market, so their trials add up; two names of one
    market (``BTC-USD`` and ``BTC/USDT``) are not recognised as one.
    """
    return symbol.strip().upper()


@dataclass(frozen=True, slots=True)
class SearchRecord:
    """One Laboratory search, as the registry of searches keeps it (ADR-0076).

    The strategies a search backtests are trials of its family, its symbol and frequency:
    whatever the preset, seed, side or bars, the next search of that family is deflated
    by them as well.

    Attributes:
        symbol: The market searched, as :func:`family_symbol` writes it.
        frequency: Its bar frequency.
        start: The first bar searched.
        end: The last bar of the holdout.
        holdout_start: The first bar of the holdout.
        preset: The preset's name (``custom`` for settings of one's own).
        seed: The search's seed.
        direction: The side it searched.
        tried: Strategies it backtested.
        prior_tried: Trials of its family recorded before it, which its gate deflated by too.
        refused: Strategies the backtest refused (not trials).
        gated: Candidates its gate tested.
        finalists: Definition hashes of the strategies that passed the gate, best first.
    """

    symbol: str
    frequency: Frequency
    start: pd.Timestamp
    end: pd.Timestamp
    holdout_start: pd.Timestamp
    preset: str
    seed: int
    direction: SearchDirection
    tried: int
    prior_tried: int
    refused: int
    gated: int
    finalists: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.symbol or self.symbol != family_symbol(self.symbol):
            raise DomainError(f"A search's symbol is written as family_symbol: {self.symbol!r}")
        if not self.preset:
            raise DomainError("A search records the preset it ran")
        numbers = {
            "seed": self.seed,
            "tried": self.tried,
            "prior_tried": self.prior_tried,
            "refused": self.refused,
            "gated": self.gated,
        }
        negative = [name for name, number in numbers.items() if number < 0]
        if negative:
            raise DomainError(f"A search's seed and counts are never negative: {negative}")
        if not self.start <= self.holdout_start <= self.end:
            raise DomainError("A search's holdout lies between its first and last bars")
        if len(self.finalists) > self.gated or not all(
            _HASH.fullmatch(code) for code in self.finalists
        ):
            raise DomainError("A search's finalists are definition hashes of strategies it gated")

    @classmethod
    def of(cls, found: Laboratory, *, symbol: str, preset: str) -> SearchRecord:
        """What the registry keeps of ``found``, the search of ``symbol`` with ``preset``."""
        search = found.config.search
        return cls(
            symbol=family_symbol(symbol),
            frequency=found.frequency,
            start=found.start,
            end=found.end,
            holdout_start=found.holdout_start,
            preset=preset,
            seed=search.seed,
            direction=SearchDirection(search.direction),
            tried=found.tried,
            prior_tried=found.prior_tried,
            refused=found.refused,
            gated=len(found.gated),
            finalists=tuple(f.strategy.definition_hash for f in found.finalists),
        )


@dataclass(frozen=True, slots=True)
class _Market:
    """What every backtest of a run trades with."""

    costs: CostModel | MarketCosts
    initial_capital: float
    funding: pd.Series | None
    borrow: pd.Series | None

    def on(self, index: pd.Index) -> _Market:
        """The same market on the bars of ``index`` only."""
        return _Market(
            costs=self.costs.on(index) if isinstance(self.costs, MarketCosts) else self.costs,
            initial_capital=self.initial_capital,
            funding=None if self.funding is None else self.funding.loc[index],
            borrow=None if self.borrow is None else self.borrow.loc[index],
        )


class _Trials:
    """Every strategy backtested, counted, and a uniform sample of them (algorithm R)."""

    def __init__(self, capacity: int, seed: int) -> None:
        self.capacity = capacity
        self.rng = np.random.default_rng(seed)
        self.sample: list[BacktestResult] = []
        self.tried = 0

    def add(self, result: BacktestResult) -> None:
        self.tried += 1
        if len(self.sample) < self.capacity:
            self.sample.append(result)
            return
        slot = int(self.rng.integers(0, self.tried))
        if slot < self.capacity:
            self.sample[slot] = result


def _hall_of_fame(evolutions: tuple[Evolution, ...] | list[Evolution]) -> tuple[Scored, ...]:
    best: dict[str, Scored] = {}
    for evolution in evolutions:
        for scored in evolution.hall_of_fame:
            if math.isfinite(scored.fitness) and (
                scored.hash not in best or scored.fitness > best[scored.hash].fitness
            ):
                best[scored.hash] = scored
    return tuple(sorted(best.values(), key=lambda s: s.fitness, reverse=True))


def _rivals(evolutions: list[Evolution], trials: _Trials) -> list[StrategySpec]:
    """The hall of fame, then the sample of the trials: distinct, in that order."""
    found: dict[str, StrategySpec] = {}
    for scored in _hall_of_fame(evolutions):
        found.setdefault(scored.hash, scored.spec)
    for result in trials.sample:
        if result.strategy is not None:
            found.setdefault(result.strategy.definition_hash, result.strategy)
    return list(found.values())


def _candidates(evolution: Evolution) -> list[Scored]:
    """The hall of fame, then the last population: distinct, scored, best first."""
    seen: set[str] = set()
    found: list[Scored] = []
    for scored in (*evolution.hall_of_fame, *evolution.population):
        if scored.hash not in seen and math.isfinite(scored.fitness):
            seen.add(scored.hash)
            found.append(scored)
    return sorted(found, key=lambda s: s.fitness, reverse=True)


def _confirmed(
    gated: list[Finalist],
    series: PriceSeries,
    start: pd.Timestamp,
    plan: LaboratoryConfig,
    market: _Market,
) -> tuple[Finalist, ...]:
    """The gated candidates, each robust one with the holdout's test of them all at once.

    The robust ones are known before the holdout is traded, so they are its family: each
    shuffle of the holdout's bars scores the best of them, and a candidate is tested
    against that (a *Reality Check* on the holdout). The bars before keep their order, so
    the search and its choice are the same in every shuffle.
    """
    robust = [f.strategy for f in gated if f.robust]
    if not robust:
        return tuple(gated)
    shuffles = Shuffles(
        series,
        permutations=plan.holdout_permutations,
        seed=plan.budget.seed,
        costs=market.costs,
        initial_capital=market.initial_capital,
        funding=market.funding,
        borrow=market.borrow,
        trade_from=start,
        since=start,
    )
    found: list[Finalist] = []
    for finalist in gated:
        if not finalist.robust:
            found.append(finalist)
            continue
        key = finalist.strategy.definition_hash
        test = permutation_test(
            series,
            finalist.strategy,
            costs=market.costs,
            initial_capital=market.initial_capital,
            funding=market.funding,
            borrow=market.borrow,
            trade_from=start,
            since=start,
            permutations=plan.holdout_permutations,
            seed=plan.budget.seed,
            rivals=[s for s in robust if s.definition_hash != key],
            shuffles=shuffles,
        )
        found.append(replace(finalist, confirmation=Confirmation(test, plan.holdout_level)))
    return tuple(found)


def _split(series: PriceSeries, holdout: float) -> int:
    """The first bar of the holdout (CryptoWorld's ``_partition``)."""
    n = len(series.bars)
    if n < MIN_BARS:
        raise DomainError(
            f"The Laboratory needs at least {MIN_BARS} bars of {series.instrument.symbol}, got {n}"
        )
    split = round(n * (1.0 - holdout))
    return max(MIN_BARS // 2, min(split, n - MIN_HOLDOUT))


def laboratory(
    series: PriceSeries,
    *,
    config: LaboratoryConfig | None = None,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    on_generation: Callable[[int, Generation], None] | None = None,
    prior_trials: int = 0,
) -> Laboratory:
    """Search ``series`` for strategies and put the best through the robustness gate.

    Every strategy a search backtests is a trial, and so is every one the earlier searches
    of the same market tried: a market searched seven nights is deflated by the seven
    (ADR-0076). ``prior_trials`` says how many those were; their returns are not kept, so
    the variance between trials is this search's.

    Args:
        series: The whole history, holdout included.
        config: The settings (``balanced`` by default).
        costs: As :func:`backtest_strategy`.
        initial_capital: As :func:`backtest_strategy`.
        funding: As :func:`backtest_strategy`.
        borrow: As :func:`backtest_strategy`.
        on_generation: Called with the round and each generation once scored.
        prior_trials: Strategies the earlier searches of this market tried.

    Raises:
        DomainError: Fewer than :data:`MIN_BARS` bars, a search of the short side on a market
            that cannot be shorted, negative ``prior_trials``, or as
            :func:`backtest_strategy` for the holdout.
    """
    if prior_trials < 0:
        raise DomainError(f"prior_trials counts searches already made: {prior_trials} < 0")
    plan = config or LABORATORY_PRESETS["balanced"]
    if (
        isinstance(costs, MarketCosts)
        and not costs.profile.shortable
        and plan.search.direction != SearchDirection.LONG
    ):
        raise DomainError(
            f"{costs.profile.name} cannot be sold short, and a {plan.search.direction} search "
            "shorts: search its perpetual, or the long side"
        )
    split = _split(series, plan.holdout)
    index = series.bars.index
    searched = series.head(split)
    whole = _Market(costs, initial_capital, funding, borrow)
    market = whole.on(index[:split])
    trials = _Trials(plan.trials, plan.search.seed)
    shuffles = Shuffles(  # every candidate is tested on the same shuffles
        searched,
        permutations=plan.budget.permutations,
        seed=plan.budget.seed,
        costs=market.costs,
        initial_capital=market.initial_capital,
        funding=market.funding,
        borrow=market.borrow,
    )
    folds = Folds(  # every strategy walks forward on the same cuts, gated or scored
        searched,
        splits=plan.budget.splits,
        costs=market.costs,
        initial_capital=market.initial_capital,
        funding=market.funding,
        borrow=market.borrow,
    )
    readings = Readings(searched)  # and reads the same indicators
    memo: dict[str, StrategyFitness] = {}
    refused = 0

    def score(spec: StrategySpec) -> float:
        nonlocal refused
        key = spec.definition_hash
        if key not in memo:
            found = strategy_fitness(
                searched,
                spec,
                splits=plan.budget.splits,
                parsimony=plan.parsimony,
                costs=market.costs,
                initial_capital=market.initial_capital,
                funding=market.funding,
                borrow=market.borrow,
                folds=folds,
                readings=readings,
            )
            memo[key] = found
            if found.backtest is None:
                refused += 1
            else:
                trials.add(found.backtest)
        return memo[key].value

    evolutions: list[Evolution] = []
    gated: list[Finalist] = []
    for round_ in range(plan.restarts):
        settings = replace(plan.search, seed=plan.search.seed + round_ * RESTART_SEED)

        def report(generation: Generation, round_: int = round_) -> None:
            if on_generation is not None:
                on_generation(round_, generation)

        evolutions.append(evolve(score, settings, on_generation=report))
        rivals = _rivals(evolutions, trials)
        tested = {f.strategy.definition_hash for f in gated}
        fresh = [c for c in _candidates(evolutions[-1]) if c.hash not in tested]
        for candidate in fresh[: plan.attempts]:
            if sum(f.robust for f in gated) >= plan.finalists:
                break
            robustness = strategy_robustness(
                searched,
                candidate.spec,
                costs=market.costs,
                initial_capital=market.initial_capital,
                funding=market.funding,
                borrow=market.borrow,
                budget=plan.budget,
                trials=list(trials.sample),
                tried=trials.tried + prior_trials,
                rivals=rivals,
                shuffles=shuffles,
                folds=folds,
            )
            holdout = backtest_strategy(
                series,
                candidate.spec,
                costs=whole.costs,
                initial_capital=whole.initial_capital,
                funding=whole.funding,
                borrow=whole.borrow,
                trade_from=index[split],
            )
            gated.append(
                Finalist(fitness=memo[candidate.hash], robustness=robustness, holdout=holdout)
            )
        if sum(f.robust for f in gated) >= plan.finalists:
            break
    return Laboratory(
        instrument=series.instrument,
        frequency=series.frequency,
        start=index[0],
        end=index[-1],
        holdout_start=index[split],
        evolutions=tuple(evolutions),
        gated=_confirmed(gated, series, index[split], plan, whole),
        tried=trials.tried,
        refused=refused,
        sampled=len(trials.sample),
        config=plan,
        prior_tried=prior_trials,
    )
