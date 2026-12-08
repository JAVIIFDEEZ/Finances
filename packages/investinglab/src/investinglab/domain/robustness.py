"""Every robustness control of a strategy at once, and its verdict (ADR-0055).

CryptoWorld's ``run_spec_robustness_suite`` for a strategy of the grammar, on InvestingLab's
pieces: one call answers whether a backtest can be believed.

* **Overfitting and deflation:** the PBO and the deflated Sharpe ratio over the trials of the
  search that found the strategy, when there are any; otherwise over its neighbours, which
  measure parameter sensitivity, not selection (and say so: :attr:`TrialSource.NEIGHBOURS`).
* **Walk-forward:** the strategy fixed, its Sharpe ratio before each cut and after it.
* **The trade bootstrap, the permutation test and the bias checks** (ADR-0053, ADR-0054).
* **The verdict** of all of them (ADR-0054).

The budget of each control is a :class:`RobustnessBudget`; ``fast``, ``balanced`` and
``thorough`` are CryptoWorld's presets.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.backtest import NO_COSTS, CostModel
from investinglab.analytics.search import neighbour
from investinglab.analytics.validation import Diagnostics, WalkForwardEfficiency
from investinglab.domain.backtest import deflated_sharpe, overfitting
from investinglab.domain.costs import MarketCosts
from investinglab.domain.errors import DomainError
from investinglab.domain.strategy import (
    Readings,
    backtest_strategy,
    permutation_test,
    strategy_bias,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    import pandas as pd

    from investinglab.analytics.search import StrategySpec
    from investinglab.analytics.validation import (
        DeflatedSharpe,
        Overfitting,
        RobustnessVerdict,
        TradeBootstrap,
    )
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.series import PriceSeries
    from investinglab.domain.strategy import PermutationTest, Shuffles, StrategyBias
    from investinglab.reporting.entrypoints import MarkdownReport

__all__ = [
    "PRESETS",
    "Folds",
    "RobustnessBudget",
    "StrategyRobustness",
    "TrialSource",
    "WalkForward",
    "WalkForwardFold",
    "strategy_robustness",
    "walk_forward",
]

MIN_FOLD: Final = 20
"""Fewest bars of a walk-forward's test (and of each of its folds)."""
MIN_TRAIN: Final = 60
"""Fewest bars a walk-forward trains on before its first test."""
_NEAR_ZERO: Final = 1e-9


@dataclass(frozen=True, slots=True)
class WalkForwardFold:
    """One cut of a walk-forward: the strategy before it and after it.

    Attributes:
        test_start: The first bar of its test.
        test_end: The last bar of its test.
        in_sample: Annualised Sharpe ratio on every bar before the test (``None``: it never
            traded there).
        out_of_sample: Annualised Sharpe ratio on the test.
        chosen: The definition hash of the strategy the fold traded: the strategy, or the
            best of the search before the cut when there were rivals.
    """

    test_start: pd.Timestamp
    test_end: pd.Timestamp
    in_sample: float | None
    out_of_sample: float | None
    chosen: str | None = None


@dataclass(frozen=True, slots=True)
class WalkForward:
    """A strategy's Sharpe ratio before and after each cut of its history, the strategy fixed.

    The means are over the folds where the strategy traded; those where it did not are left
    out (a Sharpe ratio it never had is not a zero).
    """

    folds: tuple[WalkForwardFold, ...]

    @property
    def in_sample_sharpe(self) -> float | None:
        """Mean in-sample Sharpe ratio."""
        found = [f.in_sample for f in self.folds if f.in_sample is not None]
        return float(np.mean(found)) if found else None

    @property
    def out_of_sample_sharpe(self) -> float | None:
        """Mean out-of-sample Sharpe ratio."""
        found = [f.out_of_sample for f in self.folds if f.out_of_sample is not None]
        return float(np.mean(found)) if found else None

    @property
    def efficiency(self) -> float | None:
        """Out-of-sample over in-sample Sharpe (CryptoWorld's rule when in-sample is not > 0).

        With no in-sample edge there is nothing to lose: 1 if it earns out of sample, 0 if not.
        ``None`` without both means.
        """
        inside, outside = self.in_sample_sharpe, self.out_of_sample_sharpe
        if inside is None or outside is None:
            return None
        if inside > _NEAR_ZERO:
            return outside / inside
        return 1.0 if outside > 0 else 0.0

    def summary(self) -> WalkForwardEfficiency | None:
        """What the verdict reads of it (``None`` if it has no efficiency)."""
        efficiency, outside = self.efficiency, self.out_of_sample_sharpe
        if efficiency is None or outside is None:
            return None
        return WalkForwardEfficiency(efficiency=efficiency, out_of_sample_sharpe=outside)


