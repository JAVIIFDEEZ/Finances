"""The markets the Laboratory searches every night, and how each night is queued (ADR-0077).

A **watch** is a market (its symbol and frequency, as the search registry groups them) and the
Laboratory's parameters to search it with, but the seed and the dates: every night its search
runs with a new seed over the whole history, so the newest bars are in. Each night is an
ordinary ``laboratory`` job of the watch's owner, so it is seen, cancelled and counted in the
market's *N* like any other search (ADR-0076).

The store keeps the watches and queues their nights. A relational implementation lives in the
API, on the same queue as the jobs, and an in-memory one in the tests; both pass the same
contract.

* There is **one watch per market and frequency**. Watching it again replaces its parameters,
  keeps its night and arms it again if its queue lost it.
* :meth:`WatchStore.fire` is one night, all or nothing: it queues the search (unless the last
  one has not finished, which skips the night), notes it on the watch and arms the next night.
  A night that runs again after its worker was lost finds its search still queued and skips:
  the same search is never queued twice.
* A watch is configuration, not an experiment: it is changed and removed, and each change is
  in the audit log (:data:`WATCH_STREAM`). The searches it queued stay in their registry.
* Like every repository, every method takes the owner first, and another owner's watch does
  not exist for the caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING, Final, Protocol, runtime_checkable

from investinglab.domain.errors import DomainError
from investinglab.domain.laboratory import family_symbol
from investinglab.ports.jobs import check_submission

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from investinglab.domain.time import Frequency
    from investinglab.ports.audit_log import JsonValue
    from investinglab.ports.jobs import Job

__all__ = [
    "NIGHT_JOB_KIND",
    "NIGHT_SEEDS",
    "NOT_WATCH_PARAMETERS",
    "WATCH_STREAM",
    "Firing",
    "Watch",
    "WatchStore",
    "check_watch",
    "next_night",
]

NIGHT_JOB_KIND: Final = "laboratory"
"""Kind of the job each night queues: an ordinary search of the Laboratory."""

NIGHT_SEEDS: Final = 2**31
"""Each night's seed is drawn below this: as many as the web draws, and one a person can type
to repeat the search."""

WATCH_STREAM: Final = "laboratory_watches"
"""Stream of the audit log where every implementation records what happens to watches."""

NOT_WATCH_PARAMETERS: Final = frozenset({"symbol", "frequency", "seed", "start", "end"})
"""What a watch's parameters leave out: its market is its own, and each night has a new seed
and the whole history."""


def check_watch(parameters: Mapping[str, JsonValue]) -> None:
    """The rules :meth:`WatchStore.watch` applies before keeping a watch's parameters.

    Raises:
        DomainError: They set what :data:`NOT_WATCH_PARAMETERS` leaves out, or are not plain
            JSON.
    """
    if kept := sorted(NOT_WATCH_PARAMETERS & set(parameters)):
        raise DomainError(f"A watch's parameters cannot set {', '.join(kept)}")
    check_submission(NIGHT_JOB_KIND, parameters)


def next_night(now: datetime, at: time) -> datetime:
    """The first instant after ``now`` at which a UTC clock reads ``at``.

    Args:
        now: The present, with its time zone.
        at: The time of the night, in UTC (a time without zone is read as UTC).

    Raises:
        DomainError: ``now`` has no time zone.
    """
    if now.tzinfo is None:
        raise DomainError("The present needs a time zone to find the next night")
    clock = at.replace(tzinfo=None)
    today = now.astimezone(UTC)
    night = datetime.combine(today.date(), clock, tzinfo=UTC)
    return night if night > today else night + timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Watch:
    """A market the Laboratory searches every night.

    Attributes:
        id: Its identifier.
        symbol: The market, as :func:`~investinglab.domain.laboratory.family_symbol` writes it.
        frequency: Its bar frequency.
        parameters: The Laboratory's parameters but those in :data:`NOT_WATCH_PARAMETERS`
            (preset, side, costs, capital...), as the job takes them.
        created_at: When it was first watched.
        updated_at: When its parameters last changed.
        next_night: When its next night is queued for.
        last_night: When its last search was queued (``None`` before the first).
        last_job: That search's job (``None`` before the first).
        nights: Searches it has queued.
        skipped: Nights it skipped because the search before had not finished.
    """

    id: UUID
    symbol: str
    frequency: Frequency
    parameters: Mapping[str, JsonValue]
    created_at: datetime
    updated_at: datetime
    next_night: datetime
    last_night: datetime | None = None
    last_job: UUID | None = None
    nights: int = 0
    skipped: int = 0

    def __post_init__(self) -> None:
        problems: list[str] = []
        if not self.symbol or self.symbol != family_symbol(self.symbol):
            problems.append(f"the symbol {self.symbol!r} is not written as its family")
        if kept := sorted(NOT_WATCH_PARAMETERS & set(self.parameters)):
            problems.append(f"its parameters cannot set {', '.join(kept)}")
        if (self.last_night is None) != (self.last_job is None):
            problems.append("a last night and its job go together")
        if self.nights < 0 or self.skipped < 0:
            problems.append("its counts cannot be negative")
        if (self.last_night is None) != (self.nights == 0):
            problems.append("it has a last night exactly when it has queued one")
        if problems:
            raise DomainError("Invalid watch: " + "; ".join(problems))

    def search(self, seed: int) -> dict[str, JsonValue]:
        """The parameters of the search of one night, with its ``seed``.

        Raises:
            DomainError: The seed is negative.
        """
        if seed < 0:
            raise DomainError(f"A seed cannot be negative, got {seed}")
        return {
            **self.parameters,
            "symbol": self.symbol,
            "frequency": self.frequency.value,
            "seed": seed,
        }


@dataclass(frozen=True, slots=True)
class Firing:
    """What one night of a watch did.

    Attributes:
        watch: The watch after the night.
        job: The search it queued; ``None`` when it skipped the night because the last search
            had not finished.
    """

    watch: Watch
    job: Job | None


@runtime_checkable
class WatchStore(Protocol):
    """The markets one owner has the Laboratory search every night."""

    async def watch(
        self,
        owner: str,
        symbol: str,
        frequency: Frequency,
        parameters: Mapping[str, JsonValue],
        *,
        first_night: datetime,
    ) -> tuple[Watch, bool]:
        """Search a market every night, from ``first_night``.

        Watching a market again replaces its parameters and keeps its night, which is armed
        again if it was not (its queue was lost): a night that has already passed then runs
        as soon as a worker takes it.

        Returns:
            The watch and whether it is new.

        Raises:
            DomainError: The parameters set what :data:`NOT_WATCH_PARAMETERS` leaves out, or
                are not plain JSON.
        """
        ...

    async def get(self, owner: str, watch_id: UUID) -> Watch:
        """One watch.

        Raises:
            RecordNotFoundError: The owner has no such watch.
        """
        ...

    async def list(self, owner: str) -> tuple[Watch, ...]:
        """Every watch of the owner, the market first watched first."""
        ...

    async def remove(self, owner: str, watch_id: UUID) -> None:
        """Stop watching: its next night finds nothing and ends.

        Raises:
            RecordNotFoundError: The owner has no such watch.
        """
        ...

    async def fire(
        self, owner: str, watch_id: UUID, *, seed: int, next_night: datetime
    ) -> Firing | None:
        """Run one night, in one transaction: queue its search, note it and arm the next.

        The search is skipped while the last one is queued or running. ``None`` when the
        watch no longer exists, and then nothing is armed.

        Raises:
            DomainError: The seed is negative.
        """
        ...
