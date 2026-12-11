"""What a model's accuracy owes each group of its features, out of sample (ADR-0068).

CryptoWorld's ``feature_importance``. The importance a random forest reports by itself (MDI,
the impurity it decreased) is measured **in sample**: it rewards a feature that memorizes
noise as much as one that informs, and it favours features with many distinct values. What
matters is what the model loses, **on data it did not train on**, when a feature stops
meaning anything: the mean decrease in accuracy (MDA, López de Prado, *Advances in Financial
Machine Learning*, ch. 8).

* :func:`cluster_columns`: features that say almost the same thing are grouped. Measured one
  by one, each would stand in for the other when shuffled and both would look useless (the
  substitution effect, *Machine Learning for Asset Managers*, ch. 6).
* :func:`permutation_drops`: in one test stretch, the accuracy lost when each group is
  shuffled. The columns of a group are shuffled **with the same permutation**, which breaks
  their link to the target and keeps the one between them.
* :func:`cluster_importance`: the drops of every stretch, as a mean with its standard error
  **between stretches**, a one-sided t-test (is the drop above zero?) and Benjamini-Hochberg
  across the groups. A drop below zero is information, not importance.

The model is anything with a ``predict``: the importance is measured on its answers, never
read from inside it.

What Finances does differently:

* The groups are the connected components of "correlates at the threshold or more": no such
  pair is ever split, whatever the order of the columns. CryptoWorld promises the same, but its
  one greedy pass puts a column in the first group it touches, so a column that bridges two
  groups formed before it leaves its pair with the second one split, and the groups depend on
  the order of the columns.
* A group whose drop cannot be tested (a single stretch, or stretches that all agree exactly)
  has no p-value (``None``), not one of 1, and is never significant; it still counts in the
  family the correction is made over.
* The figures are not rounded, and the inputs are validated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol

import numpy as np
from scipy import stats

from investinglab.analytics.validation import benjamini_hochberg

if TYPE_CHECKING:
    from collections.abc import Sequence

    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "CLUSTER_THRESHOLD",
    "DEFAULT_FDR",
    "DEFAULT_PERMUTATIONS",
    "ClusterImportance",
    "Predictor",
    "absolute_correlations",
    "cluster_columns",
    "cluster_importance",
    "permutation_drops",
]

CLUSTER_THRESHOLD: Final = 0.7
"""Absolute correlation from which two features say the same thing (the book's threshold)."""
DEFAULT_PERMUTATIONS: Final = 3
"""Shuffles per stretch and group: they average the draw; the uncertainty is between stretches."""
DEFAULT_FDR: Final = 0.10
"""False discovery rate across the groups."""
_MIN_ROWS: Final = 3
"""Fewest complete rows a correlation is measured on."""


class Predictor(Protocol):
    """A fitted model: what it predicts for some rows."""

    def predict(self, rows: NDArray[np.float64], /) -> ArrayLike:
        """The predicted class of each row."""
        ...


@dataclass(frozen=True, slots=True)
class ClusterImportance:
    """What the model's accuracy owes one group of features.

    Attributes:
        columns: The features of the group, the first naming it.
        importance: Mean accuracy lost when it is shuffled, across stretches: points of
            accuracy, which can be negative.
        std_error: Its standard error between stretches; ``None`` with a single stretch.
        p_value: One-sided p-value of a drop above zero; ``None`` if it cannot be tested.
        significant: Whether it survives Benjamini-Hochberg across the groups.
    """

    columns: tuple[str, ...]
    importance: float
    std_error: float | None
    p_value: float | None
    significant: bool

    @property
    def name(self) -> str:
        """The group's first feature."""
        return self.columns[0]


def absolute_correlations(values: ArrayLike) -> NDArray[np.float64]:
    """Absolute correlation of every pair of columns, each on the rows where both are known.

    ``np.corrcoef`` propagates: one missing value turns a column's whole row of correlations
    into ``NaN``, and it would never be grouped with the ones that stand in for it. Here each
    pair uses its complete rows, as ``DataFrame.corr`` does. A pair with fewer than three
    complete rows, or with a constant, correlates with nothing: there is no evidence they say
    the same.

    Args:
        values: Rows by columns.

    Returns:
        A symmetric matrix with ones on its diagonal.

    Raises:
        ValueError: Values that are not a table.
    """
    table = _table(values)
    columns = table.shape[1]
    found = np.eye(columns)
    for i in range(columns):
        for j in range(i + 1, columns):
            known = np.isfinite(table[:, i]) & np.isfinite(table[:, j])
            if known.sum() < _MIN_ROWS:
                continue
            a, b = table[known, i], table[known, j]
            spread_a, spread_b = a.std(), b.std()
            if spread_a <= 0 or spread_b <= 0:
                continue
            r = float(np.mean((a - a.mean()) * (b - b.mean())) / (spread_a * spread_b))
            found[i, j] = found[j, i] = abs(r) if np.isfinite(r) else 0.0
    return found


def cluster_columns(
    values: ArrayLike, threshold: float = CLUSTER_THRESHOLD
) -> tuple[tuple[int, ...], ...]:
    """Group the columns that say almost the same thing, by absolute correlation.

    Single linkage: two columns that correlate at ``threshold`` or more are in the same group,
    and so is everything linked to them by such a chain. No strongly correlated pair is left in
    two groups, which is what the importance needs, and the groups do not depend on the order
    of the columns.

    Args:
        values: Rows by columns.
        threshold: Absolute correlation from which two columns go together, in (0, 1].

    Returns:
        The column positions of each group, in order of their first column.

    Raises:
        ValueError: Values that are not a table, or a threshold outside (0, 1].
    """
    if not 0.0 < threshold <= 1.0:
        msg = f"the threshold must be in (0, 1], not {threshold}"
        raise ValueError(msg)
    linked = absolute_correlations(values) >= threshold
    group = [-1] * linked.shape[0]
    found: list[tuple[int, ...]] = []
    for first in range(linked.shape[0]):
        if group[first] >= 0:
            continue
        group[first] = len(found)
        members, pending = [first], [first]
        while pending:
            for other in np.flatnonzero(linked[pending.pop()]).tolist():
                if group[other] < 0:
                    group[other] = len(found)
                    members.append(other)
                    pending.append(other)
        found.append(tuple(sorted(members)))
    return tuple(found)


def permutation_drops(
    model: Predictor,
    rows: ArrayLike,
    targets: ArrayLike,
    clusters: Sequence[Sequence[int]],
    *,
    rng: np.random.Generator,
    permutations: int = DEFAULT_PERMUTATIONS,
) -> NDArray[np.float64]:
    """Accuracy lost in one test stretch when each group of features is shuffled.

    Args:
        model: The model, trained on the stretch's training rows; it is only asked to predict.
        rows: The test rows, by column.
        targets: The class of each test row.
        clusters: The column positions of each group (:func:`cluster_columns`).
        rng: The generator of the shuffles, drawn group by group and shuffle by shuffle.
        permutations: Shuffles per group, averaged.

    Returns:
        One mean drop per group: positive if shuffling it costs accuracy. Zeros without rows.

    Raises:
        ValueError: Rows that are not a table, a target per row missing, a column out of the
            table or fewer than one shuffle.
    """
    table = _table(rows)
    truth = np.asarray(targets).ravel()
    if truth.size != table.shape[0]:
        msg = f"one target per row: {table.shape[0]} rows and {truth.size} targets"
        raise ValueError(msg)
    if permutations < 1:
        msg = f"at least one shuffle per group, not {permutations}"
        raise ValueError(msg)
    if any(not 0 <= column < table.shape[1] for group in clusters for column in group):
        msg = f"a group names a column outside the {table.shape[1]} of the rows"
        raise ValueError(msg)
    drops = np.zeros(len(clusters))
    if table.shape[0] == 0:
        return drops
    base = _accuracy(model, table, truth)
    for c, group in enumerate(clusters):
        lost = []
        for _ in range(permutations):
            broken = table.copy()
            order = rng.permutation(table.shape[0])
            for column in group:
                broken[:, column] = table[order, column]
            lost.append(base - _accuracy(model, broken, truth))
        drops[c] = float(np.mean(lost))
    return drops


def cluster_importance(
    names: Sequence[str],
    clusters: Sequence[Sequence[int]],
    drops: ArrayLike,
    *,
    fdr: float = DEFAULT_FDR,
) -> tuple[ClusterImportance, ...]:
    """The drops of every test stretch, as an importance with its uncertainty.

    Args:
        names: The name of each column.
        clusters: The column positions of each group.
        drops: One row per stretch, one column per group (:func:`permutation_drops`).
        fdr: False discovery rate across the groups.

    Returns:
        One importance per group, the largest first (ties in the groups' order); none
        without stretches.

    Raises:
        ValueError: Drops that are not one row per stretch and one column per group, a group
            naming a column without a name, or a rate outside (0, 1).
    """
    found = np.asarray(drops, dtype=np.float64)
    if found.size == 0:
        return ()
    if found.ndim != 2 or found.shape[1] != len(clusters):  # noqa: PLR2004 - a table
        msg = f"one row per stretch and one column per group ({len(clusters)})"
        raise ValueError(msg)
    if any(not 0 <= column < len(names) for group in clusters for column in group):
        msg = f"a group names a column outside the {len(names)} named"
        raise ValueError(msg)
    stretches = found.shape[0]
    means = found.mean(axis=0)
    errors = (
        found.std(axis=0, ddof=1) / np.sqrt(stretches)
        if stretches > 1
        else np.full(len(clusters), np.nan)
    )
    p_values: list[float | None] = [
        float(stats.t.sf(mean / error, df=stretches - 1))
        if np.isfinite(error) and error > 0
        else None
        for mean, error in zip(means, errors, strict=True)
    ]
    survivors = benjamini_hochberg([1.0 if p is None else p for p in p_values], fdr=fdr)
    rows = [
        ClusterImportance(
            columns=tuple(str(names[column]) for column in group),
            importance=float(means[c]),
            std_error=float(errors[c]) if np.isfinite(errors[c]) else None,
            p_value=p_values[c],
            significant=p_values[c] is not None and survivors.significant[c],
        )
        for c, group in enumerate(clusters)
    ]
    return tuple(sorted(rows, key=lambda row: row.importance, reverse=True))


def _table(values: ArrayLike) -> NDArray[np.float64]:
    table = np.asarray(values, dtype=np.float64)
    if table.ndim != 2:  # noqa: PLR2004 - rows by columns
        msg = f"the values must be rows by columns, not {table.ndim}-dimensional"
        raise ValueError(msg)
    return table


def _accuracy(model: Predictor, rows: NDArray[np.float64], truth: NDArray[np.generic]) -> float:
    predicted = np.asarray(model.predict(rows)).ravel()
    return float(np.mean(predicted == truth))