def _sharpe(result: BacktestResult) -> float | None:
    found = result.significance().sharpe
    return None if found is None else found.point


def _ranked(sharpe: float | None) -> float:
    """A Sharpe ratio to rank by: one it never had ranks below any it had."""
    return -math.inf if sharpe is None else sharpe


def _until(
    series: PriceSeries,
    end: int,
    costs: CostModel | MarketCosts,
    funding: pd.Series | None,
    borrow: pd.Series | None,
) -> tuple[PriceSeries, CostModel | MarketCosts, pd.Series | None, pd.Series | None]:
    """The first ``end`` bars, with the costs, funding and borrow of those bars."""
    prices = series.head(end)
    index = prices.bars.index
    return (
        prices,
        costs.on(index) if isinstance(costs, MarketCosts) else costs,
        None if funding is None else funding.loc[index],
        None if borrow is None else borrow.loc[index],
    )


@dataclass(frozen=True, slots=True)
class _Cut:
    """The first bars of a history, their market, and what strategies read from them."""

    prices: PriceSeries
    costs: CostModel | MarketCosts
    funding: pd.Series | None
    borrow: pd.Series | None
    readings: Readings


class Folds:
    """The cuts of a walk-forward, and each strategy's Sharpe ratio before and after each.

    A search walks forward the selection of every candidate it gates against the same
    rivals: give each of its walk-forwards the same ``Folds`` (:func:`walk_forward`,
    :func:`strategy_robustness`) and each strategy's ratio before each cut, and after it, is
    computed once, not once per candidate. The results are the same to the last bit. A
    walk-forward of another history, market or number of cuts refuses it. Each cut keeps
    what the strategies read from its bars (:class:`~investinglab.domain.strategy.Readings`),
    so a search's strategies share their indicators too.

    Attributes:
        series: The history it cuts.
        splits: Cuts.
        costs: As :func:`backtest_strategy`.
        initial_capital: As :func:`backtest_strategy`.
        funding: As :func:`backtest_strategy`.
        borrow: As :func:`backtest_strategy`.
    """

    __slots__ = (
        "_after",
        "_before",
        "_histories",
        "borrow",
        "costs",
        "funding",
        "initial_capital",
        "series",
        "splits",
    )

    def __init__(
        self,
        series: PriceSeries,
        *,
        splits: int = 4,
        costs: CostModel | MarketCosts = NO_COSTS,
        initial_capital: float = 10_000.0,
        funding: pd.Series | None = None,
        borrow: pd.Series | None = None,
    ) -> None:
        """Prepare the cuts; each strategy is traded on them when first asked for.

        Raises:
            DomainError: Fewer than one split.
        """
        if splits < 1:
            raise DomainError(f"A walk-forward needs at least one split, got {splits}")
        self.series = series
        self.splits = splits
        self.costs = costs
        self.initial_capital = initial_capital
        self.funding = funding
        self.borrow = borrow
        self._histories: dict[int, _Cut] = {}
        self._before: dict[tuple[str, int], float | None] = {}
        self._after: dict[tuple[str, int], float | None] = {}

    def cuts(self) -> list[tuple[int, int]]:
        """Where each test starts and stops (the bar after its last), the short ones skipped."""
        n = len(self.series.bars.index)
        fold = n // (self.splits + 1)
        if fold < MIN_FOLD:
            return []
        found: list[tuple[int, int]] = []
        for k in range(1, self.splits + 1):
            start = k * fold
            end = n if k == self.splits else (k + 1) * fold
            if start >= MIN_TRAIN and end - start >= MIN_FOLD:
                found.append((start, end))
        return found

    def _history(self, end: int) -> _Cut:
        """The first ``end`` bars and their market, and what the strategies read from them."""
        if end not in self._histories:
            prices, costs, funding, borrow = _until(
                self.series, end, self.costs, self.funding, self.borrow
            )
            self._histories[end] = _Cut(prices, costs, funding, borrow, Readings(prices))
        return self._histories[end]

    def before(self, strategy: StrategySpec, start: int) -> float | None:
        """The strategy's ratio on the bars before ``start`` (``None``: it never traded)."""
        key = (strategy.definition_hash, start)
        if key not in self._before:
            train = self._history(start)
            self._before[key] = _sharpe(
                backtest_strategy(
                    train.prices,
                    strategy,
                    costs=train.costs,
                    initial_capital=self.initial_capital,
                    funding=train.funding,
                    borrow=train.borrow,
                    readings=train.readings,
                )
            )
        return self._before[key]

    def after(self, strategy: StrategySpec, start: int, end: int) -> float | None:
        """The strategy's ratio from ``start`` to ``end``, its indicators warmed before."""
        key = (strategy.definition_hash, start)
        if key not in self._after:
            tested = self._history(end)
            self._after[key] = _sharpe(
                backtest_strategy(
                    tested.prices,
                    strategy,
                    costs=tested.costs,
                    initial_capital=self.initial_capital,
                    funding=tested.funding,
                    borrow=tested.borrow,
                    trade_from=self.series.bars.index[start],
                    readings=tested.readings,
                )
            )
        return self._after[key]

    def fits(self, other: Folds) -> bool:
        """Whether ``other`` cuts the same history the same way, with the same market."""
        return (
            other.series is self.series
            and other.splits == self.splits
            and other.costs is self.costs
            and other.initial_capital == self.initial_capital
            and other.funding is self.funding
            and other.borrow is self.borrow
        )


