"""A book of strategies with different sources of return: CryptoWorld's decorrelated book.

Five strategies that pass every check may be five ways of writing the same edge: their
returns move together, and holding them all is holding one strategy five times. The book
keeps a strategy only if its returns are not correlated beyond a threshold with any
strategy already kept, best score first (a greedy pass, as CryptoWorld's
``decorrelate_finalists``).

What is set aside is not thrown away. A correlated strategy is a **variant** of the one it
clashes with: it passed the same checks, and choosing between the two (by drawdown, by
trades, by turnover) is the user's decision, not one the search should take in silence.

Numbers in, positions out. A pair whose correlation cannot be measured (fewer than
:data:`MIN_OVERLAP` bars in common, a flat series, a missing value) does not clash: there is
no evidence that the two are the same strategy, and it is counted in
:attr:`Book.unmeasured`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Sequence

    from numpy.typing import ArrayLike

__all__ = [
    "CORRELATION_THRESHOLD",
    "MIN_OVERLAP",
    "Book",
    "Variant",
    "correlations",
    "decorrelated_book",
]

CORRELATION_THRESHOLD: Final = 0.7
"""Absolute correlation of returns from which two strategies are the same source (CryptoWorld's)."""
MIN_OVERLAP: Final = 20
"""Bars two strategies must have in common for their correlation to be measured."""
_FLAT: Final = 1e-12
"""Standard deviation below which a series of returns is flat (it never traded)."""


@dataclass(frozen=True, slots=True)
class Variant:
    """A strategy set aside from the book because it duplicates one kept.

    Attributes:
        position: The strategy set aside.
        of: The kept strategy it duplicates: the first, best score first, it clashes with.
        correlation: The correlation of their returns (its sign says whether they move
            together or against each other; either is the same source).
    """

    position: int
    of: int
    correlation: float


@dataclass(frozen=True, slots=True)
class Book:
    """The decorrelated book.

    Attributes:
        kept: The positions kept, best score first.
        variants: The positions set aside, in the order they were considered, each with the
            kept strategy it duplicates.
        threshold: The absolute correlation from which two strategies clash.
        unmeasured: Pairs compared whose correlation could not be measured.
    """

    kept: tuple[int, ...]
    variants: tuple[Variant, ...]
    threshold: float
    unmeasured: int

    def variants_of(self, position: int) -> tuple[Variant, ...]:
        """The strategies set aside as variants of the kept ``position``."""
        return tuple(v for v in self.variants if v.of == position)


def _correlation(a: np.ndarray, b: np.ndarray) -> float | None:
    """The correlation of the bars two series share from their start (``None``: unmeasured)."""
    n = min(a.size, b.size)
    if n < MIN_OVERLAP:
        return None
    first, second = a[:n], b[:n]
    if not (np.isfinite(first).all() and np.isfinite(second).all()):
        return None
    if first.std() < _FLAT or second.std() < _FLAT:
        return None
    return float(np.corrcoef(first, second)[0, 1])


def correlations(returns: Sequence[ArrayLike]) -> tuple[tuple[float | None, ...], ...]:
    """The correlation of every pair of strategies, measured as the book measures it.

    Args:
        returns: Each strategy's returns per bar, over the same bars from the same start.

    Returns:
        A symmetric matrix with ones on its diagonal; ``None`` where a pair cannot be
        measured (too few bars in common, a flat series or a missing value).
    """
    series = [np.asarray(r, dtype=float).ravel() for r in returns]
    pairs = {
        (i, j): _correlation(series[i], series[j])
        for i in range(len(series))
        for j in range(i + 1, len(series))
    }
    return tuple(
        tuple(1.0 if i == j else pairs[min(i, j), max(i, j)] for j in range(len(series)))
        for i in range(len(series))
    )


def decorrelated_book(
    returns: Sequence[ArrayLike],
    scores: Sequence[float],
    threshold: float = CORRELATION_THRESHOLD,
) -> Book:
    """Keep the best strategies whose returns are not correlated with any kept before them.

    Args:
        returns: Each strategy's returns per bar, over the same bars from the same start
            (the shorter of two decides how many are compared).
        scores: Each strategy's score, higher better; a ``NaN`` goes last.
        threshold: The absolute correlation from which two strategies are the same source.

    Returns:
        The positions kept and the variants of each.

    Raises:
        ValueError: ``returns`` and ``scores`` of different lengths, or a threshold outside
            (0, 1].
    """
    if len(returns) != len(scores):
        raise ValueError(f"{len(returns)} series of returns for {len(scores)} scores")
    if not 0 < threshold <= 1:
        raise ValueError(f"The threshold must be in (0, 1], got {threshold}")
    series = [np.asarray(r, dtype=float).ravel() for r in returns]
    order = sorted(
        range(len(series)),
        key=lambda i: -math.inf if math.isnan(scores[i]) else scores[i],
        reverse=True,
    )
    kept: list[int] = []
    variants: list[Variant] = []
    unmeasured = 0
    for candidate in order:
        clash: Variant | None = None
        for held in kept:
            correlation = _correlation(series[candidate], series[held])
            if correlation is None:
                unmeasured += 1
            elif abs(correlation) >= threshold:
                clash = Variant(candidate, held, correlation)
                break
        if clash is None:
            kept.append(candidate)
        else:
            variants.append(clash)
    return Book(tuple(kept), tuple(variants), threshold, unmeasured)
