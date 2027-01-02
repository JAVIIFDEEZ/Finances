"""Who an issuer is: its name, industry, domicile, listings and filings (ADR-0086).

An :class:`IssuerProfile` is what a source says about the company behind an instrument on the
day it was read: its legal name, the industry it is classified in, where it is incorporated
and has its business, the tickers it lists, the names it had before and its latest filings.

It is a snapshot, not a history. Only the former names and the filings carry their dates: a
sector, a domicile or an exchange is today's, and reading it into the past (grouping a
backtest's universe by sector, say) uses something that was not known then. The source says
which classification it is (:attr:`Classification.scheme`); two schemes are never mixed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

from investinglab.domain.errors import DomainError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

    from investinglab.domain.series import DataSource

__all__ = [
    "SIC_DIVISIONS",
    "Classification",
    "Domicile",
    "Filing",
    "FiscalYearEnd",
    "FormerName",
    "IssuerProfile",
    "Listing",
    "sic_division",
]

SIC_DIVISIONS: Final = (
    (1, 9, "A", "Agriculture, Forestry and Fishing"),
    (10, 14, "B", "Mining"),
    (15, 17, "C", "Construction"),
    (20, 39, "D", "Manufacturing"),
    (40, 49, "E", "Transportation, Communications, Electric, Gas and Sanitary Services"),
    (50, 51, "F", "Wholesale Trade"),
    (52, 59, "G", "Retail Trade"),
    (60, 67, "H", "Finance, Insurance and Real Estate"),
    (70, 89, "I", "Services"),
    (91, 99, "J", "Public Administration"),
)
"""The divisions of the Standard Industrial Classification, by their two-digit major groups.

