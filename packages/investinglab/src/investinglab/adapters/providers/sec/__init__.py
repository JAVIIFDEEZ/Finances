"""SEC EDGAR: an issuer's statements as first filed, with the day they were filed (ADR-0085)."""

from investinglab.adapters.providers.sec.provider import (
    BASE_URL,
    NAME,
    RATE_LIMITS,
    SYMBOLS,
    SecEdgarProvider,
)

__all__ = ["BASE_URL", "NAME", "RATE_LIMITS", "SYMBOLS", "SecEdgarProvider"]
