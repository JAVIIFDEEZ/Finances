"""Where the strategies that incubate are kept, from the moment they were fixed (ADR-0075).

An incubation is the evidence that a strategy was fixed before the bars it is judged on
existed (ADR-0074). Only a moment the caller cannot choose makes that evidence: the store
stamps it with its own clock when it receives the plan, and never changes it. A relational
implementation lives in the API (a table that only takes ``INSERT``) and an in-memory one in
the tests; both pass the same contract.

* A strategy is fixed **once per symbol and frequency**: fixing the same definition again
  (by its hash) returns the first incubation, untouched. Restarting the clock on a strategy
  whose record goes badly would be choosing its start after seeing it.
* Like every repository, every method takes the owner first, and another owner's
  incubation does not exist for the caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from investinglab.domain.incubation import IncubationPlan

__all__ = ["IncubationStore", "StoredIncubation"]


@dataclass(frozen=True, slots=True)
class StoredIncubation:
    """A strategy as it was fixed.

    Attributes:
        id: Its identifier.
        plan: What was fixed: the strategy, its market, its costs and its policy.
        fixed_at: When the store received it: the moment the strategy was fixed.
    """

    id: UUID
    plan: IncubationPlan
    fixed_at: datetime


@runtime_checkable
class IncubationStore(Protocol):
    """The strategies of one owner that incubate."""

    async def fix(self, owner: str, plan: IncubationPlan) -> tuple[StoredIncubation, bool]:
        """Start incubating a strategy now.

        Returns:
            The incubation kept and whether it is new: the same strategy on the same symbol
            and frequency again returns the first one, untouched, and ``False``.
        """
        ...

    async def get(self, owner: str, incubation_id: UUID) -> StoredIncubation:
        """One incubation.

        Raises:
            RecordNotFoundError: The owner has no such incubation.
        """
        ...

    async def list(self, owner: str) -> tuple[StoredIncubation, ...]:
        """Every incubation of the owner, from the most recently fixed."""
        ...
