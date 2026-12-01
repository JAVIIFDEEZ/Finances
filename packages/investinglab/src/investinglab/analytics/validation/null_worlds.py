"""Worlds without edge, by construction: what a strategy is worth where there is nothing (ADR-0056).

A validation procedure that approves strategies on worlds that have no edge approves noise.
These generators build such worlds from a real series, keeping what makes it look real and
removing only what a strategy could earn:

* **Random walk** with the series' volatility: independent log returns whose expected price
  change is zero (a martingale). Nothing to learn, not even fat tails.
* **Stationary bootstrap** of its returns, demeaned (Politis & Romano): blocks of real returns
  of random length, so volatility clusters and fat tails stay, and the drift is gone.
* **Block permutation** of its returns, demeaned: its blocks in a random order, so whatever
  happened within a few bars stays and the order of the regimes does not.

Every world is a series of simple returns with mean zero (exactly, for a permutation of the
whole series; in expectation, for the bootstrap and the random walk), so neither a long nor a
short strategy has an edge in it before costs. CryptoWorld's experiment of 6 August
(``nullexp``) measured its generator on random walks; these add the two that keep the
market's texture.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.montecarlo import stationary_bootstrap_indices

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = ["DEFAULT_BLOCK", "DEFAULT_MEAN_BLOCK", "NullWorld", "null_returns"]

DEFAULT_MEAN_BLOCK: Final = 10.0
"""Mean length of a stationary bootstrap's blocks, in bars."""
DEFAULT_BLOCK: Final = 20
"""Length of a block permutation's blocks, in bars."""
_MIN_RETURNS: Final = 2


class NullWorld(StrEnum):
    """How a world without edge is built from a real series."""

    RANDOM_WALK = "random_walk"
    BOOTSTRAP = "bootstrap"
    BLOCK_PERMUTATION = "block_permutation"


def _demeaned(returns: NDArray[np.float64]) -> NDArray[np.float64]:
    centred = returns - returns.mean()
    if np.any(centred <= -1):
        raise ValueError("a demeaned return reaches -100 %: the series cannot be resampled so")
    return centred


def null_returns(
    kind: NullWorld | str,
    returns: ArrayLike,
    length: int,
    *,
    rng: np.random.Generator,
    mean_block: float = DEFAULT_MEAN_BLOCK,
    block: int = DEFAULT_BLOCK,
) -> NDArray[np.float64]:
    """``length`` simple returns of a world without edge built from ``returns``.

    Args:
        kind: How the world is built.
        returns: The real series' simple returns (non-finite ones are left out).
        length: Returns to build (at most as many as ``returns`` for a block permutation).
        rng: The generator the draws come from.
        mean_block: Mean block length of the stationary bootstrap.
        block: Block length of the block permutation.

    Raises:
        ValueError: Fewer than two finite returns, or more returns asked of a permutation
            than it has, or a return that demeaned would lose everything.
    """
    world = NullWorld(kind)
    values = np.asarray(returns, dtype=np.float64)
    values = values[np.isfinite(values)]
    if values.size < _MIN_RETURNS:
        raise ValueError(f"a null world needs at least {_MIN_RETURNS} returns, got {values.size}")
    if world is NullWorld.RANDOM_WALK:
        sigma = float(np.log1p(values).std(ddof=1))
        # E[exp(N(-s^2/2, s))] = 1: the price is a martingale, without drift either way.
        return np.expm1(rng.normal(-(sigma**2) / 2, sigma, size=length))
    centred = _demeaned(values)
    if world is NullWorld.BOOTSTRAP:
        rows = stationary_bootstrap_indices(
            centred.size, horizon=length, n_paths=1, mean_block=mean_block, rng=rng
        )
        bootstrapped: NDArray[np.float64] = centred[rows[0]]
        return bootstrapped
    if length > centred.size:
        raise ValueError(f"a permutation of {centred.size} returns cannot give {length}")
    pieces = [centred[start : start + block] for start in range(0, centred.size, block)]
    order = rng.permutation(len(pieces))
    return np.concatenate([pieces[i] for i in order])[:length]
