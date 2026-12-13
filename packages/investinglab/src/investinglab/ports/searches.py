"""Where the Laboratory's searches are kept, so the next search of a market counts them (ADR-0076).

Every strategy a search backtests is a trial, and the deflated Sharpe ratio charges a
candidate for all the trials made to find it: those of its own search and those of every
search of the same market before it. The registry keeps one record per search, and the
Laboratory reads the sum of its family before it runs. A relational implementation lives in
the API (a table that only takes ``INSERT``) and an in-memory one in the tests; both pass the
same contract.

* A search's **family** is its owner, its symbol (as
  :func:`~investinglab.domain.laboratory.family_symbol` writes it) and its frequency:
  whatever the preset, seed, side or bars, the trials add up.
* A record is never changed or removed: forgetting a search would hide its trials.
* Like every repository, every method takes the owner first, and another owner's searches do
  not exist for the caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from investinglab.domain.laboratory import SearchRecord
    from investinglab.domain.time import Frequency

__all__ = ["SEARCHES_LISTED", "SearchFamily", "SearchRegistry", "StoredSearch"]

SEARCHES_LISTED: Final = 100
"""How many searches a listing returns unless asked for fewer."""


@dataclass(frozen=True, slots=True)
class StoredSearch:
    """A search as the registry keeps it.

    Attributes:
        id: Its identifier.
        search: What was searched and how many strategies it tried.
        recorded_at: When the registry received it: after the search had ended.
    """

    id: UUID
    search: SearchRecord
    recorded_at: datetime


@dataclass(frozen=True, slots=True)
class SearchFamily:
    """The searches of one market: what the next one is deflated by.

    Attributes:
        symbol: The market, as :func:`~investinglab.domain.laboratory.family_symbol` writes it.
        frequency: Its bar frequency.
        searches: How many searches it has.
        tried: Strategies they backtested between them.
        last: When the most recent one was recorded.
    """

    symbol: str
    frequency: Frequency
    searches: int
    tried: int
    last: datetime


@runtime_checkable
class SearchRegistry(Protocol):
    """The Laboratory searches of one owner."""

    async def record(self, owner: str, search: SearchRecord) -> StoredSearch:
        """Keep a search that has ended, stamped with the registry's clock."""
        ...

    async def tried(self, owner: str, symbol: str, frequency: Frequency) -> int:
        """Strategies the owner's searches of a market have tried between them (0 if none).

        ``symbol`` is counted as :func:`~investinglab.domain.laboratory.family_symbol`
        writes it.
        """
        ...

    async def families(self, owner: str) -> tuple[SearchFamily, ...]:
        """Every market the owner has searched, from the most recently searched."""
        ...

    async def list(
        self,
        owner: str,
        *,
        symbol: str | None = None,
        frequency: Frequency | None = None,
        limit: int = SEARCHES_LISTED,
    ) -> tuple[StoredSearch, ...]:
        """The owner's most recent searches, newest first, of one market if given."""
        ...
