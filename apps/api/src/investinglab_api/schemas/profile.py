"""An issuer's profile: who it is, where it is and what it filed (ADR-0086)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from investinglab_api.schemas.common import ApiModel
from investinglab_api.schemas.market import SourceOut

__all__ = [
    "ClassificationOut",
    "DomicileOut",
    "FilingOut",
    "FormerNameOut",
    "ListingOut",
    "ProfileOut",
]


class ClassificationOut(ApiModel):
    """A class the issuer belongs to, in one scheme; two schemes are never mixed."""

    scheme: str = Field(description="Whose classification it is: SIC, SIC division or yahoo.")
    code: str | None = Field(description="Its code in the scheme (3571), when it has one.")
    name: str = Field(description="Its name in the scheme (Electronic Computers).")


class DomicileOut(ApiModel):
    """Where the issuer is: a country, and its state or province when the source says."""

    country: str = Field(description="The country's name (United States, Israel).")
    region: str | None = Field(description="Its state or province (CA), when given.")
    city: str | None = Field(description="Its city, as the source writes it.")


class ListingOut(ApiModel):
    """A ticker the issuer lists, and where."""

    symbol: str
    exchange: str | None = Field(description="Where it trades, when the source says.")


class FormerNameOut(ApiModel):
    """A name the issuer had, from one day to another."""

    name: str
    since: date
    until: date


class FilingOut(ApiModel):
    """A document the issuer filed with its regulator, newest first in the list."""

    form: str = Field(description="Its form: 10-K, 10-Q, 8-K, 20-F, 6-K, DEF 14A…")
    filed: date = Field(description="The day it was filed.")
    accepted: datetime = Field(description="When the regulator accepted it and made it public.")
    period: date | None = Field(
        description="The period or event it reports on; for a proxy, the meeting it calls."
    )
    accession: str = Field(description="The regulator's number for it.")
    url: str = Field(description="Its main document, or its index.")
    description: str = Field(description="What the issuer called it; empty when it did not.")
    items: list[str] = Field(
        description="For a current report, the items it covers (2.02 results, 5.02 officers…)."
    )


class ProfileOut(ApiModel):
    """What a source says about the issuer behind an instrument, the day it was read.

    A snapshot: only the former names and the filings carry their dates. The sector, the
    domicile or an exchange are today's and say nothing of the past.
    """

    symbol: str
    name: str = Field(description="The issuer's name, as the source writes it.")
    source: SourceOut
    identifiers: dict[str, str] = Field(
        description="Its codes in other registers, by register (cik, ein, lei)."
    )
    sector: ClassificationOut | None
    industry: ClassificationOut | None
    fiscal_year_end: str | None = Field(
        description="The month and day its fiscal year ends (09-25), when the source says."
    )
    incorporation: DomicileOut | None = Field(description="Where it is incorporated.")
    domicile: DomicileOut | None = Field(description="Where it has its business.")
    filer_category: list[str] = Field(
        description="How its regulator files it (Large accelerated filer…)."
    )
    listings: list[ListingOut]
    former_names: list[FormerNameOut] = Field(description="Its earlier names, latest first.")
    filings: list[FilingOut] = Field(description="Its latest reports, newest first.")
