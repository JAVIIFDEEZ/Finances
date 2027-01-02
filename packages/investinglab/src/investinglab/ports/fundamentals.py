"""Port of the financial statements of an issuer (ADR-0082).

A provider (Yahoo) implements :class:`FundamentalsProvider` and declares
``Dataset.FUNDAMENTALS``. What it returns is a validated
:class:`~investinglab.domain.fundamentals.FinancialStatements`: the figures by fiscal period
end, with the day each period became public when the source knows it; and the instrument's
:class:`~investinglab.domain.fundamentals.ShareSplits`, which put the shares it reported in
the unit of its price (ADR-0083).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from investinglab.domain.errors import DomainError
from investinglab.domain.fundamentals import StatementPeriod

if TYPE_CHECKING:
    from datetime import date

    from investinglab.domain.fundamentals import FinancialStatements, ShareSplits
    from investinglab.ports.market_data import ProviderCapabilities

__all__ = ["FundamentalsProvider", "StatementsRequest"]


@dataclass(frozen=True, slots=True)
class StatementsRequest:
    """A request for an issuer's statements.

    Attributes:
        symbol: The instrument whose issuer reported them (``SAN.MC``, ``AAPL``).
        period: Annual or quarterly periods.
        start: Earliest period end wanted; every period the source keeps by default.

    Raises:
        DomainError: An empty symbol.
    """

    symbol: str
    period: StatementPeriod = StatementPeriod.ANNUAL
    start: date | None = None

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise DomainError("a request for statements needs a symbol")


@runtime_checkable
class FundamentalsProvider(Protocol):
    """A source of financial statements."""

    @property
    def name(self) -> str:
        """Provider slug."""
        ...

    @property
    def capabilities(self) -> ProviderCapabilities:
        """What it serves."""
        ...

    async def fetch_statements(self, request: StatementsRequest) -> FinancialStatements:
        """The issuer's statements for ``request``.

        Raises:
            SymbolNotFoundError: The source does not know the symbol.
            UnsupportedRequestError: It has no statements for it (a fund, an index, a
                crypto-asset), or none of that period.
            ProviderDataError: Its statements break the domain rules.
            ProviderError: Any other failure.
        """
        ...

    async def fetch_splits(self, symbol: str) -> ShareSplits:
        """Every share split of ``symbol`` the source knows (an empty record if none).

        Raises:
            SymbolNotFoundError: The source does not know the symbol.
            ProviderDataError: A split that breaks the domain rules.
            ProviderError: Any other failure.
        """
        ...
