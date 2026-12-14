"""Accounting analytics: trailing sums, returns on capital, DuPont and point-in-time reads.

Pure functions over pandas objects indexed by the end of each fiscal period. A value the
issuer did not report is ``NaN`` and stays ``NaN``: nothing is filled, interpolated or carried
across a gap. Every ratio whose denominator is not positive is undefined (``NaN``), never a
sign-flipped number: a negative equity has no meaningful return on equity, a loss has no
price-to-earnings ratio.
"""

from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

__all__ = [
    "QUARTERS_PER_YEAR",
    "average_balance",
    "consecutive_quarters",
    "dupont",
    "growth",
    "known_at",
    "safe_ratio",
    "trailing_sum",
    "year_apart",
]

QUARTERS_PER_YEAR: Final = 4
"""Quarters in a trailing twelve months."""

_QUARTER_DAYS: Final = (80, 100)
"""Days between two consecutive quarter ends (89 to 92 in the calendar, with slack)."""

_YEAR_DAYS: Final = (350, 380)
"""Days between two consecutive fiscal year ends (364 to 366, with slack)."""


def safe_ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    """``numerator / denominator`` where the denominator is positive, ``NaN`` elsewhere."""
    numerator, denominator = numerator.align(denominator)
    positive = denominator > 0
    return (numerator / denominator.where(positive)).astype("float64")


def consecutive_quarters(ends: pd.DatetimeIndex) -> np.ndarray:
    """Whether each period end follows the previous one by one quarter (the first never)."""
    days = np.diff(ends.to_numpy()).astype("timedelta64[D]").astype(np.int64)
    low, high = _QUARTER_DAYS
    follows = (days >= low) & (days <= high)
    return np.concatenate([[False], follows])


def trailing_sum(quarters: pd.Series) -> pd.Series:
    """The sum of the last four reported quarters at each quarter end (TTM).

    Defined only where the four quarters are consecutive and all reported: a missing
    quarter is a gap, never a zero, so the trailing twelve months across it are ``NaN``.
    """
    ends = pd.DatetimeIndex(quarters.index)
    step = pd.Series(consecutive_quarters(ends), index=quarters.index)
    chained = step.astype(int).rolling(QUARTERS_PER_YEAR - 1).sum() == QUARTERS_PER_YEAR - 1
    total = quarters.rolling(QUARTERS_PER_YEAR, min_periods=QUARTERS_PER_YEAR).sum()
    return total.where(chained).astype("float64")


def year_apart(ends: pd.DatetimeIndex, lag: int) -> np.ndarray:
    """Whether each period end is one year after the end ``lag`` periods before it.

    ``lag=1`` on fiscal years and ``lag=4`` on quarters; ``False`` where the history is
    shorter or a period is missing in between (its base would be from another year).
    """
    stamps = ends.to_numpy()
    found = np.zeros(len(stamps), dtype=bool)
    if len(stamps) > lag:
        days = (stamps[lag:] - stamps[:-lag]).astype("timedelta64[D]").astype(np.int64)
        low, high = _YEAR_DAYS
        found[lag:] = (days >= low) & (days <= high)
    return found


def average_balance(balance: pd.Series, *, lag: int) -> pd.Series:
    """Mean of a balance at the period end and one year before (``lag`` periods back).

    Returns on capital divide a flow over a year by the capital employed during it; the
    average of the opening and closing balance is the convention. Without the balance of a
    year before (the first year, or a missing period) it is ``NaN``.
    """
    mean = (balance + balance.shift(lag)) / 2
    return mean.where(year_apart(pd.DatetimeIndex(balance.index), lag)).astype("float64")


def growth(values: pd.Series, *, lag: int) -> pd.Series:
    """Change against the same period a year before, defined when that base is positive.

    ``lag=1`` on fiscal years and ``lag=4`` on quarters: a quarter against the one before
    mixes seasons and is not offered. A missing period in between leaves it ``NaN``.
    """
    base = values.shift(lag)
    change = safe_ratio(values - base, base)
    return change.where(year_apart(pd.DatetimeIndex(values.index), lag)).astype("float64")


def dupont(
    net_income: pd.Series, revenue: pd.Series, assets: pd.Series, equity: pd.Series
) -> pd.DataFrame:
    """Return on equity split into margin, turnover and leverage (DuPont, three steps).

    ``net_income`` and ``revenue`` are flows over each period; ``assets`` and ``equity`` are
    the average balances of the same periods. ``margin * turnover * leverage`` equals the
    return on equity wherever all three are defined.

    Returns:
        Columns ``margin``, ``turnover``, ``leverage`` and ``roe``, by period end.
    """
    margin = safe_ratio(net_income, revenue)
    turnover = safe_ratio(revenue, assets)
    leverage = safe_ratio(assets, equity)
    return pd.DataFrame(
        {
            "margin": margin,
            "turnover": turnover,
            "leverage": leverage,
            "roe": safe_ratio(net_income, equity),
        }
    )


def known_at(values: pd.Series, known_from: pd.Series, moments: pd.DatetimeIndex) -> pd.Series:
    """The last value already public at each of ``moments`` (point in time).

    Args:
        values: A figure by period end.
        known_from: The day each period's figure became public, by the same period ends.
        moments: When it is read (tz-naive dates, increasing).

    Returns:
        By moment, the value of the latest period public on or before it; ``NaN`` before the
        first one was published or where that period's value was not reported. A newer
        period never fills an older one, and an unreported period hides the one before it.
    """
    table = pd.DataFrame({"value": values, "known": known_from}).dropna(subset=["known"])
    table = table.sort_values("known", kind="stable")
    left = pd.DataFrame({"moment": moments})
    joined = pd.merge_asof(left, table, left_on="moment", right_on="known", direction="backward")
    return pd.Series(joined["value"].to_numpy(dtype=np.float64), index=moments)
