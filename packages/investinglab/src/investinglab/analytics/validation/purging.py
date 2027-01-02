"""Walk-forward splits with purging and embargo (López de Prado; ADR-0052).

Respecting time order is not enough. With labels five bars ahead, the sample at bar ``k``
is labelled with ``close[k + 5]``: if the test starts at ``k + 1``, the last five training
rows already know the test period. The leak is small, systematic and always flattering:
it inflates the out-of-sample accuracy reported, with the rows most like the test's.

* **Purging** drops from the training rows those whose label interval ``[i, i + horizon]``
  reaches the test: exact, since a label's length is known.
* **The embargo** drops a further margin against serial correlation: neighbouring bars
  share a regime and a volatility even when their labels do not touch.

The splits here are an expanding window, as CryptoWorld's ``purged_cv``: training always
precedes its test, so the embargo goes between them (in López de Prado's k-fold, where
training may follow the test, it goes after the test). ``horizon=0`` and ``embargo=0``
give plain time-series splits, so the correction's effect can be measured, not assumed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

__all__ = ["DEFAULT_EMBARGO", "LeakageReport", "Split", "gap", "leakage_report", "purged_splits"]

DEFAULT_EMBARGO: Final = 0.01
"""Embargo as a share of the series: López de Prado's 1 % (20 bars of 2,000)."""

MIN_SPLITS: Final = 2


@dataclass(frozen=True, slots=True)
class Split:
    """One fold: the positions it trains on and those it tests on."""

    train: np.ndarray
    test: np.ndarray


def _check(n_samples: int, n_splits: int, horizon: int, embargo: float) -> None:
    if n_splits < MIN_SPLITS:
        raise ValueError(f"n_splits must be at least {MIN_SPLITS}, got {n_splits}")
    if horizon < 0:
        raise ValueError(f"horizon must be zero or more, got {horizon}")
    if not (math.isfinite(embargo) and 0 <= embargo < 1):
        raise ValueError(f"embargo must be a share from 0 to 1, got {embargo}")
    if n_samples // (n_splits + 1) < 1:
        raise ValueError(f"{n_samples} samples are too few for {n_splits} splits")


def gap(n_samples: int, *, horizon: int, embargo: float = DEFAULT_EMBARGO) -> int:
    """Bars left out between the end of training and the start of its test."""
    return horizon + math.ceil(embargo * n_samples)


def purged_splits(
    n_samples: int, n_splits: int, *, horizon: int, embargo: float = DEFAULT_EMBARGO
) -> list[Split]:
    """Expanding-window splits of ``n_samples`` bars, purged and embargoed.

    The series is cut into ``n_splits + 1`` folds; split ``k`` tests on fold ``k`` (the last
    takes the remainder) and trains on everything before it but the gap. A split with no
    training left after the gap is dropped: shrinking the gap would bring back the leak it
    closes, and one split fewer is a figure fewer, not a figure mismeasured.

    Raises:
        ValueError: Fewer than two splits, a negative horizon, an embargo outside [0, 1),
            or too few samples.
    """
    _check(n_samples, n_splits, horizon, embargo)
    fold = n_samples // (n_splits + 1)
    left_out = gap(n_samples, horizon=horizon, embargo=embargo)
    positions = np.arange(n_samples)
    found = []
    for k in range(1, n_splits + 1):
        start = k * fold
        end = n_samples if k == n_splits else (k + 1) * fold
        train_end = start - left_out
        if train_end > 0:
            found.append(Split(train=positions[:train_end], test=positions[start:end]))
    return found


@dataclass(frozen=True, slots=True)
class LeakageReport:
    """What the purging and the embargo take out: to say so, not just claim it.

    Attributes:
        splits: Splits asked for.
        usable: Splits left with training rows.
        horizon: Bars of each label.
        embargo_bars: Bars of embargo.
        removed: Training rows left out over every usable split.
    """

    splits: int
    usable: int
    horizon: int
    embargo_bars: int
    removed: int

    @property
    def gap(self) -> int:
        """Bars between each training window and its test."""
        return self.horizon + self.embargo_bars


def leakage_report(
    n_samples: int, n_splits: int, *, horizon: int, embargo: float = DEFAULT_EMBARGO
) -> LeakageReport:
    """How many training rows the correction removes from ``n_samples`` in ``n_splits``.

    Raises:
        ValueError: As :func:`purged_splits`.
    """
    usable = purged_splits(n_samples, n_splits, horizon=horizon, embargo=embargo)
    left_out = gap(n_samples, horizon=horizon, embargo=embargo)
    fold = n_samples // (n_splits + 1)
    removed = sum(min(left_out, k * fold) for k in range(1, len(usable) + 1))
    return LeakageReport(
        splits=n_splits,
        usable=len(usable),
        horizon=horizon,
        embargo_bars=left_out - horizon,
        removed=removed,
    )
