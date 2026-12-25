"""Where the portfolios that incubate are kept, from the moment they were fixed (ADR-0090).

The same evidence as a strategy's incubation (ADR-0075), for a portfolio: its members, their
markets and costs and the share of the capital each gets, stamped by the store with its own
clock when it receives them and never changed. A relational implementation lives in the API
(a table that only takes ``INSERT``) and an in-memory one in the tests; both pass the same
contract.

* A portfolio is fixed **once per owner and definition** (its members and weights, in any
  order: :attr:`~investinglab.domain.PortfolioIncubationPlan.definition_hash`): fixing it
  again, even with other costs or capital, returns the first, untouched.
* Every method takes the owner first, and another owner's portfolio does not exist for the
  caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from investinglab.domain.portfolio_incubation import PortfolioIncubationPlan

__all__ = ["PortfolioIncubationStore", "StoredPortfolioIncubation"]


@dataclass(frozen=True, slots=True)
class StoredPortfolioIncubation:
    """A portfolio as it was fixed.

    Attributes:
        id: Its identifier.
        plan: What was fixed: its members, their costs and weights, its capital and policy.
        fixed_at: When the store received it: the moment the portfolio was fixed.
    """

    id: UUID
    plan: PortfolioIncubationPlan
    fixed_at: datetime


@runtime_checkable
class PortfolioIncubationStore(Protocol):
    """The portfolios of one owner that incubate."""

    async def fix(
        self, owner: str, plan: PortfolioIncubationPlan
    ) -> tuple[StoredPortfolioIncubation, bool]:
        """Start incubating a portfolio now.

        Returns:
            The portfolio kept and whether it is new: the same members and weights again
            return the first one, untouched, and ``False``.
        """
        ...

    async def get(self, owner: str, portfolio_id: UUID) -> StoredPortfolioIncubation:
        """One portfolio.

        Raises:
            RecordNotFoundError: The owner has no such portfolio.
        """
        ...

    async def list(self, owner: str) -> tuple[StoredPortfolioIncubation, ...]:
        """Every portfolio of the owner, from the most recently fixed."""
        ...
