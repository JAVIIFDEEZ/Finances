"""Port of an issuer's profile: who it is and what it filed (ADR-0086).

A provider (SEC EDGAR, Yahoo) implements :class:`IssuerProfileProvider` and declares
``Dataset.PROFILE``. What it returns is a validated
:class:`~investinglab.domain.issuer.IssuerProfile`: the issuer's name, classification,
domicile, listings, former names and latest filings, as the source says them on the day it
is read.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol, runtime_checkable

from investinglab.domain.errors import DomainError

if TYPE_CHECKING:
    from investinglab.domain.issuer import IssuerProfile
    from investinglab.ports.market_data import ProviderCapabilities

__all__ = ["MAX_FILINGS", "IssuerProfileProvider", "ProfileRequest"]

MAX_FILINGS: Final = 100
"""The most filings a profile lists: the rest are on the regulator's site."""


@dataclass(frozen=True, slots=True)
class ProfileRequest:
    """A request for an issuer's profile.

    Attributes:
        symbol: The instrument whose issuer it is (``AAPL``, ``SAN.MC``).
        filings: How many of its latest reports to list, from 0 to :data:`MAX_FILINGS`.

    Raises:
        DomainError: An empty symbol, or a number of filings outside that range.
    """

    symbol: str
    filings: int = 20

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise DomainError("a request for a profile needs a symbol")
        if not 0 <= self.filings <= MAX_FILINGS:
            raise DomainError(f"a profile lists 0 to {MAX_FILINGS} filings, not {self.filings}")


@runtime_checkable
class IssuerProfileProvider(Protocol):
    """A source of issuers' profiles."""

    @property
    def name(self) -> str:
        """Provider slug."""
        ...

    @property
    def capabilities(self) -> ProviderCapabilities:
        """What it serves."""
        ...

    async def fetch_profile(self, request: ProfileRequest) -> IssuerProfile:
        """The profile of ``request.symbol``'s issuer.

        Raises:
            SymbolNotFoundError: The source does not know the symbol.
            UnsupportedRequestError: It has no profile of it.
            ProviderDataError: A profile that breaks the domain rules.
            ProviderError: Any other failure.
        """
        ...
