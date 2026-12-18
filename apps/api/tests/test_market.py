"""Market endpoints over SYNTHETIC data: bars, flow, holding rates, comparisons and quality."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
import pytest

from investinglab.domain import OVERNIGHT_ACT_360
from investinglab.domain.fundamentals import (
    FinancialStatements,
    Publication,
    ShareSplits,
    StatementPeriod,
)
from investinglab.domain.money import EUR
from investinglab.domain.series import PriceAdjustment
from investinglab.domain.valuation import valuation
from investinglab_api.mappers import valuation_out
from support.factories import SYNTHETIC_SOURCE, make_series

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def test_bars_come_with_metadata_provenance_and_statistics(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/bars",
        params={"symbol": "AAA.MC", "start": "2023-03-01", "end": "2023-03-31"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["instrument"]["symbol"] == "AAA.MC"
    assert body["instrument"]["currency"] == "EUR"
    assert body["instrument"]["exchange"]["code"] == "XMAD"
    assert body["frequency"] == "1d"
    assert body["source"]["provider"] == "synthetic"
    assert body["bars"][0]["time"] == "2023-03-01"  # a session date, not an instant
    assert body["bars"][-1]["time"] == "2023-03-31"
    assert body["bars"][0]["open"] is None  # absent columns are null, never invented
    assert body["stats"]["n_observations"] == len(body["bars"])


def test_intraday_bars_are_instants_in_utc(client: TestClient) -> None:
    body = client.get(
        "/api/v1/market/bars", params={"symbol": "HOURLY.MC", "interval": "1h"}
    ).json()

    assert body["frequency"] == "1h"
    assert body["bars"][0]["time"] == "2024-03-04T08:00:00Z"


def test_an_unknown_symbol_is_a_data_not_found_problem(client: TestClient) -> None:
    response = client.get("/api/v1/market/bars", params={"symbol": "NOPE.MC"})

    assert response.status_code == 404
    problem = response.json()
    assert problem["type"].endswith("#data-not-found")
    assert problem["attempts"] == [
        {
            "provider": "synthetic",
            "error": "SymbolNotFoundError",
            "message": problem["attempts"][0]["message"],
        }
    ]
    assert problem["instance"] == f"urn:request:{response.headers['X-Request-ID']}"


@pytest.mark.parametrize(
    ("params", "location"),
    [
        ({"symbol": "bad symbol!"}, ["query", "symbol"]),
        ({"symbol": "AAA.MC", "interval": "2d"}, ["query", "interval"]),
        ({}, ["query", "symbol"]),
    ],
)
def test_malformed_queries_are_invalid_request_problems(
    client: TestClient, params: dict[str, str], location: list[str]
) -> None:
    response = client.get("/api/v1/market/bars", params=params)

    assert response.status_code == 422
    problem = response.json()
    assert problem["type"].endswith("#invalid-request")
    assert problem["errors"][0]["location"] == location


def test_inverted_dates_are_a_domain_problem(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/bars",
        params={"symbol": "AAA.MC", "start": "2024-01-01", "end": "2023-01-01"},
    )

    assert response.status_code == 422
    assert "after end" in response.json()["detail"]


def test_comparisons_rebase_to_100_and_report_failures(client: TestClient) -> None:
    response = client.post(
        "/api/v1/market/compare",
        json={"symbols": ["AAA.MC", "BBB.MC", "NOPE.MC"], "start": "2023-01-02"},
    )

    assert response.status_code == 200
    body = response.json()
    assert [s["instrument"]["symbol"] for s in body["series"]] == ["AAA.MC", "BBB.MC"]
    first = body["series"][0]
    assert first["performance"][0]["value"] == pytest.approx(100.0)
    assert first["drawdown"][0]["value"] == pytest.approx(0.0)
    assert first["metrics"]["risk_free_coverage"] > 0  # the synthetic €STR is used
    assert body["correlation"]["labels"] == ["AAA.MC", "BBB.MC"]
    assert body["correlation"]["values"][0][0] == pytest.approx(1.0)
    assert body["failed"][0]["symbol"] == "NOPE.MC"


def test_inverted_dates_in_a_body_are_an_invalid_request(client: TestClient) -> None:
    response = client.post(
        "/api/v1/market/compare",
        json={"symbols": ["AAA.MC"], "start": "2024-01-01", "end": "2023-01-01"},
    )

    assert response.status_code == 422
    assert "is after end" in response.json()["errors"][0]["message"]


def test_a_single_instrument_has_no_correlation(client: TestClient) -> None:
    body = client.post("/api/v1/market/compare", json={"symbols": ["AAA.MC"]}).json()

    assert body["correlation"] is None


def test_a_comparison_of_unknown_instruments_is_not_found(client: TestClient) -> None:
    response = client.post("/api/v1/market/compare", json={"symbols": ["NOPE.MC", "NADA.MC"]})

    assert response.status_code == 404
    assert len(response.json()["attempts"]) == 2


def test_requests_above_the_limits_are_refused(client: TestClient) -> None:
    symbols = [f"S{i}.MC" for i in range(26)]

    response = client.post("/api/v1/market/compare", json={"symbols": symbols})

    assert response.status_code == 422
    assert response.json()["detail"] == "At most 25 symbols per request, got 26"


def test_unknown_fields_are_refused(client: TestClient) -> None:
    response = client.post(
        "/api/v1/market/compare", json={"symbols": ["AAA.MC"], "unexpected": True}
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["location"] == ["body", "unexpected"]


def test_quality_is_checked_against_the_official_calendar(client: TestClient) -> None:
    body = client.get("/api/v1/market/quality", params={"symbol": "AAA.MC"}).json()

    assert body["symbol"] == "AAA.MC"
    assert body["observations"] == 600
    assert body["expected_sessions"] is not None
    assert isinstance(body["ok"], bool)
    for issue in body["issues"]:
        assert len(issue["examples"]) <= min(issue["count"], 10) or issue["count"] == 0


def test_risk_free_rates_are_known_only_after_publication(client: TestClient) -> None:
    body = client.get(
        "/api/v1/rates/risk-free",
        params={"currency": "EUR", "start": "2022-11-28", "end": "2023-01-06"},
    ).json()

    rates = {point["time"]: point["value"] for point in body["rates"]}
    assert body["currency"] == "EUR"
    assert rates["2022-11-28"] is None  # nothing published yet
    # 3 % quoted ACT/360, compounded daily for a year.
    assert rates["2023-01-02"] == pytest.approx(OVERNIGHT_ACT_360.effective_annual(0.03))


# ── Trade flow and holding rates (SYNTHETIC) ─────────────────────────


def test_flow_with_aggressor_side_brings_delta_and_cvd(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/flow",
        params={"symbol": "SYN/USDT", "start": "2023-01-02", "end": "2023-01-31"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["has_aggressor_side"] is True
    assert body["columns"] == ["volume", "quote_volume", "trades", "buy_volume"]
    first, last = body["bars"][0], body["bars"][-1]
    assert first["time"] == "2023-01-02"
    assert first["delta"] == pytest.approx(2 * first["buy_volume"] - first["volume"])
    assert first["sell_volume"] == pytest.approx(first["volume"] - first["buy_volume"])
    assert first["vwap"] == pytest.approx(50.0)
    assert last["cvd"] == pytest.approx(sum(bar["delta"] for bar in body["bars"]))
    summary = body["summary"]
    assert summary["delta"] == pytest.approx(last["cvd"])
    assert summary["volume"] == pytest.approx(sum(bar["volume"] for bar in body["bars"]))
    assert 0.0 < summary["buy_ratio"] < 1.0
    assert body["source"]["provider"] == "synthetic"


def test_flow_of_a_listed_share_is_its_volume_only(client: TestClient) -> None:
    body = client.get("/api/v1/market/flow", params={"symbol": "AAA.MC"}).json()

    assert body["has_aggressor_side"] is False
    assert body["columns"] == ["volume"]
    bar = body["bars"][0]
    assert bar["delta"] is bar["cvd"] is bar["buy_ratio"] is bar["vwap"] is None
    assert body["summary"]["delta"] is None
    assert body["summary"]["buy_ratio"] is None


def test_flow_nobody_serves_is_not_found(client: TestClient) -> None:
    response = client.get("/api/v1/market/flow", params={"symbol": "BBB.MC"})

    assert response.status_code == 404
    assert response.json()["type"].endswith("#data-not-found")


def test_funding_comes_with_its_interval_and_accumulation(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/holding-rates",
        params={"symbol": "SYN/USDT:USDT", "kind": "funding"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["venue"], body["kind"], body["payer"], body["exchanged"]) == (
        "synthetic-venue",
        "funding",
        "long",
        True,
    )
    assert body["interval_hours"] == pytest.approx(8.0)
    assert body["periods_per_year"] == pytest.approx(1095.0)
    rates = body["rates"]
    assert rates[0]["time"] == "2024-03-01T00:00:00Z"
    assert rates[0]["annualized"] == pytest.approx(rates[0]["rate"] * 1095.0)
    assert rates[-1]["accumulated_long"] == pytest.approx(-sum(r["rate"] for r in rates))
    summary = body["summary"]
    assert summary["payments"] == 30
    assert summary["accumulated_short"] == pytest.approx(-summary["accumulated_long"])
    assert 0.0 <= summary["positive_share"] <= 1.0


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"symbol": "SYN/USDT:USDT", "venue": "other"}, 404),
        ({"symbol": "SYN/USDT:USDT", "kind": "rebate"}, 422),
        ({"symbol": "SYN/USDT:USDT", "venue": "Not A Venue"}, 422),
        ({"symbol": "NOPE/USDT:USDT"}, 404),
    ],
    ids=["other-venue", "unknown-kind", "bad-venue", "unknown-swap"],
)
def test_rates_requests_are_checked(
    client: TestClient, params: dict[str, str], status: int
) -> None:
    assert client.get("/api/v1/market/holding-rates", params=params).status_code == status


def test_positioning_comes_by_field_aligned_on_its_instants(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/positioning", params={"symbol": "SYN/USDT:USDT", "start": "2024-03-01"}
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["venue"], body["frequency"], body["value_currency"]) == (
        "synthetic-oi",
        "1h",
        "USD",
    )
    assert body["times"][0] == "2024-03-01T00:00:00Z"
    assert len(body["times"]) == 48
    columns = {column["field"]: column for column in body["columns"]}
    assert list(columns) == ["open_interest", "open_interest_value", "long_short_accounts"]
    assert (columns["open_interest"]["kind"], columns["long_short_accounts"]["kind"]) == (
        "amount",
        "ratio",
    )
    contracts = columns["open_interest"]["values"]
    assert len(contracts) == 48
    assert columns["open_interest"]["first"] == contracts[0]
    assert columns["open_interest"]["latest"] == contracts[-1]
    assert columns["open_interest"]["minimum"] == min(contracts)
    ratio = columns["long_short_accounts"]["values"]
    assert ratio[5] is None  # a skipped snapshot stays missing, never filled in
    assert columns["long_short_accounts"]["maximum"] == max(v for v in ratio if v is not None)


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"symbol": "SYN/USDT:USDT", "venue": "other"}, 404),
        ({"symbol": "SYN/USDT:USDT", "interval": "1w"}, 422),
        ({"symbol": "SYN/USDT:USDT", "venue": "Not A Venue"}, 422),
        ({"symbol": "NOPE/USDT:USDT"}, 404),
    ],
    ids=["other-venue", "unread-interval", "bad-venue", "unknown-swap"],
)
def test_positioning_requests_are_checked(
    client: TestClient, params: dict[str, str], status: int
) -> None:
    assert client.get("/api/v1/market/positioning", params=params).status_code == status


@pytest.mark.parametrize(
    ("dataset", "venues"),
    [
        ("holding_rates", ["synthetic-venue"]),
        ("positioning", ["synthetic-oi"]),
        ("book_depth", ["synthetic-book"]),
        ("trades", ["synthetic-tape"]),
    ],
)
def test_the_venues_of_a_dataset_are_those_registered(
    client: TestClient, dataset: str, venues: list[str]
) -> None:
    response = client.get(
        "/api/v1/market/venues", params={"symbol": "SYN/USDT:USDT", "dataset": dataset}
    )

    assert response.status_code == 200
    assert response.json() == {"symbol": "SYN/USDT:USDT", "dataset": dataset, "venues": venues}


def test_only_funding_and_positioning_are_served_per_venue(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/venues", params={"symbol": "SYN/USDT:USDT", "dataset": "bars"}
    )

    assert response.status_code == 422


def test_book_depth_comes_by_band_aligned_on_its_instants(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/book-depth", params={"symbol": "SYN/USDT:USDT", "start": "2024-03-01"}
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["venue"], body["frequency"], body["notional_currency"]) == (
        "synthetic-book",
        "1h",
        "USD",
    )
    assert len(body["times"]) == 24
    assert body["times"][0] == "2024-03-01T00:00:00Z"
    narrow, wide = body["bands"]
    assert (narrow["band"], wide["band"]) == (1.0, 2.0)
    first = 0
    bid, ask = narrow["bid"][first], narrow["ask"][first]
    assert narrow["imbalance"][first] == pytest.approx((bid - ask) / (bid + ask))
    assert narrow["liquidity"][first] == pytest.approx((bid + ask) * 50.0)
    assert narrow["bid_notional"][first] == pytest.approx(bid * 50.0)
    assert wide["ask"][3] is None  # a skipped band stays missing, never filled in
    assert wide["imbalance"][3] is None
    assert wide["latest_bid"] == wide["bid"][-1]
    assert all(w >= n for w, n in zip(wide["bid"], narrow["bid"], strict=True))  # cumulative


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"symbol": "SYN/USDT:USDT", "venue": "other"}, 404),
        ({"symbol": "SYN/USDT:USDT", "interval": "1w"}, 422),
        ({"symbol": "NOPE/USDT:USDT"}, 404),
    ],
    ids=["other-venue", "unread-interval", "unknown-swap"],
)
def test_book_depth_requests_are_checked(
    client: TestClient, params: dict[str, str], status: int
) -> None:
    assert client.get("/api/v1/market/book-depth", params=params).status_code == status


TAPE = {"symbol": "SYN/USDT", "end": "2026-03-02T09:15:00Z", "minutes": "15"}
"""The window of the SYNTHETIC tape the test app serves (``conftest``)."""


def test_the_tape_comes_as_bars_session_vwap_large_and_latest_prints(client: TestClient) -> None:
    response = client.get("/api/v1/market/trades", params=TAPE)

    assert response.status_code == 200
    body = response.json()
    assert body["source"]["provider"] == "synthetic"
    assert (body["start"], body["end"]) == ("2026-03-02T09:00:00Z", "2026-03-02T09:15:00Z")
    assert (body["frequency"], body["has_aggressor_side"], body["trades"]) == ("1m", True, 600)
    bars = body["bars"]
    assert len(bars) == 15
    assert bars[0]["time"] == "2026-03-02T09:00:00Z"
    assert sum(bar["trades"] for bar in bars) == 600
    assert sum(bar["volume"] for bar in bars) == pytest.approx(body["volume"])
    # The window starts after the day opened: the VWAP is the one since the window started.
    vwap = body["vwap"]
    assert (vwap["anchor"], vwap["since"]) == ("1d", "2026-03-02T09:00:00Z")
    assert vwap["vwap"] == pytest.approx(bars[-1]["vwap"])
    assert vwap["vwap"] == pytest.approx(body["notional"] / body["volume"])
    assert all(bar["sigma"] >= 0 for bar in bars)
    assert all(bar["delta"] is not None for bar in bars)
    assert vwap["distance"] == pytest.approx((vwap["last_price"] - vwap["vwap"]) / vwap["sigma"])
    large = body["large"]
    assert (large["percentile"], large["consolidated"]) == (99.0, True)
    assert large["count"] == len(large["prints"]) > 0
    assert all(item["notional"] >= large["min_notional"] for item in large["prints"])
    assert large["buy_notional"] + large["sell_notional"] == pytest.approx(large["notional"])
    assert large["share"] == pytest.approx(large["notional"] / body["notional"])
    recent = body["recent"]
    assert len(recent) == 50
    assert recent[0]["time"] >= recent[-1]["time"]  # newest first
    assert sum(item["trades"] for item in recent) >= 50  # a sweep joins two trades


def test_a_large_print_can_be_a_value_and_the_vwap_restart_each_hour(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/trades",
        params=TAPE | {"min_notional": "500", "anchor": "tape", "interval": "5m", "recent": "0"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["large"]["min_notional"], body["large"]["percentile"]) == (500.0, None)
    assert [bar["time"][11:16] for bar in body["bars"]] == ["09:00", "09:05", "09:10"]
    assert body["vwap"]["anchor"] == "tape"
    assert body["recent"] == []


@pytest.mark.parametrize(
    ("params", "status"),
    [
        (TAPE | {"min_notional": "500", "percentile": "99"}, 422),
        (TAPE | {"minutes": "31"}, 422),
        (TAPE | {"interval": "1h"}, 422),
        (TAPE | {"anchor": "1w"}, 422),
        (TAPE | {"percentile": "100"}, 422),
        (TAPE | {"minutes": "5"}, 503),
        (TAPE | {"symbol": "NOPE/USDT"}, 404),
        (TAPE | {"venue": "other"}, 404),
    ],
    ids=[
        "two-thresholds",
        "too-long",
        "unread-interval",
        "coarse-anchor",
        "whole-percentile",
        "another-window",
        "unknown-pair",
        "other-venue",
    ],
)
def test_tape_requests_are_checked(client: TestClient, params: dict[str, str], status: int) -> None:
    assert client.get("/api/v1/market/trades", params=params).status_code == status


def test_the_market_snapshot_says_what_the_largest_and_the_rest_hold(client: TestClient) -> None:
    response = client.get("/api/v1/market/snapshot")

    assert response.status_code == 200
    body = response.json()
    assert (body["asset_class"], body["currency"]) == ("crypto", "USD")
    assert body["as_of"] == "2024-03-01T12:00:00Z"
    assert body["total_market_cap"] == pytest.approx(1.0e12)
    assert body["market_cap_change_24h"] == pytest.approx(0.02)
    assert [item["symbol"] for item in body["dominance"]] == ["SYNA", "SYNB"]
    assert body["others"] == pytest.approx(0.3)


def test_the_ranking_is_as_long_as_asked_with_unknown_figures_null(client: TestClient) -> None:
    response = client.get("/api/v1/market/caps", params={"top": 2})
    everything = client.get("/api/v1/market/caps").json()

    assert response.status_code == 200
    assert [asset["symbol"] for asset in response.json()["assets"]] == ["SYNA", "SYNB"]
    last = everything["assets"][-1]
    assert (last["rank"], last["price"], last["market_cap"]) == (3, None, None)


@pytest.mark.parametrize(
    ("path", "params", "status"),
    [
        ("/api/v1/market/snapshot", {"currency": "usd"}, 422),
        ("/api/v1/market/snapshot", {"currency": "ZZZ"}, 422),
        ("/api/v1/market/snapshot", {"asset_class": "equity"}, 404),
        ("/api/v1/market/caps", {"top": 0}, 422),
        ("/api/v1/market/caps", {"top": 251}, 422),
    ],
    ids=["lowercase", "unknown-currency", "no-source", "none", "too-many"],
)
def test_market_reference_requests_are_checked(
    client: TestClient, path: str, params: dict[str, str | int], status: int
) -> None:
    assert client.get(path, params=params).status_code == status


# ── Technical indicators (SYNTHETIC) ─────────────────────────────────


def test_technical_indicators_of_a_series_of_closes(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/technical",
        params={"symbol": "AAA.MC", "start": "2024-01-02", "end": "2024-06-28"},
    )

    assert response.status_code == 200
    body = response.json()
    names = {indicator["name"] for indicator in body["indicators"]}
    assert {"RSI", "MACD_LINE", "BB_UPPER", "SMA"} <= names
    unavailable = {item["name"]: item["missing"] for item in body["unavailable"]}
    assert unavailable["ADX"] == ["high", "low"]  # synthetic closes only
    assert names.isdisjoint(unavailable)
    rsi = next(i for i in body["indicators"] if i["name"] == "RSI")
    assert (rsi["kind"], rsi["parameters"], rsi["threshold"]) == (
        "oscillator",
        {"window": 14},
        [15.0, 85.0],
    )
    assert rsi["values"][0]["time"] == "2024-01-02"
    assert rsi["values"][0]["value"] is not None  # warmed up on the bars before the start
    assert rsi["latest"] == rsi["values"][-1]["value"]
    sma = next(i for i in body["indicators"] if i["name"] == "SMA")
    assert (sma["kind"], sma["threshold"]) == ("level", None)
    assert (rsi["family"], rsi["zone"]) == ("momentum", [30.0, 70.0])
    assert rsi["reading"] in {"high", "low", "neutral"}
    assert (sma["family"], sma["zone"], sma["reading"]) == ("trend", None, sma["reading"])
    assert sma["reading"] in {"above", "below"}


def test_relative_measures_are_ranked_against_their_own_history(client: TestClient) -> None:
    body = client.get(
        "/api/v1/market/technical", params=[("symbol", "BARS.MC"), ("name", "ATR_PCT")]
    ).json()

    (atr,) = body["indicators"]
    assert (atr["family"], atr["zone"]) == ("volatility", None)
    assert 0 <= atr["percentile"] <= 1
    expected = (
        "high" if atr["percentile"] > 0.8 else "low" if atr["percentile"] < 0.2 else "neutral"
    )
    assert atr["reading"] == expected


def test_a_selection_of_indicators(client: TestClient) -> None:
    body = client.get(
        "/api/v1/market/technical",
        params=[("symbol", "AAA.MC"), ("name", "RSI"), ("name", "EMA")],
    ).json()

    assert [i["name"] for i in body["indicators"]] == ["RSI", "EMA"]
    assert body["unavailable"] == []


def test_an_unknown_indicator_is_an_invalid_request(client: TestClient) -> None:
    response = client.get("/api/v1/market/technical", params={"symbol": "AAA.MC", "name": "NOPE"})

    assert response.status_code == 422
    assert "Unknown indicators" in response.json()["detail"]


# ── Price patterns (SYNTHETIC) ───────────────────────────────────────


def test_patterns_of_daily_bars(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/patterns",
        params={"symbol": "BARS.MC", "start": "2024-01-02", "end": "2024-12-31"},
    )

    assert response.status_code == 200
    body = response.json()
    patterns = {pattern["name"]: pattern for pattern in body["patterns"]}
    assert {"BULL_ENGULF", "FVG_BULL", "SWEEP_LOW", "OB_BULL", "FIB_DISCOUNT"} <= set(patterns)
    unavailable = {item["name"]: item["missing"] for item in body["unavailable"]}
    assert unavailable == {"ORB_UP": ["intraday"], "ORB_DOWN": ["intraday"]}  # daily bars
    engulf = patterns["BULL_ENGULF"]
    assert (engulf["family"], engulf["direction"], engulf["state"]) == ("candle", "bullish", False)
    assert patterns["FIB_DISCOUNT"]["state"] is True
    assert patterns["SWEEP_LOW"]["parameters"] == {"window": 20}
    times = [event["time"] for event in body["events"]]
    assert times == sorted(times)
    assert times[0] >= "2024-01-02"
    assert times[-1] <= "2024-12-31"
    for name, pattern in patterns.items():
        mine = [event["time"] for event in body["events"] if event["name"] == name]
        if pattern["state"]:
            assert mine == []  # zones are counted, not listed
        else:
            assert len(mine) == pattern["count"]
            assert pattern["last"] == (mine[-1] if mine else None)


def test_patterns_of_a_series_of_closes_say_what_is_missing(client: TestClient) -> None:
    body = client.get("/api/v1/market/patterns", params={"symbol": "AAA.MC"}).json()

    assert body["patterns"] == []
    assert body["events"] == []
    unavailable = {item["name"]: item["missing"] for item in body["unavailable"]}
    assert unavailable["DOJI"] == ["high", "low", "open"]
    assert unavailable["ORB_UP"] == ["high", "low", "intraday"]


def test_session_patterns_on_intraday_bars(client: TestClient) -> None:
    body = client.get(
        "/api/v1/market/patterns",
        params=[
            ("symbol", "SESSION.MC"),
            ("interval", "1h"),
            ("name", "ORB_UP"),
            ("name", "ORB_DOWN"),
        ],
    ).json()

    assert [pattern["name"] for pattern in body["patterns"]] == ["ORB_UP", "ORB_DOWN"]
    assert body["unavailable"] == []
    assert sum(pattern["count"] for pattern in body["patterns"]) > 0
    days = [event["time"][:10] for event in body["events"] if event["name"] == "ORB_UP"]
    assert len(days) == len(set(days))  # once per session at most


def test_an_unknown_pattern_is_an_invalid_request(client: TestClient) -> None:
    response = client.get("/api/v1/market/patterns", params={"symbol": "BARS.MC", "name": "NOPE"})

    assert response.status_code == 422
    assert "Unknown patterns" in response.json()["detail"]


# ── Price structure (SYNTHETIC) ──────────────────────────────────────


def test_structure_of_daily_bars(client: TestClient) -> None:
    response = client.get(
        "/api/v1/market/structure",
        params={"symbol": "BARS.MC", "start": "2024-01-02", "end": "2024-12-31"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["basis"] == "range"
    assert body["last_at"] <= "2024-12-31"
    assert 0 < len(body["levels"]) <= 8
    for level in body["levels"]:
        assert level["kind"] == (
            "resistance" if level["price"] >= body["last_close"] else "support"
        )
        assert len(level["touched_at"]) == level["touches"]
        assert all("2024-01-02" <= t <= "2024-12-31" for t in level["touched_at"])
    supports = [lv["price"] for lv in body["levels"] if lv["kind"] == "support"]
    assert body["nearest_support"] == (max(supports) if supports else None)
    swing = body["fibonacci"]
    assert [lv["ratio"] for lv in swing["levels"]] == [0.236, 0.382, 0.5, 0.618, 0.786]
    assert swing["low"] <= min(lv["price"] for lv in swing["levels"])
    for divergence in body["divergences"]:
        assert divergence["first_at"] < divergence["second_at"] < divergence["confirmed_at"]
    assert body["parameters"]["k"] == 3


def test_structure_of_a_series_of_closes(client: TestClient) -> None:
    body = client.get("/api/v1/market/structure", params={"symbol": "AAA.MC"}).json()

    assert body["basis"] == "close"
    assert body["fibonacci"] is not None


# ── Confluence across timeframes (SYNTHETIC) ─────────────────────────


def test_confluence_reads_daily_and_weekly_and_says_why_not_monthly(client: TestClient) -> None:
    response = client.get("/api/v1/market/confluence", params={"symbol": "BARS.MC"})

    assert response.status_code == 200
    body = response.json()
    daily, weekly, monthly = body["frames"]
    assert [f["frequency"] for f in body["frames"]] == ["1d", "1w", "1mo"]
    assert [f["weight"] for f in body["frames"]] == [1.0, 2.0, 3.0]
    assert (daily["derived"], weekly["derived"], monthly["derived"]) == (False, True, True)
    assert (monthly["issue"], monthly["score"], monthly["rules"]) == ("too_few_bars", None, [])
    assert 0 < monthly["bars"] < body["min_bars"] == 50  # 600 synthetic sessions: 28 months
    for frame in (daily, weekly):
        assert frame["issue"] is None
        assert len(frame["rules"]) + len(frame["skipped"]) == 11
        counts = frame["bullish"] + frame["bearish"] + frame["neutral"]
        assert counts == len(frame["rules"])
        assert frame["score"] == pytest.approx((frame["bullish"] - frame["bearish"]) / counts)
        assert {rule["style"] for rule in frame["rules"]} == {"trend", "reversal"}
        assert frame["trend"]["direction"] in {"up", "down", "sideways"}
    assert body["frames_read"] == 2
    assert body["alignment"] == pytest.approx((daily["score"] + 2 * weekly["score"]) / 3)
    assert body["verdict"] in {"aligned_bullish", "aligned_bearish", "mixed", "neutral"}
    assert 0 <= body["agreement"] <= 1


def test_confluence_of_closes_skips_the_rules_that_need_highs_and_lows(client: TestClient) -> None:
    body = client.get("/api/v1/market/confluence", params={"symbol": "AAA.MC"}).json()

    skipped = {item["name"]: item["missing"] for item in body["frames"][0]["skipped"]}
    assert skipped == {name: ["high", "low"] for name in ("ADX", "CCI", "WILLR")}
    assert len(body["frames"][0]["rules"]) == 8


def test_one_readable_frame_is_not_a_consensus(client: TestClient) -> None:
    body = client.get(
        "/api/v1/market/confluence",
        params=[("symbol", "SESSION.MC"), ("frame", "1h"), ("frame", "1d"), ("end", "2024-03-29")],
    ).json()

    hourly, daily = body["frames"]
    assert (hourly["frequency"], hourly["issue"], hourly["derived"]) == ("1h", None, False)
    assert (daily["issue"], daily["bars"], daily["last_at"]) == ("no_data", 0, None)
    assert (body["verdict"], body["frames_read"], body["agreement"]) == ("insufficient", 1, None)
    assert body["alignment"] == hourly["score"]


def test_the_card_of_a_share_has_its_pillars_and_says_which_it_has_not(client: TestClient) -> None:
    response = client.get("/api/v1/market/card", params={"symbol": "BARS.MC"})

    assert response.status_code == 200
    body = response.json()
    assert [pillar["pillar"] for pillar in body["pillars"]] == [
        "technical",
        "risk",
        "fundamentals",
        "quality",
    ]
    assert body["not_applicable"] == ["derivatives"]
    assert body["instrument"]["symbol"] == "BARS.MC"
    assert body["last_close"] > 0
    technical, risk, fundamentals, quality = body["pillars"]
    confluence = client.get("/api/v1/market/confluence", params={"symbol": "BARS.MC"}).json()
    assert (technical["directional"], technical["issue"]) == (True, None)
    assert technical["score"] == pytest.approx(confluence["alignment"])
    facts = {fact["key"]: fact for fact in technical["facts"]}
    assert facts["verdict"] == {"key": "verdict", "value": confluence["verdict"], "unit": "code"}
    assert facts["frames_read"]["value"] == confluence["frames_read"]
    assert (risk["directional"], risk["score"]) == (False, None)
    figures = {fact["key"]: fact["value"] for fact in risk["facts"]}
    assert figures["volatility"] > 0
    assert figures["max_drawdown"] <= figures["drawdown"] <= 0
    assert {fact["unit"] for fact in risk["facts"]} == {"ratio", "date"}
    assert {fact["key"] for fact in quality["facts"]} >= {"state", "observations", "until"}
    accounts = {fact["key"]: fact["value"] for fact in fundamentals["facts"]}
    assert (fundamentals["directional"], fundamentals["score"]) == (False, None)
    assert (accounts["period_end"], accounts["published"]) == ("2024-12-31", "2025-04-30")
    assert accounts["publication"] == "deadline"
    assert accounts["revenue_growth"] == pytest.approx(0.2)


def test_the_card_on_a_day_reads_the_accounts_public_that_day(client: TestClient) -> None:
    body = client.get("/api/v1/market/card", params={"symbol": "BARS.MC", "end": "2025-04-18"})

    fundamentals = next(p for p in body.json()["pillars"] if p["pillar"] == "fundamentals")
    accounts = {fact["key"]: fact["value"] for fact in fundamentals["facts"]}
    # 2024 is only public at its deadline, 2025-04-30: on 2025-04-18 the card reads 2023
    assert (accounts["period_end"], accounts["published"]) == ("2023-12-31", "2024-02-23")
    assert accounts["publication"] == "filed"
    assert accounts["revenue_growth"] == pytest.approx(100 / 90 - 1)
    assert accounts["roe"] == pytest.approx(10.5 / 57.5)  # on the average equity
    assert accounts["payout"] == pytest.approx(0.4)


def test_an_issuers_statements_period_by_period(client: TestClient) -> None:
    response = client.get("/api/v1/market/fundamentals", params={"symbol": "BARS.MC"})

    assert response.status_code == 200
    body = response.json()
    assert (body["symbol"], body["currency"], body["period"]) == ("BARS.MC", "EUR", "annual")
    assert (body["known_on"], body["source"]["provider"]) == (None, "synthetic")
    assert body["split_adjusted"]  # the source gives its splits: none
    assert "gross_profit" not in body["items"]
    assert {"revenue", "net_income", "dividends_paid"} <= set(body["items"])
    periods = {period["end"]: period for period in body["periods"]}
    assert list(periods) == ["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31"]
    first, last = periods["2021-12-31"], periods["2024-12-31"]
    assert (last["published"], last["publication"]) == ("2025-04-30", "deadline")
    assert last["figures"]["revenue"] == 120.0
    assert first["ratios"]["roe"] is None  # no year before to average with
    assert first["ratios"]["revenue_growth"] is None
    ratios = periods["2023-12-31"]["ratios"]
    assert ratios["gross_margin"] is None  # not reported
    assert ratios["net_margin"] == pytest.approx(0.105)
    assert ratios["roe"] == pytest.approx(
        ratios["net_margin"] * ratios["asset_turnover"] * ratios["equity_multiplier"]
    )
    assert ratios["net_debt_to_ebitda"] == pytest.approx(2.0)
    assert ratios["interest_coverage"] == pytest.approx(8.0)
    assert ratios["effective_tax_rate"] == pytest.approx(0.25)
    assert ratios["earnings_per_share"] == pytest.approx(1.05)
    assert ratios["eps_growth"] == pytest.approx(1.05 / 0.9 - 1)


def test_the_statements_known_on_a_day_are_only_those_already_public(
    client: TestClient,
) -> None:
    before = client.get(
        "/api/v1/market/fundamentals", params={"symbol": "BARS.MC", "known_on": "2024-03-01"}
    )
    none_yet = client.get(
        "/api/v1/market/fundamentals", params={"symbol": "BARS.MC", "known_on": "2022-01-01"}
    )

    assert before.status_code == 200
    assert before.json()["known_on"] == "2024-03-01"
    assert [period["end"] for period in before.json()["periods"]] == [
        "2021-12-31",
        "2022-12-31",
        "2023-12-31",
    ]
    assert none_yet.status_code == 404
    assert "2022-01-01" in none_yet.json()["detail"]


def test_statements_that_do_not_exist_or_cannot_be_asked_are_problems(client: TestClient) -> None:
    unknown = client.get("/api/v1/market/fundamentals", params={"symbol": "NOPE.MC"})
    coin = client.get("/api/v1/market/fundamentals", params={"symbol": "SYN/USDT"})
    weekly = client.get(
        "/api/v1/market/fundamentals", params={"symbol": "BARS.MC", "period": "weekly"}
    )

    assert (unknown.status_code, coin.status_code, weekly.status_code) == (404, 404, 422)
    assert unknown.json()["type"].endswith("data-not-found")


def test_an_issuers_profile_says_who_it_is_and_what_it_filed(client: TestClient) -> None:
    response = client.get("/api/v1/market/profile", params={"symbol": "BARS.MC"})

    assert response.status_code == 200
    body = response.json()
    assert (body["name"], body["source"]["provider"]) == ("SYNTHETIC BARS SA", "synthetic")
    assert body["identifiers"] == {"cik": "0000000001"}
    assert body["sector"] == {"scheme": "SIC division", "code": "D", "name": "Manufacturing"}
    assert body["industry"]["code"] == "3571"
    assert body["fiscal_year_end"] == "12-31"
    assert body["incorporation"] == {"country": "Spain", "region": None, "city": None}
    assert body["domicile"]["city"] == "Madrid"
    assert body["listings"] == [{"symbol": "BARS.MC", "exchange": "BME"}]
    assert body["former_names"] == [
        {"name": "SYNTHETIC OLD SA", "since": "2010-01-04", "until": "2019-06-28"}
    ]
    current, annual = body["filings"]
    assert (current["form"], current["items"], current["description"]) == (
        "8-K",
        ["2.02", "9.01"],
        "",
    )
    assert (annual["form"], annual["period"], annual["filed"]) == (
        "10-K",
        "2024-12-31",
        "2025-02-24",
    )
    assert annual["accepted"].startswith("2025-02-24T21:05:00")


def test_a_profile_lists_between_none_and_a_hundred_filings(client: TestClient) -> None:
    negative = client.get("/api/v1/market/profile", params={"symbol": "BARS.MC", "filings": -1})
    too_many = client.get("/api/v1/market/profile", params={"symbol": "BARS.MC", "filings": 101})

    assert (negative.status_code, too_many.status_code) == (422, 422)


def test_a_profile_nobody_has_is_not_found(client: TestClient) -> None:
    unknown = client.get("/api/v1/market/profile", params={"symbol": "NOPE.MC"})
    coin = client.get("/api/v1/market/profile", params={"symbol": "SYN/USDT"})

    assert (unknown.status_code, coin.status_code) == (404, 404)
    assert unknown.json()["type"].endswith("data-not-found")


def test_the_card_of_a_missing_symbol_is_a_problem(client: TestClient) -> None:
    response = client.get("/api/v1/market/card", params={"symbol": "NOPE.MC"})

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


def test_confluence_refuses_frames_it_cannot_read(client: TestClient) -> None:
    yearly = client.get(
        "/api/v1/market/confluence", params=[("symbol", "BARS.MC"), ("frame", "1y")]
    )
    bogus = client.get(
        "/api/v1/market/confluence", params=[("symbol", "BARS.MC"), ("frame", "soon")]
    )
    unknown = client.get("/api/v1/market/confluence", params={"symbol": "NOPE.MC"})

    assert yearly.status_code == 422
    assert "cannot be read" in yearly.json()["detail"]
    assert bogus.status_code == 422
    assert unknown.status_code == 404


def test_an_issuers_valuation_reads_on_each_session_only_what_was_public(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/market/valuation", params={"symbol": "BARS.MC"})

    assert response.status_code == 200
    body = response.json()
    assert (body["symbol"], body["currency"], body["period"]) == ("BARS.MC", "EUR", "annual")
    assert (body["years"], body["splits"], body["source"]["provider"]) == (5.0, [], "synthetic")
    history = {point["day"]: point for point in body["history"]}
    assert history["2023-02-24"]["period_end"] == "2021-12-31"  # FY2022 filed that day
    assert history["2023-02-27"]["period_end"] == "2022-12-31"  # read from the next session
    latest = body["latest"]
    assert latest == body["history"][-1]
    # FY2024 is public at its deadline, 2025-04-30: after the last session.
    assert (latest["day"], latest["period_end"]) == ("2025-04-18", "2023-12-31")
    assert (latest["published"], latest["publication"]) == ("2024-02-23", "filed")
    multiples = latest["multiples"]
    assert multiples["market_cap"] == pytest.approx(10 * latest["close"])
    assert multiples["price_to_earnings"] == pytest.approx(10 * latest["close"] / 10.5)
    assert multiples["earnings_yield"] == pytest.approx(1 / multiples["price_to_earnings"])
    assert multiples["shareholder_yield"] is None  # no buybacks reported
    percentiles = body["percentiles"]
    assert set(percentiles) == set(multiples)
    assert 0 < percentiles["price_to_earnings"] <= 1
    assert percentiles["shareholder_yield"] is None


def test_a_valuations_window_counts_back_from_its_last_session(client: TestClient) -> None:
    year = client.get("/api/v1/market/valuation", params={"symbol": "BARS.MC", "years": 1})
    before = client.get(
        "/api/v1/market/valuation", params={"symbol": "BARS.MC", "end": "2024-01-15"}
    )

    assert year.status_code == before.status_code == 200
    days = [point["day"] for point in year.json()["history"]]
    assert (days[0], days[-1]) == ("2024-04-18", "2025-04-18")
    latest = before.json()["latest"]
    assert latest["day"] <= "2024-01-15"
    assert latest["period_end"] == "2022-12-31"


def test_accounts_in_another_currency_are_converted_with_each_sessions_fixing(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/market/valuation", params={"symbol": "CCC.MC"})
    receipts = client.get(
        "/api/v1/market/valuation", params={"symbol": "CCC.MC", "shares_per_unit": 2}
    )

    assert response.status_code == receipts.status_code == 200
    body = response.json()
    assert (body["currency"], body["reporting_currency"]) == ("EUR", "USD")
    assert body["conversion"]["pair"] == "USDEUR"
    assert body["shares_per_unit"] == 1.0
    latest = body["latest"]
    rate = latest["fx_rate"]
    assert 0 < rate < 2  # euros per dollar
    multiples = latest["multiples"]
    assert multiples["market_cap"] == pytest.approx(10 * latest["close"])
    # FY2023 earned 10.5 dollars: in euros, at that session's fixing.
    assert multiples["price_to_earnings"] == pytest.approx(10 * latest["close"] / (10.5 * rate))
    assert all(point["fx_rate"] is not None for point in body["history"])
    halved = receipts.json()["latest"]["multiples"]
    assert halved["market_cap"] == pytest.approx(multiples["market_cap"] / 2)


def test_one_currency_needs_no_conversion(client: TestClient) -> None:
    body = client.get("/api/v1/market/valuation", params={"symbol": "BARS.MC"}).json()

    assert (body["reporting_currency"], body["conversion"]) == ("EUR", None)
    assert body["latest"]["fx_rate"] is None


def test_a_valuation_that_cannot_be_measured_is_a_problem(client: TestClient) -> None:
    unknown = client.get("/api/v1/market/valuation", params={"symbol": "NOPE.MC"})
    coin = client.get("/api/v1/market/valuation", params={"symbol": "SYN/USDT"})
    empty = client.get("/api/v1/market/valuation", params={"symbol": "BARS.MC", "years": 0})
    long = client.get("/api/v1/market/valuation", params={"symbol": "BARS.MC", "years": 21})
    receipt = client.get(
        "/api/v1/market/valuation", params={"symbol": "BARS.MC", "shares_per_unit": 0}
    )

    assert (unknown.status_code, coin.status_code) == (404, 404)
    assert (empty.status_code, long.status_code, receipt.status_code) == (422, 422, 422)
    assert unknown.json()["type"].endswith("data-not-found")


def test_a_session_before_any_period_was_public_has_no_multiple() -> None:
    """Sessions before the first publication are gaps, not errors (seen on AAPL's history)."""
    years = pd.DatetimeIndex(["2022-12-31", "2023-12-31"])
    figures = pd.DataFrame(
        {"net_income": [10.0, 11.0], "shares_outstanding": [10.0, 10.0]}, index=years
    )
    statements = FinancialStatements(
        "SYN.MC", EUR, StatementPeriod.ANNUAL, SYNTHETIC_SOURCE, figures
    )
    days = pd.bdate_range("2023-04-27", periods=4)  # FY2022 is public on 2023-05-01
    prices = make_series([10.0, 10.0, 10.0, 10.0], symbol="SYN.MC", index=days)
    prices = prices.with_bars(prices.bars, adjustment=PriceAdjustment.SPLITS)

    out = valuation_out(valuation(statements, prices, ShareSplits("SYN.MC", SYNTHETIC_SOURCE)), 5.0)

    first, last = out.history[0], out.latest
    assert (first.period_end, first.published, first.publication) == (None, None, None)
    assert first.multiples.price_to_earnings is None
    assert (last.day.isoformat(), last.publication) == ("2023-05-02", Publication.DEADLINE)
    assert last.multiples.price_to_earnings == pytest.approx(10.0)
