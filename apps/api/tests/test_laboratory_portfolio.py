"""Saved strategies of several markets held together, over HTTP (ADR-0089).

The searches are SYNTHETIC records written straight into the in-memory registry; their
strategies are measured on the SYNTHETIC bars of the conftest, as the Laboratory would have.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from investinglab.analytics.search import STRATEGIES, SearchDirection, StrategySpec
from investinglab.domain import backtest_strategy, market_costs
from investinglab.domain.laboratory import KeptStrategy, SearchRecord, Standing
from investinglab.domain.time import Frequency
from support.factories import business_days

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

    from investinglab.ports import StoredSearch
    from support.fakes import FakeBarsProvider
    from support.repositories import InMemorySearchRegistry

URL = "/api/v1/laboratory/portfolio"
EMA = STRATEGIES["ema_trend"].spec
DAYS = business_days(600, start="2023-01-02")  # the bars of the conftest's daily series
HOLDOUT, END = DAYS[400], DAYS[499]


def _kept(bars: FakeBarsProvider, symbol: str, spec: StrategySpec) -> KeptStrategy:
    """What a search of ``symbol`` to ``END`` would have kept of ``spec``."""
    searched = bars.series[symbol].between(None, END)
    holdout = backtest_strategy(
        searched, spec, costs=market_costs(searched, None), trade_from=HOLDOUT
    )
    sharpe = holdout.sharpe() if holdout.trades else None
    return KeptStrategy(
        strategy=spec,
        standing=Standing.VALIDATED if sharpe is not None and sharpe > 0 else Standing.CANDIDATE,
        fitness=0.33,
        score=64,
        holdout_sharpe=sharpe,
        holdout_return=holdout.total_return,
        holdout_trades=len(holdout.trades),
    )


def _validated(bars: FakeBarsProvider, symbol: str) -> KeptStrategy:
    """The first catalogued strategy a search of ``symbol`` would have validated."""
    for entry in STRATEGIES.values():
        kept = _kept(bars, symbol, entry.spec)
        if kept.standing is Standing.VALIDATED:
            return kept
    raise AssertionError(f"No catalogued strategy validates on {symbol}")  # pragma: no cover


def _search(symbol: str, *kept: KeptStrategy) -> SearchRecord:
    return SearchRecord(
        symbol=symbol,
        frequency=Frequency.DAY_1,
        start=DAYS[0],
        end=END,
        holdout_start=HOLDOUT,
        preset="fast",
        seed=42,
        direction=SearchDirection.LONG,
        tried=150,
        prior_tried=0,
        refused=2,
        gated=3,
        finalists=tuple(k.definition_hash for k in kept),
        strategies=kept,
    )


def _record(
    client: TestClient, searches: InMemorySearchRegistry, search: SearchRecord
) -> StoredSearch:
    assert client.portal is not None
    owner: str = client.app.state.settings.local_owner  # type: ignore[attr-defined]
    return client.portal.call(searches.record, owner, search)


def test_the_strategies_picked_are_held_together(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    first = _record(client, searches, _search("BARS.MC", _kept(bars, "BARS.MC", EMA)))
    second = _record(client, searches, _search("AAA.MC", _kept(bars, "AAA.MC", EMA)))

    response = client.get(
        URL,
        params={
            "strategy": [f"{first.id}:{EMA.definition_hash}", f"{second.id}:{EMA.definition_hash}"]
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["champions"] is False
    assert [m["strategy"]["search_id"] for m in body["members"]] == [str(first.id), str(second.id)]
    assert [m["currency"] for m in body["members"]] == ["EUR", "EUR"]
    assert all(m["reproduced"] for m in body["members"])
    assert (body["sessions"], body["forward_sessions"]) == (600, 100)
    assert body["formed"] == END.date().isoformat()
    assert body["threshold"] == 0.7
    assert body["confidence"] == 0.95
    assert [row[i] for i, row in enumerate(body["correlation"])] == [1.0, 1.0]
    assert len(body["forward_correlation"]) == 2
    assert body["equal"]["weights"] == [0.5, 0.5]
    assert body["equal"]["effective_bets"] == pytest.approx(2.0)
    assert body["hrp"] is not None
    assert sum(body["hrp"]["weights"]) == pytest.approx(1.0)
    assert body["held"] == "hrp"
    assert body["evidence"] in {"confirmed", "undecided", "contradicted", "unmeasured"}
    for member in body["members"]:
        assert member["search_end"] == END.date().isoformat()
        assert len(member["values"]) == 600
        assert member["values"][0] == {"time": DAYS[0].date().isoformat(), "value": 1.0}
        assert member["in_sample"]["significance"]["bars"] == 499
        assert member["forward"]["significance"]["bars"] == 100
    curve = body["hrp"]["curve"]
    assert len(curve) == 600
    assert curve[499]["value"] - 1 == pytest.approx(body["hrp"]["in_sample"]["total_return"])
    assert curve[-1]["value"] / curve[499]["value"] - 1 == pytest.approx(
        body["hrp"]["forward"]["total_return"]
    )


def test_without_picks_each_markets_champion_is_held(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    champion = _validated(bars, "BARS.MC")
    _record(client, searches, _search("BARS.MC", champion))
    _record(client, searches, _search("AAA.MC", _validated(bars, "AAA.MC")))
    _record(client, searches, _search("BBB.MC"))  # validated nothing: no champion

    body = client.get(URL).json()

    assert body["champions"] is True
    assert sorted(m["strategy"]["symbol"] for m in body["members"]) == ["AAA.MC", "BARS.MC"]
    assert champion.definition_hash in {m["strategy"]["definition_hash"] for m in body["members"]}


def test_without_two_champions_there_is_no_portfolio(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    _record(client, searches, _search("BARS.MC", _validated(bars, "BARS.MC")))

    response = client.get(URL)

    assert response.status_code == 422
    assert "Fewer than 2 markets" in response.json()["detail"]


def test_one_strategy_is_not_a_portfolio(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    stored = _record(client, searches, _search("BARS.MC", _kept(bars, "BARS.MC", EMA)))

    response = client.get(URL, params={"strategy": f"{stored.id}:{EMA.definition_hash}"})

    assert response.status_code == 422
    assert "2 to 8" in response.json()["detail"]


def test_a_strategy_no_search_kept_cannot_be_held(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    stored = _record(client, searches, _search("BARS.MC", _kept(bars, "BARS.MC", EMA)))
    other = STRATEGIES["rsi_reversal"].spec.definition_hash

    response = client.get(
        URL,
        params={"strategy": [f"{stored.id}:{EMA.definition_hash}", f"{uuid4()}:{other}"]},
    )

    assert response.status_code == 404
    assert response.json()["type"].endswith("#not-found")


@pytest.mark.parametrize(
    "picks",
    [
        ["not-a-pick"],
        [f"{uuid4()}:NOT-A-HASH"],
        [f"{uuid4()}:{EMA.definition_hash}"] * 9,
    ],
    ids=["shape", "hash", "too-many"],
)
def test_a_malformed_portfolio_request_is_refused(client: TestClient, picks: list[str]) -> None:
    assert client.get(URL, params={"strategy": picks}).status_code == 422
