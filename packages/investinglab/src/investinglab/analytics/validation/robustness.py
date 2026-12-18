"""Whether a selected strategy survives the search that found it (ADR-0053).

Trying more configurations raises the best Sharpe ratio even when none has an edge: the
*false strategy theorem* (Bailey & López de Prado). A Sharpe of 2 found among five trials
and one found among five thousand are different claims. These measures, CryptoWorld's
``backtest_robustness`` checked against its own output, say how much of a result the search
explains:

* **Expected maximum Sharpe** of ``N`` trials without edge, and its curve against ``N``.
* **Effective number of trials:** trials clustered by the correlation of their returns, so
  that a genetic search exploring one neighbourhood is not counted as thousands of tries.
* **Deflated Sharpe ratio (DSR):** the probabilistic Sharpe ratio against that expected
  maximum: the probability that the selected Sharpe is real once the search is accounted
  for.
* **Probability of backtest overfitting (PBO)** by combinatorially symmetric
  cross-validation (Bailey et al., 2014): how often the best configuration in sample ranks
  below the median out of sample.
* **Combinatorial paths:** the distribution of the Sharpe ratio over every combination of
  ``k`` of a series' blocks, instead of the single path a walk-forward measures.
* **A bootstrap of the trades:** their order and mix resampled, for the spread of the final
  return and of the drawdown.

Numbers without words, unrounded; what cannot be estimated is ``None`` or excluded and
counted, never a zero made up.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations
from typing import TYPE_CHECKING, Final

import numpy as np
from scipy.stats import norm

from investinglab.analytics.validation.significance import sharpe_moments

if TYPE_CHECKING:
    from collections.abc import Sequence

    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "EULER_MASCHERONI",
    "DeflatedSharpe",
    "EffectiveTrials",
    "Overfitting",
    "PathDistribution",
    "TradeBootstrap",
    "TrialDispersion",
    "bootstrap_trades",
    "combinatorial_paths",
    "deflated_sharpe_ratio",
    "effective_trials",
    "expected_max_sharpe",
    "expected_max_sharpe_curve",
    "probability_of_backtest_overfitting",
    "trial_dispersion",
]

EULER_MASCHERONI: Final = 0.5772156649015329
_MIN_RETURNS: Final = 2
_LOGIT_EDGE: Final = 1e-6
"""How close to 0 or 1 a relative rank is let go before its logit."""


def _per_period_sharpe(values: NDArray[np.float64]) -> float | None:
    """Mean over sample deviation; ``None`` for fewer than two returns or constant ones."""
    if values.size < _MIN_RETURNS or np.ptp(values) == 0:
        return None
    deviation = float(values.std(ddof=1))
    return float(values.mean() / deviation) if deviation > 0 else None


def expected_max_sharpe(variance: float, trials: int) -> float:
    """The best per-period Sharpe ratio ``trials`` strategies without edge are expected to show.

    ``√V·[(1 - g)·Z(1 - 1/N) + g·Z(1 - 1/(N·e))]``, the expected maximum of ``N`` normal
    draws of variance ``V`` (``g``: the Euler-Mascheroni constant). Zero for one trial or no
    variance.
    """
    if trials <= 1 or variance <= 0:
        return 0.0
    z1 = float(norm.ppf(1 - 1.0 / trials))
    z2 = float(norm.ppf(1 - 1.0 / (trials * math.e)))
    return math.sqrt(variance) * ((1 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)


def expected_max_sharpe_curve(
    variance: float, trials: int, *, points: int = 24
) -> list[tuple[int, float]]:
    """The expected maximum Sharpe against the number of trials, up to ``trials``.

    Points spaced logarithmically: where an observed Sharpe ratio stays above the curve at
    its own number of trials, the search alone does not explain it.
    """
    top = max(trials, 2)
    grid = np.unique(np.round(np.geomspace(1, top, num=max(2, points))).astype(int))
    return [(int(n), expected_max_sharpe(variance, int(n))) for n in grid]


@dataclass(frozen=True, slots=True)
class TrialDispersion:
    """How far apart the Sharpe ratios of a search's trials are.

    Attributes:
        variance: Sample variance of their per-period Sharpe ratios; zero with fewer than
            two of them.
        sampled: Trials with a Sharpe ratio: two returns or more, not all equal.
    """

    variance: float
    sampled: int


def trial_dispersion(trial_returns: Sequence[ArrayLike]) -> TrialDispersion:
    """The dispersion of the trials' per-period Sharpe ratios, which sets a search's luck.

    A trial that never traded has no Sharpe ratio: it is left out (a zero would be made up,
    and would widen it).
    """
    ratios = []
    for trial in trial_returns:
        found = _per_period_sharpe(np.asarray(trial, dtype=np.float64))
        if found is not None:
            ratios.append(found)
    sampled = len(ratios)
    variance = float(np.var(ratios, ddof=1)) if sampled > 1 else 0.0
    return TrialDispersion(variance=variance, sampled=sampled)


@dataclass(frozen=True, slots=True)
class EffectiveTrials:
    """How many independent trials a search made.

    Attributes:
        trials: Trials with at least two returns.
        effective: Groups of trials linked by a chain of correlations at least ``threshold``.
        threshold: The correlation that joins two trials.
    """

    trials: int
    effective: int
    threshold: float

    @property
    def clustered(self) -> bool:
        """Whether some trials were near copies of others."""
        return self.effective < self.trials


def effective_trials(
    trial_returns: Sequence[ArrayLike], *, threshold: float = 0.9
) -> EffectiveTrials:
    """The trials of a search, clustered by the correlation of their returns (single linkage).

    A genetic search evaluates many near-identical genomes: counting them as independent
    would deflate a legitimate champion for having explored one neighbourhood thoroughly.
    Constant series correlate with nothing and stay groups of their own. Quadratic in the
    trials: sample them first when there are tens of thousands.

    Raises:
        ValueError: A threshold outside (0, 1].
    """
    if not 0 < threshold <= 1:
        raise ValueError(f"threshold must be in (0, 1], got {threshold}")
    series = [np.asarray(r, dtype=np.float64) for r in trial_returns]
    series = [s for s in series if s.size >= _MIN_RETURNS]
    n = len(series)
    if n <= 1:
        return EffectiveTrials(trials=n, effective=n, threshold=threshold)
    length = min(s.size for s in series)
    matrix = np.column_stack([s[:length] for s in series])
    varying = matrix.std(axis=0, ddof=1) > 0
    correlation = np.eye(n)
    if varying.sum() >= _MIN_RETURNS:
        found = np.nan_to_num(np.corrcoef(matrix[:, varying], rowvar=False), nan=0.0)
        where = np.flatnonzero(varying)
        correlation[np.ix_(where, where)] = found
    parent = list(range(n))

    def root(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for i in range(n):
        for j in range(i + 1, n):
            if abs(correlation[i, j]) >= threshold:
                ri, rj = root(i), root(j)
                if ri != rj:
                    parent[ri] = rj
    return EffectiveTrials(
        trials=n, effective=len({root(i) for i in range(n)}), threshold=threshold
    )


@dataclass(frozen=True, slots=True)
class DeflatedSharpe:
    """A selected Sharpe ratio deflated by the search that found it.

    Attributes:
        dsr: Probability that its true Sharpe ratio beats what the search alone would show.
        sharpe: Its per-period Sharpe ratio.
        threshold: The expected maximum per-period Sharpe of the search without edge.
        trials: Trials the search made: the declared count, or every trial given (those
            that never traded too: the search spent them).
        sampled: Trials whose returns gave the variance (those with a Sharpe ratio).
        variance: Variance of the trials' per-period Sharpe ratios.
    """

    dsr: float
    sharpe: float
    threshold: float
    trials: int
    sampled: int
    variance: float


def deflated_sharpe_ratio(
    returns: ArrayLike, trial_returns: Sequence[ArrayLike], *, trials: int | None = None
) -> DeflatedSharpe | None:
    """The deflated Sharpe ratio of ``returns``, selected among ``trial_returns``.

    The trials give the variance between them; ``trials`` declares how many there were
    when only a sample of their returns was kept (a search that evaluated 3,000 genomes
    and kept 300 deflates by 3,000; a count below the trials given is raised to them). A
    trial that never traded has no Sharpe ratio: it counts in the trials, not in the
    variance (a zero would be made up, and would widen it).

    ``None`` where the selected Sharpe ratio cannot be estimated.
    """
    values = np.asarray(returns, dtype=np.float64)
    moments = sharpe_moments(values)
    if moments is None:
        return None
    dispersion = trial_dispersion(trial_returns)
    given = len(trial_returns)
    count = max(int(trials or 0), given, 1)
    threshold = expected_max_sharpe(dispersion.variance, count)
    numerator = moments.variance_numerator
    if numerator <= 0:
        dsr = 0.0
    else:
        statistic = (moments.sharpe - threshold) * math.sqrt(moments.observations - 1)
        dsr = float(norm.cdf(statistic / math.sqrt(numerator)))
    return DeflatedSharpe(
        dsr=dsr,
        sharpe=moments.sharpe,
        threshold=threshold,
        trials=count,
        sampled=dispersion.sampled,
        variance=dispersion.variance,
    )


@dataclass(frozen=True, slots=True)
class Overfitting:
    """The probability of backtest overfitting of a set of configurations.

    Attributes:
        pbo: Share of the splits where the best configuration in sample ranks at or below
            the median out of sample.
        partitions: Blocks the returns were cut into (even).
        combinations: Splits of half the blocks in sample and half out.
        configurations: Configurations compared.
        logits: Logit of the out-of-sample relative rank of the in-sample best, per split.
    """

    pbo: float
    partitions: int
    combinations: int
    configurations: int
    logits: tuple[float, ...] = field(repr=False)


def _partition_sharpe(rows: NDArray[np.float64]) -> NDArray[np.float64]:
    """Per-period Sharpe ratio of each configuration (column) over some rows.

    For ranking, a configuration with no varying return scores zero: it earned nothing.
    """
    mean = rows.mean(axis=0)
    deviation = rows.std(axis=0, ddof=1)
    return np.divide(mean, deviation, out=np.zeros_like(mean), where=deviation > 0)


def probability_of_backtest_overfitting(
    returns: ArrayLike, *, partitions: int = 10
) -> Overfitting | None:
    """PBO by CSCV over ``returns``, a matrix of bars (rows) by configurations (columns).

    The bars are cut into ``partitions`` blocks (one fewer if odd); every choice of half of
    them is the sample, the rest out of sample. The best configuration in sample is ranked
    out of sample; PBO is the share of splits where it ranks in the lower half. High:
    selection by in-sample performance does not carry out of sample.

    ``None`` with fewer than two configurations or fewer bars than blocks.

    Raises:
        ValueError: ``returns`` is not a matrix.
    """
    matrix = np.asarray(returns, dtype=np.float64)
    if matrix.ndim != 2:  # noqa: PLR2004 - bars by configurations
        raise ValueError(f"returns must be a matrix of bars by configurations, got {matrix.ndim}D")
    bars, configurations = matrix.shape
    blocks_count = partitions - partitions % 2
    if configurations < 2 or blocks_count < 2 or bars < blocks_count:  # noqa: PLR2004
        return None
    blocks = np.array_split(np.arange(bars), blocks_count)
    logits = []
    for chosen in combinations(range(blocks_count), blocks_count // 2):
        inside = set(chosen)
        in_rows = np.concatenate([blocks[i] for i in chosen])
        out_rows = np.concatenate([blocks[i] for i in range(blocks_count) if i not in inside])
        in_sample = _partition_sharpe(matrix[in_rows])
        out_sample = _partition_sharpe(matrix[out_rows])
        best = int(np.argmax(in_sample))
        rank = float((out_sample < out_sample[best]).sum()) / max(configurations - 1, 1)
        omega = min(max(rank, _LOGIT_EDGE), 1 - _LOGIT_EDGE)
        logits.append(math.log(omega / (1 - omega)))
    found = np.asarray(logits)
    return Overfitting(
        pbo=float((found <= 0).mean()),
        partitions=blocks_count,
        combinations=len(logits),
        configurations=configurations,
        logits=tuple(logits),
    )


@dataclass(frozen=True, slots=True)
class PathDistribution:
    """The annualised Sharpe ratio over combinatorial paths of blocks.

    Attributes:
        sharpes: The ratio of each path whose ratio could be estimated.
        blocks: Blocks the paths were made of.
        per_path: Blocks in each path.
        undefined: Paths with no varying return (no ratio: left out, not counted as zero).
    """

    sharpes: tuple[float, ...] = field(repr=False)
    blocks: int
    per_path: int
    undefined: int = 0

    @property
    def paths(self) -> int:
        """Paths with a ratio."""
        return len(self.sharpes)

    def percentile(self, q: float) -> float:
        """The ratio below which ``q`` percent of the paths fall."""
        return float(np.percentile(self.sharpes, q)) if self.sharpes else math.nan

    @property
    def median(self) -> float:
        """The central expectation."""
        return self.percentile(50)

    @property
    def positive_share(self) -> float:
        """Share of the paths with a positive ratio."""
        return float(np.mean(np.asarray(self.sharpes) > 0)) if self.sharpes else math.nan


def combinatorial_paths(
    block_returns: Sequence[ArrayLike],
    *,
    per_path: int = 2,
    periods_per_year: float,
    max_paths: int = 200,
) -> PathDistribution | None:
    """The Sharpe ratio over every combination of ``per_path`` of the blocks.

    At most ``max_paths`` combinations, in lexicographic order. A walk-forward measures one
    path: the past in the order it happened, a point with a huge variance. Every
    combination of blocks gives a distribution instead, whose low
    percentile, not its mean, is the honest expectation. The strategy is fixed: the blocks'
    returns are computed once and combined here (the original CPCV refits on each).

    ``None`` with fewer than two blocks of two returns, or ``per_path`` out of range.
    """
    blocks = [np.asarray(b, dtype=np.float64) for b in block_returns]
    blocks = [b for b in blocks if b.size >= _MIN_RETURNS]
    n = len(blocks)
    if n < 2 or not 1 <= per_path <= n:  # noqa: PLR2004
        return None
    scale = math.sqrt(periods_per_year)
    sharpes: list[float] = []
    undefined = 0
    for chosen in combinations(range(n), per_path):
        if len(sharpes) + undefined >= max_paths:
            break
        ratio = _per_period_sharpe(np.concatenate([blocks[i] for i in chosen]))
        if ratio is None:
            undefined += 1
        else:
            sharpes.append(ratio * scale)
    return PathDistribution(
        sharpes=tuple(sharpes), blocks=n, per_path=per_path, undefined=undefined
    )


@dataclass(frozen=True, slots=True)
class TradeBootstrap:
    """The trades of a backtest resampled with replacement.

    Attributes:
        final_returns: Final return of each simulation (decimals).
        max_drawdowns: Largest drawdown of each simulation (a positive decimal).
    """

    final_returns: tuple[float, ...] = field(repr=False)
    max_drawdowns: tuple[float, ...] = field(repr=False)

    @property
    def simulations(self) -> int:
        """Simulations run."""
        return len(self.final_returns)

    def return_percentile(self, q: float) -> float:
        """The final return below which ``q`` percent of the simulations fall."""
        return float(np.percentile(self.final_returns, q))

    def drawdown_percentile(self, q: float) -> float:
        """The drawdown below which ``q`` percent of the simulations fall."""
        return float(np.percentile(self.max_drawdowns, q))

    @property
    def profit_share(self) -> float:
        """Share of the simulations that end with a profit."""
        return float(np.mean(np.asarray(self.final_returns) > 0))


def _max_drawdown(equity: NDArray[np.float64]) -> float:
    peaks = np.maximum.accumulate(equity)
    return float(np.max((peaks - equity) / peaks))


def bootstrap_trades(
    trade_returns: ArrayLike, *, simulations: int = 1_000, seed: int = 42
) -> TradeBootstrap | None:
    """The trades' returns resampled with replacement, compounded in each simulation.

    Answers how much of a backtest's result came from the order its trades happened to
    fall in. ``None`` with fewer than two trades.

    Raises:
        ValueError: Fewer than one simulation.
    """
    if simulations < 1:
        raise ValueError(f"simulations must be at least 1, got {simulations}")
    values = np.asarray(trade_returns, dtype=np.float64)
    if values.size < _MIN_RETURNS:
        return None
    rng = np.random.default_rng(seed)
    finals = np.empty(simulations)
    drawdowns = np.empty(simulations)
    for s in range(simulations):
        sample = rng.choice(values, size=values.size, replace=True)
        equity = np.concatenate([[1.0], np.cumprod(1 + sample)])
        finals[s] = equity[-1] - 1.0
        drawdowns[s] = _max_drawdown(equity)
    return TradeBootstrap(
        final_returns=tuple(float(v) for v in finals),
        max_drawdowns=tuple(float(v) for v in drawdowns),
    )
