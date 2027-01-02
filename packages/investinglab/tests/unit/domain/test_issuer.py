"""An issuer's profile: what it holds and what it refuses (ADR-0086). SYNTHETIC issuers."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from investinglab.domain import (
    SIC_DIVISIONS,
    Classification,
    DataSource,
    DomainError,
    Domicile,
    Filing,
    FiscalYearEnd,
    FormerName,
    IssuerProfile,
    Listing,
    sic_division,
)

NOW = datetime(2026, 12, 18, tzinfo=UTC)
SOURCE = DataSource("synthetic", NOW)


def _filing(form: str, day: int, *, hour: int = 12) -> Filing:
    return Filing(
        form=form,
        filed=date(2026, 11, day),
        accepted=datetime(2026, 11, day, hour, tzinfo=UTC),
        period=date(2026, 9, 30),
        accession=f"0000000001-26-{day:06d}",
        url=f"https://example.com/{day}.htm",
    )


def _profile(**changes: object) -> IssuerProfile:
    fields: dict[str, object] = {
        "symbol": "SYN",
        "name": "SYNTHETIC ISSUER INC",
        "source": SOURCE,
        "identifiers": {"cik": "0000000001"},
    }
    fields.update(changes)
    return IssuerProfile(**fields)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("code", "letter"),
    [
        ("0100", "A"),
        ("1311", "B"),
        ("1700", "C"),
        ("3571", "D"),
        ("4911", "E"),
        ("5000", "F"),
        ("5900", "G"),
        ("6331", "H"),
        ("7372", "I"),
        ("9100", "J"),
    ],
)
def test_an_sic_code_belongs_to_its_division(code: str, letter: str) -> None:
    division = sic_division(code)

    assert division is not None
    assert (division.scheme, division.code) == ("SIC division", letter)


def test_a_code_outside_every_division_has_none() -> None:
    assert sic_division("0000") is None
    assert sic_division("9000") is None
    assert len(SIC_DIVISIONS) == 10


@pytest.mark.parametrize("code", ["357", "35711", "35A1", ""])
def test_an_sic_code_has_four_digits(code: str) -> None:
    with pytest.raises(DomainError, match="four digits"):
        sic_division(code)


def test_a_classification_needs_a_scheme_a_name_and_no_empty_code() -> None:
    assert Classification("yahoo", None, "Technology").code is None
    with pytest.raises(DomainError, match="scheme and a name"):
        Classification(" ", None, "Technology")
    with pytest.raises(DomainError, match="scheme and a name"):
        Classification("SIC", "3571", "")
    with pytest.raises(DomainError, match="not empty"):
        Classification("SIC", " ", "Electronic Computers")


def test_a_fiscal_year_ends_on_a_day_some_year_has() -> None:
    assert str(FiscalYearEnd(9, 25)) == "09-25"
    assert str(FiscalYearEnd(2, 29)) == "02-29"
    for month, day in ((13, 1), (4, 31), (0, 10)):
        with pytest.raises(DomainError, match="no year ends"):
            FiscalYearEnd(month, day)


def test_a_domicile_needs_a_country_and_no_empty_part() -> None:
    assert Domicile("United States", "CA", "CUPERTINO").region == "CA"
    with pytest.raises(DomainError, match="needs a country"):
        Domicile("")
    with pytest.raises(DomainError, match="not empty"):
        Domicile("Israel", city=" ")


def test_a_listing_needs_a_symbol_and_no_empty_exchange() -> None:
    assert Listing("SYN").exchange is None
    with pytest.raises(DomainError, match="needs a symbol"):
        Listing(" ")
    with pytest.raises(DomainError, match="not empty"):
        Listing("SYN", "")


def test_a_former_name_spans_forward_in_time() -> None:
    held = FormerName("OLD SYNTHETIC", date(2001, 1, 1), date(2001, 1, 1))
    assert held.since == held.until
    with pytest.raises(DomainError, match="cannot be empty"):
        FormerName(" ", date(2001, 1, 1), date(2002, 1, 1))
    with pytest.raises(DomainError, match="held until"):
        FormerName("OLD", date(2002, 1, 1), date(2001, 1, 1))


def test_a_filing_needs_its_keys_and_an_aware_moment() -> None:
    proxy = Filing(
        "DEF 14A",
        date(2026, 1, 8),
        datetime(2026, 1, 8, 21, tzinfo=UTC),
        date(2026, 2, 24),  # the meeting it calls, after it was filed
        "0000000001-26-000001",
        "https://example.com/proxy.htm",
    )
    assert proxy.period is not None
    assert proxy.period > proxy.filed
    with pytest.raises(DomainError, match="form, an accession"):
        Filing("", date(2026, 1, 8), NOW, None, "x", "https://example.com")
    with pytest.raises(DomainError, match="timezone-aware"):
        Filing("8-K", date(2026, 1, 8), datetime(2026, 1, 8), None, "x", "https://example.com")  # noqa: DTZ001


def test_a_profile_needs_a_symbol_a_name_and_real_identifiers() -> None:
    with pytest.raises(DomainError, match="symbol and a name"):
        _profile(name=" ")
    with pytest.raises(DomainError, match="register and a value"):
        _profile(identifiers={"cik": ""})


def test_a_profile_keeps_its_identifiers_read_only() -> None:
    identifiers = {"cik": "0000000001"}
    profile = _profile(identifiers=identifiers)
    identifiers["ein"] = "123"

    assert dict(profile.identifiers) == {"cik": "0000000001"}
    with pytest.raises(TypeError):
        profile.identifiers["lei"] = "x"  # type: ignore[index]


def test_filings_and_former_names_go_from_the_most_recent() -> None:
    older, newer = _filing("10-Q", 3), _filing("8-K", 9)
    with pytest.raises(DomainError, match="filings go from the most recent"):
        _profile(filings=(older, newer))
    first = FormerName("FIRST", date(2000, 1, 1), date(2004, 1, 1))
    second = FormerName("SECOND", date(2004, 1, 2), date(2010, 1, 1))
    with pytest.raises(DomainError, match="former names go from the most recent"):
        _profile(former_names=(first, second))


def test_the_filings_of_a_form_include_its_amendments() -> None:
    filings = (
        _filing("8-K", 20),
        _filing("10-K/A", 15),
        _filing("8-K/A", 12),
        _filing("10-K", 3),
    )
    profile = _profile(filings=filings)

    assert [f.form for f in profile.filings_of("8-k")] == ["8-K", "8-K/A"]
    assert [f.form for f in profile.filings_of("10-K", "20-F")] == ["10-K/A", "10-K"]
    assert profile.last_report() == filings[1]


def test_a_profile_without_a_listed_report_has_no_last_one() -> None:
    assert _profile(filings=(_filing("6-K", 20),)).last_report() is None
    assert _profile().last_report() is None
