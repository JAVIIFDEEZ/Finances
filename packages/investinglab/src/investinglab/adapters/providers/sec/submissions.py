"""An issuer's profile from its submissions on EDGAR (ADR-0086).

``data.sec.gov/submissions/CIK##########.json`` is what the SEC keeps about an issuer: its
name, the industry it files under (SIC), its state or country of incorporation, its business
address, its fiscal year end, its tickers, its former names and its latest filings (up to a
thousand, or a year).

What the adapter guarantees, beyond the domain's validation:

* **As EDGAR says it.** Names, cities and descriptions as filed (often in capitals); nothing
  is looked up elsewhere. A field EDGAR leaves empty, or fills with zeros (a foreign issuer's
  employer number), is absent, never guessed.
* **Two classes of one scheme.** The industry is the SIC code and its description; the sector
  is its SIC division, read from the code's first two digits.
* **A country by its name.** A US state's code (``CA``) is a region of the United States;
  any other code is EDGAR's code for a country, whose name EDGAR gives (``L3``, Israel).
* **Reports, not every form.** Only the filings an investor reads about the company: annual,
  quarterly and current reports, proxies, registrations, late-filing notices and their
  amendments. Insiders' and holders' forms (3, 4, 5, 144, 13D, 13G) are left out.
* **From the most recent.** By the moment the SEC accepted each one, which made it public.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from investinglab.domain.errors import DomainError
from investinglab.domain.issuer import (
    Classification,
    Domicile,
    Filing,
    FiscalYearEnd,
    FormerName,
    IssuerProfile,
    Listing,
    sic_division,
)
from investinglab.domain.series import DataSource
from investinglab.ports.errors import ProviderDataError

if TYPE_CHECKING:
    from investinglab.ports.profile import ProfileRequest

__all__ = [
    "ARCHIVES",
    "REPORT_FORMS",
    "SUBMISSIONS",
    "US_STATES",
    "parse_submissions",
    "submissions_path",
]

SUBMISSIONS: Final = "submissions"
ARCHIVES: Final = "https://www.sec.gov/Archives/edgar/data"
"""Where the documents of every filing are, by issuer and accession number."""

REPORT_FORMS: Final = frozenset(
    {
        "10-K",
        "10-KT",
        "10-Q",
        "10-QT",
        "20-F",
        "40-F",
        "8-K",
        "6-K",
        "DEF 14A",
        "DEFA14A",
        "PRE 14A",
        "S-1",
        "F-1",
        "S-4",
        "F-4",
        "10-12B",
        "10-12G",
        "NT 10-K",
        "NT 10-Q",
        "NT 20-F",
    }
)
"""The forms a profile lists, with their amendments (``10-K/A``)."""

_STATE_CODES: Final = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR VI GU AS MP"
)
US_STATES: Final = frozenset(_STATE_CODES.split())
"""EDGAR's codes of the US states, the District of Columbia and the territories."""

_UNITED_STATES: Final = "United States"