def walk_forward(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    splits: int = 4,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    rivals: Sequence[StrategySpec] = (),
    folds: Folds | None = None,
) -> WalkForward:
    """The strategy, fixed, before and after each of ``splits`` cuts of its history.

    The series is cut into ``splits + 1`` folds (CryptoWorld's ``walk_forward_oos``); fold
    ``k`` is tested after training on every bar before it. Nothing is fitted: the in-sample
    Sharpe ratio is what the history before the cut showed, the out-of-sample one what came
    next. The test trades from its first bar with its indicators warmed on the bars before,
    as it would have live (CryptoWorld recompiles the test cold). A fold with fewer than
    :data:`MIN_TRAIN` bars before it or :data:`MIN_FOLD` in it is skipped.

    With ``rivals`` (the rest of the search it was chosen from), it walks forward the
    selection, not the strategy chosen with hindsight: before each cut the best of all of
    them by in-sample Sharpe is chosen, and that one is tested after it. A strategy chosen
    on the whole history has already seen every fold (ADR-0056).

    Args:
        series: The history.
        strategy: The strategy.
        splits: Cuts.
        costs: As :func:`backtest_strategy`.
        initial_capital: As :func:`backtest_strategy`.
        funding: As :func:`backtest_strategy`.
        borrow: As :func:`backtest_strategy`.
        rivals: The rest of the search it was chosen from.
        folds: The cuts, shared by the candidates of one search (:class:`Folds`): of
            ``series``, with this market and number of splits.

    Raises:
        DomainError: Fewer than one split, ``folds`` that do not fit, or as
            :func:`backtest_strategy`.
    """
    cut = Folds(
        series,
        splits=splits,
        costs=costs,
        initial_capital=initial_capital,
        funding=funding,
        borrow=borrow,
    )
    if folds is not None:
        if not folds.fits(cut):
            raise DomainError("These folds are of another history, market or number of splits")
        cut = folds
    index = series.bars.index
    found: list[WalkForwardFold] = []
    for start, end in cut.cuts():
        inside, chosen = max(
            ((cut.before(spec, start), spec) for spec in (strategy, *rivals)),
            key=lambda pair: _ranked(pair[0]),
        )
        found.append(
            WalkForwardFold(
                test_start=index[start],
                test_end=index[end - 1],
                in_sample=inside,
                out_of_sample=cut.after(chosen, start, end),
                chosen=chosen.definition_hash,
            )
        )
    return WalkForward(folds=tuple(found))