Its 1987 manual groups every four-digit industry into one of these ten; the SEC still files
issuers by it.
"""


def sic_division(code: str) -> Classification | None:
    """The SIC division of a four-digit industry code (``"3571"`` → Manufacturing).

    ``None`` for a code outside every division (``"0000"``, ``"9995"`` in some filers' data
    is "non-classifiable").

    Raises:
        DomainError: ``code`` is not four digits.
    """
    if len(code) != 4 or not code.isdigit():  # noqa: PLR2004
        raise DomainError(f"an SIC code has four digits, not {code!r}")
    group = int(code[:2])
    for first, last, letter, name in SIC_DIVISIONS:
        if first <= group <= last:
            return Classification("SIC division", letter, name)
    return None


@dataclass(frozen=True, slots=True)
class Classification:
    """A class an issuer belongs to in one scheme.

    Attributes:
        scheme: Whose classification it is (``SIC``, ``SIC division``, ``yahoo``).
        code: Its code in the scheme, when it has one (``3571``).
        name: Its name in the scheme (``Electronic Computers``).

    Raises:
        DomainError: An empty scheme or name, or an empty code.
    """

    scheme: str
    code: str | None
    name: str

    def __post_init__(self) -> None:
        if not self.scheme.strip() or not self.name.strip():
            raise DomainError("a classification needs a scheme and a name")
        if self.code is not None and not self.code.strip():
            raise DomainError("a classification's code is a code or None, not empty")


@dataclass(frozen=True, slots=True)
class FiscalYearEnd:
    """The month and day an issuer's fiscal year ends (``09-25``).

    Some issuers end it on a weekday rather than a date (Apple: the last Saturday of
    September); the source then gives the date of a recent year.

    Raises:
        DomainError: A month and day that no year has.
    """

    month: int
    day: int

    def __post_init__(self) -> None:
        try:
            date(2000, self.month, self.day)  # a leap year: 29 February exists
        except ValueError as error:
            raise DomainError(f"no year ends on {self.month:02d}-{self.day:02d}") from error

    def __str__(self) -> str:
        return f"{self.month:02d}-{self.day:02d}"


@dataclass(frozen=True, slots=True)
class Domicile:
    """Where an issuer is: a country, and its state or province when the source says.

    Attributes:
        country: The country's name (``United States``, ``Israel``).
        region: Its state or province (``CA``), or ``None``.
        city: Its city, or ``None``.

    Raises:
        DomainError: An empty country, region or city.
    """

    country: str
    region: str | None = None
    city: str | None = None

    def __post_init__(self) -> None:
        if not self.country.strip():
            raise DomainError("a domicile needs a country")
        for part in (self.region, self.city):
            if part is not None and not part.strip():
                raise DomainError("a domicile's region and city are names or None, not empty")


@dataclass(frozen=True, slots=True)
class Listing:
    """A ticker the issuer lists, and where.

    Attributes:
        symbol: The ticker (``BRK-B``).
        exchange: The exchange it trades on (``NYSE``), or ``None`` when the source does not
            say.

    Raises:
        DomainError: An empty symbol or exchange.
    """

    symbol: str
    exchange: str | None = None

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise DomainError("a listing needs a symbol")
        if self.exchange is not None and not self.exchange.strip():
            raise DomainError("a listing's exchange is a name or None, not empty")


@dataclass(frozen=True, slots=True)
class FormerName:
    """A name the issuer had, from one day to another.

    Raises:
        DomainError: An empty name, or a span that ends before it starts.
    """

    name: str
    since: date
    until: date

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise DomainError("a former name cannot be empty")
        if self.until < self.since:
            raise DomainError(f"{self.name}: a name held until {self.until} from {self.since}")


@dataclass(frozen=True, slots=True)
class Filing:
    """A document the issuer filed with its regulator.

    Attributes:
        form: Its form (``10-K``, ``8-K``, ``20-F``…).
        filed: The day it was filed.
        accepted: The moment the regulator accepted it and made it public (timezone-aware);
            one accepted after hours is filed on the next business day.
        period: The day of the period or event it reports on, when it has one; for a proxy
            statement, the meeting it calls (after it was filed).
        accession: The regulator's number for it.
        url: Where its main document is.
        description: What the issuer called it, or empty.
        items: For a current report, the items it covers (``2.02`` results, ``5.02``
            officers…), in order.

    Raises:
        DomainError: An empty form, accession or URL, or a naive moment.
    """

    form: str
    filed: date
    accepted: datetime
    period: date | None
    accession: str
    url: str
    description: str = ""
    items: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not (self.form.strip() and self.accession.strip() and self.url.strip()):
            raise DomainError("a filing needs a form, an accession number and a URL")
        if self.accepted.tzinfo is None or self.accepted.utcoffset() is None:
            raise DomainError(f"{self.accession}: its acceptance must be timezone-aware")


@dataclass(frozen=True, slots=True)
class IssuerProfile:
    """What a source says about the issuer behind an instrument, the day it was read.

    Attributes:
        symbol: The instrument it was asked for (``AAPL``, ``SAN.MC``).
        name: The issuer's name.
        source: Who said it and when.
        identifiers: Its codes in other registers (``cik``, ``ein``, ``lei``), by register.
        sector: Its broad class, in the source's scheme, or ``None``.
        industry: Its narrow class, in the same scheme's family, or ``None``.
        fiscal_year_end: When its fiscal year ends, or ``None``.
        incorporation: Where it is incorporated, or ``None``.
        domicile: Where it has its business, or ``None``.
        filer_category: How its regulator files it (``Large accelerated filer``), in order.
        listings: The tickers it lists.
        former_names: Its earlier names, the most recent first.
        filings: Its latest filings, the most recent first.

    Raises:
        DomainError: An empty symbol, name or identifier, or filings or former names out of
            order.
    """

    symbol: str
    name: str
    source: DataSource
    identifiers: Mapping[str, str] = field(default_factory=dict)
    sector: Classification | None = None
    industry: Classification | None = None
    fiscal_year_end: FiscalYearEnd | None = None
    incorporation: Domicile | None = None
    domicile: Domicile | None = None
    filer_category: tuple[str, ...] = ()
    listings: tuple[Listing, ...] = ()
    former_names: tuple[FormerName, ...] = ()
    filings: tuple[Filing, ...] = ()

    def __post_init__(self) -> None:
        if not self.symbol.strip() or not self.name.strip():
            raise DomainError("an issuer profile needs a symbol and a name")
        if any(not key.strip() or not value.strip() for key, value in self.identifiers.items()):
            raise DomainError(f"{self.symbol}: an identifier needs a register and a value")
        object.__setattr__(self, "identifiers", MappingProxyType(dict(self.identifiers)))
        filed = [filing.accepted for filing in self.filings]
        if filed != sorted(filed, reverse=True):
            raise DomainError(f"{self.symbol}: filings go from the most recent")
        since = [former.since for former in self.former_names]
        if since != sorted(since, reverse=True):
            raise DomainError(f"{self.symbol}: former names go from the most recent")

    def filings_of(self, *forms: str) -> tuple[Filing, ...]:
        """The filings of these forms, amendments included (``"10-K"`` keeps ``10-K/A``)."""
        wanted = {form.upper() for form in forms}
        return tuple(f for f in self.filings if f.form.upper().removesuffix("/A") in wanted)

    def last_report(self) -> Filing | None:
        """The latest annual or quarterly report (10-K, 10-Q, 20-F, 40-F) listed, or ``None``.

        Only among :attr:`filings`: a foreign issuer files many current reports (6-K) between
        two annual ones, so a short list may hold none.
        """
        reports = self.filings_of("10-K", "10-Q", "20-F", "40-F")
        return reports[0] if reports else None
