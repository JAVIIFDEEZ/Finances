"""Where the price goes next, and whether that beats knowing nothing (ADR-0069).

CryptoWorld's ``predict_price_direction``: will the close be higher in ``horizon`` bars?

* :func:`direction_features`: sixteen causal features of each bar (momentum, trend, bands,
  returns, volatility and volume), relative so that they do not depend on the price level.
* :func:`direction_dataset`: the rows whose features **and** outcome are known.
* :func:`walk_forward`: an ensemble (a random forest, gradient boosting and a scaled logistic
  regression, by soft vote) trained on expanding windows and judged on the stretch after
  each, purged and embargoed (ADR-0052): the label of a training row reaches ``horizon``
  bars ahead, into the stretch it is judged on. Each stretch also measures the importance
  of each group of features (ADR-0068).
* :func:`assess`: what its out-of-sample answers are worth: the hit rate against the
  majority class with its interval, against **persistence** with McNemar, the AUC, Platt's
  calibration learnt from those answers, a Brier score from a calibrator that did not see
  them, and the conformal threshold (ADR-0067).
* :func:`fit_direction`: all of it, plus the final model, its call on the last bar and what
  drove that call.

What Finances does differently:

* **No invented outcome.** CryptoWorld labels each bar with ``close[t + h] > close[t]`` cast
  to an integer; for the last ``h`` bars the future close is missing, the comparison is
  false and they enter training (and the last test stretch) as "down". Here their outcome
  is unknown and they are left out.
* **The naive baselines are compulsory.** Beating the majority class is not enough: a model
  is only an edge if it also beats persistence (the last ``h``-bar move, repeated) on the
  same rows, by McNemar's paired test. :func:`challenge` is the same rule between any two
  models: a challenger replaces the champion only if it wins out of sample.
* **The conformal set is decided on the probability its threshold was calibrated on.**
  CryptoWorld calibrates on the ensemble's own probabilities and applies the threshold to
  Platt's, another score whose guarantee nobody measured. Here the set reads the ensemble's,
  and the calibrated probability is shown beside it.
* **The call is on the last bar or there is none.** CryptoWorld predicts from the last row
  with every feature known, which may be an older bar.
* Without a volume, there is no volume feature (not a column of zeros), and a jump from no
  volume is unknown, not a change of zero. Figures are not rounded.

The models are scikit-learn's, the optional ``ml`` extra (``investinglab[ml]``), imported
only when one is trained.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from investinglab.analytics.conformal import (
    DEFAULT_ALPHA,
    MIN_CALIBRATION,
    AdaptiveCoverage,
    Coverage,
    PredictionSet,
    Threshold,
    adaptive_coverage,
    calibrate,
    coverage,
    nonconformity,
    prediction_set,
)
from investinglab.analytics.importance import (
    ClusterImportance,
    cluster_columns,
    cluster_importance,
    permutation_drops,
)
from investinglab.analytics.technical.averages import sma
from investinglab.analytics.technical.oscillators import macd, rsi, stochastic
from investinglab.analytics.technical.trend import adx
from investinglab.analytics.technical.volatility import bollinger
from investinglab.analytics.validation.purging import (
    LeakageReport,
    Split,
    leakage_report,
    purged_splits,
)
from investinglab.analytics.validation.significance import (
    EdgeTest,
    McNemarTest,
    edge_test,
    mcnemar,
)

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "BOOSTING",
    "DEFAULT_HORIZON",
    "FEATURES",
    "FOREST",
    "LOGISTIC",
    "Assessment",
    "Call",
    "Challenge",
    "DecisionRule",
    "DirectionDataset",
    "DirectionModel",
    "Driver",
    "Platt",
    "Refusal",
    "Verdict",
    "WalkForward",
    "assess",
    "challenge",
    "direction_dataset",
    "direction_features",
    "fit_direction",
    "persistence",
    "walk_forward",
]

DEFAULT_HORIZON: Final = 5
"""Bars ahead, CryptoWorld's default."""
FEATURES: Final = (
    "rsi_14",
    "rsi_7",
    "macd_hist",
    "price_vs_sma20",
    "price_vs_sma50",
    "sma20_vs_sma50",
    "bb_width",
    "bb_position",
    "adx",
    "stoch_k",
    "ret_1",
    "ret_3",
    "ret_10",
    "volatility_10",
    "high_low_ratio",
    "vol_change",
)
"""CryptoWorld's features, in its order (the last only with a volume)."""
FOREST: Final = {
    "n_estimators": 150,
    "max_depth": 6,
    "min_samples_leaf": 8,
    "class_weight": "balanced",
}
"""The ensemble's forest, also alone for the local drivers."""
BOOSTING: Final = {"max_iter": 80, "max_depth": 3}
"""Histogram gradient boosting: shallow, few rounds."""
LOGISTIC: Final = {"max_iter": 1000, "class_weight": "balanced"}
"""The logistic regression, on standardized features."""
MIN_BARS: Final = 100
"""Bars below which it does not try."""
MIN_ROWS: Final = 80
"""Rows with features and outcome below which it does not try."""
MIN_IMPORTANCE_ROWS: Final = 10
"""Test rows a stretch needs for its importance drops to count."""
MIN_NESTED_HALF: Final = 20
"""Rows each half of the out-of-sample stretch needs for the nested Brier score."""
NEUTRAL_BAND: Final = 0.05
"""Half-width of the band around one half where, without a conformal threshold, it says
nothing."""
TOP_IMPORTANCE: Final = 8
"""Groups of features it reports."""
TOP_DRIVERS: Final = 6
"""Features it reports as drivers of the last call."""
DEFAULT_SEED: Final = 42
_SPLIT_ROWS: Final = 40
"""Rows per stretch: three to six stretches, as many as forty rows each allow."""
_ML_EXTRA: Final = (
    "The direction model needs the optional 'ml' extra (scikit-learn): "
    "pip install 'investinglab[ml]' or uv sync --extra ml"
)