@dataclass(frozen=True, slots=True)
class RobustnessBudget:
    """How much each control computes (CryptoWorld's ``SpecRobustnessConfig``).

    Attributes:
        neighbours: Configurations for the PBO and the deflated Sharpe without a search's
            trials (the strategy and its neighbours).
        permutations: Shuffles of the permutation test.
        simulations: Simulations of the trade bootstrap.
        splits: Cuts of the walk-forward.
        seed: Seed of every draw.
    """

    neighbours: int = 16
    permutations: int = 120
    simulations: int = 800
    splits: int = 4
    seed: int = 42


PRESETS: Final[Mapping[str, RobustnessBudget]] = MappingProxyType(
    {
        "fast": RobustnessBudget(neighbours=8, permutations=40, simulations=300, splits=3),
        "balanced": RobustnessBudget(),
        "thorough": RobustnessBudget(neighbours=24, permutations=250, simulations=1200, splits=5),
    }
)
"""CryptoWorld's budgets: ``balanced`` by default."""


class TrialSource(StrEnum):
    """Where the PBO and the deflated Sharpe's trials came from."""

    SEARCH = "search"
    """The configurations the search tried: they measure selection."""
    NEIGHBOURS = "neighbours"
    """The strategy's neighbours: they measure parameter sensitivity, and deflate little."""


@dataclass(frozen=True, slots=True)
class StrategyRobustness:
    """Every robustness control of a strategy, and the verdict they give.

    Attributes:
        backtest: The strategy's backtest.
        trials: Where the PBO's and the deflated Sharpe's configurations came from.
        overfitting: The PBO (``None`` with too few configurations or bars).
        deflated: The deflated Sharpe ratio (``None`` without a Sharpe ratio).
        walk_forward: Its walk-forward, the strategy fixed.
        bootstrap: Its trades resampled (``None`` with fewer than two).
        permutation: Its permutation test.
        bias: Its look-ahead and recursive-drift checks.
        verdict: The score and the verdict.
        budget: What each control computed.
        diagnostics: What the verdict read of each control, to weigh it with another policy.
    """

    backtest: BacktestResult = field(repr=False)
    trials: TrialSource
    overfitting: Overfitting | None
    deflated: DeflatedSharpe | None
    walk_forward: WalkForward = field(repr=False)
    bootstrap: TradeBootstrap | None = field(repr=False)
    permutation: PermutationTest = field(repr=False)
    bias: StrategyBias = field(repr=False)
    verdict: RobustnessVerdict
    budget: RobustnessBudget
    diagnostics: Diagnostics = field(default_factory=Diagnostics, repr=False)

    def report(self, language: str = "es") -> MarkdownReport:
        """Its Markdown report: the verdict and why, and every control with its figure.

        The Sharpe ratio goes with its uncertainty and the number of configurations tried.

        Args:
            language: ``es`` (default) or ``en``.
        """
        from investinglab.reporting.entrypoints import robustness_report  # noqa: PLC0415

        return robustness_report(self, language=language)


