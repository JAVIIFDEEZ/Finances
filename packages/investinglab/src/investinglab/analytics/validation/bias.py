"""Whether a backtest's signals could only have been known later (ADR-0054).

Two integrity checks, CryptoWorld's ``backtest_bias`` checked against its own output:

* **Look-ahead.** The signals are recomputed on the bars up to a sample of positions and
  compared, at each one, with the signal of the whole history. A signal that changes once
  later bars exist was reading them: the backtest knew the future.
* **Recursive instability.** An indicator computed from fewer bars back is compared with
  the same dates of the whole history. A recursive one (an EMA, Wilder's RSI) drags its
  seed along and drifts; a window one (an SMA) does not. A large drift means the figure
  depends on where the history happens to start.

Both take functions, so that any signal or indicator can be checked, and both say how
many positions they could check: a detector that checked nothing has not cleared anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final, Literal

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from numpy.typing import ArrayLike

__all__ = [
    "DEFAULT_DRIFT_THRESHOLD",
    "Lookahead",
    "RecursiveDrift",
    "detect_lookahead",
    "recursive_drift",
]

DEFAULT_DRIFT_THRESHOLD: Final = 0.05
"""Relative drift above which an indicator depends on where its history starts."""

_NEAR_ZERO: Final = 1e-9


@dataclass(frozen=True, slots=True)
class Lookahead:
    """The positions where a truncated history gave another signal.

    Attributes:
        checked: Positions compared.
        leaks: Positions whose signal changed once later bars existed.
    """

    checked: int
    leaks: tuple[int, ...] = field(repr=False)

    @property
    def leaky(self) -> bool | None:
        """Whether some signal read the future (``None``: nothing could be checked)."""
        return None if self.checked == 0 else bool(self.leaks)

    @property
    def leak_ratio(self) -> float | None:
        """Share of the positions checked that leaked."""
        return None if self.checked == 0 else len(self.leaks) / self.checked


def detect_lookahead(
    signals_until: Callable[[int], ArrayLike],
    full: ArrayLike,
    *,
    sample: int = 40,
    warmup: int = 20,
    seed: int = 42,
) -> Lookahead:
    """Recompute the signals up to a sample of positions and compare them with ``full``.

    Args:
        signals_until: The signals computed on the first ``end`` bars, given ``end``.
        full: The signals computed on every bar.
        sample: Positions to check, drawn without replacement after the warm-up.
        warmup: Positions skipped at the start.
        seed: Seed of the draw.
    """
    reference = np.asarray(full, dtype=np.float64)
    candidates = list(range(warmup, reference.size))
    if not candidates:
        return Lookahead(checked=0, leaks=())
    chosen = candidates
    if len(candidates) > sample:
        drawn = np.random.default_rng(seed).choice(candidates, size=sample, replace=False)
        chosen = sorted(int(i) for i in drawn)
    checked = 0
    leaks = []
    for i in chosen:
        truncated = np.asarray(signals_until(i + 1), dtype=np.float64)
        if truncated.size <= i:
            continue
        checked += 1
        if truncated[i] != reference[i]:
            leaks.append(i)
    return Lookahead(checked=checked, leaks=tuple(leaks))


@dataclass(frozen=True, slots=True)
class RecursiveDrift:
    """How far an indicator moves when its history starts later.

    Attributes:
        by_offset: For each start checked (bars dropped), the largest relative drift.
        threshold: The drift above which it is unstable.
    """

    by_offset: tuple[tuple[int, float], ...]
    threshold: float = DEFAULT_DRIFT_THRESHOLD

    @property
    def max_drift(self) -> float | None:
        """The largest relative drift (``None``: no start could be checked)."""
        return max(d for _, d in self.by_offset) if self.by_offset else None

    @property
    def unstable(self) -> bool | None:
        """Whether its values depend on where the history starts."""
        drift = self.max_drift
        return None if drift is None else drift > self.threshold


def recursive_drift(
    indicator_from: Callable[[int], ArrayLike],
    full: ArrayLike,
    *,
    offsets: Sequence[int] = (30, 60, 90),
    window: int = 40,
    warmup: int = 30,
    threshold: float = DEFAULT_DRIFT_THRESHOLD,
    relative_to: Literal["value", "level"] = "value",
) -> RecursiveDrift:
    """Compare an indicator started ``offset`` bars later with the whole history.

    The comparison covers ``window`` bars once the later start has had ``warmup`` bars to
    settle: the same dates in both, where both have a value.

    Args:
        indicator_from: The indicator computed on the bars from ``offset`` on, given it.
        full: The indicator computed on every bar.
        offsets: Bars dropped at the start, one check each (those too long are skipped).
        window: Bars compared.
        warmup: Bars the later start settles for before the comparison.
        threshold: The relative drift above which it is unstable.
        relative_to: What a difference is measured against: each value (CryptoWorld's), or
            the indicator's mean absolute level over the window. An oscillator centred on
            zero (a MACD) crosses it, and a tiny difference next to a tiny value is not a
            drift: measure it against its level.
    """
    reference = np.asarray(full, dtype=np.float64)
    drifts = []
    for offset in offsets:
        if offset + warmup + window >= reference.size:
            continue
        later = np.asarray(indicator_from(offset), dtype=np.float64)
        whole = reference[offset + warmup : offset + warmup + window]
        moved = later[warmup : warmup + window]
        if moved.size != whole.size:
            continue
        both = ~np.isnan(whole) & ~np.isnan(moved)
        if not both.any():
            continue
        size = np.abs(whole[both])
        if relative_to == "level":
            level = float(size.mean())
            scale = np.full_like(size, level if level > _NEAR_ZERO else 1.0)
        else:
            scale = np.where(size > _NEAR_ZERO, size, 1.0)
        drifts.append((int(offset), float(np.max(np.abs(moved[both] - whole[both]) / scale))))
    return RecursiveDrift(by_offset=tuple(drifts), threshold=threshold)
