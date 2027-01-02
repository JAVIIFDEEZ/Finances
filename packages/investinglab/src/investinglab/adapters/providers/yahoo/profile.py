"""An issuer's profile from Yahoo's search (ADR-0086).

``/v1/finance/search?q={symbol}`` answers, without a key or a session, the instruments that
match a text: each with its name, its exchange and its type, and for a share its sector and
industry in Yahoo's classification. The adapter keeps the one whose symbol is the one asked
for.

What the adapter guarantees, beyond the domain's validation:

* **Only what has an issuer.** A share, an ETF or a fund: an index, a currency pair or a
  crypto-asset has none, and is refused.
* **The exact symbol.** A search returns lookalikes (``AAPL`` brings ``AAPL.TO``); none of
  them stands for the one asked for.
* **Yahoo's classes, as Yahoo's.** Its sector and industry are the scheme ``yahoo``, never
  mapped to another one. An ETF or a fund has neither.
* **Less than a regulator.** No identifiers, domicile, fiscal year or filings: Yahoo's search
  does not give them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from investinglab.domain.issuer import Classification, IssuerProfile, Listing
from investinglab.domain.series import DataSource
from investinglab.ports.errors import (
    ProviderDataError,
    SymbolNotFoundError,
    UnsupportedRequestError,
)

if TYPE_CHECKING:
    from datetime import datetime

    from investinglab.ports.profile import ProfileRequest

__all__ = ["ISSUER_TYPES", "SEARCH", "params", "parse_search"]

SEARCH: Final = "v1/finance/search"
ISSUER_TYPES: Final = frozenset({"EQUITY", "ETF", "MUTUALFUND"})
"""Yahoo's types of instrument that have an issuer."""
_SCHEME: Final = "yahoo"


class _Quote(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    symbol: str
    long_name: str | None = Field(default=None, alias="longname")
    short_name: str | None = Field(default=None, alias="shortname")
    exchange: str | None = Field(default=None, alias="exchDisp")
    quote_type: str | None = Field(default=None, alias="quoteType")
    sector: str | None = Field(default=None, alias="sectorDisp")
    industry: str | None = Field(default=None, alias="industryDisp")


class _Search(BaseModel):
    model_config = ConfigDict(extra="ignore")

    quotes: list[_Quote]


def params(symbol: str) -> dict[str, str | int]:
    """The search for ``symbol``: a few instruments, no news, no fuzzy matches."""
    return {
        "q": symbol,
        "quotesCount": 5,
        "newsCount": 0,
        "listsCount": 0,
        "enableFuzzyQuery": "false",
    }


def parse_search(
    provider: str, raw: object, request: ProfileRequest, now: datetime
) -> IssuerProfile:
    """The profile of the instrument the search found under ``request.symbol``.

    Raises:
        SymbolNotFoundError: The search found no instrument with that symbol.
        UnsupportedRequestError: It has no issuer (an index, a currency, a crypto-asset).
        ProviderDataError: An unexpected payload or a quote without a name.
    """
    symbol = request.symbol
    try:
        search = _Search.model_validate(raw)
    except ValidationError as error:
        raise ProviderDataError(provider, f"{symbol}: unexpected search: {error}") from error
    quote = next((q for q in search.quotes if q.symbol.upper() == symbol.upper()), None)
    if quote is None:
        raise SymbolNotFoundError(provider, f"{symbol}: Yahoo's search does not find it")
    kind = (quote.quote_type or "").upper()
    if kind not in ISSUER_TYPES:
        raise UnsupportedRequestError(
            provider, f"{symbol}: Yahoo lists it as {kind or 'an unknown type'}, without an issuer"
        )
    name = _text(quote.long_name) or _text(quote.short_name)
    if name is None:
        raise ProviderDataError(provider, f"{symbol}: Yahoo gives it no name")
    sector, industry = _text(quote.sector), _text(quote.industry)
    # Every part is checked above: the symbol, a name, non-empty classes and exchange.
    return IssuerProfile(
        symbol=symbol,
        name=name,
        source=DataSource(provider, now, SEARCH),
        sector=Classification(_SCHEME, None, sector) if sector else None,
        industry=Classification(_SCHEME, None, industry) if industry else None,
        listings=(Listing(quote.symbol, _text(quote.exchange)),),
    )


def _text(value: str | None) -> str | None:
    return value.strip() if value and value.strip() else None
