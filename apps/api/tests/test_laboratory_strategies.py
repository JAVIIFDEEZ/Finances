"""The strategies the Laboratory's searches kept, over HTTP (ADR-0087).

The worker records them with their search (``test_backtests.py`` runs one); here they are
written straight into the in-memory registry, as SYNTHETIC records.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from investinglab.analytics.search import STRATEGIES, SearchDirection, StrategySpec
from investinglab.domain.laboratory import KeptStrategy, SearchRecord, Standing
from investinglab.domain.time import Frequency
from investinglab_api.app import create_app
from investinglab_api.settings import ApiSettings
from support.repositories import InMemorySearchRegistry

if TYPE_CHECKING:
    from investinglab.config import Settings
    from investinglab.ports import StoredSearch
    from investinglab.toolkit import AsyncToolkit

URL = "/api/v1/laboratory/strategies"
EMA = STRATEGIES["ema_trend"].spec
RSI = STRATEGIES["rsi_reversal"].spec


def _kept(spec: StrategySpec, *, sharpe: float | None = 1.25, trades: int = 9) -> KeptStrategy:
    earned = sharpe is not None and sharpe > 0
    return KeptStrategy(
        strategy=spec,
        standing=Standing.VALIDATED if earned else Standing.CANDIDATE,
        fitness=0.4125,
        score=71,
        holdout_sharpe=sharpe,
        holdout_return=0.0831 if earned else 0.0,
        holdout_trades=trades,
    )


def _search(*kept: KeptStrategy, **changes: object) -> SearchRecord:
    fields: dict[str, object] = {
        "symbol": "BTC/USDT",
        "frequency": Frequency.DAY_1,
        "start": pd.Timestamp("2020-01-01"),
        "end": pd.Timestamp("2024-12-31"),
        "holdout_start": pd.Timestamp("2024-01-01"),
        "preset": "fast",
        "seed": 42,
        "direction": SearchDirection.LONG,
        "tried": 180,
        "prior_tried": 0,
        "refused": 3,
        "gated": 4,
        "finalists": tuple(k.definition_hash for k in kept),
        "strategies": kept,
        **changes,
    }
    return SearchRecord(**fields)  # type: ignore[arg-type]


def _record(
    client: TestClient, searches: InMemorySearchRegistry, search: SearchRecord
) -> StoredSearch:
    owner: str = client.app.state.settings.local_owner  # type: ignore[attr-defined]
    assert client.portal is not None
    return client.portal.call(searches.record, owner, search)


def test_the_strategies_are_listed_with_what_they_were_judged_on(
    client: TestClient, searches: InMemorySearchRegistry
) -> None:
    first = _record(client, searches, _search(_kept(EMA), _kept(RSI, sharpe=None, trades=0)))
    _record(client, searches, _search(seed=7))  # it kept nothing
    hourly = _record(
        client,
        searches,
        _search(
            _kept(RSI),
            frequency=Frequency.HOUR_4,
            start=pd.Timestamp("2024-01-01", tz="UTC"),
            holdout_start=pd.Timestamp("2024-05-01 08:00", tz="UTC"),
            end=pd.Timestamp("2024-06-30 20:00", tz="UTC"),
        ),
    )

    listed = client.get(URL)

    assert listed.status_code == 200
    found = listed.json()["strategies"]
    assert [(s["search_id"], s["rank"]) for s in found] == [
        (str(hourly.id), 0),
        (str(first.id), 0),
        (str(first.id), 1),
    ]
    best = found[1]
    assert (best["symbol"], best["frequency"], best["definition_hash"]) == (
        "BTC/USDT",
        "1d",
        EMA.definition_hash,
    )
    assert (best["holdout_start"], best["end"]) == ("2024-01-01", "2024-12-31")
    assert StrategySpec.from_dict(best["strategy"]) == EMA
    assert (best["standing"], best["fitness"], best["score"]) == ("validated", 0.4125, 71)
    assert (best["holdout_sharpe"], best["holdout_return"], best["holdout_trades"]) == (
        1.25,
        0.0831,
        9,
    )
    idle = found[2]
    assert (idle["standing"], idle["holdout_sharpe"], idle["holdout_trades"]) == (
        "candidate",
        None,
        0,
    )
    assert found[0]["holdout_start"].startswith("2024-05-01T08:00:00")


def test_the_strategies_of_one_market(client: TestClient, searches: InMemorySearchRegistry) -> None:
    _record(client, searches, _search(_kept(EMA)))
    _record(client, searches, _search(_kept(RSI), symbol="ETH/USDT"))
    _record(client, searches, _search(_kept(EMA), _kept(RSI), frequency=Frequency.HOUR_4))

    def listed(**params: str | int) -> list[tuple[str, str, int]]:
        found = client.get(URL, params=params).json()["strategies"]
        return [(s["symbol"], s["frequency"], s["rank"]) for s in found]

    assert listed(symbol=" btc/usdt", frequency="1d") == [("BTC/USDT", "1d", 0)]
    assert listed(symbol="ETH/USDT") == [("ETH/USDT", "1d", 0)]
    assert listed(limit=2) == [("BTC/USDT", "4h", 0), ("BTC/USDT", "4h", 1)]


def test_one_strategy_is_read_by_its_search_and_its_hash(
    client: TestClient, searches: InMemorySearchRegistry
) -> None:
    stored = _record(client, searches, _search(_kept(EMA), _kept(RSI, sharpe=-0.3, trades=4)))

    read = client.get(f"{URL}/{stored.id}/{RSI.definition_hash}")

    assert read.status_code == 200
    body = read.json()
    assert (body["rank"], body["standing"], body["holdout_sharpe"]) == (1, "candidate", -0.3)
    assert StrategySpec.from_dict(body["strategy"]) == RSI
    assert read.json() == client.get(URL).json()["strategies"][1]


@pytest.mark.parametrize(
    "path",
    [
        f"{uuid4()}/{EMA.definition_hash}",  # no such search
        "{search}/" + STRATEGIES["sma_crossover"].spec.definition_hash,  # not among its own
    ],
    ids=["search", "strategy"],
)
def test_a_strategy_no_search_kept_does_not_exist(
    client: TestClient, searches: InMemorySearchRegistry, path: str
) -> None:
    stored = _record(client, searches, _search(_kept(EMA)))

    response = client.get(f"{URL}/{path.format(search=stored.id)}")

    assert response.status_code == 404
    assert response.json()["type"].endswith("#not-found")


def test_a_request_out_of_range_is_refused(client: TestClient) -> None:
    for params in ({"limit": 0}, {"limit": 501}, {"symbol": ""}, {"frequency": "2d"}):
        assert client.get(URL, params=params).status_code == 422
    assert client.get(f"{URL}/not-a-uuid/{EMA.definition_hash}").status_code == 422
    assert client.get(f"{URL}/{uuid4()}/NOT-A-HASH").status_code == 422


def test_another_owners_strategies_do_not_exist(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    searches = InMemorySearchRegistry()

    def app(owner: str) -> TestClient:
        settings = ApiSettings(local_owner=owner)
        return TestClient(
            create_app(
                settings, core_settings=core_settings, toolkit=toolkit, search_registry=searches
            )
        )

    with app("alice") as alice, app("bob") as bob:
        stored = _record(alice, searches, _search(_kept(EMA)))

        assert len(alice.get(URL).json()["strategies"]) == 1
        assert bob.get(URL).json() == {"strategies": []}
        assert bob.get(f"{URL}/{stored.id}/{EMA.definition_hash}").status_code == 404


def test_without_a_database_the_strategies_are_unavailable(
    toolkit: AsyncToolkit, core_settings: Settings
) -> None:
    with TestClient(create_app(ApiSettings(), core_settings=core_settings, toolkit=toolkit)) as c:
        response = c.get(URL)

    assert response.status_code == 503
    assert response.json()["type"].endswith("#persistence-not-configured")
