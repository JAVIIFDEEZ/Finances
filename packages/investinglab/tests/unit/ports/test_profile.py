"""A request for an issuer's profile (ADR-0086)."""

from __future__ import annotations

import pytest

from investinglab.domain import DomainError
from investinglab.ports import MAX_FILINGS, ProfileRequest


def test_a_request_lists_twenty_filings_by_default() -> None:
    assert ProfileRequest("SYN").filings == 20
    assert ProfileRequest("SYN", MAX_FILINGS).filings == MAX_FILINGS


def test_a_request_needs_a_symbol_and_a_sensible_number_of_filings() -> None:
    with pytest.raises(DomainError, match="needs a symbol"):
        ProfileRequest(" ")
    for filings in (-1, MAX_FILINGS + 1):
        with pytest.raises(DomainError, match=f"0 to {MAX_FILINGS} filings"):
            ProfileRequest("SYN", filings)
