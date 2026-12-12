"""Anchored volume-weighted average price, and its volume-weighted dispersion.

The VWAP anchored at a moment is the average price paid since then, each trade weighted by
its size: ``sum(p_i q_i) / sum(q_i)``. Reset at the start of every session it is the
*session VWAP* that execution desks benchmark against; its volume-weighted standard
deviation, ``sqrt(sum(q_i p_i^2) / sum(q_i) - vwap^2)``, gives the usual bands around it.

Both are running figures: the value at a trade uses that trade and every earlier one of its
group, never a later one.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

__all__ = ["AnchoredVwap", "anchored_vwap"]

type FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class AnchoredVwap:
    """The running VWAP of each observation, and the dispersion of prices around it.

    Attributes:
        vwap: Average price of the group so far, weighted by size.
        sigma: Volume-weighted standard deviation of those prices around ``vwap``.
        volume: Size traded in the group so far (the weight behind ``vwap``).
    """

    vwap: FloatArray
    sigma: FloatArray
    volume: FloatArray


def anchored_vwap(
    prices: npt.ArrayLike, sizes: npt.ArrayLike, groups: npt.ArrayLike | None = None
) -> AnchoredVwap:
    """Running VWAP and its dispersion, restarted wherever ``groups`` changes.

    Args:
        prices: Price of each trade (or the VWAP of each bar), in time order.
        sizes: Size of each trade (units, not value); zero sizes add nothing.
        groups: Label of the session each observation belongs to, in the same order; the
            running sums restart where the label changes. ``None`` runs over everything.

    Returns:
        Arrays as long as ``prices``. Before the first positive size of a group the VWAP and
        its dispersion are NaN: nothing has been paid yet.

    Raises:
        ValueError: If the arrays differ in length, a price is not finite and positive, or a
            size is not finite and non-negative.
    """
    price = np.asarray(prices, dtype=np.float64)
    size = np.asarray(sizes, dtype=np.float64)
    if price.ndim != 1 or price.shape != size.shape:
        raise ValueError("prices and sizes must be one-dimensional and equally long")
    if not np.all(np.isfinite(price) & (price > 0)):
        raise ValueError("prices must be finite and positive")
    if not np.all(np.isfinite(size) & (size >= 0)):
        raise ValueError("sizes must be finite and non-negative")
    starts = _group_starts(groups, len(price))
    group = np.zeros(len(price), dtype=np.intp)
    group[starts[1:]] = 1
    group = np.cumsum(group)
    # Prices are centred on each group's first price before squaring, so that the variance
    # is a difference of small numbers instead of two large ones that nearly cancel.
    first = price[starts][group] if len(price) else price
    centred = price - first
    value = _grouped_cumsum(size * centred, starts, group)
    square = _grouped_cumsum(size * centred * centred, starts, group)
    volume = _grouped_cumsum(size, starts, group)
    with np.errstate(divide="ignore", invalid="ignore"):
        mean = np.where(volume > 0, value / volume, np.nan)
        variance = np.where(volume > 0, square / volume - mean * mean, np.nan)
    sigma = np.sqrt(np.clip(variance, 0.0, None))
    return AnchoredVwap(vwap=first + mean, sigma=sigma, volume=volume)


def _group_starts(groups: npt.ArrayLike | None, length: int) -> npt.NDArray[np.intp]:
    if length == 0:
        return np.empty(0, dtype=np.intp)
    if groups is None:
        return np.zeros(1, dtype=np.intp)
    labels = np.asarray(groups)
    if labels.shape != (length,):
        raise ValueError("groups must be as long as prices")
    changes = np.flatnonzero(labels[1:] != labels[:-1]) + 1
    return np.concatenate(([0], changes)).astype(np.intp)


def _grouped_cumsum(
    values: FloatArray, starts: npt.NDArray[np.intp], group: npt.NDArray[np.intp]
) -> FloatArray:
    total = np.cumsum(values)
    if len(starts) <= 1:
        return total
    before = np.concatenate(([0.0], total))[starts]
    return total - before[group]
