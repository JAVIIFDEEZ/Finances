"""SEC EDGAR provider: an issuer's statements as first filed (ADR-0085).

The SEC publishes, without a key, every figure a listed issuer tagged in its filings since
2009, with the day each filing was made public. The adapter reads three documents through the
shared :class:`~investinglab.adapters.http.HttpClient`: the list of tickers, once, to find the
issuer (:mod:`~investinglab.adapters.providers.sec.tickers`), the issuer's company facts
(:mod:`~investinglab.adapters.providers.sec.facts`) and, for its profile, its submissions
(:mod:`~investinglab.adapters.providers.sec.submissions`, ADR-0086).

* **Who it serves.** Issuers that file with the SEC, by their US ticker (``AAPL``,
  ``BRK-B``): US companies, quarterly and annual; foreign ones that file a 20-F or 40-F
  (``ASML``, ``TSM``), annual only. A symbol with a market suffix (``SAN.MC``) is not
  asked.
* **A declared client.** The SEC refuses automated requests that do not say who makes them:
  the User-Agent carries a name and a contact email
  (``INVESTINGLAB_SEC_USER_AGENT``); without one the provider is not registered.
* **Its quota.** At most ten requests a second, the SEC's fair-access limit.
* **No splits.** EDGAR does not publish an instrument's splits; another source gives them.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, Self

from investinglab.adapters.http import HttpClient
from investinglab.adapters.providers.sec import facts, submissions
from investinglab.adapters.providers.sec.tickers import TICKERS, parse_tickers
from investinglab.domain.instruments import AssetClass
from investinglab.ports.errors import (
    AuthenticationError,
    SymbolNotFoundError,
    UnsupportedRequestError,
)
from investinglab.ports.market_data import Dataset, ProviderCapabilities, RateLimit

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import TracebackType

    import httpx

    from investinglab.adapters.http import RetryPolicy
    from investinglab.domain.fundamentals import FinancialStatements, ShareSplits
    from investinglab.domain.issuer import IssuerProfile
    from investinglab.ports.errors import ProviderError
    from investinglab.ports.fundamentals import StatementsRequest
    from investinglab.ports.profile import ProfileRequest

__all__ = ["BASE_URL", "NAME", "RATE_LIMITS", "SYMBOLS", "SecEdgarProvider"]

NAME: Final = "sec"
BASE_URL: Final = "https://data.sec.gov"
RATE_LIMITS: Final = (RateLimit(10, 1.0),)
"""The SEC's fair-access limit: ten requests a second."""
SYMBOLS: Final = r"[A-Z]{1,5}(?:-[A-Z]{1,2})?"
"""A US ticker, with its share class after a hyphen (``BRK-B``): no market suffix."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _explain(response: httpx.Response, path: str) -> ProviderError | None:
    """The SEC answers 403 to a client that does not declare who it is."""
    if response.status_code == 403:  # noqa: PLR2004
        return AuthenticationError(
            NAME,
            f"HTTP 403 on {path}: the SEC refuses requests without a declared User-Agent "
            "(a name and a contact email in INVESTINGLAB_SEC_USER_AGENT)",
        )
    return None


class SecEdgarProvider:
    """An issuer's statements from SEC EDGAR, as first filed, and its profile.

    Args:
        user_agent: Who makes the requests: a name and a contact email, as the SEC asks.
        client: HTTP client to use; one with the SEC's base URL, quota and ``user_agent`` is
            created by default.
        timeout: Seconds before a request times out (default client only).
        retry: Retry policy for transient failures (default client only).
        clock: Current time (injectable for tests).
    """

    def __init__(
        self,
        user_agent: str,
        *,
        client: HttpClient | None = None,
        timeout: float = 30.0,
        retry: RetryPolicy | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._client = client or HttpClient(
            NAME,
            base_url=BASE_URL,
            timeout=timeout,
            retry=retry,
            rate_limits=RATE_LIMITS,
            headers={"User-Agent": user_agent},
            explain=_explain,
        )
        self._clock = clock
        self._issuers: dict[str, int] | None = None

    @property
    def name(self) -> str:
        """Provider slug."""
        return NAME

    @property
    def capabilities(self) -> ProviderCapabilities:
        """The statements and profile of equities with a US ticker whose issuer files with the SEC.

        No canary: its smallest answer is a whole issuer's facts (megabytes), too much to ask
        every quarter of an hour.
        """
        return ProviderCapabilities(
            datasets=frozenset({Dataset.FUNDAMENTALS, Dataset.PROFILE}),
            asset_classes=frozenset({AssetClass.EQUITY}),
            rate_limits=RATE_LIMITS,
            identifiers=SYMBOLS,
        )

    async def fetch_statements(self, request: StatementsRequest) -> FinancialStatements:
        """The issuer's statements, every period EDGAR keeps from ``request.start`` on.

        Raises:
            SymbolNotFoundError: The ticker is not on the SEC's list.
            UnsupportedRequestError: The issuer tagged no statements of that period (a fund,
                a foreign issuer's quarters).
            ProviderDataError: Figures that break the domain rules.
            ProviderError: Any other failure, translated by the HTTP client.
        """
        cik = await self._issuer(request.symbol)
        try:
            raw = await self._client.get_json(facts.facts_path(cik))
        except SymbolNotFoundError as error:
            raise UnsupportedRequestError(
                NAME, f"{request.symbol}: EDGAR has no structured statements of it"
            ) from error
        return facts.parse_facts(NAME, raw, request, self._clock())

    async def fetch_profile(self, request: ProfileRequest) -> IssuerProfile:
        """The issuer's profile, with its latest ``request.filings`` reports.

        Raises:
            SymbolNotFoundError: The ticker is not on the SEC's list.
            UnsupportedRequestError: EDGAR keeps no submissions of the issuer.
            ProviderDataError: A profile that breaks the domain rules.
            ProviderError: Any other failure, translated by the HTTP client.
        """
        cik = await self._issuer(request.symbol)
        try:
            raw = await self._client.get_json(submissions.submissions_path(cik))
        except SymbolNotFoundError as error:
            raise UnsupportedRequestError(
                NAME, f"{request.symbol}: EDGAR keeps no submissions of it"
            ) from error
        return submissions.parse_submissions(NAME, raw, request, self._clock())

    async def fetch_splits(self, symbol: str) -> ShareSplits:
        """Always refused: EDGAR does not publish splits, another source does.

        Raises:
            UnsupportedRequestError: Always.
        """
        raise UnsupportedRequestError(NAME, f"{symbol}: EDGAR does not publish share splits")

    async def _issuer(self, symbol: str) -> int:
        if self._issuers is None:
            self._issuers = parse_tickers(await self._client.get_text(TICKERS))
        cik = self._issuers.get(symbol.upper())
        if cik is None:
            raise SymbolNotFoundError(NAME, f"{symbol}: not on the SEC's list of tickers")
        return cik

    async def aclose(self) -> None:
        """Close the HTTP connection pool."""
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()
