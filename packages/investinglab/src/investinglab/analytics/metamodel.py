"""When a strategy's signal is right: the meta-model of its trades (ADR-0066).

CryptoWorld's ``meta_model`` and the features of its ``meta_sizing``. The primary model (a
strategy's signal) already chose **where** to enter. The meta-model does not repeat that
choice: it learns **when the primary is right**, from the market's state at each entry, and
its probability sizes the trade (:func:`~investinglab.analytics.labeling.bet_size`).
Predicting whether a given signal will work is a far narrower problem than predicting the
market, and a meta-model can only shrink a position, never turn it: its mistakes cost
trading too little, not trading the wrong way.

* :func:`market_features`: the state of the market at each close, from what is known at it.
  Few and generic on purpose: the meta-model describes the context of a signal, not the
  signal again, and more features over a few hundred trades is more room to overfit.
* :func:`fit_meta_model` (and :func:`train_meta_model`, from labelled trades): a random
  forest trained on the first part of the trades and judged on the last, never on a random
  split, which trains on the future. Each trade weighs by its uniqueness, and the training
  trades whose outcome reached into the test stretch, plus an embargo, are purged.
* :class:`MetaEvaluation`: how it did on that last stretch against the honest baseline,
  taking every signal of the primary.

What Finances adds:

* **The edge must be more than luck.** CryptoWorld calls a meta-model usable when its
  precision beats the primary's hit rate by two points on five trades or more; on a hundred
  trades that is well within chance (on its own daily candles it calls one usable with 37 %
  against 34 % on 65 trades). Here the precision must also beat the baseline with a
  one-sided binomial test at 5 %, on the trades counted by their uniqueness: two trades over
  the same bars are about one observation.
* **What it does not know is said.** Without trades selected, the precision and the edge are
  ``None``, not zero.

The forest is scikit-learn's, the optional ``ml`` extra (``investinglab[ml]``), imported
only when a model is trained.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final, Protocol

import numpy as np
import pandas as pd
from scipy.special import betainc

from investinglab.analytics.labeling import (
    BET_FLOOR,
    BarrierLabels,
    bet_size,
    meta_labels,
    realized_volatility,
)

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "FOREST",
    "MetaEvaluation",
    "MetaModel",
    "MetaModelConfig",
    "Refusal",
    "conviction",
    "fit_meta_model",
    "market_features",
    "train_meta_model",
]

FOREST: Final = {
    "n_estimators": 200,
    "max_depth": 4,
    "min_samples_leaf": 10,
    "class_weight": "balanced",
}
"""CryptoWorld's forest: shallow trees, large leaves, both classes weighed alike."""
_ML_EXTRA: Final = (
    "The meta-model needs the optional 'ml' extra (scikit-learn): "
    "pip install 'investinglab[ml]' or uv sync --extra ml"
)


class _Classifier(Protocol):
    def predict_proba(self, rows: NDArray[np.float64], /) -> NDArray[np.float64]: ...


@dataclass(frozen=True, slots=True)
class MetaModelConfig:
    """How much a meta-model needs and how strictly it is judged (CryptoWorld's defaults).

    Attributes:
        test_fraction: Last share of the trades kept out of the training, to judge it.
        embargo_bars: Bars before the test stretch whose training trades are dropped too.
        min_train_events: Fewest training trades to learn anything from.
        min_test_events: Fewest trades to judge it on.
        min_edge: Points of precision over the primary's hit rate it must add.
        min_taken: Fewest trades it must select to be judged.
        alpha: Level of the one-sided test that its precision beats the baseline.
        seed: Seed of the forest.

    Raises:
        ValueError: A value out of its range.
    """

    test_fraction: float = 0.3
    embargo_bars: int = 10
    min_train_events: int = 40
    min_test_events: int = 10
    min_edge: float = 0.02
    min_taken: int = 5
    alpha: float = 0.05
    seed: int = 42

    def __post_init__(self) -> None:
        if not 0.0 < self.test_fraction < 1.0:
            msg = f"the test share must be in (0, 1), not {self.test_fraction}"
            raise ValueError(msg)
        if self.embargo_bars < 0 or self.min_train_events < 2 or self.min_test_events < 1:  # noqa: PLR2004 - two classes
            msg = "the embargo cannot be negative, and the model needs trades to learn and judge"
            raise ValueError(msg)
        if not 0.0 < self.alpha < 1.0:
            msg = f"the test level must be in (0, 1), not {self.alpha}"
            raise ValueError(msg)


