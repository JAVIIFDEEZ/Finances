"""Where the calls of the direction model are kept, with their outcomes (ADR-0071).

A call and its outcome are written once and never changed. The record is the evidence of
what a model said before anyone knew what would happen; a store that let either be rewritten
would prove nothing. A relational implementation lives in the API (two append-only tables)
and an in-memory one in the tests; both pass the same contract.

* A call is kept **once per bar, model and horizon**: calling the same bar again (a reload)
  is the same call, and the store returns the first one.
* An outcome is kept **once per call**, when it is final: resolved, a gap or lost. A pending
  call has none, and is what the worker resolves next.
* A pending call is resolved by the worker, **owner by owner**: keeping a new call, and
  :meth:`PredictionStore.schedule`, arrange for the owner's pending calls to be resolved at a
  given moment. In the API that is a task in the queue, written in the same transaction as
  the call, so that no call is kept without someone coming back for it.
* Like every repository, every method takes the owner first, and another owner's call does
  not exist for the caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from investinglab.ports.repositories import RepositoryError

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from investinglab.domain.predictions import PredictionRecord, Resolution

__all__ = ["OutcomeExistsError", "PredictionStore", "StoredCall"]


class OutcomeExistsError(RepositoryError):
    """The call already has its outcome: an outcome is final."""


@dataclass(frozen=True, slots=True)
class StoredCall:
    """A call as it was kept.

    Attributes:
        id: Its identifier.
        record: The call.
        recorded_at: When the store received it.
    """

    id: UUID
    record: PredictionRecord
    recorded_at: datetime


@runtime_checkable
class PredictionStore(Protocol):
    """The calls of one owner and their outcomes."""

    async def record(
        self, owner: str, record: PredictionRecord, *, resolve_at: datetime | None = None
    ) -> tuple[StoredCall, bool]:
        """Keep a call and, if it is new and ``resolve_at`` is given, schedule its resolution.

        Returns:
            The call kept and whether it is new: the same bar, model and horizon again
            returns the first call, untouched, and ``False``.
        """
        ...

    async def settle(self, owner: str, call: UUID, resolution: Resolution) -> None:
        """Keep the final outcome of a call.

        Raises:
            ValueError: A pending resolution: it is not an outcome.
            RecordNotFoundError: The owner has no such call.
            OutcomeExistsError: The call already has its outcome.
        """
        ...

    async def schedule(self, owner: str, at: datetime) -> None:
        """Have the owner's pending calls resolved at ``at`` (with a time zone).

        Asking twice for the same moment is asking once.
        """
        ...

    async def pending(self, owner: str, *, limit: int = 500) -> tuple[StoredCall, ...]:
        """Calls without an outcome, from the oldest bar called."""
        ...

    async def history(
        self, owner: str, *, symbol: str | None = None
    ) -> tuple[tuple[StoredCall, Resolution], ...]:
        """Every call with its outcome (pending without one), in the order they were made."""
        ...
