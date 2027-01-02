"""Bar labels in the database: in UTC, without a time zone (ADR-0007).

An intraday bar is labelled by its open time in UTC and a longer one by its session; a column
without a time zone holds both, and the frequency says how to read it back.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from investinglab.domain.time import Frequency

__all__ = ["bar_label", "stored_bar"]


def stored_bar(bar: pd.Timestamp) -> datetime:
    """A bar label in UTC, without its time zone."""
    stamp = bar.tz_convert(UTC).tz_localize(None) if bar.tzinfo is not None else bar
    found: datetime = stamp.to_pydatetime()
    return found


def bar_label(stored: datetime, frequency: Frequency) -> pd.Timestamp:
    """A stored bar as the domain labels it: with its time zone if intraday (ADR-0007)."""
    stamp = pd.Timestamp(stored)
    return stamp.tz_localize(UTC) if frequency.is_intraday else stamp
