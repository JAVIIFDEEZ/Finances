"""A saved strategy's dossier, over HTTP (ADR-0088).

The searches are SYNTHETIC records written straight into the in-memory registry; their
strategies are measured on the SYNTHETIC bars of ``BARS.MC``, as the Laboratory would have.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from investinglab.analytics.search import STRATEGIES, SearchDirection, StrategySpec
from investinglab.domain import backtest_strategy, market_costs
from investinglab.domain.incubation import IncubationPlan
from investinglab.domain.laboratory import KeptStrategy, SearchRecord, Standing
from investinglab.domain.time import Frequency
from support.factories import business_days

if TYPE_CHECKING:
    import pandas as pd
    from fastapi.testclient import TestClient

    from investinglab.domain import PriceSeries
    from investinglab.ports import StoredSearch
    from support.fakes import FakeBarsProvider
    from support.repositories import InMemoryIncubationStore, InMemorySearchRegistry

URL = "/api/v1/laboratory/strategies"
EMA = STRATEGIES["ema_trend"].spec
RSI = STRATEGIES["rsi_reversal"].spec
DAYS = business_days(600, start="2023-01-02")  # the bars of ``BARS.MC`` (conftest)
HOLDOUT, END = DAYS[400], DAYS[499]


def _kept(bars: FakeBarsProvider, spec: StrategySpec) -> KeptStrategy:
    """What a search of ``BARS.MC`` to ``END`` would have kept of ``spec``."""
    series: PriceSeries = bars.series["BARS.MC"]
    assert series.bars.index.equals(DAYS)
    searched = series.between(None, END)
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


def _search(*kept: KeptStrategy, end: pd.Timestamp = END) -> SearchRecord:
    return SearchRecord(
        symbol="BARS.MC",
        frequency=Frequency.DAY_1,
        start=DAYS[0],
        end=end,
        holdout_start=HOLDOUT,
        preset="fast",
        seed=42,
        direction=SearchDirection.LONG,
        tried=150,
        prior_tried=30,
        refused=2,
        gated=3,
        finalists=tuple(k.definition_hash for k in kept),
        strategies=kept,
    )


def _owner(client: TestClient) -> str:
    return client.app.state.settings.local_owner  # type: ignore[attr-defined,no-any-return]


def _record(
    client: TestClient, searches: InMemorySearchRegistry, search: SearchRecord
) -> StoredSearch:
    assert client.portal is not None
    return client.portal.call(searches.record, _owner(client), search)


def test_the_dossier_measures_the_strategy_again_and_since_its_search(
    client: TestClient,
    searches: InMemorySearchRegistry,
    incubations: InMemoryIncubationStore,
    bars: FakeBarsProvider,
) -> None:
    kept = _kept(bars, EMA)
    stored = _record(client, searches, _search(kept, _kept(bars, RSI)))
    assert client.portal is not None
    owner = _owner(client)
    following, _ = client.portal.call(
        incubations.fix, owner, IncubationPlan(symbol="bars.mc ", strategy=EMA)
    )
    client.portal.call(incubations.fix, owner, IncubationPlan(symbol="AAA.MC", strategy=EMA))
    client.portal.call(incubations.fix, owner, IncubationPlan(symbol="BARS.MC", strategy=RSI))

    response = client.get(f"{URL}/{stored.id}/{EMA.definition_hash}/dossier")

    assert response.status_code == 200
    body = response.json()
    assert body["strategy"]["definition_hash"] == EMA.definition_hash
    assert body["strategy"]["rank"] == 0
    assert (body["search"]["id"], body["search"]["tried"]) == (str(stored.id), 150)
    assert (body["currency"], body["profile"], body["initial_capital"]) == ("EUR", "XMAD", 1e4)
    assert body["reproduced"] is True
    assert body["evidence"] in {"confirmed", "undecided", "contradicted", "unmeasured"}
    assert body["confidence"] == 0.95
    search, holdout, since = body["periods"]
    assert [p["stretch"] for p in body["periods"]] == ["search", "holdout", "since"]
    assert (search["start"], search["bars"]) == (DAYS[0].date().isoformat(), 400)
    assert (holdout["start"], holdout["end"], holdout["bars"]) == (
        HOLDOUT.date().isoformat(),
        END.date().isoformat(),
        100,
    )
    assert (holdout["trades"], holdout["sharpe"]) == (kept.holdout_trades, kept.holdout_sharpe)
    assert holdout["total_return"] == pytest.approx(kept.holdout_return)
    assert (since["start"], since["bars"]) == (DAYS[500].date().isoformat(), 100)
    for period in body["periods"]:
        assert period["max_drawdown"] is None or period["max_drawdown"] <= 0
        assert period["psr"] is None or 0 <= period["psr"] <= 1
    assert len(body["equity"]) == len(DAYS)
    assert [i["id"] for i in body["incubations"]] == [str(following.id)]


def test_a_holdout_measured_otherwise_is_not_reproduced(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    kept = _kept(bars, EMA)
    flattered = replace(kept, holdout_return=kept.holdout_return + 0.05)
    stored = _record(client, searches, _search(flattered))

    body = client.get(f"{URL}/{stored.id}/{EMA.definition_hash}/dossier").json()

    assert body["reproduced"] is False
    assert body["strategy"]["holdout_return"] == pytest.approx(flattered.holdout_return)


def test_a_search_to_the_last_bar_has_nothing_since(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    stored = _record(client, searches, _search(_kept(bars, EMA), end=DAYS[-1]))

    body = client.get(f"{URL}/{stored.id}/{EMA.definition_hash}/dossier").json()

    assert [p["stretch"] for p in body["periods"]] == ["search", "holdout"]
    assert body["evidence"] == "unmeasured"
    assert body["reproduced"] is False  # its holdout now runs to the last bar


@pytest.mark.parametrize(
    "path",
    [
        f"{uuid4()}/{EMA.definition_hash}",  # no such search
        "{search}/" + RSI.definition_hash,  # not among its own
    ],
    ids=["search", "strategy"],
)
def test_a_strategy_no_search_kept_has_no_dossier(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider, path: str
) -> None:
    stored = _record(client, searches, _search(_kept(bars, EMA)))

    response = client.get(f"{URL}/{path.format(search=stored.id)}/dossier")

    assert response.status_code == 404
    assert response.json()["type"].endswith("#not-found")


def test_bars_that_no_longer_cover_the_search_are_refused(
    client: TestClient, searches: InMemorySearchRegistry, bars: FakeBarsProvider
) -> None:
    later = DAYS[-1] + (DAYS[-1] - DAYS[-2]) * 5
    stored = _record(client, searches, _search(_kept(bars, EMA), end=later))

    response = client.get(f"{URL}/{stored.id}/{EMA.definition_hash}/dossier")

    assert response.status_code == 422
    assert "do not cover" in response.json()["detail"]


def test_a_malformed_dossier_request_is_refused(client: TestClient) -> None:
    assert client.get(f"{URL}/not-a-uuid/{EMA.definition_hash}/dossier").status_code == 422
    assert client.get(f"{URL}/{uuid4()}/NOT-A-HASH/dossier").status_code == 422
