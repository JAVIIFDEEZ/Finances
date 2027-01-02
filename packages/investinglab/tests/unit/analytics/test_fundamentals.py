from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from investinglab.analytics.fundamentals import (
    average_balance,
    consecutive_quarters,
    dupont,
    growth,
    known_at,
    safe_ratio,
    trailing_sum,
    year_apart,
)

QUARTER_ENDS = pd.DatetimeIndex(
    ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31", "2025-06-30"]
)
YEAR_ENDS = pd.DatetimeIndex(["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31"])


def test_a_ratio_with_a_denominator_that_is_not_positive_is_undefined() -> None:
    ratio = safe_ratio(pd.Series([1.0, 1.0, 1.0, np.nan]), pd.Series([2.0, 0.0, -2.0, 1.0]))

    assert ratio.iloc[0] == 0.5
    assert ratio.iloc[1:].isna().all()


def test_quarters_follow_each_other_by_three_months() -> None:
    ends = QUARTER_ENDS.delete(2)  # September is missing

    assert consecutive_quarters(QUARTER_ENDS).tolist() == [False, True, True, True, True, True]
    assert consecutive_quarters(ends).tolist() == [False, True, False, True, True]


def test_the_trailing_twelve_months_are_four_consecutive_quarters() -> None:
    quarters = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 6.0], index=QUARTER_ENDS)

    ttm = trailing_sum(quarters)

    assert ttm.iloc[:3].isna().all()
    assert ttm.iloc[3:].tolist() == [10.0, 14.0, 18.0]


def test_a_missing_quarter_is_a_gap_not_a_zero() -> None:
    unreported = pd.Series([1.0, 2.0, np.nan, 4.0, 5.0, 6.0], index=QUARTER_ENDS)
    skipped = pd.Series([1.0, 2.0, 4.0, 5.0, 6.0], index=QUARTER_ENDS.delete(2))

    assert trailing_sum(unreported).iloc[3:5].isna().all()
    assert trailing_sum(skipped).isna().all()  # never four quarters in a row


def test_a_year_apart_needs_every_period_in_between() -> None:
    assert year_apart(QUARTER_ENDS, 4).tolist() == [False, False, False, False, True, True]
    assert year_apart(YEAR_ENDS, 1).tolist() == [False, True, True, True]
    assert not year_apart(YEAR_ENDS.delete(1), 1)[1]  # 2021 to 2023 is two years
    assert year_apart(YEAR_ENDS[:1], 1).tolist() == [False]


def test_the_average_balance_is_the_opening_and_closing_mean() -> None:
    equity = pd.Series([100.0, 120.0, 90.0, 110.0], index=YEAR_ENDS)

    average = average_balance(equity, lag=1)

    assert math.isnan(average.iloc[0])
    assert average.iloc[1:].tolist() == [110.0, 105.0, 100.0]


def test_growth_is_against_the_same_period_a_year_before() -> None:
    revenue = pd.Series([100.0, 110.0, 99.0, 0.0], index=YEAR_ENDS)
    quarters = pd.Series([10.0, 11.0, 12.0, 13.0, 12.0, 11.0], index=QUARTER_ENDS)

    assert growth(revenue, lag=1).iloc[1:3].round(6).tolist() == [0.1, -0.1]
    assert growth(quarters, lag=4).iloc[4:].round(6).tolist() == [0.2, 0.0]
    assert growth(quarters, lag=4).iloc[:4].isna().all()
    losses = pd.Series([-5.0, 3.0], index=YEAR_ENDS[:2])
    assert growth(losses, lag=1).isna().all()  # from a loss, a rate of growth means nothing


def test_dupont_splits_the_return_on_equity() -> None:
    parts = dupont(
        net_income=pd.Series([10.0]),
        revenue=pd.Series([100.0]),
        assets=pd.Series([200.0]),
        equity=pd.Series([50.0]),
    )

    assert parts.iloc[0].to_dict() == pytest.approx(
        {"margin": 0.1, "turnover": 0.5, "leverage": 4.0, "roe": 0.2}
    )


@given(
    income=st.floats(-1e6, 1e6, allow_nan=False),
    revenue=st.floats(1.0, 1e7),
    assets=st.floats(1.0, 1e8),
    equity=st.floats(1.0, 1e8),
)
def test_margin_turnover_and_leverage_multiply_to_the_return_on_equity(
    income: float, revenue: float, assets: float, equity: float
) -> None:
    parts = dupont(
        pd.Series([income]), pd.Series([revenue]), pd.Series([assets]), pd.Series([equity])
    ).iloc[0]

    product = parts["margin"] * parts["turnover"] * parts["leverage"]
    assert product == pytest.approx(parts["roe"], rel=1e-9, abs=1e-12)


def test_a_figure_is_known_only_from_the_day_it_was_published() -> None:
    values = pd.Series([1.0, 2.0, np.nan], index=YEAR_ENDS[:3])
    known = pd.Series(
        pd.to_datetime(["2022-04-30", "2023-04-30", "2024-04-30"]), index=values.index
    )
    moments = pd.DatetimeIndex(["2022-04-29", "2022-04-30", "2023-12-31", "2024-05-02"])

    read = known_at(values, known, moments)

    assert math.isnan(read.iloc[0])  # not public yet
    assert read.iloc[1:3].tolist() == [1.0, 2.0]
    assert math.isnan(read.iloc[3])  # the newest year was not reported: no older one instead
