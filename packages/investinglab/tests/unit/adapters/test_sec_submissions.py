"""An issuer's profile from its EDGAR submissions, rule by rule (ADR-0086).

Every payload here is SYNTHETIC, shaped as ``data.sec.gov/submissions``; the recorded ones are
in ``test_sec.py``.
"""

from __future__ import annotations

import copy
from datetime import UTC, date, datetime
from typing import Any

import pytest

from investinglab.adapters.providers.sec.submissions import (
    REPORT_FORMS,
    US_STATES,
    parse_submissions,
    submissions_path,
)
from investinglab.domain import Domicile, FiscalYearEnd
from investinglab.ports import ProfileRequest, ProviderDataError

NOW = datetime(2026, 12, 18, tzinfo=UTC)
REQUEST = ProfileRequest("SYN")


def _recent(*rows: tuple[str, str, str, str, str]) -> dict[str, list[Any]]:
    """Columns of filings from rows of (form, filed, period, accepted, items)."""
    return {
        "accessionNumber": [f"0000000001-26-{i:06d}" for i in range(len(rows))],
        "filingDate": [row[1] for row in rows],
        "reportDate": [row[2] for row in rows],
        "acceptanceDateTime": [row[3] for row in rows],
        "form": [row[0] for row in rows],
        "items": [row[4] for row in rows],
        "primaryDocument": [f"doc{i}.htm" for i in range(len(rows))],
        "primaryDocDescription": [row[0] for row in rows],
    }


SYNTHETIC: dict[str, Any] = {
    "cik": "0000000001",
    "name": "SYNTHETIC ISSUER INC",
    "sic": "3571",
    "sicDescription": "Electronic Computers",
    "ein": "123456789",
    "lei": None,
    "category": "Large accelerated filer<br>Smaller reporting company",
    "fiscalYearEnd": "0925",
    "stateOfIncorporation": "DE",
    "stateOfIncorporationDescription": "DE",
    "addresses": {
        "mailing": {"city": "SYNTHVILLE", "stateOrCountry": "CA"},
        "business": {
            "city": "SYNTHVILLE",
            "stateOrCountry": "CA",
            "stateOrCountryDescription": "CA",
        },
    },
    "tickers": ["SYN", "SYN-B"],
    "exchanges": ["Nasdaq", None],
    "formerNames": [
        {
            "name": "OLDEST SYNTHETIC",
            "from": "1990-01-01T05:00:00.000Z",
            "to": "1999-12-31T05:00:00.000Z",
        },
        {
            "name": "OLD SYNTHETIC",
            "from": "2000-01-01T05:00:00.000Z",
            "to": "2010-01-01T05:00:00.000Z",
        },
        {"name": "UNDATED SYNTHETIC", "from": None, "to": None},
    ],
    "filings": {
        "recent": _recent(
            ("4", "2026-11-20", "2026-11-18", "2026-11-20T21:00:00.000Z", ""),
            ("8-K", "2026-11-10", "2026-11-09", "2026-11-10T21:30:00.000Z", "2.02,9.01"),
            # Filed the same day as the 8-K but accepted earlier: listed after it.
            ("10-K", "2026-11-10", "2026-09-26", "2026-11-10T13:00:00.000Z", ""),
            ("SC 13G/A", "2026-11-05", "", "2026-11-05T10:00:00.000Z", ""),
            ("DEF 14A", "2026-01-08", "2026-02-24", "2026-01-08T21:00:00.000Z", ""),
            ("8-K/A", "2025-12-01", "2025-11-28", "2025-12-01T22:00:00.000Z", "5.02"),
        ),
        "files": [],
    },
}


def _payload(**changes: Any) -> dict[str, Any]:
    payload = copy.deepcopy(SYNTHETIC)
    payload.update(changes)
    return payload


def test_the_path_names_the_issuer_by_its_ten_digit_cik() -> None:
    assert submissions_path(320193) == "/submissions/CIK0000320193.json"


def test_a_profile_reads_who_the_issuer_is() -> None:
    profile = parse_submissions("sec", SYNTHETIC, REQUEST, NOW)

    assert (profile.symbol, profile.name) == ("SYN", "SYNTHETIC ISSUER INC")
    assert (profile.source.provider, profile.source.dataset) == ("sec", "submissions")
    assert dict(profile.identifiers) == {"cik": "0000000001", "ein": "123456789"}
    assert profile.industry is not None
    assert (profile.industry.scheme, profile.industry.code) == ("SIC", "3571")
    assert profile.sector is not None
    assert (profile.sector.code, profile.sector.name) == ("D", "Manufacturing")
    assert profile.fiscal_year_end == FiscalYearEnd(9, 25)
    assert profile.incorporation == Domicile("United States", "DE")
    assert profile.domicile == Domicile("United States", "CA", "SYNTHVILLE")
    assert profile.filer_category == ("Large accelerated filer", "Smaller reporting company")
    assert [(lst.symbol, lst.exchange) for lst in profile.listings] == [
        ("SYN", "Nasdaq"),
        ("SYN-B", None),
    ]


def test_former_names_need_both_days_and_go_from_the_most_recent() -> None:
    profile = parse_submissions("sec", SYNTHETIC, REQUEST, NOW)

    assert [(f.name, f.since) for f in profile.former_names] == [
        ("OLD SYNTHETIC", date(2000, 1, 1)),
        ("OLDEST SYNTHETIC", date(1990, 1, 1)),
    ]