class Refusal(StrEnum):
    """Why no direction model was trained."""

    FEW_BARS = "few_bars"
    """Fewer bars than it needs to try."""
    FEW_ROWS = "few_rows"
    """Too few rows with every feature and the outcome known."""
    ONE_CLASS = "one_class"
    """The price only went one way over the horizon: nothing to tell apart."""
    NO_TEST = "no_test"
    """No stretch had both outcomes to learn from: nothing was judged out of sample."""


class Verdict(StrEnum):
    """What its out-of-sample hit rate says."""

    EDGE = "edge"
    """It beats the majority class beyond its interval, and persistence by McNemar."""
    WEAK = "weak"
    """It beats the majority class, but not beyond chance or not persistence."""
    NO_EDGE = "no_edge"
    """It does not beat the majority class: a coin toss."""


class Call(StrEnum):
    """What it says about the last bar."""

    UP = "up"
    DOWN = "down"
    BOTH = "both"
    """Its conformal set holds both directions: it cannot tell them apart."""
    NEITHER = "neither"
    """Its conformal set is empty: the bar is unlike anything it was calibrated on."""
    NEUTRAL = "neutral"
    """Without a conformal threshold, its probability is within the band around a half."""


class DecisionRule(StrEnum):
    """What decided the call."""

    CONFORMAL = "conformal"
    FIXED_BAND = "fixed_band"


@dataclass(frozen=True, slots=True)
class DirectionDataset:
    """The rows a direction model learns from.

    Attributes:
        features: Names of the features, in the order the model reads them.
        rows: Features of each row.
        targets: Whether the close was higher ``horizon`` bars later (``1``) or not.
        positions: Bar of each row.
        naive: Persistence's answer at each row: whether the last ``horizon`` bars went up.
        last: Features of the last bar, or ``None`` if one is unknown.
    """

    features: tuple[str, ...]
    rows: NDArray[np.float64]
    targets: NDArray[np.int64]
    positions: NDArray[np.int64]
    naive: NDArray[np.int64]
    last: NDArray[np.float64] | None


@dataclass(frozen=True, slots=True)
class WalkForward:
    """The ensemble's answers on the stretches it did not train on.

    Attributes:
        splits: The stretches that had both outcomes to learn from.
        leakage: What the purging and the embargo left out.
        positions: Row of each out-of-sample answer, in order.
        probabilities: Its probability of a rise at each.
        fold_accuracy: Hit rate on each stretch.
        clusters: Groups of features, shuffled together for their importance.
        drops: Accuracy lost on each stretch of ten rows or more when each group is shuffled.
    """

    splits: tuple[Split, ...]
    leakage: LeakageReport
    positions: NDArray[np.int64]
    probabilities: NDArray[np.float64]
    fold_accuracy: tuple[float, ...]
    clusters: tuple[tuple[int, ...], ...]
    drops: NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class Platt:
    """A logistic map from the model's probability to one that matches how often it is right.

    Attributes:
        slope: Weight of the model's probability.
        intercept: The constant.
    """

    slope: float
    intercept: float

    def __call__(self, probability: ArrayLike) -> NDArray[np.float64]:
        """The calibrated probability of each of the model's."""
        values = np.asarray(probability, dtype=np.float64)
        found: NDArray[np.float64] = 1.0 / (1.0 + np.exp(-(self.slope * values + self.intercept)))
        return found