class Refusal(StrEnum):
    """Why no meta-model was trained."""

    NO_EVENTS = "no_events"
    """No trade was labelled."""
    FEW_EVENTS = "few_events"
    """Fewer trades with every feature known than it needs to learn."""
    SHORT_TEST = "short_test"
    """Too few trades left to judge it, or to learn before them."""
    PURGED = "purged"
    """Too few training trades once those reaching into the test stretch are purged."""
    ONE_CLASS = "one_class"
    """The primary was always right (or always wrong) in the training trades: nothing to
    tell apart."""


@dataclass(frozen=True, slots=True)
class MetaEvaluation:
    """How a meta-model did on the trades it did not see.

    Attributes:
        hits: Whether each test trade of the primary was right (``1``) or not.
        probabilities: The meta-model's probability that each was right.
        weights: Average uniqueness of each test trade.
        config: The thresholds it is judged by.
    """

    hits: NDArray[np.int64]
    probabilities: NDArray[np.float64]
    weights: NDArray[np.float64]
    config: MetaModelConfig = field(default_factory=MetaModelConfig)

    @property
    def taken(self) -> NDArray[np.bool_]:
        """The test trades it would take: a probability of a half or more."""
        return self.probabilities >= 0.5  # noqa: PLR2004 - the classifier's own threshold

    @property
    def selected(self) -> int:
        """Test trades it would take."""
        return int(np.count_nonzero(self.taken))

    @property
    def taken_share(self) -> float:
        """Share of the primary's test trades it would take."""
        return self.selected / self.hits.size

    @property
    def accuracy(self) -> float:
        """Share of test trades whose outcome it called."""
        return float(np.mean(self.taken.astype(np.int64) == self.hits))

    @property
    def baseline(self) -> float:
        """Hit rate of the primary on the test trades: taking every signal."""
        return float(self.hits.mean())

    @property
    def precision(self) -> float | None:
        """Hit rate of the trades it would take; ``None`` if it takes none."""
        return float(self.hits[self.taken].mean()) if self.selected else None

    @property
    def edge(self) -> float | None:
        """Precision over the baseline; ``None`` if it takes no trade."""
        precision = self.precision
        return None if precision is None else precision - self.baseline

    @property
    def p_value(self) -> float | None:
        """Chance of a precision this high if its trades were a random draw of the primary's.

        A one-sided binomial test, on the trades it takes counted by their uniqueness.
        ``None`` if it takes none.
        """
        if not self.selected:
            return None
        trials = float(self.weights[self.taken].sum())
        wins = float(self.weights[self.taken & (self.hits == 1)].sum())
        if wins <= 0.0:
            return 1.0
        if self.baseline <= 0.0:
            return 0.0
        return float(betainc(wins, trials - wins + 1.0, self.baseline))

    @property
    def usable(self) -> bool:
        """It takes enough trades, beats the baseline by the margin and beyond luck."""
        edge, p_value = self.edge, self.p_value
        return (
            self.selected >= self.config.min_taken
            and edge is not None
            and edge >= self.config.min_edge
            and p_value is not None
            and p_value <= self.config.alpha
        )


@dataclass(frozen=True, slots=True)
class MetaModel:
    """A meta-model, or why there is none, and how it did on the trades it did not see.

    Attributes:
        events: Labelled trades with every feature known.
        features: Names of the features, in the order the model reads them.
        refusal: Why it was not trained; ``None`` if it was.
        train: Trades it learned from, after the purge.
        test_start: Bar of the first test trade: from it on, the data is out of sample.
        test_entries: Bars of the test trades.
        evaluation: How it did on them; ``None`` if it was not trained.
        estimator: The trained forest (scikit-learn's); ``None`` if it was not trained.
    """

    events: int
    features: tuple[str, ...]
    refusal: Refusal | None = None
    train: int = 0
    test_start: int | None = None
    test_entries: NDArray[np.int64] = field(default_factory=lambda: np.empty(0, np.int64))
    evaluation: MetaEvaluation | None = None
    estimator: Any = field(default=None, repr=False, compare=False)

    @property
    def usable(self) -> bool:
        """Whether it was trained and adds something over taking every signal."""
        return self.evaluation is not None and self.evaluation.usable

    def probabilities(self, rows: pd.DataFrame) -> NDArray[np.float64]:
        """Probability that the primary is right at each row of features.

        Args:
            rows: Features, with the columns it was trained on.

        Returns:
            One probability per row; ``NaN`` where a feature is unknown.

        Raises:
            ValueError: It was not trained, or the columns are not its features.
        """
        if self.estimator is None:
            msg = f"no meta-model was trained ({self.refusal})"
            raise ValueError(msg)
        if tuple(rows.columns) != self.features:
            msg = f"the meta-model reads {self.features}, not {tuple(rows.columns)}"
            raise ValueError(msg)
        values = rows.to_numpy(dtype=np.float64)
        known = np.isfinite(values).all(axis=1)
        found = np.full(len(rows), np.nan)
        if known.any():
            classifier: _Classifier = self.estimator
            found[known] = classifier.predict_proba(values[known])[:, 1]
        return found


