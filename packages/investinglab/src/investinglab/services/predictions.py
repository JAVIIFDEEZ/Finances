"""Resolve the calls of one owner that are due, from finished bars (ADR-0070, ADR-0071).

The worker runs it for one owner at a time: when a call falls due (the close of the bar it is
about), and again while some call that was due is still pending. No query crosses owners.

* Only the calls that are due are looked at, and each series once: the closes of a symbol
  are downloaded afresh (never the cache, which may stop before the bar) from its oldest bar
  called, and every call on it is resolved on that one series.
* An outcome is kept only when it is final: resolved, a gap, or lost. A call whose bar has
  not arrived stays pending.
* A source that fails leaves its calls pending, never lost: the bar is not missing, the
  source did not answer. They are looked at again later
  (:func:`~investinglab.domain.predictions.retry_at`).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from investinglab.config.logging import get_logger
from investinglab.domain.predictions import Status, outcome_closes, resolve, retry_at
from investinglab.ports.predictions import OutcomeExistsError
from investinglab.services.market_data import DataUnavailableError

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from datetime import datetime

    import pandas as pd

    from investinglab.domain.series import PriceSeries
    from investinglab.domain.time import Frequency
    from investinglab.ports.predictions import PredictionStore, StoredCall

    type Fetch = Callable[[str, Frequency, pd.Timestamp], Awaitable[PriceSeries]]
    """Finished bars of a symbol from a bar on, downloaded afresh."""

__all__ = ["Settlement", "settle_due"]

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Settlement:
    """What one pass over an owner's pending calls did.

    Attributes:
        resolved: Calls resolved now, with both closes.
        gaps: Calls whose bar is missing: final, without an outcome.
        lost: Calls whose series no longer holds the bar called.
        pending: Calls still pending, due or not.
        failed: Symbols whose source did not answer; their calls stay pending.
        retry_at: When to look again at the calls that were due and are still pending;
            ``None`` if there are none (the others fall due by themselves).
    """

    resolved: int = 0
    gaps: int = 0
    lost: int = 0
    pending: int = 0
    failed: tuple[str, ...] = ()
    retry_at: datetime | None = None

    @property
    def settled(self) -> int:
        """Outcomes kept in this pass."""
        return self.resolved + self.gaps + self.lost


async def settle_due(
    store: PredictionStore, owner: str, fetch: Fetch, *, now: datetime, limit: int = 500
) -> Settlement:
    """Resolve the owner's calls that are due and keep the final outcomes.

    Args:
        store: Where the calls are kept.
        owner: Whose calls.
        fetch: Finished bars of a symbol from a bar on, downloaded afresh.
        now: When (with time zone): calls due later are not looked at.
        limit: Most pending calls read in one pass, from the oldest bar called.

    Returns:
        What it kept, what is still pending and when to look again.
    """
    calls = await store.pending(owner, limit=limit)
    groups: defaultdict[tuple[str, Frequency], list[StoredCall]] = defaultdict(list)
    for call in calls:
        if call.record.due <= now:
            groups[call.record.symbol, call.record.frequency].append(call)
    counts = {Status.RESOLVED: 0, Status.GAP: 0, Status.LOST: 0}
    failed: list[str] = []
    waiting = [call.record for call in calls if call.record.due > now]
    for (symbol, frequency), due in groups.items():
        try:
            series = await fetch(symbol, frequency, min(call.record.bar for call in due))
        except DataUnavailableError as error:
            log.warning("predictions_source_failed", symbol=symbol, error=str(error))
            failed.append(symbol)
            waiting.extend(call.record for call in due)
            continue
        closes = outcome_closes(series)
        for call in due:
            resolution = resolve(call.record, closes)
            if resolution.status is Status.PENDING:
                waiting.append(call.record)
                continue
            try:
                await store.settle(owner, call.id, resolution)
            except OutcomeExistsError:
                continue  # another pass kept it first: final either way
            counts[resolution.status] += 1
    overdue = [record for record in waiting if record.due <= now]
    settlement = Settlement(
        resolved=counts[Status.RESOLVED],
        gaps=counts[Status.GAP],
        lost=counts[Status.LOST],
        pending=len(waiting),
        failed=tuple(failed),
        retry_at=retry_at(overdue, now),
    )
    log.info(
        "predictions_settled",
        resolved=settlement.resolved,
        gaps=settlement.gaps,
        lost=settlement.lost,
        pending=settlement.pending,
        failed=len(settlement.failed),
    )
    return settlement