@dataclass(frozen=True, slots=True)
class Challenge:
    """Whether a challenger replaces a champion: it must win on the same rows, out of sample.

    Attributes:
        test: McNemar's test of the challenger (B) against the champion (A); ``None``
            without rows.
        level: The level it must win at.
    """

    test: McNemarTest | None
    level: float = 0.05

    @property
    def replaces(self) -> bool:
        """Whether the challenger hits more, beyond chance."""
        return self.test is not None and self.test.better(self.level)


@dataclass(frozen=True, slots=True)
class Assessment:
    """What the out-of-sample answers are worth.

    Attributes:
        truth: Whether each out-of-sample row went up.
        probabilities: The model's probability of a rise at each.
        naive: Persistence's answer at each.
        edge: The hit rate against the majority class, with its Wilson interval.
        persistence: The model against persistence; ``None`` without its answers.
        platt: The calibration learnt from every answer; ``None`` with one outcome only.
        brier: Brier score of the calibrated probabilities; ``None`` with one outcome only.
        brier_nested: Whether that calibrator learnt from the first half and was scored on
            the second; if not, it was scored on what it learnt from.
        threshold: Conformal threshold calibrated on the first half; ``None`` if too short.
        holdout: Its coverage on the second half.
        adaptive: The adaptive run on the second half.
    """

    truth: NDArray[np.int64]
    probabilities: NDArray[np.float64]
    naive: NDArray[np.int64] | None
    edge: EdgeTest
    persistence: Challenge | None
    platt: Platt | None
    brier: float | None
    brier_nested: bool
    threshold: Threshold | None
    holdout: Coverage | None
    adaptive: AdaptiveCoverage | None

    @property
    def predictions(self) -> NDArray[np.int64]:
        """Its call at each row: up when the rise is more likely than not."""
        found: NDArray[np.int64] = (self.probabilities > 0.5).astype(np.int64)  # noqa: PLR2004
        return found

    @property
    def correct(self) -> NDArray[np.bool_]:
        """Whether each call was right."""
        found: NDArray[np.bool_] = self.predictions == self.truth
        return found

    @property
    def observations(self) -> int:
        """Out-of-sample rows."""
        return int(self.truth.size)

    @property
    def accuracy(self) -> float:
        """Share of rows it called right."""
        return float(self.correct.mean())

    @property
    def up_rate(self) -> float:
        """Share of rows that went up."""
        return float(self.truth.mean())

    @property
    def baseline(self) -> float:
        """Hit rate of always calling the majority class (known after the fact: generous)."""
        return max(self.up_rate, 1.0 - self.up_rate)

    @property
    def naive_accuracy(self) -> float | None:
        """Hit rate of persistence; ``None`` without its answers."""
        return None if self.naive is None else float(np.mean(self.naive == self.truth))

    @property
    def auc(self) -> float | None:
        """Chance that a rise gets a higher probability than a fall; ``None`` with one."""
        ups = int(self.truth.sum())
        downs = self.observations - ups
        if not ups or not downs:
            return None
        ranks = rankdata(self.probabilities)
        return float((ranks[self.truth == 1].sum() - ups * (ups + 1) / 2) / (ups * downs))

    @property
    def precision_up(self) -> float:
        """Share of its calls up that went up (``0`` without any)."""
        called = self.predictions == 1
        return float(self.truth[called].mean()) if called.any() else 0.0

    @property
    def recall_up(self) -> float:
        """Share of rises it called (``0`` without any)."""
        rose = self.truth == 1
        return float(self.predictions[rose].mean()) if rose.any() else 0.0

    @property
    def f1_up(self) -> float:
        """Harmonic mean of the two."""
        total = self.precision_up + self.recall_up
        return 0.0 if total == 0 else 2.0 * self.precision_up * self.recall_up / total

    @property
    def verdict(self) -> Verdict:
        """Edge, weak or none (see :class:`Verdict`)."""
        beats_majority = self.edge.significant and self.accuracy > 0.5  # noqa: PLR2004
        if beats_majority and self.persistence is not None and self.persistence.replaces:
            return Verdict.EDGE
        if self.accuracy > self.baseline:
            return Verdict.WEAK
        return Verdict.NO_EDGE


