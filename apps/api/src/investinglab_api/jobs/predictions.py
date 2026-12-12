"""Resolve one owner's pending calls of the direction model (ADR-0070, ADR-0071).

The worker runs :func:`resolve_pending` for one owner at a time, at the moment a call of
theirs was due: the store scheduled it when it kept the call. Nothing here crosses owners.

* Each pending call is resolved on bars downloaded afresh
  (:meth:`~investinglab.toolkit.AsyncToolkit.resolve_calls`).
* A final outcome (resolved, a gap or lost) is kept; one kept meanwhile by another run is
  left as it is: an outcome is final.
* Whatever is still pending is asked about again at the earliest
  :func:`~investinglab.domain.predictions.next_attempt` among them: one task per owner and
  moment, however many calls wait.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from investinglab.config import get_logger
from investinglab.domain.predictions import Status, next_attempt
from investinglab.ports import OutcomeExistsError

if TYPE_CHECKING:
    from collections.abc import Callable

    from investinglab.ports import PredictionStore
    from investinglab.toolkit import AsyncToolkit

__all__ = ["Settled", "resolve_pending"]

log = get_logger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class Settled:
    """What one run did for an owner.

    Attributes:
        resolved: Calls that got their outcome.
        gaps: Whose bar is missing.
        lost: Whose bar called is no longer in its series.
        pending: Still waiting for the bar they are about.
        again: When the pending ones are asked about again; ``None`` if none is.
    """

    resolved: int = 0
    gaps: int = 0
    lost: int = 0
    pending: int = 0
    again: datetime | None = None


async def resolve_pending(
    toolkit: AsyncToolkit,
    store: PredictionStore,
    owner: str,
    *,
    clock: Callable[[], datetime] = _now,
) -> Settled:
    """Resolve the owner's pending calls, keep the final outcomes and schedule the rest."""
    calls = await store.pending(owner)
    if not calls:
        return Settled()
    resolutions = await toolkit.resolve_calls([call.record for call in calls])
    counts = dict.fromkeys(Status, 0)
    waiting = []
    for call, resolution in zip(calls, resolutions, strict=True):
        counts[resolution.status] += 1
        if resolution.status is Status.PENDING:
            waiting.append(call)
            continue
        try:
            await store.settle(owner, call.id, resolution)
        except OutcomeExistsError:
            continue  # another run kept it first
    again = None
    if waiting:
        now = clock()
        again = min(next_attempt(call.record, now) for call in waiting)
        await store.schedule(owner, again)
    settled = Settled(
        resolved=counts[Status.RESOLVED],
        gaps=counts[Status.GAP],
        lost=counts[Status.LOST],
        pending=counts[Status.PENDING],
        again=again,
    )
    log.info(
        "predictions_resolved",
        owner=owner,
        resolved=settled.resolved,
        gaps=settled.gaps,
        lost=settled.lost,
        pending=settled.pending,
        again=None if again is None else again.isoformat(),
    )
    return settled