def market_features(
    close: ArrayLike | pd.Series,
    high: ArrayLike | pd.Series | None = None,
    low: ArrayLike | pd.Series | None = None,
    volume: ArrayLike | pd.Series | None = None,
) -> pd.DataFrame:
    """The state of the market at each close, from what is known at that close.

    CryptoWorld's ``market_features``: returns over one, five and twenty bars; the
    volatility before the bar (twenty bars) and its ratio to that of sixty (a calm breaking
    or not); the distance to the 50-bar average; the fall from the 60-bar high; the bar's
    range; and the volume against its 20-bar average, when there is a volume.

    Args:
        close: Closes, oldest first (a series keeps its index).
        high: Highs (the closes if omitted).
        low: Lows (the closes if omitted).
        volume: Volumes; without them there is no volume feature.

    Returns:
        One row per bar, ``NaN`` where a feature is still warming up.
    """
    closes = pd.Series(close, dtype=np.float64) if not isinstance(close, pd.Series) else close
    closes = closes.astype(np.float64)
    index = closes.index

    def aligned(values: ArrayLike | pd.Series | None) -> pd.Series:
        if values is None:
            return closes
        return pd.Series(np.asarray(values, dtype=np.float64), index=index)

    highs, lows = aligned(high), aligned(low)
    vol20 = pd.Series(realized_volatility(closes.to_numpy(), 20), index=index)
    vol60 = pd.Series(realized_volatility(closes.to_numpy(), 60), index=index)
    sma50 = closes.rolling(50, min_periods=50).mean()
    high60 = closes.rolling(60, min_periods=60).max()
    columns = {
        "ret_1": closes.pct_change(),
        "ret_5": closes.pct_change(5),
        "ret_20": closes.pct_change(20),
        "vol_20": vol20,
        "vol_regime": vol20 / vol60.replace(0.0, np.nan),
        "dist_sma50": (closes - sma50) / sma50,
        "drawdown_60": closes / high60 - 1.0,
        "range_pct": (highs - lows) / closes,
    }
    if volume is not None:
        volumes = aligned(volume)
        average = volumes.rolling(20, min_periods=20).mean()
        columns["volume_ratio"] = volumes / average.replace(0.0, np.nan)
    return pd.DataFrame(columns).replace([np.inf, -np.inf], np.nan)