@dataclass(frozen=True, slots=True)
class Driver:
    """How much one feature pushes the last call up: the drop when it takes its median.

    Attributes:
        feature: Its name.
        contribution: The forest's probability of a rise less that with the feature at its
            median over the rows it learnt from.
    """

    feature: str
    contribution: float


@dataclass(frozen=True, slots=True)
class DirectionModel:
    """A direction model, or why there is none, and what it is worth.

    Attributes:
        horizon: Bars ahead.
        features: Names of its features.
        rows: Rows it learnt from.
        refusal: Why it was not trained; ``None`` if it was.
        walk: Its answers on the stretches it did not train on.
        assessment: What they are worth.
        raw_probability: The final ensemble's probability of a rise after the last bar.
        probability: The same, calibrated by Platt (the raw one without a calibrator).
        rule: What decided the call.
        prediction_set: The conformal set of the last bar, under the conformal rule.
        call: What it says about the last bar; ``None`` if a feature of it is unknown.
        importance: The groups of features that matter most out of sample.
        drivers: The features that pushed the last call most.
        estimator: The final ensemble (scikit-learn's).
    """

    horizon: int
    features: tuple[str, ...]
    rows: int
    refusal: Refusal | None = None
    walk: WalkForward | None = None
    assessment: Assessment | None = None
    raw_probability: float | None = None
    probability: float | None = None
    rule: DecisionRule | None = None
    prediction_set: PredictionSet | None = None
    call: Call | None = None
    importance: tuple[ClusterImportance, ...] = ()
    drivers: tuple[Driver, ...] = ()
    estimator: Any = None


def direction_features(
    close: ArrayLike | pd.Series,
    high: ArrayLike | pd.Series,
    low: ArrayLike | pd.Series,
    volume: ArrayLike | pd.Series | None = None,
) -> pd.DataFrame:
    """CryptoWorld's sixteen features of each bar, from what is known at its close.

    RSI over fourteen and seven bars; the MACD histogram; the close against its 20- and
    50-bar averages and those against each other; Bollinger's width (in percent of the
    middle band) and where the close sits in it; ADX; stochastic %K; returns over one, three
    and ten bars; the deviation of ten returns; the bar's range; and the change in volume,
    when there is one.

    Args:
        close: Closes, oldest first (a series keeps its index).
        high: Highs.
        low: Lows.
        volume: Volumes; without them there is no volume feature.

    Returns:
        One row per bar, ``NaN`` where a feature is still warming up or unknown.
    """
    closes = pd.Series(close, dtype=np.float64) if not isinstance(close, pd.Series) else close
    closes = closes.astype(np.float64)

    def aligned(values: ArrayLike | pd.Series) -> pd.Series:
        return pd.Series(np.asarray(values, dtype=np.float64), index=closes.index)

    highs, lows = aligned(high), aligned(low)
    sma20, sma50 = sma(closes, 20), sma(closes, 50)
    bands = bollinger(closes, 20, 2.0)
    returns = closes.pct_change()
    columns = {
        "rsi_14": rsi(closes, 14),
        "rsi_7": rsi(closes, 7),
        "macd_hist": macd(closes)["histogram"],
        "price_vs_sma20": closes / sma20 - 1.0,
        "price_vs_sma50": closes / sma50 - 1.0,
        "sma20_vs_sma50": sma20 / sma50 - 1.0,
        "bb_width": 100.0 * bands["bandwidth"],
        "bb_position": bands["percent_b"],
        "adx": adx(highs, lows, closes)["adx"],
        "stoch_k": stochastic(highs, lows, closes),
        "ret_1": returns,
        "ret_3": closes.pct_change(3),
        "ret_10": closes.pct_change(10),
        "volatility_10": returns.rolling(10, min_periods=10).std(),
        "high_low_ratio": (highs - lows) / closes,
    }
    if volume is not None:
        columns["vol_change"] = aligned(volume).pct_change()
    return pd.DataFrame(columns).replace([np.inf, -np.inf], np.nan)


