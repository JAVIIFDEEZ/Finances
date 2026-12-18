"""The SEC's list of tickers and the issuers they belong to (ADR-0085).

``www.sec.gov/include/ticker.txt`` is one line per ticker, ``ticker<TAB>cik``, in lower case:
every listed security of an issuer that files with the SEC, foreign issuers' depositary
receipts included. A ticker that is not on it has no filings to read.
"""

from __future__ import annotations

from typing import Final

__all__ = ["TICKERS", "parse_tickers"]

TICKERS: Final = "https://www.sec.gov/include/ticker.txt"
"""The list of tickers, on the SEC's main site (the facts are on ``data.sec.gov``)."""


def parse_tickers(text: str) -> dict[str, int]:
    """The issuer (its CIK) of each ticker, by the ticker in upper case.

    Lines that are not ``ticker<TAB>number`` are skipped.
    """
    issuers: dict[str, int] = {}
    for line in text.splitlines():
        ticker, _, cik = line.strip().partition("\t")
        if ticker and cik.isdigit():
            issuers[ticker.upper()] = int(cik)
    return issuers