def fit_meta_model(
    features: pd.DataFrame,
    entries: ArrayLike,
    exits: ArrayLike,
    hits: ArrayLike,
    weights: ArrayLike,
    *,
    config: MetaModelConfig | None = None,
) -> MetaModel:
    """Train a meta-model on the first trades and judge it on the last ones.

    The trades are read in order: the first ``1 - test_fraction`` of those with every
    feature known train it, the rest judge it. A training trade whose exit reaches
    ``embargo_bars`` before the first test trade is purged: its outcome overlaps the test.

    Args:
        features: Features of every bar (:func:`market_features`), read at each entry.
        entries: Entry bar of each trade, in order.
        exits: Exit bar of each trade.
        hits: Whether each trade was right (``1``) or not (``0``).
        weights: Average uniqueness of each trade.
        config: What it needs and how it is judged.

    Returns:
        The model and its evaluation, or why there is none.

    Raises:
        ValueError: Arrays of different lengths or entries beyond the features.
        ImportError: Without scikit-learn (the ``ml`` extra).
    """
    setup = config or MetaModelConfig()
    start = np.asarray(entries, dtype=np.int64).ravel()
    end = np.asarray(exits, dtype=np.int64).ravel()
    target = np.asarray(hits, dtype=np.int64).ravel()
    weight = np.asarray(weights, dtype=np.float64).ravel()
    if not start.size == end.size == target.size == weight.size:
        msg = "one entry, exit, hit and weight per trade"
        raise ValueError(msg)
    if start.size and (start.min() < 0 or start.max() >= len(features)):
        msg = f"the entries must be bars of the {len(features)} rows of features"
        raise ValueError(msg)
    names = tuple(str(name) for name in features.columns)
    table = features.replace([np.inf, -np.inf], np.nan).to_numpy(dtype=np.float64)
    if start.size == 0:
        return MetaModel(events=0, features=names, refusal=Refusal.NO_EVENTS)
    rows = table[start]
    known = np.isfinite(rows).all(axis=1)
    rows, start, end, target, weight = (
        rows[known],
        start[known],
        end[known],
        target[known],
        weight[known],
    )
    events = int(start.size)
    split = int(events * (1.0 - setup.test_fraction))
    refused = _refusal(events, split, setup)
    if refused is not None:
        return MetaModel(events=events, features=names, refusal=refused)
    test_start = int(start[split])
    training = (np.arange(events) < split) & (end < test_start - setup.embargo_bars)
    if int(training.sum()) < setup.min_train_events:
        return MetaModel(events=events, features=names, refusal=Refusal.PURGED)
    if np.unique(target[training]).size < 2:  # noqa: PLR2004 - two classes
        return MetaModel(events=events, features=names, refusal=Refusal.ONE_CLASS)
    forest = _forest(setup.seed)
    forest.fit(rows[training], target[training], sample_weight=weight[training])
    probabilities = forest.predict_proba(rows[split:])[:, 1]
    return MetaModel(
        events=events,
        features=names,
        train=int(training.sum()),
        test_start=test_start,
        test_entries=start[split:],
        evaluation=MetaEvaluation(
            hits=target[split:],
            probabilities=np.asarray(probabilities, dtype=np.float64),
            weights=weight[split:],
            config=setup,
        ),
        estimator=forest,
    )


def train_meta_model(
    features: pd.DataFrame,
    labels: BarrierLabels,
    *,
    hurdle: float = 0.0,
    config: MetaModelConfig | None = None,
) -> MetaModel:
    """Train a meta-model on the primary's trades, labelled by the triple barrier.

    Args:
        features: Features of every bar (:func:`market_features`).
        labels: The primary's trades and what came first after each.
        hurdle: Return a trade has to beat to count as right (its round-trip costs).
        config: What it needs and how it is judged.

    Returns:
        The model and its evaluation, or why there is none.
    """
    meta = meta_labels(labels, hurdle)
    return fit_meta_model(
        features, labels.entries, labels.exits, meta.hits, meta.weights, config=config
    )


def conviction(
    model: MetaModel,
    features: pd.DataFrame,
    bars: ArrayLike,
    *,
    max_fraction: float = 1.0,
    floor: float = BET_FLOOR,
) -> NDArray[np.float64]:
    """The size of the signal at each bar, from the meta-model's probability that it is right.

    A meta-model that is not usable sizes every signal at ``max_fraction``: without a
    measured conviction, the signal trades as it would anyway. So does a signal whose
    features are still warming up.

    Args:
        model: The meta-model.
        features: Features of every bar, as it was trained on.
        bars: Bars of the signals.
        max_fraction: Size of a certain signal, and of one it cannot judge.
        floor: Probability that sizes nothing.

    Returns:
        One fraction of the capital per signal.
    """
    at = np.asarray(bars, dtype=np.int64).ravel()
    sizes = np.full(at.size, max_fraction)
    if not model.usable or at.size == 0:
        return sizes
    probabilities = model.probabilities(features.iloc[at])
    for k, probability in enumerate(probabilities):
        if math.isfinite(probability):
            sizes[k] = bet_size(float(probability), max_fraction, floor)
    return sizes


def _refusal(events: int, split: int, config: MetaModelConfig) -> Refusal | None:
    """Why so many trades, split there, cannot train and judge a model."""
    if events < config.min_train_events:
        return Refusal.FEW_EVENTS
    if split < config.min_train_events or events - split < config.min_test_events:
        return Refusal.SHORT_TEST
    return None


def _forest(seed: int) -> Any:  # noqa: ANN401 - scikit-learn has no types
    """CryptoWorld's forest, with ``seed``."""
    try:
        from sklearn.ensemble import RandomForestClassifier  # noqa: PLC0415 - optional extra
    except ImportError as error:  # pragma: no cover - the test environment has the extra
        raise ImportError(_ML_EXTRA) from error
    return RandomForestClassifier(**FOREST, random_state=seed, n_jobs=1)