def persistence(close: ArrayLike | pd.Series, horizon: int) -> NDArray[np.float64]:
    """The naive call at each bar: the next ``horizon`` bars go the way the last ones went.

    Returns:
        ``1`` if the close is above that of ``horizon`` bars before, ``0`` if not, ``NaN``
        for the first ``horizon`` bars.
    """
    closes = np.asarray(close, dtype=np.float64)
    found = np.full(closes.size, np.nan)
    found[horizon:] = (closes[horizon:] > closes[:-horizon]).astype(np.float64)
    return found


def direction_dataset(
    features: pd.DataFrame, close: ArrayLike | pd.Series, *, horizon: int = DEFAULT_HORIZON
) -> DirectionDataset:
    """The rows whose features and outcome ``horizon`` bars later are both known.

    Persistence's answer must be known too: it is the baseline the model is judged by. With a
    horizon under the fifty bars the features warm up for, that drops no row.

    Raises:
        ValueError: A horizon below one, or features that are not one row per close.
    """
    if horizon < 1:
        msg = f"the horizon must be one bar or more, not {horizon}"
        raise ValueError(msg)
    closes = np.asarray(close, dtype=np.float64)
    if len(features) != closes.size:
        msg = f"one row of features per close: {len(features)} rows and {closes.size} closes"
        raise ValueError(msg)
    table = features.replace([np.inf, -np.inf], np.nan).to_numpy(dtype=np.float64)
    outcome = np.full(closes.size, np.nan)
    outcome[:-horizon] = (closes[horizon:] > closes[:-horizon]).astype(np.float64)
    naive = persistence(closes, horizon)
    known = np.isfinite(table).all(axis=1) & np.isfinite(outcome) & np.isfinite(naive)
    positions = np.flatnonzero(known)
    last = table[-1] if table.size and np.isfinite(table[-1]).all() else None
    return DirectionDataset(
        features=tuple(str(name) for name in features.columns),
        rows=table[known],
        targets=outcome[known].astype(np.int64),
        positions=positions.astype(np.int64),
        naive=naive[known].astype(np.int64),
        last=last,
    )


