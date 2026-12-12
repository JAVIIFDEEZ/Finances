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

A verdict that approves nothing passes on null worlds, so :func:`edge_returns` builds the
other kind (ADR-0058): **worlds with memory**, a stationary bootstrap like the null one plus a
drift that follows the mean of the last returns (momentum: trends persist) or opposes it
(reversion: moves undo). Some strategies have an edge there and some lose; how much each earns
is measured, not assumed.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.montecarlo import stationary_bootstrap_indices

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "DEFAULT_BLOCK",
    "DEFAULT_MEAN_BLOCK",
    "DEFAULT_MEMORY",
    "NullWorld",
    "edge_returns",
    "null_returns",
]

DEFAULT_MEAN_BLOCK: Final = 10.0
"""Mean length of a stationary bootstrap's blocks, in bars."""
DEFAULT_BLOCK: Final = 20
"""Length of a block permutation's blocks, in bars."""
DEFAULT_MEMORY: Final = 20
"""Bars whose mean return a world with memory's drift follows."""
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


def edge_returns(
    returns: ArrayLike,
    length: int,
    *,
    persistence: float,
    memory: int = DEFAULT_MEMORY,
    rng: np.random.Generator,
    mean_block: float = DEFAULT_MEAN_BLOCK,
) -> NDArray[np.float64]:
    """``length`` simple returns of a world with memory: an edge of known sign, by construction.

    The noise is a null world with the market's texture (a stationary bootstrap of the
    demeaned ``returns``); each bar adds a drift of ``persistence`` times the mean of the
    ``memory`` returns before it::

        r[t] = (1 + noise[t]) * (1 + persistence * mean(r[t - memory : t])) - 1

    With ``persistence > 0`` trends persist and following them earns; with
    ``persistence < 0`` moves undo and buying a fall earns. The process is stationary for
    ``-memory < persistence < 1``. With ``persistence = 0`` it is the bootstrap null world.

    Args:
        returns: The real series' simple returns (non-finite ones are left out).
        length: Returns to build.
        persistence: How much of the recent mean return carries over to the next bar.
        memory: Bars whose mean return the drift follows.
        rng: The generator the draws come from.
        mean_block: Mean block length of the bootstrap noise.

    Raises:
        ValueError: A memory below one, a persistence outside the stationary range, too few
            returns, or a world that would lose everything in a bar.
    """
    if memory < 1:
        raise ValueError(f"a world with memory remembers at least one bar, got {memory}")
    if not -memory < persistence < 1:
        raise ValueError(
            f"persistence must be between {-memory} and 1 for a stationary world, got {persistence}"
        )
    noise = null_returns(NullWorld.BOOTSTRAP, returns, length, rng=rng, mean_block=mean_block)
    found = np.empty(length, dtype=np.float64)
    window = 0.0
    for t in range(length):
        seen = min(t, memory)
        drift = persistence * window / seen if seen else 0.0
        found[t] = (1 + noise[t]) * (1 + drift) - 1
        window += found[t] - (found[t - memory] if t >= memory else 0.0)
    if not np.all(np.isfinite(found)) or np.any(found <= -1):
        raise ValueError("a world with this persistence loses everything in a bar")
    return found