class _Address(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    city: str | None = None
    state_or_country: str | None = Field(default=None, alias="stateOrCountry")
    description: str | None = Field(default=None, alias="stateOrCountryDescription")


class _Addresses(BaseModel):
    model_config = ConfigDict(extra="ignore")

    business: _Address | None = None
    mailing: _Address | None = None


class _FormerName(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    name: str
    since: datetime | None = Field(default=None, alias="from")
    until: datetime | None = Field(default=None, alias="to")


class _Recent(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    accession: list[str] = Field(alias="accessionNumber")
    filed: list[date] = Field(alias="filingDate")
    period: list[str] = Field(alias="reportDate")
    accepted: list[datetime] = Field(alias="acceptanceDateTime")
    form: list[str]
    items: list[str]
    document: list[str] = Field(alias="primaryDocument")
    description: list[str] = Field(alias="primaryDocDescription")


class _Filings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recent: _Recent


class _Submissions(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    cik: str
    name: str
    sic: str = ""
    sic_description: str = Field(default="", alias="sicDescription")
    ein: str | None = None
    lei: str | None = None
    category: str = ""
    fiscal_year_end: str | None = Field(default=None, alias="fiscalYearEnd")
    incorporation: str = Field(default="", alias="stateOfIncorporation")
    incorporation_description: str = Field(default="", alias="stateOfIncorporationDescription")
    addresses: _Addresses = _Addresses()
    tickers: list[str] = []
    exchanges: list[str | None] = []
    former_names: list[_FormerName] = Field(default=[], alias="formerNames")
    filings: _Filings


def submissions_path(cik: int) -> str:
    """The path of an issuer's submissions on ``data.sec.gov``."""
    return f"/{SUBMISSIONS}/CIK{cik:010d}.json"


def parse_submissions(
    provider: str, raw: object, request: ProfileRequest, now: datetime
) -> IssuerProfile:
    """The profile in an issuer's submissions, with ``request.filings`` of its latest reports.

    Raises:
        ProviderDataError: An unexpected payload or a profile that breaks the domain rules.
    """
    symbol = request.symbol
    try:
        payload = _Submissions.model_validate(raw)
    except ValidationError as error:
        raise ProviderDataError(provider, f"{symbol}: unexpected submissions: {error}") from error
    try:
        cik = int(payload.cik)
        sector, industry = _classes(payload.sic.strip(), payload.sic_description.strip())
        return IssuerProfile(
            symbol=symbol,
            name=payload.name.strip(),
            source=DataSource(provider, now, SUBMISSIONS),
            identifiers=_identifiers(cik, payload),
            sector=sector,
            industry=industry,
            fiscal_year_end=_fiscal_year_end(payload.fiscal_year_end),
            incorporation=_place(
                payload.incorporation.strip(), payload.incorporation_description.strip(), None
            ),
            domicile=_domicile(payload.addresses),
            filer_category=tuple(
                part.strip() for part in payload.category.split("<br>") if part.strip()
            ),
            listings=_listings(payload.tickers, payload.exchanges),
            former_names=_former_names(payload.former_names),
            filings=_filings(cik, payload.filings.recent, request.filings),
        )
    except (DomainError, ValueError) as error:
        raise ProviderDataError(provider, f"{symbol}: {error}") from error


def _identifiers(cik: int, payload: _Submissions) -> dict[str, str]:
    identifiers = {"cik": f"{cik:010d}"}
    for register, value in (("ein", payload.ein), ("lei", payload.lei)):
        # A foreign issuer has no employer number: EDGAR writes nine zeros.
        if value and value.strip().strip("0"):
            identifiers[register] = value.strip()
    return identifiers


def _classes(sic: str, description: str) -> tuple[Classification | None, Classification | None]:
    """The SIC division and the SIC industry; ``None`` for what EDGAR leaves empty."""
    if not sic or sic == "0000":
        return None, None
    industry = Classification("SIC", sic, description) if description else None
    return sic_division(sic), industry


def _fiscal_year_end(text: str | None) -> FiscalYearEnd | None:
    """``"0925"`` → 25 September."""
    if not text or not text.strip():
        return None
    text = text.strip()
    if len(text) != 4 or not text.isdigit():  # noqa: PLR2004
        raise DomainError(f"a fiscal year end of {text!r}")
    return FiscalYearEnd(int(text[:2]), int(text[2:]))


def _place(code: str, description: str, city: str | None) -> Domicile | None:
    """A state is a region of the United States; any other code, a country EDGAR names."""
    city = city.strip() if city and city.strip() else None
    if code in US_STATES:
        return Domicile(_UNITED_STATES, code, city)
    if description and description != code:
        return Domicile(description, None, city)
    return None


def _domicile(addresses: _Addresses) -> Domicile | None:
    """Where the issuer has its business, or its mailing address if EDGAR has no other."""
    for address in (addresses.business, addresses.mailing):
        if address is None or not address.state_or_country:
            continue
        code = address.state_or_country.strip()
        place = _place(code, (address.description or "").strip(), address.city)
        if place is not None:
            return place
    return None


def _listings(tickers: list[str], exchanges: list[str | None]) -> tuple[Listing, ...]:
    if exchanges and len(exchanges) != len(tickers):
        raise DomainError(f"{len(tickers)} tickers on {len(exchanges)} exchanges")
    venues = exchanges or [None] * len(tickers)
    return tuple(
        Listing(ticker.strip(), venue.strip() if venue and venue.strip() else None)
        for ticker, venue in zip(tickers, venues, strict=True)
        if ticker.strip()
    )


def _former_names(names: list[_FormerName]) -> tuple[FormerName, ...]:
    """Earlier names with both their days, the most recent first."""
    held = [
        FormerName(name.name.strip(), name.since.date(), name.until.date())
        for name in names
        if name.since is not None and name.until is not None and name.name.strip()
    ]
    return tuple(sorted(held, key=lambda former: former.since, reverse=True))


def _filings(cik: int, recent: _Recent, wanted: int) -> tuple[Filing, ...]:
    columns = (
        recent.accession,
        recent.filed,
        recent.period,
        recent.accepted,
        recent.form,
        recent.items,
        recent.document,
        recent.description,
    )
    if len({len(column) for column in columns}) != 1:
        raise DomainError("the columns of its filings differ in length")
    filings = [
        Filing(
            form=form.strip(),
            filed=filed,
            accepted=_aware(accepted),
            period=date.fromisoformat(period) if period.strip() else None,
            accession=accession,
            url=_url(cik, accession, document),
            description=description.strip(),
            items=tuple(item.strip() for item in items.split(",") if item.strip()),
        )
        for accession, filed, period, accepted, form, items, document, description in zip(
            *columns, strict=True
        )
        if form.strip().upper().removesuffix("/A") in REPORT_FORMS
    ]
    filings.sort(key=lambda filing: filing.accepted, reverse=True)
    return tuple(filings[:wanted])


def _aware(moment: datetime) -> datetime:
    """EDGAR writes its acceptance times in UTC."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _url(cik: int, accession: str, document: str) -> str:
    """The filing's main document, or its index when EDGAR names none."""
    folder = f"{ARCHIVES}/{cik}/{accession.replace('-', '')}"
    return f"{folder}/{document.strip()}" if document.strip() else f"{folder}/{accession}-index.htm"