def strategy_robustness(
    series: PriceSeries,
    strategy: StrategySpec,
    *,
    costs: CostModel | MarketCosts = NO_COSTS,
    initial_capital: float = 10_000.0,
    funding: pd.Series | None = None,
    borrow: pd.Series | None = None,
    trade_from: pd.Timestamp | None = None,
    budget: RobustnessBudget | None = None,
    trials: Sequence[BacktestResult] | None = None,
    tried: int | None = None,
    rivals: Sequence[StrategySpec] | None = None,
    shuffles: Shuffles | None = None,
    folds: Folds | None = None,
) -> StrategyRobustness:
    """Run every robustness control of ``strategy`` and weigh them into a verdict.

    Args:
        series: The prices, with the warm-up before ``trade_from``.
        strategy: The strategy.
        costs: As :func:`backtest_strategy`.
        initial_capital: As :func:`backtest_strategy`.
        funding: As :func:`backtest_strategy`.
        borrow: As :func:`backtest_strategy`.
        trade_from: As :func:`backtest_strategy`.
        budget: What each control computes (``balanced`` by default).
        trials: The backtests of the search that chose it, if any: the PBO and the deflated
            Sharpe then measure selection, and the permutation test and the walk-forward
            test the selection too (the strategies of the trials are its rivals). Without
            them, its neighbours stand in.
        tried: How many configurations the search tried, when ``trials`` is a sample.
        rivals: The strategies the selection chose among, when they are not only those of
            ``trials``: the Laboratory adds its hall of fame to the uniform sample of every
            trial. They are the rivals of the walk-forward and of the permutation test of
            the selection; a few of the best alone would understate the luck of the choice
            (ADR-0061). Ignored without ``trials``.
        shuffles: The shuffles of the permutation test, shared by the candidates of one
            search (:class:`~investinglab.domain.strategy.Shuffles`): each strategy's ratio
            on each shuffle is then computed once. Of ``series``, with this market and the
            budget's permutations and seed.
        folds: The cuts of the walk-forward, shared by the candidates of one search
            (:class:`Folds`): each strategy's ratio before and after each cut is then
            computed once. Of ``series``, with this market and the budget's splits.

    Raises:
        DomainError: As :func:`backtest_strategy`, or ``shuffles`` or ``folds`` that do not
            fit.
    """
    plan = budget or PRESETS["balanced"]

    def run(spec: StrategySpec) -> BacktestResult:
        return backtest_strategy(
            series,
            spec,
            costs=costs,
            initial_capital=initial_capital,
            funding=funding,
            borrow=borrow,
            trade_from=trade_from,
        )

    result = run(strategy)
    others: list[StrategySpec] = []
    if trials is not None and len(trials) >= 2:  # noqa: PLR2004 - a comparison needs two
        source, compared, deflating = TrialSource.SEARCH, list(trials), list(trials)
        chosen_among = [t.strategy for t in trials] if rivals is None else list(rivals)
        others = [s for s in chosen_among if s is not None and s != strategy]
    else:
        rng = np.random.default_rng(plan.seed)
        nearby = [run(neighbour(strategy, rng)) for _ in range(max(plan.neighbours - 1, 1))]
        source, compared, deflating = TrialSource.NEIGHBOURS, [result, *nearby], nearby
        tried = None  # the neighbours drawn are all there are
    overfit = overfitting(compared)
    deflated = deflated_sharpe(result, deflating, tried=tried)
    walk = walk_forward(
        series,
        strategy,
        splits=plan.splits,
        costs=costs,
        initial_capital=initial_capital,
        funding=funding,
        borrow=borrow,
        rivals=others,
        folds=folds,
    )
    bootstrap = result.bootstrap(simulations=plan.simulations, seed=plan.seed)
    permuted = permutation_test(
        series,
        strategy,
        costs=costs,
        initial_capital=initial_capital,
        funding=funding,
        borrow=borrow,
        trade_from=trade_from,
        permutations=plan.permutations,
        seed=plan.seed,
        rivals=others,
        shuffles=shuffles,
    )
    bias = strategy_bias(series, strategy, trade_from=trade_from, seed=plan.seed)
    summary = walk.summary()
    diagnostics = Diagnostics(
        pbo=None if overfit is None else overfit.pbo,
        dsr=None if deflated is None else deflated.dsr,
        walk_forward=() if summary is None else (summary,),
        profit_share=None if bootstrap is None else bootstrap.profit_share,
        p_value=permuted.p_value,
        leaky=bias.leaky,
        unstable=bias.unstable,
    )
    return StrategyRobustness(
        backtest=result,
        trials=source,
        overfitting=overfit,
        deflated=deflated,
        walk_forward=walk,
        bootstrap=bootstrap,
        permutation=permuted,
        bias=bias,
        verdict=diagnostics.verdict(),
        budget=plan,
        diagnostics=diagnostics,
    )