def test_only_reports_are_listed_by_the_moment_they_were_accepted() -> None:
    profile = parse_submissions("sec", SYNTHETIC, REQUEST, NOW)

    assert [f.form for f in profile.filings] == ["8-K", "10-K", "DEF 14A", "8-K/A"]
    current = profile.filings[0]
    assert current.items == ("2.02", "9.01")
    assert current.accepted == datetime(2026, 11, 10, 21, 30, tzinfo=UTC)
    assert current.url == "https://www.sec.gov/Archives/edgar/data/1/000000000126000001/doc1.htm"
    proxy = profile.filings_of("DEF 14A")[0]
    assert proxy.period == date(2026, 2, 24)
    assert profile.last_report() == profile.filings[1]
    assert {"10-K", "20-F", "8-K", "6-K"} <= REPORT_FORMS
    assert not {"4", "144", "SC 13G"} & REPORT_FORMS


def test_a_request_lists_as_many_filings_as_it_asks() -> None:
    assert len(parse_submissions("sec", SYNTHETIC, ProfileRequest("SYN", 2), NOW).filings) == 2
    assert parse_submissions("sec", SYNTHETIC, ProfileRequest("SYN", 0), NOW).filings == ()


def test_a_filing_without_a_named_document_links_to_its_index() -> None:
    payload = _payload()
    payload["filings"]["recent"]["primaryDocument"][1] = ""
    payload["filings"]["recent"]["reportDate"][1] = ""

    current = parse_submissions("sec", payload, REQUEST, NOW).filings[0]

    assert current.url.endswith("/000000000126000001/0000000001-26-000001-index.htm")
    assert current.period is None


def test_a_foreign_issuer_is_placed_by_the_country_edgar_names() -> None:
    payload = _payload(
        ein="000000000",
        lei="SYNTHETICLEI000000001",
        stateOfIncorporation="L3",
        stateOfIncorporationDescription="Israel",
        addresses={
            "business": {
                "city": "SYNTH AVIV",
                "stateOrCountry": "L3",
                "stateOrCountryDescription": "Israel",
            }
        },
    )

    profile = parse_submissions("sec", payload, REQUEST, NOW)

    assert dict(profile.identifiers) == {"cik": "0000000001", "lei": "SYNTHETICLEI000000001"}
    assert profile.incorporation == Domicile("Israel")
    assert profile.domicile == Domicile("Israel", None, "SYNTH AVIV")
    assert {"CA", "DE", "NY", "DC", "PR"} <= US_STATES
    assert "L3" not in US_STATES


def test_what_edgar_leaves_empty_is_absent() -> None:
    payload = _payload(
        sic="",
        sicDescription="",
        fiscalYearEnd=None,
        stateOfIncorporation="",
        stateOfIncorporationDescription="",
        addresses={"business": {"stateOrCountry": "X9", "stateOrCountryDescription": "X9"}},
        category="",
        tickers=[],
        exchanges=[],
        ein=None,
    )

    profile = parse_submissions("sec", payload, REQUEST, NOW)

    assert (profile.sector, profile.industry, profile.fiscal_year_end) == (None, None, None)
    assert (profile.incorporation, profile.domicile) == (None, None)
    assert (profile.filer_category, profile.listings) == ((), ())
    assert dict(profile.identifiers) == {"cik": "0000000001"}


def test_the_mailing_address_stands_in_for_a_missing_business_one() -> None:
    payload = _payload(addresses={"mailing": {"city": "SYNTHVILLE", "stateOrCountry": "TX"}})

    assert parse_submissions("sec", payload, REQUEST, NOW).domicile == Domicile(
        "United States", "TX", "SYNTHVILLE"
    )


def test_an_industry_without_a_description_keeps_its_division() -> None:
    profile = parse_submissions("sec", _payload(sicDescription=""), REQUEST, NOW)

    assert profile.industry is None
    assert profile.sector is not None
    assert profile.sector.code == "D"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"fiscalYearEnd": "925"}, "fiscal year end"),
        ({"fiscalYearEnd": "1332"}, "no year ends"),
        ({"tickers": ["SYN"], "exchanges": ["Nasdaq", "NYSE"]}, "1 tickers on 2 exchanges"),
        ({"sic": "35X1"}, "four digits"),
        ({"name": " "}, "symbol and a name"),
    ],
)
def test_a_profile_that_breaks_the_rules_is_refused(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ProviderDataError, match=message):
        parse_submissions("sec", _payload(**changes), REQUEST, NOW)


def test_columns_of_different_length_are_refused() -> None:
    payload = _payload()
    payload["filings"]["recent"]["form"].pop()

    with pytest.raises(ProviderDataError, match="differ in length"):
        parse_submissions("sec", payload, REQUEST, NOW)


def test_an_unexpected_payload_is_refused() -> None:
    with pytest.raises(ProviderDataError, match="unexpected submissions"):
        parse_submissions("sec", {"cik": "1"}, REQUEST, NOW)


def test_a_naive_acceptance_is_read_as_utc() -> None:
    payload = _payload()
    payload["filings"]["recent"]["acceptanceDateTime"][1] = "2026-11-10T21:30:00"

    current = parse_submissions("sec", payload, REQUEST, NOW).filings[0]

    assert current.accepted.tzinfo is UTC