def walk_forward(
    rows: ArrayLike,
    targets: ArrayLike,
    *,
    horizon: int = DEFAULT_HORIZON,
    seed: int = DEFAULT_SEED,
) -> WalkForward:
    """Train the ensemble on expanding windows and collect its answers on each next stretch.

    Three to six stretches, as many as forty rows each allow; each training window ends
    ``horizon`` bars plus the embargo before its stretch. A stretch whose training rows all
    went the same way is skipped: there is nothing to learn. The importance drops of a
    stretch of ten rows or more use a generator seeded with ``seed``, as CryptoWorld's.

    Raises:
        ValueError: Rows and targets of different lengths, or too few rows to split.
        ImportError: Without scikit-learn (the ``ml`` extra).
    """
    table = np.asarray(rows, dtype=np.float64)
    truth = np.asarray(targets, dtype=np.int64).ravel()
    if table.ndim != 2 or table.shape[0] != truth.size:  # noqa: PLR2004 - a table
        msg = f"one target per row: {table.shape[0]} rows and {truth.size} targets"
        raise ValueError(msg)
    with _one_thread():
        n_splits = max(3, min(6, truth.size // _SPLIT_ROWS))
        clusters = cluster_columns(table)
        used, positions, probabilities, accuracy, drops = [], [], [], [], []
        for split in purged_splits(truth.size, n_splits, horizon=horizon):
            if np.unique(truth[split.train]).size < 2:  # noqa: PLR2004 - two classes
                continue
            model = _ensemble(seed).fit(table[split.train], truth[split.train])
            answered = np.asarray(model.predict_proba(table[split.test])[:, 1], dtype=np.float64)
            used.append(split)
            positions.append(split.test)
            probabilities.append(answered)
            accuracy.append(float(np.mean((answered > 0.5) == truth[split.test])))  # noqa: PLR2004
            if split.test.size >= MIN_IMPORTANCE_ROWS:
                drops.append(
                    permutation_drops(
                        model,
                        table[split.test],
                        truth[split.test],
                        clusters,
                        rng=np.random.default_rng(seed),
                    )
                )
        return WalkForward(
            splits=tuple(used),
            leakage=leakage_report(truth.size, n_splits, horizon=horizon),
            positions=np.concatenate(positions) if positions else np.empty(0, np.int64),
            probabilities=np.concatenate(probabilities) if probabilities else np.empty(0),
            fold_accuracy=tuple(accuracy),
            clusters=clusters,
            drops=np.array(drops) if drops else np.empty((0, len(clusters))),
        )


def assess(
    truth: ArrayLike,
    probabilities: ArrayLike,
    *,
    naive: ArrayLike | None = None,
    alpha: float = DEFAULT_ALPHA,
) -> Assessment:
    """What a model's out-of-sample probabilities of a rise are worth.

    * The hit rate against the majority class, with its Wilson interval
      (:func:`~investinglab.analytics.validation.edge_test`).
    * Against persistence (``naive``), McNemar's test on the same rows.
    * Platt's calibration, learnt from every answer: it re-trains nothing.
    * The Brier score of a calibrator learnt from the first half and scored on the second;
      with halves under twenty rows or of one outcome, of the full one, flagged as not nested.
    * The conformal threshold of the first half, its coverage on the second and the adaptive
      run there, with sixty rows or more.

    Args:
        truth: Whether each row went up (``1``) or not (``0``), in time order.
        probabilities: The model's probability of a rise at each.
        naive: Persistence's answer at each, if known.
        alpha: The conformal error rate.

    Raises:
        ValueError: No rows, arrays of different lengths, outcomes other than 0 and 1, or
            probabilities outside [0, 1].
        ImportError: Without scikit-learn (the ``ml`` extra), for Platt's calibration.
    """
    labels = np.asarray(truth, dtype=np.int64).ravel()
    answers = np.asarray(probabilities, dtype=np.float64).ravel()
    if labels.size == 0 or labels.size != answers.size:
        msg = f"one probability per outcome, and some: {labels.size} and {answers.size}"
        raise ValueError(msg)
    if not np.isin(labels, (0, 1)).all():
        msg = "the outcomes must be 0 or 1"
        raise ValueError(msg)
    if not ((answers >= 0.0) & (answers <= 1.0)).all():
        msg = "the probabilities must be in [0, 1]"
        raise ValueError(msg)
    paired = None if naive is None else np.asarray(naive, dtype=np.int64).ravel()
    if paired is not None and paired.size != labels.size:
        msg = f"one naive answer per outcome: {paired.size} and {labels.size}"
        raise ValueError(msg)
    correct = (answers > 0.5) == labels  # noqa: PLR2004 - more likely than not
    up_rate = float(labels.mean())
    tested = edge_test(int(correct.sum()), labels.size, baseline=max(up_rate, 1.0 - up_rate))
    if tested is None:  # pragma: no cover - there are rows
        msg = "no rows"
        raise ValueError(msg)
    both = np.unique(labels).size == 2  # noqa: PLR2004 - two outcomes
    platt = _platt(answers, labels) if both else None
    brier, nested = _brier(answers, labels, platt) if both else (None, False)
    threshold = holdout = adaptive = None
    if both and labels.size >= 2 * MIN_CALIBRATION:
        half = labels.size // 2
        scores = nonconformity(answers[:half], labels[:half])
        threshold = calibrate(scores, alpha)
        if threshold is not None:  # pragma: no branch - thirty scores or more calibrate
            holdout = coverage(answers[half:], labels[half:], threshold.q_hat)
            adaptive = adaptive_coverage(answers[half:], labels[half:], scores, alpha=alpha)
    return Assessment(
        truth=labels,
        probabilities=answers,
        naive=paired,
        edge=tested,
        persistence=None if paired is None else challenge(paired == labels, correct),
        platt=platt,
        brier=brier,
        brier_nested=nested,
        threshold=threshold,
        holdout=holdout,
        adaptive=adaptive,
    )


def challenge(champion: ArrayLike, challenger: ArrayLike, *, level: float = 0.05) -> Challenge:
    """Whether a challenger replaces a champion: McNemar on whether each was right.

    Args:
        champion: Whether the champion was right on each row.
        challenger: Whether the challenger was right on the same rows.
        level: The level the challenger must win at.

    Raises:
        ValueError: Rows that are not the same.
    """
    return Challenge(test=mcnemar(champion, challenger), level=level)


def decide(
    raw_probability: float, threshold: Threshold | None
) -> tuple[DecisionRule, Call, PredictionSet | None]:
    """The call on a bar: the conformal set if there is a threshold, else the fixed band.

    Args:
        raw_probability: The model's own probability of a rise: the score the threshold was
            calibrated on.
        threshold: The conformal threshold, if any.
    """
    if threshold is not None:
        found = prediction_set(raw_probability, threshold.q_hat)
        if found.size == 2:  # noqa: PLR2004 - both labels
            return DecisionRule.CONFORMAL, Call.BOTH, found
        if found.size == 0:
            return DecisionRule.CONFORMAL, Call.NEITHER, found
        return DecisionRule.CONFORMAL, Call.UP if found.up else Call.DOWN, found
    if raw_probability >= 0.5 + NEUTRAL_BAND:
        return DecisionRule.FIXED_BAND, Call.UP, None
    if raw_probability <= 0.5 - NEUTRAL_BAND:
        return DecisionRule.FIXED_BAND, Call.DOWN, None
    return DecisionRule.FIXED_BAND, Call.NEUTRAL, None


def drivers(
    model: Any,  # noqa: ANN401 - scikit-learn has no types
    rows: ArrayLike,
    last: ArrayLike,
    names: tuple[str, ...],
) -> tuple[Driver, ...]:
    """The features that pushed a call most: occlusion, each at its median in turn.

    Not SHAP: the change in the model's probability when one feature takes its median over
    ``rows``, the others kept. It gives the direction and size of each push on this call.

    Args:
        model: Anything with ``predict_proba``.
        rows: The rows it learnt from (for the medians).
        last: Features of the bar called.
        names: Names of the features.

    Returns:
        Up to six, by the size of their push.
    """
    table = np.asarray(rows, dtype=np.float64)
    bar = np.asarray(last, dtype=np.float64).reshape(1, -1)
    base = float(model.predict_proba(bar)[0, 1])
    medians = np.median(table, axis=0)
    found = []
    for column, name in enumerate(names):
        occluded = bar.copy()
        occluded[0, column] = medians[column]
        found.append(Driver(name, base - float(model.predict_proba(occluded)[0, 1])))
    found.sort(key=lambda driver: abs(driver.contribution), reverse=True)
    return tuple(found[:TOP_DRIVERS])


def fit_direction(
    close: ArrayLike | pd.Series,
    high: ArrayLike | pd.Series,
    low: ArrayLike | pd.Series,
    volume: ArrayLike | pd.Series | None = None,
    *,
    horizon: int = DEFAULT_HORIZON,
    alpha: float = DEFAULT_ALPHA,
    seed: int = DEFAULT_SEED,
) -> DirectionModel:
    """Train the direction model on some bars, judge it out of sample and call the last bar.

    Args:
        close: Closes, oldest first.
        high: Highs.
        low: Lows.
        volume: Volumes, if any.
        horizon: Bars ahead.
        alpha: The conformal error rate.
        seed: Seed of every model and shuffle.

    Returns:
        The model, its assessment and its call, or why there is none.

    Raises:
        ValueError: A horizon below one, or series of different lengths.
        ImportError: Without scikit-learn (the ``ml`` extra).
    """
    features = direction_features(close, high, low, volume)
    names = tuple(str(name) for name in features.columns)
    data = direction_dataset(features, close, horizon=horizon)
    refused = _refusal(len(features), data)
    if refused is not None:
        return DirectionModel(horizon, names, int(data.targets.size), refusal=refused)
    with _one_thread():
        walk = walk_forward(data.rows, data.targets, horizon=horizon, seed=seed)
        if walk.positions.size == 0:
            return DirectionModel(horizon, names, int(data.targets.size), refusal=Refusal.NO_TEST)
        assessment = assess(
            data.targets[walk.positions],
            walk.probabilities,
            naive=data.naive[walk.positions],
            alpha=alpha,
        )
        final = _ensemble(seed).fit(data.rows, data.targets)
        found = DirectionModel(
            horizon,
            names,
            int(data.targets.size),
            walk=walk,
            assessment=assessment,
            importance=cluster_importance(names, walk.clusters, walk.drops)[:TOP_IMPORTANCE]
            if walk.drops.size
            else (),
            estimator=final,
        )
        if data.last is None:
            return found
        raw = float(final.predict_proba(data.last.reshape(1, -1))[0, 1])
        rule, call, chosen = decide(raw, assessment.threshold)
        forest = _forest(seed).fit(data.rows, data.targets)
        return DirectionModel(
            horizon,
            names,
            int(data.targets.size),
            walk=walk,
            assessment=assessment,
            raw_probability=raw,
            probability=raw if assessment.platt is None else float(assessment.platt(raw)),
            rule=rule,
            prediction_set=chosen,
            call=call,
            importance=found.importance,
            drivers=drivers(forest, data.rows, data.last, names),
            estimator=final,
        )


def _refusal(bars: int, data: DirectionDataset) -> Refusal | None:
    """Why there is not enough to try, if there is not."""
    if bars < MIN_BARS:
        return Refusal.FEW_BARS
    if data.targets.size < MIN_ROWS:
        return Refusal.FEW_ROWS
    if np.unique(data.targets).size < 2:  # noqa: PLR2004 - two outcomes
        return Refusal.ONE_CLASS
    return None


def _platt(answers: NDArray[np.float64], labels: NDArray[np.int64]) -> Platt:
    """Platt's calibration: scikit-learn's logistic regression on the one probability."""
    model = _logistic().fit(answers.reshape(-1, 1), labels)
    return Platt(slope=float(model.coef_[0, 0]), intercept=float(model.intercept_[0]))


def _brier(
    answers: NDArray[np.float64], labels: NDArray[np.int64], platt: Platt | None
) -> tuple[float, bool]:
    """Brier score of a calibrator that did not see the rows it is scored on, if possible."""
    half = labels.size // 2
    first, second = labels[:half], labels[half:]
    if (
        half >= MIN_NESTED_HALF
        and np.unique(first).size == 2  # noqa: PLR2004 - two outcomes
        and np.unique(second).size == 2  # noqa: PLR2004
    ):
        learnt = _platt(answers[:half], first)
        return float(np.mean((learnt(answers[half:]) - second) ** 2)), True
    shown = answers if platt is None else platt(answers)
    return float(np.mean((shown - labels) ** 2)), False


def _one_thread() -> Any:  # noqa: ANN401 - threadpoolctl's context manager
    """Every native thread pool down to one while the models train and answer.

    With a few hundred rows, starting threads costs more than they save: on a busy four-core
    machine, gradient boosting took a second to answer forty-nine rows on four threads and
    under a millisecond on one. CryptoWorld runs its forest on one thread for the same
    reason. A pool is only limited once loaded, so scikit-learn's models are loaded first.
    """
    try:
        import sklearn.ensemble  # noqa: F401, PLC0415 - loads its OpenMP runtime
        from threadpoolctl import threadpool_limits  # noqa: PLC0415 - comes with scikit-learn
    except ImportError as error:  # pragma: no cover - the test environment has the extra
        raise ImportError(_ML_EXTRA) from error
    return threadpool_limits(limits=1)


def _logistic() -> Any:  # noqa: ANN401 - scikit-learn has no types
    """A plain logistic regression, as Platt's calibration."""
    try:
        from sklearn.linear_model import LogisticRegression  # noqa: PLC0415 - optional extra
    except ImportError as error:  # pragma: no cover - the test environment has the extra
        raise ImportError(_ML_EXTRA) from error
    return LogisticRegression(max_iter=1000)


def _forest(seed: int) -> Any:  # noqa: ANN401 - scikit-learn has no types
    """The ensemble's forest, alone."""
    try:
        from sklearn.ensemble import RandomForestClassifier  # noqa: PLC0415 - optional extra
    except ImportError as error:  # pragma: no cover - the test environment has the extra
        raise ImportError(_ML_EXTRA) from error
    return RandomForestClassifier(**FOREST, random_state=seed, n_jobs=1)


def _ensemble(seed: int) -> Any:  # noqa: ANN401 - scikit-learn has no types
    """CryptoWorld's soft vote of a forest, gradient boosting and a logistic regression."""
    try:
        from sklearn.ensemble import (  # noqa: PLC0415 - optional extra
            HistGradientBoostingClassifier,
            VotingClassifier,
        )
        from sklearn.linear_model import LogisticRegression  # noqa: PLC0415
        from sklearn.pipeline import make_pipeline  # noqa: PLC0415
        from sklearn.preprocessing import StandardScaler  # noqa: PLC0415
    except ImportError as error:  # pragma: no cover - the test environment has the extra
        raise ImportError(_ML_EXTRA) from error
    return VotingClassifier(
        [
            ("rf", _forest(seed)),
            ("gb", HistGradientBoostingClassifier(**BOOSTING, random_state=seed)),
            ("lr", make_pipeline(StandardScaler(), LogisticRegression(**LOGISTIC))),
        ],
        voting="soft",
    )
