"""Point-in-time valuation multiples on SYNTHETIC statements and prices (ADR-0083)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from investinglab.domain.errors import DomainError, InvalidSeriesError
from investinglab.domain.fundamentals import (
    FinancialStatements,
    ShareSplits,
    StatementPeriod,
    fundamental_ratios,
)
from investinglab.domain.fx import FxRates
from investinglab.domain.money import EUR, GBP, USD, CurrencyPair
from investinglab.domain.series import PriceAdjustment, PriceSeries
from investinglab.domain.valuation import MULTIPLES, valuation
from support.factories import SYNTHETIC_SOURCE, make_series

YEARS = pd.DatetimeIndex(["2022-12-31", "2023-12-31", "2024-12-31"])
# Without a filing date, each year is public at its deadline: 2023-05-01, 2024-04-29 and
# 2025-04-30 (120 days after it ends).


def _statements(symbol: str = "SYN.MC", **overrides: list[float]) -> FinancialStatements:
    figures = {
        "revenue": [100.0, 110.0, 120.0],
        "ebit": [20.0, 22.0, 24.0],
        "depreciation": [5.0, 5.0, 6.0],
        "net_income": [10.0, 11.0, 12.0],
        "shares_outstanding": [10.0, 10.0, 10.0],
        "total_equity": [50.0, 55.0, 60.0],
        "total_debt": [40.0, 40.0, 40.0],
        "cash": [10.0, 10.0, 10.0],
        "free_cash_flow": [6.0, 7.0, 8.0],
        "dividends_paid": [-3.0, -3.0, -4.0],
        "buybacks": [-1.0, -1.0, -2.0],
    }
    figures.update(overrides)
    return FinancialStatements(
        symbol, EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, pd.DataFrame(figures, index=YEARS)
    )


def _prices(
    values: list[float] | np.ndarray,
    start: str,
    *,
    adjustment: PriceAdjustment = PriceAdjustment.SPLITS,
    **kwargs: object,
) -> PriceSeries:
    days = pd.bdate_range(start=start, periods=len(values))
    series = make_series(values, symbol="SYN.MC", index=days, **kwargs)  # type: ignore[arg-type]
    return series.with_bars(series.bars, adjustment=adjustment)


def _splits(**ratios: float) -> ShareSplits:
    days = pd.DatetimeIndex(list(ratios))
    return ShareSplits("SYN.MC", SYNTHETIC_SOURCE, pd.Series(list(ratios.values()), index=days))


NO_SPLITS = ShareSplits("SYN.MC", SYNTHETIC_SOURCE)


def test_a_bar_reads_only_what_was_published_before_its_session() -> None:
    prices = _prices([10.0] * 3, "2025-04-29")  # 29 and 30 April, 1 May

    found = valuation(_statements(), prices, NO_SPLITS)

    ends = list(found.period_end)
    assert ends[0] == pd.Timestamp("2023-12-31")
    assert ends[1] == pd.Timestamp("2023-12-31")  # FY2024 is public that day, after the close
    assert ends[2] == pd.Timestamp("2024-12-31")
    assert list(found.publication) == ["deadline"] * 3
    assert found.published.iloc[2] == pd.Timestamp("2025-04-30")


def test_the_multiples_of_a_bar() -> None:
    found = valuation(_statements(), _prices([10.0] * 3, "2025-05-05"), NO_SPLITS)

    last = found.latest()
    assert list(last.index) == list(MULTIPLES)
    assert last["market_cap"] == pytest.approx(100.0)
    assert last["enterprise_value"] == pytest.approx(130.0)
    assert last["price_to_earnings"] == pytest.approx(100 / 12)
    assert last["earnings_yield"] == pytest.approx(0.12)
    assert last["price_to_book"] == pytest.approx(100 / 60)
    assert last["price_to_sales"] == pytest.approx(100 / 120)
    assert last["ev_to_ebitda"] == pytest.approx(130 / 30)
    assert last["ev_to_sales"] == pytest.approx(130 / 120)
    assert last["free_cash_flow_yield"] == pytest.approx(0.08)
    assert last["dividend_yield"] == pytest.approx(0.04)
    assert last["shareholder_yield"] == pytest.approx(0.06)


def test_before_any_period_was_public_there_is_no_multiple() -> None:
    found = valuation(_statements(), _prices([10.0] * 3, "2023-04-03"), NO_SPLITS)

    assert found.multiples.isna().all().all()
    assert found.period_end.isna().all()
    assert found.publication.isna().all()


def test_a_split_changes_nothing_whether_the_prices_are_adjusted_or_not() -> None:
    splits = _splits(**{"2025-01-15": 2.0})
    days = 15  # 2025-01-06 to 2025-01-24, across the split
    adjusted = _prices([10.0] * days, "2025-01-06")
    raw_closes = [20.0 if day < pd.Timestamp("2025-01-15") else 10.0 for day in adjusted.bars.index]
    raw = _prices(raw_closes, "2025-01-06", adjustment=PriceAdjustment.RAW)

    on_adjusted = valuation(_statements(), adjusted, splits).multiples["market_cap"]
    on_raw = valuation(_statements(), raw, splits).multiples["market_cap"]

    assert np.allclose(on_adjusted, 200.0)  # 10 shares reported, 20 in today's unit
    assert np.allclose(on_raw, 200.0)  # 20 old shares at 20, then 20 new at 10


def test_a_loss_or_a_negative_book_has_no_multiple_never_a_negative_one() -> None:
    statements = _statements(net_income=[10.0, 11.0, -5.0], total_equity=[50.0, 55.0, -1.0])

    last = valuation(statements, _prices([10.0] * 3, "2025-05-05"), NO_SPLITS).latest()

    assert math.isnan(last["price_to_earnings"])
    assert last["earnings_yield"] == pytest.approx(-0.05)  # a yield keeps its sign
    assert math.isnan(last["price_to_book"])


def test_a_missing_figure_is_never_taken_as_zero() -> None:
    statements = _statements(total_debt=[40.0, 40.0, math.nan], buybacks=[-1.0] * 3)

    last = valuation(statements, _prices([10.0] * 3, "2025-05-05"), NO_SPLITS).latest()

    assert math.isnan(last["enterprise_value"])
    assert math.isnan(last["ev_to_ebitda"])
    assert last["market_cap"] == pytest.approx(100.0)


def test_a_period_published_late_does_not_replace_a_later_one() -> None:
    filed = pd.Series(
        pd.to_datetime(["2025-06-02", "2024-02-01", "2025-02-03"]), index=YEARS
    )  # FY2022 published after FY2024
    statements = FinancialStatements(
        "SYN.MC",
        EUR,
        StatementPeriod.ANNUAL,
        SYNTHETIC_SOURCE,
        _statements().values,
        filed,
    )

    found = valuation(statements, _prices([10.0] * 3, "2025-06-03"), NO_SPLITS)

    assert (found.period_end == pd.Timestamp("2024-12-31")).all()


def test_where_the_last_multiple_stands_in_its_history() -> None:
    closes = np.linspace(5.0, 15.0, 300)
    found = valuation(_statements(), _prices(closes, "2025-05-05"), NO_SPLITS)

    assert found.percentile("price_to_earnings") == pytest.approx(1.0)  # the dearest
    assert found.percentile("market_cap", years=0.01) == pytest.approx(1.0)
    with pytest.raises(DomainError, match="unknown multiple"):
        found.percentile("pe")
    with pytest.raises(DomainError, match="not positive"):
        found.percentile("market_cap", years=0)


def test_an_undefined_last_multiple_has_no_percentile() -> None:
    found = valuation(_statements(), _prices([10.0] * 3, "2023-04-03"), NO_SPLITS)

    assert math.isnan(found.percentile("price_to_earnings"))


def test_it_refuses_what_it_cannot_compare() -> None:
    prices = _prices([10.0] * 3, "2025-05-05")
    with pytest.raises(DomainError, match="need fixings of EURUSD"):
        valuation(_statements(), _prices([10.0] * 3, "2025-05-05", currency=USD), NO_SPLITS)
    with pytest.raises(DomainError, match="not positive"):
        valuation(_statements(), prices, NO_SPLITS, shares_per_unit=0.0)
    with pytest.raises(DomainError, match="adjusted for dividends"):
        valuation(
            _statements(),
            prices.with_bars(prices.bars, adjustment=PriceAdjustment.SPLITS_AND_DIVIDENDS),
            NO_SPLITS,
        )
    with pytest.raises(DomainError, match=r"must be of SYN\.MC"):
        valuation(_statements("OTHER.MC"), prices, NO_SPLITS)


def test_splits_count_the_shares_between_two_days() -> None:
    splits = _splits(**{"2020-06-01": 2.0, "2024-01-02": 4.0})
    after = pd.DatetimeIndex(["2019-12-31", "2020-06-01", "2023-12-31", "2024-06-30", "NaT"])

    every = splits.factor(after, None)
    upto = splits.factor(after[:3], pd.DatetimeIndex(["2024-01-01"] * 3))

    assert list(every[:4]) == [8.0, 4.0, 4.0, 1.0]
    assert math.isnan(every[4])
    assert list(upto) == [2.0, 1.0, 1.0]
    assert list(NO_SPLITS.factor(after[:2], None)) == [1.0, 1.0]
    assert len(splits) == 2


@pytest.mark.parametrize(
    ("ratios", "problem"),
    [
        (pd.Series([2.0, 3.0], index=pd.DatetimeIndex(["2024-01-02", "2023-01-02"])), "increasing"),
        (pd.Series([0.0], index=pd.DatetimeIndex(["2024-01-02"])), "finite positive"),
        (pd.Series([2.0], index=pd.DatetimeIndex(["2024-01-02"], tz="UTC")), "time zone"),
    ],
)
def test_splits_are_validated(ratios: pd.Series, problem: str) -> None:
    with pytest.raises(InvalidSeriesError, match=problem):
        ShareSplits("SYN.MC", SYNTHETIC_SOURCE, ratios)


def test_earnings_per_share_compare_across_a_split() -> None:
    statements = _statements(shares_outstanding=[10.0, 10.0, 20.0])  # 2:1 in 2024
    splits = _splits(**{"2024-06-03": 2.0})

    reported = fundamental_ratios(statements)["earnings_per_share"]
    adjusted = statements.ratios(splits)["earnings_per_share"]

    assert reported.iloc[-1] == pytest.approx(0.6)
    assert reported.iloc[-2] == pytest.approx(1.1)  # a fall that is only the split
    assert list(adjusted) == pytest.approx([0.5, 0.55, 0.6])
    assert statements.ratios(splits)["eps_growth"].iloc[-1] == pytest.approx(0.6 / 0.55 - 1)


FX_DAYS = pd.bdate_range("2025-05-05", periods=3)  # 5, 6 and 7 May


EURUSD = CurrencyPair(EUR, USD)


def _fx(values: list[float], pair: CurrencyPair = EURUSD) -> FxRates:
    return FxRates(pair, SYNTHETIC_SOURCE, pd.Series(values, index=FX_DAYS))


def test_figures_reported_in_another_currency_take_the_fixing_of_each_session() -> None:
    prices = _prices([10.0] * 3, "2025-05-05", currency=USD)

    found = valuation(_statements(), prices, NO_SPLITS, fx=_fx([1.25, 1.20, 1.10]))
    inverse = valuation(_statements(), prices, NO_SPLITS, fx=_fx([1.25, 1.20, 1.10]).inverse())

    first = found.multiples.iloc[0]
    assert (found.currency, found.reporting_currency) == (USD, EUR)
    assert found.fx_pair == CurrencyPair(EUR, USD)
    assert list(found.fx_rate) == pytest.approx([1.25, 1.20, 1.10])  # type: ignore[arg-type]
    assert first["market_cap"] == pytest.approx(100.0)  # the price is already in dollars
    assert first["enterprise_value"] == pytest.approx(100 + 30 * 1.25)
    assert first["price_to_earnings"] == pytest.approx(100 / (12 * 1.25))
    assert found.multiples.iloc[2]["price_to_earnings"] == pytest.approx(100 / (12 * 1.10))
    pd.testing.assert_frame_equal(inverse.multiples, found.multiples)


def test_a_session_without_a_fixing_is_dropped_never_filled() -> None:
    prices = _prices([10.0] * 3, "2025-05-05", currency=USD)
    gappy = FxRates(
        CurrencyPair(EUR, USD),
        SYNTHETIC_SOURCE,
        pd.Series([1.25, 1.10], index=pd.DatetimeIndex(["2025-05-05", "2025-05-07"])),
    )

    found = valuation(_statements(), prices, NO_SPLITS, fx=gappy, max_staleness=pd.Timedelta(0))

    assert list(found.multiples.index) == [pd.Timestamp("2025-05-05"), pd.Timestamp("2025-05-07")]
    assert list(found.close.index) == list(found.multiples.index)
    with pytest.raises(DomainError, match="no fixing"):
        valuation(
            _statements(),
            _prices([10.0] * 3, "2025-06-02", currency=USD),
            NO_SPLITS,
            fx=gappy,
            max_staleness=pd.Timedelta(days=1),
        )


def test_fixings_of_another_pair_or_of_the_same_currency_are_refused_or_ignored() -> None:
    prices = _prices([10.0] * 3, "2025-05-05", currency=USD)
    with pytest.raises(DomainError, match="got fixings of GBPUSD"):
        valuation(_statements(), prices, NO_SPLITS, fx=_fx([1.3] * 3, CurrencyPair(GBP, USD)))

    same = valuation(_statements(), _prices([10.0] * 3, "2025-05-05"), NO_SPLITS, fx=_fx([2.0] * 3))

    assert (same.fx_pair, same.fx_rate) == (None, None)
    assert same.latest()["market_cap"] == pytest.approx(100.0)


def test_a_depositary_receipt_counts_the_shares_it_stands_for() -> None:
    prices = _prices([10.0] * 3, "2025-05-05")

    found = valuation(_statements(), prices, NO_SPLITS, shares_per_unit=5.0)

    # Ten shares are two receipts of five: the market cap is two receipts at their price.
    assert found.latest()["market_cap"] == pytest.approx(20.0)
    assert found.latest()["price_to_earnings"] == pytest.approx(20 / 12)
    assert found.shares_per_unit == 5.0
